"""La rueda del mouse y las barras de desplazamiento de Ruido, Detección y Hamming."""

import pytest

from tele_ir_link.tramas import TipoTrama, armar_trama
from tele_ir_link.ui import parametros as P
from tele_ir_link.ui.escena import EscenaTrama
from tele_ir_link.ui.tabs.base import delta_touchpad

PESTANAS = (("Ruido", "ruido"), ("Detección", "deteccion"), ("Hamming", "hamming"))


def _abrir(app, nombre, atributo, datos=b"abcdefghijkl", alto_ventana=700):
    """La pestaña con una ventana baja, para que las tres tengan que desplazarse."""
    enviada = armar_trama(0, TipoTrama.DATOS, datos, "crc")
    app.seleccion.cargar([EscenaTrama(0, "crc", enviada, enviada, P.MEDIO_SIMULACION, 0.0)])
    app.geometry(f"1440x{alto_ventana}")
    app.seleccionar(nombre)
    app.update()
    app.ruido.rep.cancelar()
    pg = getattr(app, atributo)
    pg.lienzo.yview_moveto(0)
    app.update()
    return pg


def _girar(app, widget, delta=-120):
    widget.event_generate("<MouseWheel>", delta=delta, x=5, y=5)
    app.update()


def _touchpad(app, widget, dy):
    widget.event_generate("<TouchpadScroll>", delta=dy & 0xFFFF, x=5, y=5)
    app.update()


def _todos(widget):
    yield widget
    for hijo in widget.winfo_children():
        yield from _todos(hijo)


def test_delta_del_touchpad():
    assert delta_touchpad(65506) == -30 and delta_touchpad(30) == 30
    assert delta_touchpad((7 << 16) | 65535) == -1           # con avance horizontal


@pytest.mark.parametrize("nombre, atributo", PESTANAS)
def test_la_rueda_baja_la_pagina_desde_cualquier_parte(app, nombre, atributo):
    pg = _abrir(app, nombre, atributo)
    assert pg.vsb.winfo_ismapped()
    probados = 0
    for widget in _todos(pg.interior):
        if not widget.winfo_ismapped():
            continue
        pg.lienzo.yview_moveto(0)
        _girar(app, widget)
        assert pg.lienzo.yview()[0] > 0, f"{widget.winfo_class()} {widget}"
        _girar(app, widget, 120)
        assert pg.lienzo.yview()[0] == 0
        probados += 1
    assert probados > 10


@pytest.mark.parametrize("nombre, atributo", PESTANAS)
def test_el_touchpad_tambien_desplaza(app, nombre, atributo):
    pg = _abrir(app, nombre, atributo)
    for _ in range(20):                         # muchos avances diminutos
        _touchpad(app, pg.interior, -3)
    assert pg.lienzo.yview()[0] > 0
    for _ in range(40):
        _touchpad(app, pg.interior, 3)
    assert pg.lienzo.yview()[0] == 0


def test_la_rueda_sobre_un_selector_no_cambia_la_opcion(app):
    pg = _abrir(app, "Detección", "deteccion")
    app.seleccion.cargar([app.seleccion.original] * 3)
    app.update()
    for combo in (pg.barra.combo, pg.combo_byte, pg.combo_poli):
        pg.lienzo.yview_moveto(0)
        antes = combo.current()
        _girar(app, combo)
        for _ in range(16):
            _touchpad(app, combo, -40)
        assert combo.current() == antes and pg.lienzo.yview()[0] > 0


@pytest.mark.parametrize("nombre, atributo", PESTANAS)
def test_sobre_la_tira_con_scroll_propio_se_mueve_la_tira(app, nombre, atributo):
    pg = _abrir(app, nombre, atributo, datos=bytes(100))
    t = pg.tira
    t.cv.yview_moveto(0)
    app.update()
    assert t.vsb.winfo_ismapped()
    _girar(app, t.cv)
    assert t.cv.yview()[0] > 0 and pg.lienzo.yview()[0] == 0
    for _ in range(40):                          # en su tope sigue siendo la tira
        _girar(app, t.cv)
    assert t.cv.yview()[1] == 1 and pg.lienzo.yview()[0] == 0
    _girar(app, t.vsb, 120)                      # también con el puntero en su barra
    assert t.cv.yview()[1] < 1


def test_las_tablas_largas_ceden_a_la_pagina_en_su_tope(app):
    pg = _abrir(app, "Detección", "deteccion", datos=bytes(100))
    pg.tablas.yview_moveto(0)
    _girar(app, pg.tablas)
    assert pg.tablas.yview()[0] > 0 and pg.lienzo.yview()[0] == 0
    pg.tablas.yview_moveto(1)
    app.update()
    _girar(app, pg.tablas)
    assert pg.lienzo.yview()[0] > 0


@pytest.mark.parametrize("nombre, atributo", PESTANAS)
def test_la_barra_se_ve_y_se_arrastra(app, nombre, atributo):
    pg = _abrir(app, nombre, atributo)
    barra = pg.vsb
    ancho, alto = barra.winfo_width(), barra.winfo_height()
    assert ancho >= 14 and not pg.hsb.winfo_ismapped()
    assert barra.winfo_rootx() + ancho <= app.winfo_rootx() + app.winfo_width()
    y = next(y for y in range(alto) if "thumb" in barra.identify(ancho // 2, y))
    barra.event_generate("<ButtonPress-1>", x=ancho // 2, y=y + 5)
    barra.event_generate("<B1-Motion>", x=ancho // 2, y=y + 105, state=0x100)
    barra.event_generate("<ButtonRelease-1>", x=ancho // 2, y=y + 105)
    app.update()
    assert pg.lienzo.yview()[0] > 0.05
