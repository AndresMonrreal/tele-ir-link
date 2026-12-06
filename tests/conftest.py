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
    """La ventana de la app con su primera simulación cargada y el reloj en pausa al inicio; se
    omite sin pantalla."""
    import tkinter

    from tele_ir_link.ui.app import App
    try:
        a = App()
    except tkinter.TclError:
        pytest.skip("sin pantalla")
    a.update()
    a.esperar_simulacion()           # la simulación en su hilo, ya terminada
    a.transmision.repetir()          # al inicio y en pausa: las pruebas mueven el reloj a mano
    a.transmision.alternar()
    a.update()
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
def usar_reloj(app, reloj):
    """Pone el reloj falso en la ventana."""

    def _usar():
        app.detener_reloj()
        app.reloj = reloj
        app._t = reloj()

    return _usar


@pytest.fixture
def paso(app, reloj):
    """Avanza la transmisión a mano: mueve el reloj falso y corre un solo ciclo."""

    def _paso(segundos):
        reloj.avanzar(segundos)
        app._tick()
        app.detener_reloj()          # el ciclo se reprograma con after(); aquí no corre solo

    return _paso


def _cargar(app, resultado):
    app.transmision.cargar(resultado, app.columna.parametros())
    if app.transmision.reproduciendo:
        app.transmision.alternar()
    app.update()


@pytest.fixture
def poner_demo(app):
    """Carga el escenario fijo de la demo (20 eventos, UTP a 100 m), en pausa al inicio."""

    def _poner():
        from tele_ir_link.arq import Estadisticas
        from tele_ir_link.canal import Sentido
        from tele_ir_link.ui import demo
        from tele_ir_link.ui.simulacion import Resultado

        _cargar(app, Resultado(demo.escenario_demo(), Estadisticas(), b"", Sentido.DUPLEX))

    return _poner


@pytest.fixture
def poner_trama(app):
    """Hace que la transmisión sea una sola trama inventada y la deja en foco (``None``: una
    transmisión sin tramas)."""

    def _poner(escena):
        from tele_ir_link.arq import Estadisticas
        from tele_ir_link.canal import Sentido
        from tele_ir_link.eventos import Direccion, Escenario, Estado, Evento
        from tele_ir_link.ui.simulacion import Resultado

        eventos, mensaje, fragmento = [], b"", 1
        metodo, medio, distancia = "crc", "enlace", 100.0
        if escena is not None:
            estado = (Estado.PERDIDA if escena.recibida is None else
                      Estado.OK if escena.recibida == escena.enviada else Estado.DANADA)
            eventos = [Evento(2e-6, escena.t_salida_s, Direccion.A_B, escena.tipo, escena.seq,
                              estado, "trama de prueba", escena.enviada, escena.recibida)]
            fragmento = max(escena.enviada[3], 1)
            mensaje = escena.enviada[4:4 + escena.enviada[3]] * (escena.seq + 1)
            metodo, medio = escena.metodo, escena.medio
            distancia = escena.distancia_m or distancia
        esc = Escenario(eventos, mensaje, fragmento, metodo, "retroceda_n", 4, medio, distancia)
        _cargar(app, Resultado(esc, Estadisticas(), b"", Sentido.DUPLEX))
        app.transmision.ir_a(len(eventos))
        app.update()

    return _poner
