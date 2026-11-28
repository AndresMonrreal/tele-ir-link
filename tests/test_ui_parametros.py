import math

import pytest

from tele_ir_link.canal import MEDIOS
from tele_ir_link.tramas import METODOS, TipoTrama, armar_trama
from tele_ir_link.ui import demo
from tele_ir_link.ui import parametros as P


@pytest.mark.parametrize("metodo", list(METODOS))
def test_tamano_trama_coincide_con_armar_trama(metodo):
    for fragmento in (1, 12, 255):
        trama = armar_trama(0, TipoTrama.DATOS, bytes(fragmento), metodo)
        assert P.tamano_trama(fragmento, metodo) == len(trama)


def test_calculado_usa_el_medio_del_repo():
    medio = MEDIOS["par_trenzado_utp"]
    c = P.calcular_canal(medio, 100, 18)
    assert c.perdida_db == pytest.approx(20.0)
    assert c.snr_db == pytest.approx(10.0)
    assert c.ber == pytest.approx(0.5 * math.erfc(math.sqrt(10)))
    assert c.propagacion_s == pytest.approx(medio.retardo_propagacion_s(100))
    assert c.transmision_s == pytest.approx(1.44e-6)
    assert c.a == pytest.approx(c.propagacion_s / c.transmision_s)


@pytest.mark.parametrize("clave", list(MEDIOS))
def test_slider_ida_y_vuelta(clave):
    medio = MEDIOS[clave]
    pos = P.slider_desde_distancia(medio.distancia_tipica_m, medio)
    assert P.distancia_desde_slider(pos, medio) == pytest.approx(medio.distancia_tipica_m)
    lo, hi = P.limites_distancia(medio)
    assert P.distancia_desde_slider(0, medio) == pytest.approx(lo)
    assert P.distancia_desde_slider(P.PASOS_SLIDER, medio) == pytest.approx(hi)


def test_formatos():
    assert P.formato_ber(3.9e-6) == "3.9 × 10⁻⁶"
    assert P.formato_ber(0) == "0"
    assert P.formato_tiempo(1.44e-6) == "1.44 µs"
    assert P.formato_tiempo(0.2387) == "238.70 ms"
    assert P.formato_distancia(100) == "100 m"
    assert P.formato_distancia(40000) == "40 km"
    assert P.formato_db(22.0) == "22.0 dB"


def test_mensaje_y_conteo_de_tramas():
    n = len(demo.MENSAJE_DEMO.encode())
    assert P.numero_tramas(n, demo.FRAGMENTO_DEFECTO) == math.ceil(n / 12)


def test_niveles_de_ruido_de_la_demo():
    assert list(demo.NIVELES_RUIDO) == ["sin ruido", "bajo", "medio", "alto"]
    assert demo.RUIDO_DEFECTO in demo.NIVELES_RUIDO
    assert set(demo.NOMBRES_DETECCION) == set(METODOS)


def test_ventana_se_construye_si_hay_pantalla():
    import tkinter

    from tele_ir_link.ui.app import App
    try:
        app = App()
    except tkinter.TclError:
        pytest.skip("sin pantalla")
    try:
        app.update()
        p = app.columna.parametros()
        assert p.medio in MEDIOS and p.deteccion == "crc" and p.ventana == 4
        assert app.parametros is not None
    finally:
        app.destroy()


def test_pestana_senal_pausar_congela_y_cubre_todos_los_medios():
    import time
    import tkinter

    from tele_ir_link.ui.app import App
    try:
        app = App()
    except tkinter.TclError:
        pytest.skip("sin pantalla")

    def bombear(segundos):
        t0 = time.monotonic()
        while time.monotonic() - t0 < segundos:
            app.update()

    try:
        app.seleccionar("Señal y errores")
        app.update()
        pagina = app.senal
        pagina._aplicar()
        pagina.duracion = 0.4
        pagina._reiniciar()
        bombear(0.1)
        pagina._alternar()                      # pausa
        antes = pagina.progreso
        bombear(0.3)
        assert not pagina.reproduciendo and pagina.progreso == antes < 1.0
        pagina._alternar()                      # reanuda hasta terminar
        bombear(0.8)
        assert pagina.progreso == 1.0
        for clave in MEDIOS:                    # cada perfil de señal se dibuja sin error
            app.columna.v_medio.set(MEDIOS[clave].nombre)
            app.columna._al_cambiar_medio()
            pagina._aplicar()
            pagina._dibujar_progreso()
            app.update()
    finally:
        app.destroy()


def test_pestana_asincrona_flujo_completo():
    import time
    import tkinter

    from tele_ir_link.ui import comparacion as cmp
    from tele_ir_link.ui.app import App
    try:
        app = App()
    except tkinter.TclError:
        pytest.skip("sin pantalla")

    def bombear(segundos):
        t0 = time.monotonic()
        while time.monotonic() - t0 < segundos:
            app.update()

    try:
        app.seleccionar("Asíncrona vs síncrona")
        app.update()
        pg = app.asincrona
        pg._aplicar()
        pg.rep.duracion = 0.4
        pg._reiniciar()
        bombear(0.1)
        pg._alternar()                                  # pausar congela
        antes = pg.progreso
        bombear(0.3)
        assert not pg.reproduciendo and pg.progreso == antes < 1.0
        pg._alternar()
        bombear(0.8)
        assert pg.progreso == 1.0
        # inversión manual de un bit de parada -> error de trama del receptor
        i = [k for k, (t, _) in enumerate(pg._win.campos) if t == cmp.PARADA][0]
        x = pg.osc.x_bit(i + 0.5)
        pg._clic(type("E", (), {"x": x, "y": 150})())
        assert pg.flips == {i}
        assert pg.progreso == 1.0                       # no repite la animación
        # paridad: se invierte su bit y el receptor reporta error de paridad
        pg.v_paridad.set("Par")
        pg._cambio_config()
        pg.rep.cancelar()
        j = [k for k, (t, _) in enumerate(pg._win.campos) if t == cmp.PARIDAD][0]
        pg._clic(type("E", (), {"x": pg.osc.x_bit(j + 0.5), "y": 150})())
        assert pg.flips == {j}
        # los bits de reposo no se invierten
        pg._clic(type("E", (), {"x": pg.osc.x_bit(0.5), "y": 150})())
        assert pg.flips == {j} and "ilustrativos" in pg._aviso
        # mensaje de ejemplo con relleno, todos los medios, bloques y mensaje vacío
        pg.v_ejemplo.set(True)
        pg._cambio_config()
        assert cmp.bloque_sincrono(pg.mensaje[:12]).relleno == 2
        for clave in MEDIOS:
            app.columna.v_medio.set(MEDIOS[clave].nombre)
            app.columna._al_cambiar_medio()
            pg._aplicar()
            app.update()
        pg._mover_bloque(1)
        pg._mover(1)
        pg.v_ejemplo.set(False)
        app.columna.texto.delete("1.0", "end")
        app.update()
        pg._aplicar()
        app.update()
    finally:
        app.destroy()
