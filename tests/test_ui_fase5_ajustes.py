"""Cierre de la fase 5: Señal y errores con el escenario del Enlace, formato de distancia, tope
del mensaje, rótulos encimados y la pestaña Comparar ARQ."""

import threading

import pytest

from tele_ir_link import experimentos as X
from tele_ir_link.arq import MODOS, NIVELES_RUIDO
from tele_ir_link.canal import MEDIOS, ConfigRuido, Sentido
from tele_ir_link.eventos import Estado, TipoEvento
from tele_ir_link.ui import comparar as C
from tele_ir_link.ui import demo, theme
from tele_ir_link.ui import enlace as E
from tele_ir_link.ui import parametros as P
from tele_ir_link.ui.parametros import Parametros
from tele_ir_link.ui.simulacion import simular_parametros


def _p(**cambios):
    base = dict(medio="par_trenzado_utp", distancia_m=100.0, sentido=Sentido.DUPLEX,
                ruido="alto", config_ruido=NIVELES_RUIDO["alto"], deteccion="crc",
                arq="retroceda_n", ventana=4, fragmento=12, mensaje=P.MENSAJE_DEFECTO)
    base.update(cambios)
    return Parametros(**base)


def _textos(canvas):
    return [canvas.itemcget(i, "text") for i in canvas.find_all() if canvas.type(i) == "text"]


# --------------------------------------------------------------------- formato de distancia

@pytest.mark.parametrize("metros,texto", [
    (0.05, "5 cm"), (1, "1 m"), (100, "100 m"), (185, "185 m"), (1850, "1.85 km"),
    (40_000, "40 km"), (99_999, "100 km"), (100_000, "100 km"),
    (71_572_000, "71 572 km"), (715_720_000, "715 720 km")])
def test_formato_de_distancia(metros, texto):
    assert P.formato_distancia(metros) == texto


def test_el_satelite_se_ve_como_71_572_km(app):
    app.columna.v_medio.set(MEDIOS["satelite_geo"].nombre)
    app.columna._al_cambiar_medio()
    assert app.columna.v_distancia.get() == "71 572 km"


# --------------------------------------------------------------------- tope del mensaje

def test_limitar_mensaje():
    assert P.limitar_mensaje("hola") == ("hola", False)
    exacto = "a" * P.MAX_MENSAJE_BYTES
    assert P.limitar_mensaje(exacto) == (exacto, False)
    largo, recortado = P.limitar_mensaje("a" * 3000)
    assert recortado and len(largo) == P.MAX_MENSAJE_BYTES
    euros, recortado = P.limitar_mensaje("€" * 1000)          # 3 bytes cada uno
    assert recortado and len(euros.encode("utf-8")) <= P.MAX_MENSAJE_BYTES
    assert set(euros) == {"€"}                                # no se partió ningún carácter
    assert len(euros.encode("utf-8")) > P.MAX_MENSAJE_BYTES - 3


def test_la_columna_avisa_cuando_el_mensaje_pasa_de_2_kb(app):
    col = app.columna
    assert not col.aviso_tope.winfo_manager() and not col.parametros().mensaje_recortado
    col.texto.delete("1.0", "end")
    col.texto.insert("1.0", "x" * 3000)
    col._emitir()
    app.update()
    p = col.parametros()
    assert p.mensaje_recortado and len(p.mensaje.encode("utf-8")) == P.MAX_MENSAJE_BYTES
    assert col.aviso_tope.winfo_manager() and "2 KB" in col.v_tope.get()
    assert col.v_conteo.get().startswith(f"{P.MAX_MENSAJE_BYTES} bytes")
    col.texto.delete("1.0", "end")
    col.texto.insert("1.0", "corto")
    col._emitir()
    assert not col.aviso_tope.winfo_manager()


def test_el_enlace_simula_el_mensaje_recortado_y_lo_dice(app):
    col, pg = app.columna, app.enlace
    col.texto.delete("1.0", "end")
    col.texto.insert("1.0", "y" * 5000)
    col._emitir()
    pg.esperar_simulacion()
    pg.rep.cancelar()
    assert len(pg.esc.mensaje) == P.MAX_MENSAJE_BYTES
    assert f"recortado a {P.MAX_MENSAJE_BYTES} bytes" in pg.v_aviso.get()


def test_un_mensaje_de_2_kb_con_fragmentos_de_1_byte_se_simula_y_se_dibuja():
    res = simular_parametros(_p(mensaje="z" * P.MAX_MENSAJE_BYTES, fragmento=1,
                                config_ruido=ConfigRuido()))
    assert res.escenario.total == P.MAX_MENSAJE_BYTES and res.caido is None


# --------------------------------------------------------------------- Señal y errores

@pytest.mark.parametrize("modo", MODOS)
def test_senal_inicial_es_la_primera_danada(modo):
    res = simular_parametros(_p(arq=modo))
    esc = res.escenario
    i = E.indice_senal_inicial(esc)
    danadas = [k for k, e in enumerate(esc.eventos)
               if e.tipo is TipoEvento.DATOS and e.estado is Estado.DANADA]
    assert danadas and i == danadas[0]
    assert esc.eventos[i].recibida is not None


def test_senal_inicial_sin_danadas_es_la_primera_trama():
    res = simular_parametros(_p(config_ruido=ConfigRuido(), medio="fibra_multimodo"))
    esc = res.escenario
    assert not any(e.estado is Estado.DANADA for e in esc.eventos)
    i = E.indice_senal_inicial(esc)
    assert i == next(k for k, e in enumerate(esc.eventos) if e.tipo is TipoEvento.DATOS)


def test_senal_inicial_sin_tramas_que_mostrar():
    assert E.indice_senal_inicial(simular_parametros(_p(mensaje="")).escenario) is None
    todo_perdido = simular_parametros(_p(config_ruido=ConfigRuido(prob_perdida=1.0)))
    assert E.indice_senal_inicial(todo_perdido.escenario) is None


def test_senal_y_errores_abre_la_primera_danada_del_enlace_y_no_la_demo(app):
    esc = app.enlace.esc
    i = E.indice_senal_inicial(esc)
    assert i is not None
    escena = app.senal.escena
    assert escena is not None and escena.evento == (i + 1, len(esc.eventos))
    assert escena.enviada == esc.eventos[i].enviada and escena.recibida == esc.eventos[i].recibida
    assert escena.recibida != demo.escena_demo(app.columna.parametros()).recibida
    assert app.senal.v_evento.get() == f"Evento {i + 1} de {len(esc.eventos)}"


def test_senal_y_errores_sigue_los_cambios_del_enlace(app):
    app.columna.v_medio.set(MEDIOS["infrarrojo"].nombre)
    app.columna._al_cambiar_medio()
    app.enlace.esperar_simulacion()
    app.senal._aplicar()
    esc = app.enlace.esc
    assert app.senal.escena.medio == "infrarrojo" == esc.medio


def test_senal_y_errores_sin_tramas_muestra_un_aviso_y_no_falla(app):
    app.enlace.mostrar(simular_parametros(_p(config_ruido=ConfigRuido(prob_perdida=1.0))))
    app.enlace.rep.cancelar()
    pg = app.senal
    assert pg.escena is None and "Ninguna trama llegó" in pg.v_sub.get()
    pg._alternar()
    pg._mover(1)
    pg._elegir_byte(3)
    pg._dibujar_progreso()
    assert pg.escena is None
    # cuando vuelve a haber una, se muestra
    app.enlace.mostrar(simular_parametros(_p()))
    app.enlace.rep.cancelar()
    assert pg.escena is not None and "Ninguna trama" not in pg.v_sub.get()


def test_abrir_desde_la_bitacora_gana_al_valor_por_defecto(app):
    pg = app.enlace
    esc = pg.esc
    otra = next(k for k, e in enumerate(esc.eventos)
                if e.tipo is TipoEvento.DATOS and e.recibida is not None
                and k != E.indice_senal_inicial(esc))
    app.abrir_senal(E.escena_de_evento(esc, otra))
    assert app.senal.escena.evento[0] == otra + 1
    app.senal.fijar_defecto(None)               # un valor por defecto nuevo no pisa lo abierto
    assert app.senal.escena.evento[0] == otra + 1


# --------------------------------------------------------------------- rótulos encimados

def _cajas(cv, empiezan):
    return [cv.bbox(i) for i in cv.find_all()
            if cv.type(i) == "text" and cv.itemcget(i, "text").startswith(empiezan)]


def _encimadas(cajas):
    return [(a, b) for k, a in enumerate(cajas) for b in cajas[k + 1:]
            if a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]]


@pytest.mark.parametrize("avance", (0.4, 1.0))
def test_en_infrarrojo_los_rotulos_de_ack_y_nak_no_se_encimas(app, avance):
    p = _p(medio="infrarrojo", distancia_m=1.0, sentido=Sentido.SEMIDUPLEX,
           arq="rechazo_selectivo")
    pg = app.enlace
    pg.mostrar(simular_parametros(p))
    pg.rep.cancelar()
    pg.cursor, pg._idx_cache = pg.t_total * avance, -1
    pg._dibujar_todo()
    app.update()
    cajas = _cajas(pg.cvd, ("ACK", "NAK", "temporizador"))
    assert cajas and not _encimadas(cajas)
    # y sí había más respuestas de las que cupieron: lo oculto sigue en la bitácora
    vistas = sum(1 for e in pg.esc.eventos if e.tipo in (TipoEvento.ACK, TipoEvento.NAK)
                 and e.t <= pg.cursor + E.EPS)
    assert vistas >= 1


def test_utp_no_oculta_nada_si_cabe(app):
    pg = app.enlace
    pg.mostrar(simular_parametros(_p(config_ruido=ConfigRuido(), medio="fibra_multimodo",
                                     mensaje="hola")))
    pg.rep.cancelar()
    pg.cursor, pg._idx_cache = pg.t_total, -1
    pg._dibujar_todo()
    assert len(_cajas(pg.cvd, "ACK")) == sum(1 for e in pg.esc.eventos
                                             if e.tipo is TipoEvento.ACK)


AVISO_OCULTAS = "etiquetas ocultas"


def test_infrarrojo_avisa_que_hay_etiquetas_ocultas_y_utp_no(app):
    pg = app.enlace
    pg.mostrar(simular_parametros(_p(medio="infrarrojo", distancia_m=1.0,
                                     sentido=Sentido.SEMIDUPLEX, arq="rechazo_selectivo")))
    pg.rep.cancelar()
    pg.cursor, pg._idx_cache = pg.t_total * 0.4, -1
    pg._dibujar_todo()
    assert pg._rotulos_ocultos > 0
    assert any(AVISO_OCULTAS in t for t in _textos(pg.cvd))
    pg.mostrar(simular_parametros(_p(config_ruido=ConfigRuido(), medio="fibra_multimodo",
                                     mensaje="hola")))
    pg.rep.cancelar()
    pg.cursor, pg._idx_cache = pg.t_total, -1
    pg._dibujar_todo()
    assert pg._rotulos_ocultos == 0
    assert not any(AVISO_OCULTAS in t for t in _textos(pg.cvd))


# --------------------------------------------------------------------- textos que no se tocan

def _cajas_visibles(cv):
    """Cajas de los textos que se ven enteros (sin las letras A/B, del margen, ni lo que el
    lienzo recorta, como el número de una trama que apenas asoma por la derecha)."""
    return [(cv.itemcget(i, "text"), cv.bbox(i)) for i in cv.find_all()
            if cv.type(i) == "text" and cv.bbox(i)[0] >= E.X_BASE - 4
            and cv.bbox(i)[2] <= int(cv.cget("width"))]


def _tocan(cajas):
    return [(a[0], b[0]) for k, a in enumerate(cajas) for b in cajas[k + 1:]
            if a[1][0] < b[1][2] and b[1][0] < a[1][2]
            and a[1][1] < b[1][3] and b[1][1] < a[1][3]]


@pytest.mark.parametrize("modo", MODOS)
def test_ningun_texto_del_diagrama_ni_del_mensaje_se_toca(app, modo):
    # el medio y la distancia salen de la tabla de medios: un enlace al límite, con tramas
    # dañadas, perdidas y reenvíos seguidos
    p = _p_enlace_al_limite(arq=modo)
    pg = app.enlace
    pg.mostrar(simular_parametros(p))
    pg.rep.cancelar()
    assert any(e.estado is Estado.DANADA for e in pg.esc.eventos)
    tiempos = sorted({e.t for e in pg.esc.eventos}) + [pg.t_total]
    tiempos = tiempos[::max(1, len(tiempos) // 14)] + [pg.t_total]     # unas 15 posiciones
    ocultas = 0
    for t in tiempos:
        pg.cursor, pg._idx_cache = t, -1
        pg._dibujar_todo()
        assert not _tocan(_cajas_visibles(pg.cvd)), (modo, t)
        assert not _tocan(_cajas_visibles(pg.cvm)), (modo, t)
        ocultas += pg._rotulos_ocultos
        textos = _textos(pg.cvd)
        assert (pg._rotulos_ocultos > 0) == any(AVISO_OCULTAS in x for x in textos)
        for i in pg.cvd.find_all():                      # el aviso y los rótulos caben a la derecha
            if pg.cvd.type(i) == "text" and (AVISO_OCULTAS in pg.cvd.itemcget(i, "text")
                                             or pg.cvd.itemcget(i, "text").startswith("A ")):
                assert pg.cvd.bbox(i)[2] <= int(pg.cvd.cget("width"))
                assert pg.cvd.bbox(i)[0] >= E.X_BASE - 4
        retrocesos = [x for x in textos if x.startswith(("A retrocede", "A reenvía"))]
        assert len(retrocesos) == len(set(retrocesos))   # la misma frase, una sola vez
    assert ocultas > 0              # este enlace sí amontona rótulos: se avisó


# --------------------------------------------------------------------- Comparar: textos

def test_comparar_el_titulo_del_diagrama_no_queda_tapado(app):
    pg = _abrir(app)
    for modo in MODOS:
        cv = pg.cvs[modo]
        titulo = next(i for i in cv.find_all() if cv.type(i) == "text"
                      and cv.itemcget(i, "text") == P.NOMBRES_ARQ[modo])
        tapas = [i for i in cv.find_all() if cv.type(i) == "rectangle"
                 and cv.itemcget(i, "fill") == theme.PAPEL]
        assert tapas and titulo
        assert cv.bbox(titulo)[3] <= min(cv.coords(i)[1] for i in tapas)   # ni la "y" se corta
        assert cv.bbox(titulo)[3] <= int(cv.cget("height"))


def test_comparar_un_modo_terminado_dice_cuando_termino_si_el_tramo_esta_vacio(app):
    pg = _abrir(app)
    pg.cursor = pg.t_total * 6               # el cursor común ya pasó el final de todos
    pg._dibujar_todo()
    for modo in MODOS:
        textos = _textos(pg.cvs[modo])
        fin = pg.escala.texto(C.tiempo_total(pg.corridas[modo]))
        assert f"Terminó en {fin}, antes de este tramo" in textos
    pg.cursor = 0.0                          # al inicio no hay nada que explicar
    pg._dibujar_todo()
    assert not any("antes de este tramo" in t for m in MODOS for t in _textos(pg.cvs[m]))


# --------------------------------------------------------------------- un enlace que se cae
# Combinación de la columna que hace caer el enlace en algunos modos pero no en todos: STP,
# ruido "medio", fragmento 12 y ~140 m. A esa distancia el ruido del medio daña ~4 de cada 5
# tramas; retroceda N (que repone más rápido) aguanta y pare y espere / selectivo se caen
# en varias corridas. La distancia se calcula del medio (no es un valor fijo del canal).

P_TRAMA_DANADA = 0.79       # probabilidad de que una trama llegue dañada que se busca


def _distancia_enlace_al_limite(medio_clave: str, fragmento: int) -> float:
    medio = MEDIOS[medio_clave]
    bits = P.tamano_trama(fragmento, "crc") * 8
    lo, hi = P.limites_distancia(medio)
    for _ in range(60):                       # biseccion: la BER sube con la distancia
        mid = (lo + hi) / 2
        if 1 - (1 - medio.prob_error_bit(mid)) ** bits < P_TRAMA_DANADA:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def _p_enlace_al_limite(**cambios):
    d = _distancia_enlace_al_limite("par_trenzado_stp", 12)
    return _p(medio="par_trenzado_stp", distancia_m=d, ruido="medio",
              config_ruido=NIVELES_RUIDO["medio"], fragmento=12, **cambios)


def test_enlace_al_limite_algunos_modos_caen_y_el_mas_rapido_no_es_uno_de_ellos():
    resumen = C.promediar(_p_enlace_al_limite(), corridas=5)
    assert any(r.fallos for r in resumen.values())
    assert not all(r.fallos == r.corridas for r in resumen.values())
    entrega_max = max(r.entrega for r in resumen.values())
    mejor = C.mas_rapido(resumen)
    assert mejor is not None and resumen[mejor].entrega == entrega_max
    # el modo que se cae cuenta su tiempo hasta la caída, que no puede ganar por rendirse antes
    for r in resumen.values():
        if r.entrega < entrega_max:
            assert r.modo != mejor
    assert "cayó en" in C.conclusion(resumen) and "hasta la caída" in C.conclusion(resumen)


def test_comparar_muestra_el_aviso_de_enlace_caido_en_la_tarjeta(app):
    pg = _abrir(app)
    p = _p_enlace_al_limite()
    pg.resumen = C.promediar(p, corridas=5)
    pg.n_corridas = next(iter(pg.resumen.values())).corridas
    pg._dibujar_tarjetas()
    for modo, r in pg.resumen.items():
        textos = _textos(pg.tarjetas[modo])
        aviso = [t for t in textos if t.startswith("Enlace caído en")]
        assert bool(aviso) == bool(r.fallos)
        if r.fallos:
            assert f"Enlace caído en {r.fallos} de {r.corridas} corridas" in aviso[0]
        assert ("Más rápido" in textos) == (modo == C.mas_rapido(pg.resumen))
        assert f"{r.entrega:.0%}" in textos


# --------------------------------------------------------------------- experimentos.comparar_modos

def test_comparar_modos_forma_y_repetibilidad():
    mensaje = P.MENSAJE_DEFECTO.encode()
    a = X.comparar_modos(mensaje, NIVELES_RUIDO["medio"], corridas=6, tam_fragmento=12)
    assert tuple(a) == MODOS
    for modo, r in a.items():
        assert r.modo == modo and r.corridas == 6 and r.fallos == 0
        assert 0 < r.eficiencia <= 1 and r.tramas_enviadas >= 8 and r.tiempo_total_s > 0
    assert a == X.comparar_modos(mensaje, NIVELES_RUIDO["medio"], corridas=6, tam_fragmento=12)


def test_comparar_modos_con_enlace_caido_cuenta_el_tiempo_hasta_la_caida():
    r = X.comparar_modos(P.MENSAJE_DEFECTO.encode(), ConfigRuido(prob_perdida=1.0), corridas=3,
                         tam_fragmento=12)
    for resumen in r.values():
        assert resumen.fallos == 3 and resumen.tiempo_total_s > 0
        assert resumen.entrega == 0.0
        assert resumen.eficiencia == 0.0 and resumen.timeouts > 0


def test_comparar_modos_entrega_es_la_fraccion_de_corridas_correctas():
    r = X.comparar_modos(P.MENSAJE_DEFECTO.encode(), ConfigRuido(), corridas=3, tam_fragmento=12)
    assert all(x.entrega == 1.0 for x in r.values())


def test_comparar_modos_y_barrido_ruido_dan_el_mismo_tiempo_promedio():
    mensaje, kw = P.MENSAJE_DEFECTO.encode(), dict(corridas=5, tam_fragmento=12, semilla=7)
    # prob_bit bajo (terminan) y prob_perdida total no es un parámetro del barrido, así que el
    # caso de enlace caído se compara con un max_reintentos mínimo y ruido muy alto
    for valor, extra in ((0.002, {}), (0.2, {"max_reintentos": 1})):
        barrido = X.barrido_ruido("prob_bit", [valor], mensaje=mensaje, **kw, **extra)
        comp = X.comparar_modos(mensaje, ConfigRuido(prob_bit=valor), **kw, **extra)
        for modo in MODOS:
            s, c = barrido.series[modo], comp[modo]
            assert c.tiempo_total_s == pytest.approx(s.tiempo_total_s[0])
            assert c.entrega == pytest.approx(s.entrega[0])
            assert c.fallos == s.fallos[0]


def test_comparar_modos_se_puede_cancelar_y_valida():
    with pytest.raises(InterruptedError):
        X.comparar_modos(b"hola", ConfigRuido(), cancelado=lambda: True)
    with pytest.raises(ValueError):
        X.comparar_modos(b"hola", ConfigRuido(), corridas=0)


def test_sin_ruido_los_tres_modos_tardan_lo_mismo_o_los_con_ventana_menos():
    r = X.comparar_modos(P.MENSAJE_DEFECTO.encode(), ConfigRuido(), corridas=2,
                         medio="fibra_multimodo", tam_fragmento=12)
    assert r["retroceda_n"].tiempo_total_s < r["pare_espera"].tiempo_total_s
    assert r["rechazo_selectivo"].tiempo_total_s < r["pare_espera"].tiempo_total_s


# --------------------------------------------------------------------- ui/comparar.py

def test_motivo_sin_comparacion():
    assert C.motivo_sin_comparacion(_p()) is None
    assert "canal de regreso" in C.motivo_sin_comparacion(_p(sentido=Sentido.SIMPLEX))
    assert "No hay mensaje" in C.motivo_sin_comparacion(_p(mensaje=""))
    assert C.motivo_sin_comparacion(_p(sentido=Sentido.SEMIDUPLEX)) is None


def test_corridas_para_el_tamano_del_mensaje():
    assert C.corridas_para(_p()) == 20
    assert C.corridas_para(_p(mensaje="x" * 2048, fragmento=12)) == 20       # 171 tramas
    assert C.corridas_para(_p(mensaje="x" * 2048, fragmento=1)) == C.MIN_CORRIDAS


def test_correr_modos_solo_cambia_el_arq():
    corridas = C.correr_modos(_p())
    assert tuple(corridas) == MODOS
    for modo, res in corridas.items():
        esc = res.escenario
        assert esc.modo == modo and esc.mensaje == P.MENSAJE_DEFECTO.encode()
        assert (esc.medio, esc.distancia_m, esc.fragmento, esc.deteccion) == \
            ("par_trenzado_utp", 100.0, 12, "crc")
    assert corridas["pare_espera"].escenario.ventana == 1
    assert corridas["retroceda_n"].escenario.ventana == 4
    assert C.correr_modos(_p())["retroceda_n"].escenario.eventos == \
        corridas["retroceda_n"].escenario.eventos          # misma semilla: repetible


def test_promediar_usa_los_parametros_de_la_columna():
    resumen = C.promediar(_p(), corridas=4)
    assert tuple(resumen) == MODOS and all(r.corridas == 4 for r in resumen.values())
    assert C.mas_rapido(resumen) in MODOS
    # con ruido alto y ventana, el selectivo no tarda más que pare y espere
    assert resumen["rechazo_selectivo"].tiempo_total_s < resumen["pare_espera"].tiempo_total_s


def _resumen(tiempos, efi=None, fallos=None, corridas=20, entrega=None):
    efi = efi or {m: 0.5 for m in MODOS}
    fallos = fallos or {m: 0 for m in MODOS}
    entrega = entrega or {m: 1.0 - fallos[m] / corridas for m in MODOS}
    return {m: X.ResumenModo(m, corridas, efi[m], 0.0, 1.0, 1.0, 10.0, tiempos[m], 0.0,
                             fallos[m], entrega[m]) for m in MODOS}


def test_conclusion_dice_quien_gana_y_que_es_un_promedio():
    r = _resumen({"pare_espera": 100e-6, "retroceda_n": 80e-6, "rechazo_selectivo": 50e-6})
    texto = C.conclusion(r)
    assert texto.startswith("Rechazo selectivo termina primero: 50.00 µs en promedio, 50% menos "
                            "que Pare y espere (100.00 µs).")
    assert "Promedio de 20 corridas con distintas semillas." in texto
    assert C.mas_rapido(r) == "rechazo_selectivo"


def test_conclusion_avisa_si_otro_modo_repite_menos_tramas():
    r = _resumen({"pare_espera": 100e-6, "retroceda_n": 80e-6, "rechazo_selectivo": 50e-6},
                 efi={"pare_espera": 0.9, "retroceda_n": 0.5, "rechazo_selectivo": 0.7})
    assert "Pare y espere repite menos tramas (eficiencia 90%) pero no es el más rápido." \
        in C.conclusion(r)


def test_conclusion_no_habla_de_eficiencia_si_hubo_caidas():
    t = {"pare_espera": 100e-6, "retroceda_n": 80e-6, "rechazo_selectivo": 50e-6}
    efi = {"pare_espera": 0.9, "retroceda_n": 0.5, "rechazo_selectivo": 0.7}
    con = _resumen(t, efi=efi, fallos={"pare_espera": 0, "retroceda_n": 3,
                                       "rechazo_selectivo": 0})
    assert "repite menos tramas" not in C.conclusion(con)
    sin = _resumen(t, efi=efi)
    assert "repite menos tramas" in C.conclusion(sin)


def test_conclusion_cuando_casi_empatan():
    r = _resumen({"pare_espera": 100e-6, "retroceda_n": 99e-6, "rechazo_selectivo": 98.5e-6})
    assert "casi lo mismo" in C.conclusion(r) and "termina primero" not in C.conclusion(r)


def test_conclusion_con_enlaces_caidos():
    # Pare y espere se cayó siempre: su tiempo (hasta la caída) es el menor pero no gana
    r = _resumen({"pare_espera": 10e-6, "retroceda_n": 80e-6, "rechazo_selectivo": 50e-6},
                 fallos={"pare_espera": 20, "retroceda_n": 0, "rechazo_selectivo": 0})
    texto = C.conclusion(r)
    assert C.mas_rapido(r) == "rechazo_selectivo"
    assert "El enlace cayó en 20 corridas (Pare y espere)" in texto and "hasta la caída" in texto
    todos = _resumen({m: 10e-6 for m in MODOS}, fallos={m: 20 for m in MODOS})
    assert "no llegó completo con ningún modo" in C.conclusion(todos)
    assert C.mas_rapido(todos) is None
    uno = _resumen({"pare_espera": 10e-6, "retroceda_n": 20e-6, "rechazo_selectivo": 50e-6},
                   fallos={"pare_espera": 20, "retroceda_n": 20, "rechazo_selectivo": 0})
    assert C.mas_rapido(uno) == "rechazo_selectivo"
    assert C.conclusion(uno).startswith("Rechazo selectivo es el que mejor entrega")


# --------------------------------------------------------------------- la pestaña (Tk)

def _abrir(app):
    app.seleccionar("Comparar ARQ")
    app.update()
    pg = app.comparar
    pg.esperar_simulacion()
    pg.rep.cancelar()
    app.update()
    return pg


def test_comparar_muestra_los_tres_modos_con_una_corrida_y_el_promedio(app):
    pg = _abrir(app)
    assert tuple(pg.corridas) == MODOS and tuple(pg.resumen) == MODOS
    assert pg.c.winfo_ismapped() and not pg.f_nada.winfo_ismapped()
    assert "Promedio de 20 corridas" in pg.v_conclusion.get()
    assert "una sola corrida" in pg.v_nota.get() and "promedio de 20" in pg.v_nota.get()
    tarjetas = [t for modo in MODOS for t in _textos(pg.tarjetas[modo])]
    assert tarjetas.count("Más rápido") == 1
    assert any("promedio de 20 corridas" in t for t in tarjetas)
    assert "Eficiencia" in tarjetas and "Retransmisiones" in tarjetas
    for modo in MODOS:                                    # una sola escala para los tres
        assert pg.corridas[modo].escenario.modo == modo
    assert pg.t_total == max(C.tiempo_total(r) for r in pg.corridas.values())
    assert pg.escala == E.escala_de(pg.corridas["retroceda_n"].escenario)


def test_comparar_dibuja_todo_el_recorrido_y_marca_cuando_termina_cada_modo(app):
    pg = _abrir(app)
    for avance in (0.0, 0.3, 0.7, 1.0):
        pg.cursor = pg.t_total * avance
        pg._dibujar_todo()
    app.update()
    for modo in MODOS:
        textos = _textos(pg.cvs[modo])
        assert any(t.startswith("Terminó en") or t.startswith("Enlace caído") for t in textos)
    pg.cursor = 0.0
    pg._dibujar_todo()
    assert not any(t.startswith("Terminó") for t in _textos(pg.cvs["pare_espera"]))
    assert pg.v_tiempo.get().startswith("Tiempo ")


def test_comparar_el_mas_rapido_termina_antes_en_la_animacion_y_en_el_promedio(app):
    pg = _abrir(app)
    tiempos = {m: C.tiempo_total(r) for m, r in pg.corridas.items()}
    assert tiempos["rechazo_selectivo"] < tiempos["pare_espera"]
    assert C.mas_rapido(pg.resumen) == "rechazo_selectivo"


def test_comparar_en_simplex_solo_muestra_el_aviso(app):
    app.columna._elegir_sentido(Sentido.SIMPLEX)
    pg = _abrir(app)
    assert pg.f_nada.winfo_ismapped() and not pg.c.winfo_ismapped()
    assert "canal de regreso" in pg.v_nada.get()
    assert pg._pendientes == 0 and not pg.resumen
    app.columna._elegir_sentido(Sentido.SEMIDUPLEX)
    pg.esperar_simulacion()
    pg.rep.cancelar()
    app.update()
    assert pg.c.winfo_ismapped() and not pg.f_nada.winfo_ismapped() and pg.resumen


def test_comparar_con_mensaje_vacio_avisa(app):
    app.columna.texto.delete("1.0", "end")
    app.columna._emitir()
    pg = _abrir(app)
    assert pg.f_nada.winfo_ismapped() and "No hay mensaje" in pg.v_nada.get()


def test_comparar_no_calcula_mientras_no_se_ve(app):
    pg = app.comparar
    gen = pg._gen
    app.seleccionar("Enlace")
    app.update()
    app.columna._elegir_sentido(Sentido.SEMIDUPLEX)
    assert pg._sucio and pg._gen == gen and not pg._hilos     # nada en el hilo todavía
    app.seleccionar("Comparar ARQ")
    app.update()
    pg.esperar_simulacion()
    pg.rep.cancelar()
    assert pg._gen > gen and pg.resumen and not pg._sucio
    assert pg.corridas["retroceda_n"].sentido is Sentido.SEMIDUPLEX


def test_comparar_corre_en_un_hilo_y_las_tarjetas_esperan_el_promedio(app, monkeypatch):
    soltar, empezo = threading.Event(), threading.Event()
    original = C.promediar

    def lento(p, corridas=None, cancelado=None):
        empezo.set()
        assert soltar.wait(5)
        return original(p, corridas, cancelado)

    monkeypatch.setattr(C, "promediar", lento)
    app.seleccionar("Comparar ARQ")
    app.update()
    pg = app.comparar
    pg._lanzar()
    assert empezo.wait(5)
    assert pg.resumen is None and pg.v_aviso.get() == "Calculando…"
    assert any("Calculando" in t for t in _textos(pg.tarjetas["pare_espera"]))
    app.update()                                          # la ventana sigue respondiendo
    soltar.set()
    pg.esperar_simulacion()
    pg.rep.cancelar()
    assert pg.resumen and pg.v_aviso.get() == "" and "Promedio de 20" in pg.v_conclusion.get()


def test_comparar_cancela_el_promedio_viejo_si_cambian_los_parametros(app, monkeypatch):
    vistos = []
    soltar = threading.Event()
    original = C.promediar

    def espia(p, corridas=None, cancelado=None):
        vistos.append(cancelado)
        if len(vistos) == 1:
            assert soltar.wait(5)
        return original(p, corridas, cancelado)

    monkeypatch.setattr(C, "promediar", espia)
    app.seleccionar("Comparar ARQ")
    app.update()
    pg = app.comparar
    pg._lanzar()
    primero = pg._hilos[-1]
    while not vistos:
        app.update()
    pg.actualizar(_p(arq="pare_espera", ruido="medio"))
    pg._lanzar()
    assert vistos[0]() is True                            # el primero ya sabe que sobra
    soltar.set()
    primero.join(5)
    pg.esperar_simulacion()
    pg.rep.cancelar()
    assert pg.resumen and not pg._cola.qsize()


def test_comparar_un_error_se_avisa_sin_romper(app, monkeypatch):
    def falla(*a, **k):
        raise ValueError("boom")

    monkeypatch.setattr(C, "correr_modos", falla)
    pg = _abrir(app)
    assert pg.v_aviso.get() == "No se pudo comparar: boom"


def test_reiniciar_reinicia_los_tres_diagramas(app):
    pg = _abrir(app)
    pg.cursor = pg.t_total
    pg._dibujar_todo()
    app.reiniciar()
    pg.rep.cancelar()
    assert pg.rep.progreso == 0.0 and pg.cursor == 0.0


def test_comparar_camara_lenta_como_en_el_enlace(app):
    pg = _abrir(app)
    assert list(pg._factores) == ["× 100 000", "× 500 000", "× 1 000 000", "× 5 000 000"]
    assert pg.v_factor.get() == "× 500 000"
    pg.v_factor.set("× 100 000")
    pg._al_cambiar_factor()
    assert pg.rep.duracion == E.duracion_reproduccion(pg.escala, pg.t_total, 0.1)
    assert 0.5 <= pg.rep.duracion <= E.MAX_REPRODUCCION_S


def test_comparar_con_otros_medios_y_los_colores_de_la_leyenda(app):
    app.columna.v_medio.set(MEDIOS["infrarrojo"].nombre)
    app.columna._al_cambiar_medio()
    pg = _abrir(app)
    assert pg.escala.sufijo == "ms"
    pg.cursor = pg.t_total * 0.5
    pg._dibujar_todo()
    assert theme.DATOS in {pg.cvs["retroceda_n"].itemcget(i, "fill")
                           for i in pg.cvs["retroceda_n"].find_all()
                           if pg.cvs["retroceda_n"].type(i) == "polygon"}
