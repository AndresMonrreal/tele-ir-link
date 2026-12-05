"""Piezas comunes de las pruebas de la interfaz (Tk) sin depender del reloj real."""

import pytest


class RelojFalso:
    """Reloj que solo avanza cuando la prueba lo dice."""

    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t

    def avanzar(self, segundos):
        self.t += segundos


@pytest.fixture
def app():
    """La ventana de la app, sin ciclos pendientes de arranque; se omite sin pantalla."""
    import tkinter

    from tele_ir_link.ui.app import App
    try:
        a = App()
    except tkinter.TclError:
        pytest.skip("sin pantalla")
    a.update()
    pagina = a.senal
    if pagina._debounce is not None:      # el redibujado diferido del arranque
        pagina.after_cancel(pagina._debounce)
        pagina._debounce = None
    pagina._aplicar()
    pagina.rep.cancelar()
    a.enlace.esperar_simulacion()      # la simulación en su hilo, ya terminada
    a.enlace.rep.cancelar()
    yield a
    a.destroy()
    import gc
    gc.collect()               # que las variables de Tk se liberen aquí y no en un hilo de simulación


@pytest.fixture
def cambiar(app):
    """Como un cambio de la columna, pero con valores que la columna ya no ofrece (otro medio u
    otro sentido): las pestañas todavía los saben dibujar."""

    def _cambiar(**cambios):
        from dataclasses import replace

        app._al_cambiar(replace(app.columna.parametros(), **cambios))

    return _cambiar


@pytest.fixture
def reloj():
    return RelojFalso()


@pytest.fixture
def paso(reloj):
    """Avanza un reproductor a mano: mueve el reloj falso y corre un solo ciclo."""

    def _paso(pagina, segundos):
        reloj.avanzar(segundos)
        pagina.rep._tick()
        pagina.rep.cancelar()        # el ciclo se reprograma con after(); aquí no corre solo

    return _paso


@pytest.fixture
def usar_reloj(reloj):
    """Pone el reloj falso en el reproductor de una pestaña."""

    def _usar(pagina):
        pagina.rep.cancelar()
        pagina.rep.reloj = reloj

    return _usar


@pytest.fixture
def poner_demo():
    """Pone en la pestaña Enlace el escenario fijo de la demo (20 eventos, UTP a 100 m)."""

    def _poner(pagina):
        from tele_ir_link.arq import Estadisticas
        from tele_ir_link.canal import Sentido
        from tele_ir_link.ui import demo
        from tele_ir_link.ui.simulacion import Resultado

        pagina.mostrar(Resultado(demo.escenario_demo(), Estadisticas(), b"", Sentido.DUPLEX))
        pagina.rep.cancelar()

    return _poner
