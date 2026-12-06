"""Cambiar de caso con la reproducción activa y cerrar la App no deja after() sueltos.

Los temporizadores de Tcl viven en la cola del hilo: uno que sobrevive a la ventana se dispara
después con «invalid command name» (o «application has been destroyed»), en cualquier App que
corra después en el mismo proceso."""

import time

import pytest

from tele_ir_link.ui import casos


def _app():
    import tkinter

    from tele_ir_link.ui.app import App
    try:
        return App()
    except tkinter.TclError:
        pytest.skip("sin pantalla")


def _bombear(a, segundos):
    fin = time.monotonic() + segundos
    while time.monotonic() < fin:
        a.update()
        time.sleep(0.005)


def _reproduciendo(a):
    a.update()
    a.esperar_simulacion()
    a.transmision.repetir()
    assert a.transmision.reproduciendo
    a.update()


def _nueva_app_en_calma(capfd):
    """Una App nueva en el mismo proceso, un rato: nada de la anterior debe dispararse."""
    capfd.readouterr()
    b = _app()
    _bombear(b, 0.25)
    b.destroy()
    return capfd.readouterr().err


def test_los_8_casos_seguidos_con_la_reproduccion_activa(capfd):
    errores = []
    a = _app()
    a.report_callback_exception = lambda exc, val, tb: errores.append(f"{exc.__name__}: {val}")
    _reproduciendo(a)
    col = a.columna
    for vuelta, nombre in enumerate(casos.NOMBRES_CASO.values()):
        col.v_caso.set(nombre)
        col.v_tipo_ruido.set(("Blanco", "Impulso")[vuelta % 2])
        col.v_ruido.set(("Sin ruido", "Bajo", "Medio", "Alto")[vuelta % 4])
        col.v_retardo.set(("Corto (100 m)", "Largo (2 km)")[vuelta % 2])
        col._emitir()
        _bombear(a, 0.06)
        a.esperar_simulacion()
        if a.transmision.eventos and not a.transmision.reproduciendo:
            a.transmision.alternar()
        _bombear(a, 0.03)
        assert a.transmision.parametros.caso == col.caso()
    assert not errores, errores
    a.destroy()                          # con la reproducción activa y el reloj pendiente
    assert "invalid command name" not in _nueva_app_en_calma(capfd)


def test_cerrar_la_app_cancela_el_reloj_y_lo_pendiente(capfd):
    a = _app()
    _reproduciendo(a)
    a.columna.v_caso.set(casos.NOMBRES_CASO[casos.RAFAGA])
    a.columna._emitir()                  # deja pendientes el reloj y la espera de la columna
    assert a._cuadro is not None and a._debounce is not None
    pendientes = a.tk.splitlist(a.tk.call("after", "info"))
    assert len(pendientes) >= 2
    a.destroy()
    err = _nueva_app_en_calma(capfd)
    assert "invalid command name" not in err and "application has been destroyed" not in err
