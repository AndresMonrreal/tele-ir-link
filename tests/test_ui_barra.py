"""La ventana: orden de las pestañas, la barra común, la tira y las pantallas de cada caso."""

import pytest

from tele_ir_link.eventos import TipoEvento
from tele_ir_link.ui import casos
from tele_ir_link.ui import parametros as P
from tele_ir_link.ui import tira

PESTANAS = ("Enlace", "Ruido", "Detección", "Hamming", "Comparar ARQ")


def _poner(app, caso, deteccion="crc", arq="retroceda_n"):
    c = app.columna
    c.v_caso.set(casos.NOMBRES_CASO[caso])
    c.v_deteccion.set(P.NOMBRES_DETECCION[deteccion])
    c.v_arq.set(P.NOMBRES_ARQ[arq])
    c._emitir()
    app.esperar_simulacion()
    app.transmision.repetir()
    app.transmision.alternar()
    app.update()
    return app.transmision


def _k(tr, condicion):
    return next(i for i, e in enumerate(tr.eventos) if condicion(e)) + 1


def _datos_1(tr):
    return _k(tr, lambda e: e.tipo is TipoEvento.DATOS and e.seq == 1)


def test_orden_de_las_pestanas_y_abre_en_enlace(app):
    assert tuple(app.paginas) == PESTANAS and app.pestana == "Enlace"


def test_la_barra_y_el_reloj_son_los_mismos_en_todas_las_pestanas(app):
    tr = _poner(app, casos.RAFAGA)
    tr.ir_a(_datos_1(tr))
    textos = set()
    for nombre in PESTANAS:
        app.seleccionar(nombre)
        app.update()
        assert app.barra.winfo_ismapped() and app.barra.cv.winfo_ismapped()
        textos.add((app.barra.v_encabezado.get(), app.barra.v_decision.get(), tr.k,
                    len(app.barra.cv.find_withtag("bloque"))))
    assert len(textos) == 1
    encabezado, decision, _k_, bloques = textos.pop()
    assert encabezado.endswith("Trama 1 · A→B · 8 bits dañados") and bloques == 1
    assert decision == "La descarta: el CHECK no coincide (CRC-16 detecta el error)."
    for nombre in PESTANAS:                       # los botones mueven a todas
        app.seleccionar(nombre)
        antes = tr.k
        app.barra.b_sig.comando()
        assert tr.k == antes + 1
        assert app.barra.v_encabezado.get().startswith(f"Evento {antes + 1}/{len(tr.eventos)}")


def test_los_controles_viejos_ya_no_existen(app):
    for pg in (app.ruido, app.deteccion, app.hamming):
        for nombre in ("tira", "barra", "rep", "b_clase", "b_clase2", "b_trama"):
            assert not hasattr(pg, nombre), (type(pg).__name__, nombre)
    assert not hasattr(app, "seleccion")


def test_el_caso_se_dice_en_pantalla_y_apaga_el_ruido(app):
    _poner(app, casos.ALEATORIO)
    assert not app.barra.aviso_caso.winfo_manager()
    assert str(app.columna.cb_nivel.cget("state")) == "readonly"
    _poner(app, casos.CORTADO)
    assert "Máximo de reintentos reducido a 3 para este caso (normal: 30)" in app.barra.v_caso.get()
    assert app.barra.aviso_caso.winfo_ismapped()
    assert str(app.columna.cb_nivel.cget("state")) == "disabled"
    assert app.columna.parametros().config_ruido.prob_bit == 0


@pytest.mark.parametrize("caso, bloque, sueltos", [(casos.RAFAGA, 1, 0), (casos.DOS_BITS, 0, 2),
                                                   (casos.COLUMNA, 0, 2),
                                                   (casos.SIN_ERRORES, 0, 0)])
def test_la_tira_muestra_el_dano_y_se_desplaza_hasta_el(app, caso, bloque, sueltos):
    app.geometry("1440x900")
    tr = _poner(app, caso)
    tr.ir_a(_datos_1(tr))
    app.update()
    cv = app.barra.cv
    assert len(cv.find_withtag("bloque")) == bloque
    assert len(cv.find_withtag("suelto")) == sueltos
    escena = tr.foco().escena
    for pos in escena.volteados:                      # a la vista sin tocar la barra
        x, _ = tira.celda(pos)
        izquierda = cv.canvasx(0)
        assert izquierda <= x and x + tira.ANCHO_BIT <= izquierda + cv.winfo_width()


def test_la_tira_larga_se_desplaza_sola_y_al_cambiar_de_trama_vuelve(app, poner_trama):
    from tele_ir_link.tramas import TipoTrama, armar_trama
    from tele_ir_link.ui.escena import EscenaTrama

    enviada = armar_trama(0, TipoTrama.DATOS, bytes(100), "crc")
    poner_trama(EscenaTrama(0, "crc", enviada, casos.invertir(enviada, (600,)),
                            P.MEDIO_SIMULACION, 0.0))
    cv = app.barra.cv
    assert app.barra.hsb.winfo_manager() and cv.xview()[0] > 0
    x, _ = tira.celda(600)
    assert cv.canvasx(0) <= x <= cv.canvasx(0) + cv.winfo_width()
    poner_trama(EscenaTrama(0, "crc", enviada, enviada, P.MEDIO_SIMULACION, 0.0))
    assert cv.xview()[0] == 0


def test_trama_perdida_en_las_tres_pestanas(app):
    tr = _poner(app, casos.PERDIDA)
    vence = _k(tr, lambda e: e.tipo is TipoEvento.TEMPORIZADOR and e.seq == 1)
    for k in (_datos_1(tr), vence):
        tr.ir_a(k)
        app.seleccionar("Ruido")
        app.update()
        osc = [app.ruido.cv.itemcget(i, "text") for i in app.ruido.cv.find_all()
               if app.ruido.cv.type(i) == "text"]
        assert "A envía" in osc and "no llegó a B" in osc and "B no recibió nada" in osc
        assert app.ruido.v_titular.get() == "La trama 1 no llegó a B"
        for nombre, pg in (("Detección", app.deteccion), ("Hamming", app.hamming)):
            app.seleccionar(nombre)
            app.update()
            assert pg.v_sin.get() == ("B no recibió nada que revisar" if k == _datos_1(tr) else
                                      "B no recibió nada que revisar (reintento 1 de 30)")
            assert pg.aviso_sin.winfo_ismapped() and not pg.cuerpo.winfo_ismapped()
        assert app.barra.cv.find_withtag("perdida")
        assert app.barra.v_decision.get() == ("No recibió nada que revisar." if k == _datos_1(tr)
                                              else "No recibió nada que revisar (reintento 1 de 30).")
    tr.siguiente()
    while tr.foco().escena.recibida is None:
        tr.siguiente()
    app.update()
    assert app.hamming.cuerpo.winfo_ismapped()          # vuelve a haber qué revisar


def test_comparar_con_un_caso_las_tarjetas_no_traen_promedio_y_el_texto_queda_a_la_vista(app):
    tr = _poner(app, casos.RAFAGA)
    app.seleccionar("Comparar ARQ")
    app.update()
    pg = app.comparar
    pg.esperar_simulacion()
    app.update()
    assert pg.resumen is None and all(t.winfo_ismapped() for t in pg.tarjetas.values())
    assert "Ruido aleatorio" in pg.v_nota.get() and "Corrida animada" in pg.v_conclusion.get()
    assert pg.l_conclusion.winfo_y() >= pg.tarjetas["pare_espera"].winfo_y() + 200   # bajo las tarjetas
    assert pg.corridas["retroceda_n"] is tr.resultado
    assert not any(t.startswith("Promedio de") for m in pg.tarjetas
                   for t in (pg.tarjetas[m].itemcget(i, "text") for i in pg.tarjetas[m].find_all()
                             if pg.tarjetas[m].type(i) == "text"))
    _poner(app, casos.ALEATORIO)
    pg.esperar_simulacion()
    app.update()
    assert pg.resumen and all(t.winfo_ismapped() for t in pg.tarjetas.values())
