"""La pestaña Detección: carriles en acordeón, 7 pasos, sellos y el reloj que espera en ella."""

import pytest

from tele_ir_link.eventos import TipoEvento
from tele_ir_link.tramas import TipoTrama, armar_trama
from tele_ir_link.ui import casos, theme
from tele_ir_link.ui import deteccion_anim as D
from tele_ir_link.ui import parametros as P
from tele_ir_link.ui import transmision as T
from tele_ir_link.ui.escena import EscenaTrama
from tele_ir_link.ui.simulacion import simular_parametros


def _escena(caso=casos.DOS_BITS, metodo="crc", datos=b"abcdefghijkl", seq=1):
    enviada = armar_trama(seq, TipoTrama.DATOS, datos, metodo)
    posiciones = casos.POSICIONES.get(caso, ())
    return EscenaTrama(seq, metodo, enviada, casos.invertir(enviada, posiciones),
                       P.MEDIO_SIMULACION, 0.0)


@pytest.fixture
def abrir(app, poner_trama):
    def _abrir(escena, paso=7):
        poner_trama(escena)
        app.seleccionar("Detección")
        app.transmision.poner_paso(paso)
        app.update()
        return app.deteccion

    return _abrir


def _textos(cv):
    return [cv.itemcget(i, "text") for i in cv.find_all() if cv.type(i) == "text"]


def _sellos(pg):
    return {c: pg.cv.itemcget(pg.cv.find_withtag(f"sello_{c}")[0], "fill") if
            pg.cv.find_withtag(f"sello_{c}") else None for c in D.CARRILES}


# ------------------------------------------------------------------ el acordeón

@pytest.mark.parametrize("paso, carril", [(1, "vrc"), (2, "crc"), (3, None), (4, "vrc"),
                                          (5, "lrc"), (6, "crc"), (7, None)])
def test_en_cada_paso_se_despliega_un_solo_carril(abrir, paso, carril):
    pg = abrir(_escena(), paso)
    abiertos = pg.cv.find_withtag("abierto")
    assert pg.v_paso.get() == f"Paso {paso}/7"
    if carril is None:
        assert abiertos == ()
    else:
        assert len(abiertos) == 1 and f"carril_{carril}" in pg.cv.gettags(abiertos[0])
    assert all(pg.cv.find_withtag(f"carril_{c}") for c in D.CARRILES)       # los 4 siempre


def test_una_sola_linea_de_texto_por_paso(abrir):
    pg = abrir(_escena())
    for paso in range(1, 8):
        app = pg.tr
        app.poner_paso(paso)
        pg.update()
        assert pg.v_linea.get() and "\n" not in pg.v_linea.get()
        assert pg.v_linea.get() == D.texto_paso(pg.analisis, paso, 2)


def test_ya_no_hay_tablas_polinomios_ni_parrafos(abrir):
    pg = abrir(_escena())
    for nombre in ("tablas", "tabla", "division", "combo_byte", "combo_poli", "v_ciego",
                   "v_nota_vrc", "v_crc16", "pie_tablas", "cab_tablas"):
        assert not hasattr(pg, nombre), nombre
    assert [w.winfo_class() for w in pg.cuerpo.winfo_children()].count("Canvas") == 1


# ------------------------------------------------------------------ los sellos

def test_los_sellos_salen_a_medida_que_b_revisa(abrir):
    pg = abrir(_escena(), 3)
    assert _sellos(pg) == dict.fromkeys(D.CARRILES)
    for paso, esperados in ((4, {"ninguno", "vrc"}), (5, {"ninguno", "vrc", "lrc"}),
                            (6, set(D.CARRILES)), (7, set(D.CARRILES))):
        pg.tr.poner_paso(paso)
        pg.update()
        assert {c for c, v in _sellos(pg).items() if v} == esperados, paso


def test_dos_bits_en_un_byte(abrir):
    pg = abrir(_escena(casos.DOS_BITS), 7)
    colores = _sellos(pg)
    assert colores["vrc"] == colores["ninguno"] == theme.ERROR
    assert colores["lrc"] == colores["crc"] == theme.ACK
    assert "PASÓ SIN VERSE" in _textos(pg.cv) and "DETECTADO" in _textos(pg.cv)
    assert pg.cv.itemcget("linea_vrc", "text") == "2 bits en el mismo byte: la paridad no cambia."
    pg.tr.poner_paso(4)                       # B cuenta los unos: todos cuadran, en verde
    pg.update()
    assert not pg.cv.find_withtag("fila_mal") and pg.cv.find_withtag("fila_ok")
    assert "todos cuadran" in pg.v_linea.get()


def test_misma_columna_en_dos_bytes(abrir):
    pg = abrir(_escena(casos.COLUMNA), 7)
    colores = _sellos(pg)
    assert colores["lrc"] == theme.ERROR and colores["vrc"] == colores["crc"] == theme.ACK
    assert pg.cv.itemcget("linea_lrc", "text") == \
        "La columna b6 cambió en 2 bytes: el XOR no cambia."
    pg.tr.poner_paso(5)                       # la barra pasó y ninguna columna se prende roja
    pg.update()
    assert not pg.cv.find_withtag("columna_mala") and not pg.cv.find_withtag("marca_mala")
    assert len(pg.cv.find_withtag("marca")) == 8
    pg.tr.poner_paso(4)
    pg.update()
    assert len(pg.cv.find_withtag("fila_mal")) == 2                 # los bytes 5 y 6 no cuadran


def test_rafaga(abrir):
    pg = abrir(_escena(casos.RAFAGA), 5)
    assert len(pg.cv.find_withtag("columna_mala")) == 8 and len(pg.cv.find_withtag("marca_mala")) == 8
    pg.tr.poner_paso(4)
    pg.update()
    assert len(pg.cv.find_withtag("fila_mal")) == 2
    pg.tr.poner_paso(7)
    pg.update()
    assert "SIN DAÑO" not in _textos(pg.cv)
    assert _sellos(pg)["ninguno"] == theme.ERROR and _sellos(pg)["crc"] == theme.ACK


def test_sin_dano_dice_sin_dano_y_no_paso_sin_verse(abrir):
    pg = abrir(_escena(casos.SIN_ERRORES), 7)
    textos = _textos(pg.cv)
    assert textos.count("SIN DAÑO") == 4 and "PASÓ SIN VERSE" not in textos
    assert pg.cv.itemcget("linea_crc", "text") == "Llegó igual que salió."


# ------------------------------------------------------------------ el CRC

def test_el_crc_muestra_la_cinta_la_ventana_de_17_bits_y_el_contador(abrir):
    pg = abrir(_escena(), 2)
    n = pg.analisis.crc_a.n
    assert pg.cv.itemcget("contador", "text") == f"XOR {n} de {n}"
    x0, _, x1, _ = pg.cv.coords(pg.cv.find_withtag("ventana")[0])
    assert round((x1 - x0 - 2) / 12) == 17
    assert len(pg.cv.find_withtag("xor_lupa")) == 3                  # la lupa: los últimos 3
    assert pg.cv.find_withtag("cociente") and pg.cv.find_withtag("lupa")
    assert len(pg.cv.find_withtag("check_lleno")) == 16              # el residuo cayó al CHECK
    pg.tr.poner_paso(6)
    pg.update()
    assert pg.cv.itemcget("contador", "text") == f"XOR {pg.analisis.crc_b.n} de {pg.analisis.crc_b.n}"
    assert pg.cv.find_withtag("veredicto_crc")
    assert not pg.cv.find_withtag("check_caido")


def test_con_crc_sin_dano_b_obtiene_residuo_cero_en_verde(abrir):
    pg = abrir(_escena(casos.SIN_ERRORES), 6)
    assert "0: cuadra" in pg.cv.itemcget("veredicto_crc", "text")
    assert pg.cv.itemcget("veredicto_crc", "fill") == theme.ACK
    pg = abrir(_escena(casos.UN_BIT), 6)
    assert "distinto de 0" in pg.cv.itemcget("veredicto_crc", "text")
    assert pg.cv.itemcget("veredicto_crc", "fill") == theme.ERROR


def test_a_mitad_del_paso_la_division_va_a_medias(app, abrir):
    pg = abrir(_escena(), 2)
    tr, n = app.transmision, pg.analisis.crc_a.n
    tr.reproduciendo, tr.retenido, tr._seg_paso = True, True, 0.9        # a los 0.9 s: 2 XOR
    tr._duraciones = pg.analisis.duraciones
    tr._avisar(T.PASO)
    app.update()
    assert pg.cv.itemcget("contador", "text") == f"XOR 2 de {n}"
    assert len(pg.cv.find_withtag("xor_lupa")) == 2 and not pg.cv.find_withtag("check_lleno")
    tr._seg_paso = 0.0
    tr._avisar(T.PASO)
    app.update()
    assert pg.cv.itemcget("contador", "text") == f"XOR 0 de {n}"
    assert not pg.cv.find_withtag("xor_lupa")


# ------------------------------------------------------------------ el método de la columna

def test_los_check_del_metodo_en_uso_van_enteros_y_los_demas_punteados(abrir):
    pg = abrir(_escena(metodo="lrc"), 7)
    dash = {c: {pg.cv.itemcget(i, "dash") for i in pg.cv.find_withtag(f"check_{c}")}
            for c in ("vrc", "lrc", "crc")}
    assert dash["lrc"] == {""} and dash["vrc"] != {""} and dash["crc"] != {""}
    assert "en_uso_lrc" in [t for i in pg.cv.find_withtag("en_uso_lrc")
                            for t in pg.cv.gettags(i)]
    assert not pg.cv.find_withtag("en_uso_vrc") and "no viaja" in " ".join(_textos(pg.cv))
    assert "Punteado: no viaja" in pg.v_fija.get() and "llegó intacto" in \
        pg.v_fija.get()


def test_cada_carril_que_no_es_el_de_la_columna_tiene_su_boton(app, abrir):
    pg = abrir(_escena(metodo="crc"), 7)
    assert [c for c in D.CARRILES if pg.botones[c].winfo_ismapped()] == ["ninguno", "vrc", "lrc"]
    pg = abrir(_escena(metodo="hamming"), 7)
    assert all(pg.botones[c].winfo_ismapped() for c in D.CARRILES)
    assert pg.botones["vrc"].cget("text") == "Usar este método"


@pytest.mark.parametrize("carril", ["ninguno", "vrc", "lrc"])
def test_usar_este_metodo_cambia_la_columna_y_simula_otra_vez(app, carril):
    app.seleccionar("Detección")
    app.update()
    assert app.parametros.deteccion == "crc"
    app.deteccion.botones[carril].invoke()
    app.esperar_simulacion()
    app.update()
    assert app.columna.v_deteccion.get() == P.NOMBRES_DETECCION[carril]
    assert app.transmision.parametros.deteccion == carril
    assert not app.deteccion.botones[carril].winfo_ismapped()


def test_se_subraya_en_la_tira_el_check_del_metodo_de_la_columna(app, abrir):
    pg = abrir(_escena(metodo="crc"), 7)
    n = len(pg.escena.enviada)
    assert app.barra.marcados == (n - 2, n - 1)
    pg = abrir(_escena(metodo="lrc"), 7)
    assert app.barra.marcados == (len(pg.escena.enviada) - 1,)
    pg = abrir(_escena(metodo="ninguno"), 7)
    assert app.barra.marcados == ()


def test_la_paridad_impar_cambia_el_vrc_y_no_la_transmision(app, abrir):
    pg = abrir(_escena(casos.SIN_ERRORES), 7)
    eventos = list(app.transmision.eventos)
    pg.v_paridad.set("impar")
    pg._cambio_paridad()
    app.update()
    assert any("VRC impar" in t for t in _textos(pg.cv)) and pg.analisis.paridad == "impar"
    assert app.transmision.eventos == eventos
    assert app.transmision.resultado.escenario.deteccion == "crc"


# ------------------------------------------------------------------ tramas largas y viaje

def test_una_trama_larga_recorta_los_renglones_y_crece_con_el_cuerpo(abrir):
    pg = abrir(_escena(casos.DOS_BITS, datos=bytes(100), seq=1), 4)
    assert len(pg.cv.find_withtag("hueco")) >= 1
    assert int(pg.cv.cget("height")) <= 4 * 58 + 420
    pg.tr.poner_paso(2)
    pg.update()
    assert pg.cv.itemcget("contador", "text").startswith("XOR ")


def test_el_viaje_y_el_veredicto_llenan_el_espacio_de_los_pasos_sin_carril(abrir):
    pg = abrir(_escena(casos.UN_BIT), 3)
    assert pg.cv.find_withtag("paquete") and "1 bit suelto" in _textos(pg.cv)
    pg.tr.poner_paso(7)
    pg.update()
    assert pg.cv.itemcget("decision", "text") == pg.foco.decision.texto
    assert pg.v_linea.get() == "Lo detectan los tres: VRC, LRC y CRC-16."


def test_con_un_ack_los_papeles_se_invierten(app, poner_trama):
    enviada = armar_trama(0, TipoTrama.ACK, b"", "crc")
    poner_trama(EscenaTrama(0, "crc", enviada, casos.invertir(enviada, (13,)), P.MEDIO_SIMULACION,
                            0.0, tipo=TipoEvento.ACK))
    app.seleccionar("Detección")
    app.transmision.poner_paso(2)
    app.update()
    assert app.deteccion.v_linea.get().startswith("B divide")
    assert "el ACK 0" in app.deteccion.v_titulo.get()


# ------------------------------------------------------------------ el reloj en la pestaña

def _con_pasos(caso=casos.DOS_BITS, metodo="crc", guion=T.DETECCION):
    tr = T.Transmision()
    prm = P.Parametros(P.MEDIO_SIMULACION, 100.0, P.SENTIDO, "sin ruido",
                              P.config_de_ruido("blanco", "sin ruido"),
                              metodo, "retroceda_n", 4, 12, P.MENSAJE_DEFECTO, caso=caso)
    tr.cargar(simular_parametros(prm, tr.semilla), prm)
    tr.activar_pasos(True, guion)
    return tr


def test_el_reloj_espera_en_la_trama_danada_y_los_pasos_duran_lo_suyo():
    tr = _con_pasos()
    tr.repetir()
    while not tr.retenido:
        tr.avanzar(0.05)
    k, t = tr.k, tr.t
    assert tr.paso == 1 and tr.progreso_paso == 0
    vistos, segundos = [1], 0.0
    while tr.retenido:
        tr.avanzar(0.05)
        segundos += 0.05
        if tr.retenido and tr.paso != vistos[-1]:
            vistos.append(tr.paso)
    assert vistos == [1, 2, 3, 4, 5, 6, 7] and tr.k == k and tr.t == t
    assert 14.5 <= segundos <= 16.5                                  # unos 15 s por trama
    assert tr.duracion_paso(2) == tr.duracion_paso(6) == pytest.approx(4.0)
    assert tr.duracion_paso(3) == D.SEG_PASO


def test_el_progreso_del_paso_avanza_con_el_reloj_y_en_pausa_es_el_paso_completo():
    tr = _con_pasos()
    tr.repetir()
    while not tr.retenido:
        tr.avanzar(0.05)
    avisos = []
    tr.suscribir(avisos.append)
    tr.avanzar(0.7)
    assert tr.progreso_paso == pytest.approx(0.5) and avisos and set(avisos) == {T.PASO}
    tr.alternar()                                                     # pausa
    assert tr.progreso_paso == 1.0
    tr.alternar()
    assert tr.paso == 1


def test_solo_las_tramas_de_datos_danadas_detienen_el_reloj():
    tr = _con_pasos(casos.SIN_ERRORES)
    tr.repetir()
    for _ in range(20000):
        if not tr.reproduciendo:
            break
        tr.avanzar(0.05)
        assert not tr.retenido
    assert tr.terminada
    tr = _con_pasos(casos.DOS_BITS)
    tr.repetir()
    paradas = set()
    for _ in range(40000):
        if not tr.reproduciendo:
            break
        tr.avanzar(0.05)
        if tr.retenido:
            paradas.add(tr.k)
    assert len(paradas) == 1 and tr.eventos[next(iter(paradas)) - 1].tipo is TipoEvento.DATOS


def test_cambiar_de_pestana_suelta_el_reloj_y_cada_guion_es_suyo():
    tr = _con_pasos()
    tr.repetir()
    while not tr.retenido:
        tr.avanzar(0.05)
    tr.activar_pasos(True, T.HAMMING)                                # otra animación: se suelta
    assert not tr.retenido and tr.guion == T.HAMMING
    tr.activar_pasos(False)
    assert tr.guion is None


def test_en_el_evento_cero_solo_se_ven_los_tres_primeros_pasos(app, abrir):
    pg = abrir(_escena(), 7)
    app.transmision.ir_a(0)
    app.update()
    assert pg._limite() == 3 and pg.v_paso.get() == "Paso 3/7"
    assert str(pg.b_paso_sig.cget("state")) == "disabled"


def test_tocar_el_encabezado_de_un_carril_va_a_su_paso(app, abrir):
    pg = abrir(_escena(), 7)
    pg.cv.event_generate("<Button-1>", x=300, y=58 * 2 + 20)         # el encabezado del LRC
    app.update()
    assert app.transmision.paso == 5 and len(pg.cv.find_withtag("abierto")) == 1
