"""Hamming con la notación de clase: pasos, bloques de la trama y la pestaña."""

from itertools import combinations

import pytest

from tele_ir_link import hamming
from tele_ir_link.tramas import TipoTrama, armar_trama
from tele_ir_link.ui import hamming_anim as A
from tele_ir_link.ui import hamming_pasos as H
from tele_ir_link.ui import theme, tira
from tele_ir_link.ui import parametros as P
from tele_ir_link.ui.casos import invertir
from tele_ir_link.ui.escena import EscenaTrama
from tele_ir_link.ui.simulacion import simular_parametros
from tele_ir_link.ui.tabs import hamming as tab_hamming


def _trama(metodo="crc", datos=b"abcdefghijkl"):
    return armar_trama(0, TipoTrama.DATOS, datos, metodo)


def _danar(trama, *posiciones):
    for pos in posiciones:
        trama = invertir(trama, (pos,))
    return trama


# ------------------------------------------------------------------ hamming.py

def test_la_palabra_se_acomoda_como_en_clase():
    assert H.ETIQUETAS == ("b4", "b3", "b2", "k3", "b1", "k2", "k1")
    assert [H.posicion(n) for n in H.ETIQUETAS] == [7, 6, 5, 4, 3, 2, 1]
    for nibble in range(16):
        palabra = H.bits_de(hamming.codificar(nibble))
        assert H.Pasos.dato(palabra) == f"{nibble:04b}"             # b4 es el más significativo
        for suma in H.sumas(palabra):
            assert palabra[H.columna(suma.constante)] == suma.resultado


@pytest.mark.parametrize("nibble", range(16))
def test_el_xor_de_las_k_es_el_sindrome_de_hamming_py(nibble):
    for n_errores in (0, 1, 2, 3):
        for posiciones in combinations(range(1, 8), n_errores):
            p = H.pasos_de(nibble, *posiciones)
            datos, sindrome = hamming.decodificar(H.a_numero(p.recibida))
            assert (int(p.dato(p.corregida), 2), p.posicion) == (datos, sindrome)
            assert p.invertidas == posiciones
            if n_errores == 0:
                assert p.estado == "sin error"
            elif n_errores == 1:
                assert p.estado == "corrige" and p.posicion == posiciones[0]
            elif n_errores == 2:
                assert p.estado == "corrige mal"
            else:
                assert p.estado in ("corrige mal", "no lo nota")


def test_ejemplo_de_clase():
    p = H.ejemplo_de_clase()
    assert p.enviada == (1, 0, 1, 0, 1, 0, 1)                      # 1011 -> 1010101
    assert [s.texto() for s in p.emisor] == [
        "k1 = b1 ⊕ b2 ⊕ b4 = 1 ⊕ 1 ⊕ 1 = 1",
        "k2 = b1 ⊕ b3 ⊕ b4 = 1 ⊕ 0 ⊕ 1 = 0",
        "k3 = b2 ⊕ b3 ⊕ b4 = 1 ⊕ 0 ⊕ 1 = 0"]
    assert p.recibida == (1, 0, 0, 0, 1, 0, 1)
    assert p.k == (0, 0, 1) and p.k_prima == (1, 0, 0) and p.xor == (1, 0, 1)
    assert p.posicion == 5 and p.corregida == p.enviada and p.estado == "corrige"


def test_los_tres_casos_de_error():
    for nibble in range(16):
        uno, dos, tres = H.casos_de_error(nibble)
        assert [c.distancia for c in (uno, dos, tres)] == [1, 2, 3]
        assert [c.estado for c in (uno, dos, tres)] == ["corrige", "corrige mal", "no lo nota"]
        assert H.combinaciones_de_tres(nibble) == (7, 35)


def test_distancia_minima_entre_las_16_palabras():
    palabras = [p for _, p in H.palabras()]
    distancias = [H.distancia(a, b) for a, b in combinations(palabras, 2)]
    assert min(distancias) == hamming.distancia_minima() == 3


# ------------------------------------------------------------------ bloques de la trama

def test_bloques_de_una_trama():
    enviada = _trama()
    bloques = H.bloques_de(enviada, enviada, "crc")
    assert len(bloques) == 2 * 15
    assert (bloques[6].byte, bloques[6].nombre, bloques[6].alto) == (4, "dato 1", True)
    assert bloques[6].pasos.dato(bloques[6].pasos.enviada) == f"{ord('a') >> 4:04b}"
    assert H.bloque_por_defecto(bloques) == 6                       # primer nibble de datos
    assert "Ninguno" in H.balance(bloques)


def test_bloque_danado_y_balance():
    enviada = _trama()
    # un bit en el nibble bajo del dato 2 y dos en el alto del dato 3
    recibida = _danar(enviada, 8 * 5 + 6, 8 * 6 + 0, 8 * 6 + 1)
    bloques = H.bloques_de(enviada, recibida, "crc")
    assert H.bloque_por_defecto(bloques) == 9
    assert H.bloques_danados(bloques) == [9, 10]
    assert bloques[9].pasos.estado == "corrige" and "dañado" in bloques[9].rotulo()
    assert bloques[10].pasos.estado == "corrige mal"
    assert H.balance(bloques).endswith("2 bloques dañados; 1 se corrige bien, 1 se corrige mal.")


def test_con_hamming_en_uso_las_k_llegan_en_el_check():
    enviada = _trama("hamming")
    check = 8 * (4 + 12)                    # primer bit del CHECK: k3 del primer bloque
    bloques = H.bloques_de(enviada, _danar(enviada, check), "hamming")
    assert bloques[0].pasos.invertidas == (4,) and bloques[0].pasos.posicion == 4
    assert bloques[0].pasos.estado == "corrige"


def _en_la_trama(trama, metodo, indice, *posiciones):
    """Los bits de la trama que son las ``posiciones`` (1 a 7) del bloque ``indice``."""
    byte, bajo = divmod(indice, 2)
    bits = []
    for q in posiciones:
        nombre = H.ETIQUETAS[H.POSICIONES.index(q)]
        if nombre.startswith("b"):
            bits.append(8 * (byte + 1) + 4 * bajo + "b4 b3 b2 b1".split().index(nombre))
        else:
            bits.append(H.bits_k_en_check(trama, metodo, indice)["k3 k2 k1".split().index(nombre)])
    return tuple(bits)


def test_el_bloque_por_defecto_no_se_salta_el_de_sindrome_000():
    enviada = _trama("hamming")
    nibble = H.bloques_de(enviada, enviada, "hamming")[6].pasos.dato(
        H.bloques_de(enviada, enviada, "hamming")[6].pasos.enviada)
    tres = H.casos_de_error(int(nibble, 2))[2].invertidas          # 3 bits que forman otra palabra
    # dos bloques: uno de 3 bits (síndrome 000) antes que otro de 1 bit
    recibida = _danar(enviada, *_en_la_trama(enviada, "hamming", 6, *tres),
                      *_en_la_trama(enviada, "hamming", 9, 5))
    bloques = H.bloques_de(enviada, recibida, "hamming")
    assert bloques[6].pasos.estado == "no lo nota" and bloques[6].pasos.posicion == 0
    assert H.bloque_por_defecto(bloques) == 6 and H.bloques_danados(bloques) == [6, 9]


def test_las_k_del_check_son_las_que_se_subrayan_solo_con_hamming():
    enviada = _trama("hamming")
    check = 8 * (len(enviada) - errores_tam(enviada))
    assert H.bits_k_en_check(enviada, "hamming", 0) == (check, check + 1, check + 2)
    assert H.bits_k_en_check(enviada, "hamming", 5) == tuple(range(check + 15, check + 18))
    assert H.bits_k_en_check(_trama("crc"), "crc", 5) == ()
    for i in (0, 5, 29):                   # son de verdad las k de ese bloque
        bloques = H.bloques_de(enviada, _danar(enviada, H.bits_k_en_check(enviada, "hamming", i)[0]),
                               "hamming")
        assert bloques[i].pasos.invertidas == (4,) and sum(b.pasos.distancia for b in bloques) == 1


def errores_tam(trama):
    from tele_ir_link.ui import errores
    return errores.tam_check(trama, "hamming")


# ------------------------------------------------------------------ los 7 pasos

def _p(*posiciones, nibble=0b1011):
    return H.pasos_de(nibble, *posiciones)


def test_cada_circulo_en_rojo_es_un_uno_del_sindrome():
    for nibble in range(16):
        for n in (0, 1, 2, 3):
            for pos in combinations(range(1, 8), n):
                p = _p(*pos, nibble=nibble)
                v = A.vista(p, 5)
                assert [v.circulos[k] == "mal" for k in A.KS] == [bool(x) for x in p.xor]
                assert v.sindrome is None and A.vista(p, 6).sindrome == p.xor


def test_los_pasos_con_un_error():
    p = _p(5)
    v = [A.vista(p, n) for n in range(1, 8)]
    assert v[0].bits["k1"] is None and v[0].bits["b2"] == 1
    assert v[1].calculando and v[1].bits["k1"] == 1
    assert v[2].viaja and not v[3].viaja
    assert v[3].rojos == {"b2"} and v[2].rojos == frozenset()
    assert [v[4].circulos[k] for k in A.CIRCULOS] == ["mal", "ok", "mal"]
    assert v[5].senalado == "b2" and v[5].sindrome == (1, 0, 1)
    assert v[6].corregido == "b2" and v[6].verdes == {"b2"} and not v[6].rojos
    assert all(v[6].circulos[k] == "ok" for k in A.CIRCULOS)
    assert all(len(x.texto) > 20 and "\n" not in x.texto for x in v)      # una línea por paso


def test_con_dos_errores_se_ve_que_corrige_el_bit_equivocado():
    p = _p(5, 2)
    v = A.vista(p, 7)
    assert p.estado == "corrige mal" and v.corregido not in ("b2", "k2")
    assert "equivocado" in v.texto and v.corregido in v.rojos and not v.verdes
    assert {"b2", "k2"} <= v.rojos                      # los dañados siguen mal


def test_con_errores_que_forman_otra_palabra_no_se_enciende_ningun_circulo():
    p = H.casos_de_error(0b1011)[2]
    assert p.estado == "no lo nota"
    assert all(A.vista(p, 5).circulos[k] == "ok" for k in A.CIRCULOS)
    v6, v7 = A.vista(p, 6), A.vista(p, 7)
    assert v6.sindrome == (0, 0, 0) and v6.senalado is None and "000" in v6.texto
    assert v7.corregido is None and "otra palabra válida" in v7.texto
    assert len(v7.rojos) == 3                          # B no cambia nada: siguen los 3


def test_sin_dano_todo_cuadra():
    p = _p()
    assert A.vista(p, 4).texto == "Llegó igual que salió: ningún bit dañado."
    assert A.vista(p, 7).texto.startswith("No hay nada que corregir")
    assert not A.vista(p, 4).rojos


# ------------------------------------------------------------------ la diana

def test_la_diana_tiene_las_16_palabras_en_anillos_y_siempre_marca_a_las_dos():
    for nibble in range(16):
        for n in (0, 1, 2, 3):
            for pos in combinations(range(1, 8), n):
                p = _p(*pos, nibble=nibble)
                d = A.diana(p)
                cuenta = {k: len(v) for k, v in d.anillos.items()}
                assert sum(cuenta.values()) == 16
                valida = 0 in cuenta
                assert cuenta == ({0: 1, 3: 7, 4: 7, 7: 1} if valida else
                                  {1: 1, 2: 3, 3: 4, 4: 4, 5: 3, 6: 1})
                assert sum(pt.mando for pt in d.puntos) == 1 and sum(pt.elige for pt in d.puntos) == 1
                assert d.mando.d == H.distancia(p.recibida, p.enviada)
                assert d.elige.d <= 1                  # Hamming es perfecto: siempre hay una a 0 o 1


def test_la_diana_en_los_casos_de_clase():
    sin = A.diana(_p())
    assert sin.mando.d == sin.elige.d == 0 and sin.mando == sin.elige
    uno = A.diana(_p(5))
    assert uno.mando == uno.elige and uno.mando.d == 1
    dos = A.diana(_p(5, 2))
    assert dos.mando.d == 2 and dos.elige.d == 1 and dos.mando != dos.elige
    tres = A.diana(H.casos_de_error(0b1011)[2])
    assert tres.elige.d == 0 and tres.mando.d == 3 and tres.mando != tres.elige


# ------------------------------------------------------------------ en la ventana

def _abrir(app, poner_trama, posiciones=(), metodo="crc", bloque=6, como_en_la_trama=True):
    enviada = _trama(metodo)
    bits = _en_la_trama(enviada, metodo, bloque, *posiciones) if como_en_la_trama else posiciones
    poner_trama(EscenaTrama(0, metodo, enviada, _danar(enviada, *bits), P.MEDIO_SIMULACION, 0.0))
    app.seleccionar("Hamming")
    app.update()
    return app.hamming


def _textos(cv, etiqueta=None):
    items = cv.find_all() if etiqueta is None else cv.find_withtag(etiqueta)
    return [cv.itemcget(i, "text") for i in items if cv.type(i) == "text"]


def test_ya_no_hay_tablas_ni_parrafos(app, poner_trama):
    pg = _abrir(app, poner_trama)
    for nombre in ("calculo", "casos", "palabras", "combo", "v_nota", "v_ham", "v_minima",
                   "v_conclusion", "insignia_ham"):
        assert not hasattr(pg, nombre), nombre
    assert [w.winfo_class() for w in pg.cuerpo.winfo_children()].count("Canvas") == 1


def test_por_defecto_el_primer_bloque_danado_y_los_demas_en_botones(app, poner_trama):
    enviada = _trama("hamming")
    # tres bloques dañados: 3 (alto de dato 1... ) = 6, 9 y 12
    bits = (_en_la_trama(enviada, "hamming", 6, 5) + _en_la_trama(enviada, "hamming", 9, 3)
            + _en_la_trama(enviada, "hamming", 12, 7))
    poner_trama(EscenaTrama(0, "hamming", enviada, _danar(enviada, *bits), P.MEDIO_SIMULACION, 0.0))
    app.seleccionar("Hamming")
    app.update()
    pg = app.hamming
    assert pg.bloque == 6 and "Bloque 7 de 30" in pg.v_origen.get()
    botones = [b.cget("text") for b in pg.fila_danados.winfo_children() if b.winfo_class() == "Button"]
    assert botones == ["7", "10", "13"]
    pg.fila_danados.winfo_children()[2].invoke()                # el botón del bloque 10
    app.update()
    assert pg.bloque == 9 and "Bloque 10 de 30" in pg.v_origen.get()
    pg.b_bloque_sig.invoke()
    assert pg.bloque == 10
    assert app.barra.marcados == (pg.bloques[10].byte,)


def test_a_lo_mas_ocho_botones_de_bloques_danados(app, poner_trama):
    enviada = _trama("crc", b"x" * 12)
    bits = tuple(8 * (4 + i) for i in range(12))                # un bit en cada dato: 12 bloques
    poner_trama(EscenaTrama(0, "crc", enviada, _danar(enviada, *bits), P.MEDIO_SIMULACION, 0.0))
    app.seleccionar("Hamming")
    app.update()
    hijos = app.hamming.fila_danados.winfo_children()
    assert len([b for b in hijos if b.winfo_class() == "Button"]) == 8
    assert "y 4 más" in hijos[-1].cget("text")


def test_los_pasos_se_controlan_con_los_botones_y_dicen_una_linea(app, poner_trama):
    pg = _abrir(app, poner_trama, (5,))
    tr = app.transmision
    assert tr.paso == 7 and pg.v_paso.get() == "Paso 7/7"        # al saltar a un evento: el final
    assert str(pg.b_paso_sig.cget("state")) == "disabled"
    for n in range(1, 8):
        pg.chips[n - 1].event_generate("<Button-1>")
        app.update()
        assert tr.paso == n and pg.v_paso.get() == f"Paso {n}/7"
        assert pg.v_linea.get() == A.vista(pg.pasos, n).texto
    pg.b_paso_ant.invoke()
    assert tr.paso == 6
    pg.b_paso_sig.invoke()
    assert tr.paso == 7
    assert [_t for _t in _textos(pg.cv, "veredicto_k1")] == ["k1  par ✓"]


def test_el_venn_pone_cada_bit_en_su_zona_y_colorea_los_circulos(app, poner_trama):
    pg = _abrir(app, poner_trama, (5,))
    tr = app.transmision
    p = pg.pasos
    tr.poner_paso(4)
    app.update()
    for nombre in H.ETIQUETAS:
        assert _textos(pg.cv, f"valor_{nombre}") == [str(p.recibida[H.columna(nombre)])]
    assert pg.cv.itemcget("ficha_b2", "fill") == theme.ERROR
    tr.poner_paso(5)
    app.update()
    color = {k: pg.cv.itemcget(f"circulo_{k}", "outline") for k in A.CIRCULOS}
    assert color == {"k1": theme.ERROR, "k2": theme.ACK, "k3": theme.ERROR}
    tr.poner_paso(1)
    app.update()
    assert _textos(pg.cv, "valor_k1") == [""] and pg.cv.itemcget("ficha_k1", "dash")


def test_las_k_van_punteadas_y_con_aviso_si_el_metodo_no_es_hamming(app, poner_trama):
    pg = _abrir(app, poner_trama, (5,), metodo="crc")
    app.transmision.poner_paso(7)
    app.update()
    assert pg.fila_fija.winfo_ismapped() and "no viaja" in pg.v_fija.get()
    assert pg.b_usar.winfo_ismapped()
    assert all(pg.cv.itemcget(f"ficha_{k}", "dash") for k in A.CIRCULOS)
    assert not pg.cv.itemcget("ficha_b2", "dash")
    assert app.barra.cv.find_withtag("marca_bit") == ()
    pg = _abrir(app, poner_trama, (5,), metodo="hamming")
    assert not pg.fila_fija.winfo_ismapped()
    assert not any(pg.cv.itemcget(f"ficha_{k}", "dash") for k in A.CIRCULOS)


def test_usar_hamming_cambia_el_metodo_de_la_columna(app):
    app.seleccionar("Hamming")
    app.update()
    assert app.parametros.deteccion != "hamming" and app.hamming.b_usar.winfo_ismapped()
    app.hamming.b_usar.invoke()
    app.esperar_simulacion()
    app.update()
    assert app.columna.v_deteccion.get() == P.NOMBRES_DETECCION["hamming"]
    assert app.transmision.parametros.deteccion == "hamming"
    assert app.transmision.eventos[0].enviada is not None
    assert not app.hamming.b_usar.winfo_ismapped()


def test_con_hamming_se_subrayan_en_la_tira_las_k_del_check(app, poner_trama):
    pg = _abrir(app, poner_trama, (5,), metodo="hamming")
    enviada = pg.escena.enviada
    esperado = H.bits_k_en_check(enviada, "hamming", pg.bloque)
    assert pg.marcados_bits == esperado and len(esperado) == 3
    lineas = app.barra.cv.find_withtag("marca_bit")
    assert len(lineas) == 3
    xs = sorted(app.barra.cv.coords(i)[0] for i in lineas)
    assert xs == [tira.celda(b)[0] for b in esperado]
    pg.b_bloque_sig.invoke()
    app.update()
    assert len(app.barra.cv.find_withtag("marca_bit")) == 3
    app.seleccionar("Ruido")
    app.update()
    assert app.barra.cv.find_withtag("marca_bit") == ()


def test_la_diana_marca_siempre_la_que_mando_a_y_la_que_elige_b(app, poner_trama):
    def rotulos(pg):
        return sorted(_textos(pg.cv, "rotulo_diana"), key=lambda t: "mandó" not in t)

    # sin daño: coinciden y están en el centro
    pg = _abrir(app, poner_trama)
    assert rotulos(pg) == ["la que elige B", "la que mandó A"] or \
        rotulos(pg) == ["y la que elige B", "la que mandó A"][::-1]
    assert pg.cv.find_withtag("mando") and pg.cv.find_withtag("elige")
    assert "recibida" in _textos(pg.cv, "recibida")
    # 1 bit: la misma palabra, a distancia 1
    pg = _abrir(app, poner_trama, (5,))
    assert rotulos(pg) == ["la que mandó A y la que elige B"]
    # 2 bits: dos palabras distintas
    pg = _abrir(app, poner_trama, (5, 3))
    assert rotulos(pg) == ["la que mandó A", "la que elige B"]
    # 3 bits que forman otra palabra válida: B elige la del centro, A queda en el anillo 3
    nibble = int(pg.pasos.dato(pg.pasos.enviada), 2)
    tres = H.casos_de_error(nibble)[2].invertidas
    pg = _abrir(app, poner_trama, tres, metodo="hamming")        # las k también viajan
    assert pg.pasos.estado == "no lo nota"
    assert sorted(_textos(pg.cv, "rotulo_diana")) == ["la que mandó A", "y la que elige B"] or \
        sorted(_textos(pg.cv, "rotulo_diana")) == ["la que elige B", "la que mandó A"]
    d = A.diana(pg.pasos)
    assert d.elige.d == 0 and d.mando.d == 3
    # antes del último paso B todavía no eligió
    app.transmision.poner_paso(6)
    app.update()
    assert not pg.cv.find_withtag("elige") and pg.cv.find_withtag("mando")
    app.transmision.poner_paso(3)
    app.update()
    assert not pg.cv.find_withtag("mando")


def test_trama_perdida_dice_que_b_no_recibio_nada(app, poner_trama):
    enviada = _trama("crc")
    poner_trama(EscenaTrama(0, "crc", enviada, None, P.MEDIO_SIMULACION, 0.0))
    app.seleccionar("Hamming")
    app.update()
    pg = app.hamming
    assert pg.v_sin.get() == "B no recibió nada que revisar" and not pg.cuerpo.winfo_ismapped()
    assert app.transmision.retenido is False


def test_check_con_relleno_danado_no_rompe_la_pestana(app, poner_trama):
    enviada = _trama("hamming")
    poner_trama(EscenaTrama(0, "hamming", enviada, _danar(enviada, 8 * len(enviada) - 1),
                            P.MEDIO_SIMULACION, 0.0))
    app.seleccionar("Hamming")
    app.update()
    pg = app.hamming
    assert pg.pasos is None and "no se puede analizar" in pg.v_linea.get()
    assert not pg.cv.find_all() and pg.marcados_bits == ()
    poner_trama(None)
    assert not pg.cv.find_all()


def test_antes_del_primer_evento_solo_se_ven_los_pasos_hasta_que_viaja(app, poner_trama):
    pg = _abrir(app, poner_trama, (5,))
    app.transmision.ir_a(0)
    app.update()
    assert pg.v_paso.get() == "Paso 3/7" and str(pg.b_paso_sig.cget("state")) == "disabled"
    assert "viaja" in pg.v_linea.get()


def test_con_la_reproduccion_corriendo_la_pestana_sigue_al_reloj_y_lo_detiene_7_pasos(
        app, usar_reloj, paso):
    usar_reloj()
    app.seleccionar("Hamming")
    tr = app.transmision
    tr.repetir()
    app.update()
    for _ in range(5000):
        paso(0.05)
        if tr.retenido:
            break
    assert tr.retenido and tr.paso == 1
    k, encabezado = tr.k, app.barra.v_encabezado.get()
    vistos = [app.hamming.v_paso.get()]
    for _ in range(400):
        paso(0.1)
        if app.hamming.v_paso.get() != vistos[-1]:
            vistos.append(app.hamming.v_paso.get())
        if not tr.retenido:
            break
    assert vistos == [f"Paso {n}/7" for n in range(1, 8)]
    assert tr.k == k and app.barra.v_encabezado.get() == encabezado   # el evento no cambió
    assert app.hamming.v_linea.get() == A.vista(app.hamming.pasos, 7).texto
    for _ in range(5000):
        paso(0.05)
        if tr.k > k:
            break
    assert tr.k > k
    assert app.v_estado.get() in ("Transmitiendo", "Completo", "Completo, con errores")


def test_la_rafaga_deja_3_bits_en_un_bloque_que_hamming_no_nota_y_ese_se_ve_primero(app):
    from dataclasses import replace
    from tele_ir_link.ui import casos
    from tele_ir_link.ui import transmision as T
    for metodo in ("crc", "hamming"):
        tr = T.Transmision()
        prm = replace(app.columna.parametros(), caso=casos.RAFAGA, deteccion=metodo,
                   ruido="sin ruido")
        tr.cargar(simular_parametros(prm, tr.semilla), prm)
        k = 1 + next(i for i, e in enumerate(tr.eventos)
                     if e.tipo.name == "DATOS" and e.seq == 1)
        tr.ir_a(k)
        e = tr.foco().escena
        assert e.volteados == list(range(37, 45))
        bloques = H.bloques_de(e.enviada, e.recibida, e.metodo)
        malos = H.bloques_danados(bloques)
        assert malos == [7, 8, 9]
        b = bloques[H.bloque_por_defecto(bloques)]
        assert b.indice == 7 and b.pasos.invertidas == (3, 5, 6)
        assert b.pasos.posicion == 0 and b.pasos.estado == "no lo nota"
    app.transmision.cargar(tr.resultado, replace(app.columna.parametros(), caso=casos.RAFAGA,
                                                 deteccion="hamming"))
    app.transmision.ir_a(k)
    app.seleccionar("Hamming")
    app.update()
    pg = app.hamming
    assert "Bloque 8 de 30" in pg.v_origen.get()
    app.transmision.poner_paso(5)
    app.update()
    assert all(pg.cv.itemcget(f"circulo_{c}", "outline") == theme.ACK for c in A.CIRCULOS)
    assert "otra palabra válida" in A.vista(pg.pasos, 7).texto


# ------------------------------------------------------------------ los rótulos de la diana

def _hueco(a, b):
    """Distancia (px) entre dos cajas (x0, y0, x1, y1): 0 si se tocan o se pisan."""
    return max(a[0] - b[2], b[0] - a[2], 0), max(a[1] - b[3], b[1] - a[3], 0)


def _rotulos_de_la_diana(pg):
    """{texto: caja} de los rótulos pegados a una palabra y {texto: caja} de los del centro."""
    cv = pg.cv
    junto = {cv.itemcget(i, "text"): cv.bbox(i) for i in cv.find_withtag("rotulo_diana")
             if "rotulo_centro" not in cv.gettags(i)}
    centro = {cv.itemcget(i, "text"): cv.bbox(i) for i in cv.find_withtag("rotulo_centro")}
    return junto, centro


@pytest.mark.parametrize("posiciones, invalida, quien", [
    ((5,), True, "la que mandó A y la que elige B"),          # 1 bit: coinciden en el anillo 1
    ((5, 6), True, None),                                      # 2 bits: la elegida y la de A
    ((6, 5, 3), False, None),                                  # 3 bits que forman otra válida
])
def test_los_rotulos_de_la_diana_quedan_dentro_del_lienzo_y_junto_a_su_palabra(
        app, poner_trama, posiciones, invalida, quien):
    pg = _abrir(app, poner_trama, posiciones)
    app.transmision.poner_paso(7)
    app.update()
    cv, p = pg.cv, pg.pasos
    ancho, alto = int(cv.cget("width")), int(cv.cget("height"))
    d = A.diana(p)
    assert (0 not in d.anillos) is invalida
    junto, centro = _rotulos_de_la_diana(pg)
    todos = {**junto, **centro}
    for i in cv.find_withtag("rotulo_diana") + cv.find_withtag("recibida"):
        x0, y0, x1, y1 = cv.bbox(i)
        assert 0 <= x0 and x1 <= ancho and 0 <= y0 and y1 <= alto, cv.itemcget(i, "text")
    fichas = [cv.bbox(i) for i in cv.find_withtag("ficha")]
    for texto, caja in junto.items():                            # no pisan ninguna palabra
        assert all(_hueco(caja, f) != (0, 0) for f in fichas), texto
    esperados = {}
    if d.mando.d:
        esperados["la que mandó A"] = d.mando
    if d.elige.d:
        esperados["la que elige B"] = d.elige
    if d.mando == d.elige and d.mando.d:
        esperados = {"la que mandó A y la que elige B": d.mando}
    assert set(junto) == set(esperados)
    if quien:
        assert set(junto) == {quien}
    for texto, pt in esperados.items():                          # pegado a su palabra
        ficha = cv.bbox(cv.find_withtag(f"palabra_{pt.dato}")[0])
        gx, gy = _hueco(junto[texto], ficha)
        assert gx <= 30 and gy <= 30, (texto, gx, gy)
    if invalida:                                                 # sus 7 bits, al centro
        assert "".join(map(str, p.recibida)) == cv.itemcget("palabra_recibida_texto", "text")
        x0, y0, x1, y1 = cv.bbox("palabra_recibida")
        assert abs((x0 + x1) / 2 - tab_hamming.X_DIANA) < 2 and abs(
            (y0 + y1) / 2 - tab_hamming.Y_DIANA) < 2
        assert cv.itemcget(cv.find_withtag("recibida")[0], "text") == "recibida"
        assert not cv.find_withtag("centro") and not centro
    else:                                                        # la del centro va debajo
        assert cv.find_withtag("recibida") and "la que elige B" in centro
