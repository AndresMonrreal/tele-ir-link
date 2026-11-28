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


@pytest.mark.parametrize("clave", list(MEDIOS))
def test_calculado_usa_el_medio_del_repo(clave):
    """Sin valores escritos a mano: todo se compara con lo que calcula el Medio."""
    medio = MEDIOS[clave]
    distancia, n = medio.distancia_tipica_m, 18
    c = P.calcular_canal(medio, distancia, n)
    assert c.perdida_db == pytest.approx(medio.perdida_db(distancia))
    assert c.snr_db == pytest.approx(medio.snr_db(distancia))
    assert c.ber == pytest.approx(medio.prob_error_bit(distancia))
    assert c.propagacion_s == pytest.approx(medio.retardo_propagacion_s(distancia))
    assert c.transmision_s == pytest.approx(medio.tiempo_transmision_s(n))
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


def test_ventana_se_construye_si_hay_pantalla(app):
    p = app.columna.parametros()
    assert p.medio in MEDIOS and p.deteccion == "crc" and p.ventana == 4
    assert app.parametros is not None


def test_pestana_senal_pausar_congela_y_cubre_todos_los_medios(app, reloj, paso, usar_reloj):
    app.seleccionar("Señal y errores")
    app.update()
    pg = app.senal
    usar_reloj(pg)
    pg._reiniciar()
    pg.rep.cancelar()
    pg.duracion = 4.0                                   # 1 s falso = 25 %
    paso(pg, 1.0)
    assert pg.progreso == pytest.approx(0.25)
    pg._alternar()                                      # pausar congela
    antes = pg.progreso
    paso(pg, 50.0)
    assert not pg.reproduciendo and pg.progreso == antes
    pg._alternar()                                      # reanudar y llegar al final
    pg.rep.cancelar()
    paso(pg, 100.0)
    assert pg.progreso == 1.0 and not pg.reproduciendo
    for clave in MEDIOS:                                # cada perfil de señal se dibuja
        app.columna.v_medio.set(MEDIOS[clave].nombre)
        app.columna._al_cambiar_medio()
        pg._aplicar()
        pg.rep.cancelar()
        pg._dibujar_progreso()
        app.update()


def test_pestana_asincrona_flujo_completo(app, reloj, paso, usar_reloj):
    from tele_ir_link.ui import comparacion as cmp

    app.seleccionar("Asíncrona vs síncrona")
    app.update()
    pg = app.asincrona
    usar_reloj(pg)
    pg._reiniciar()
    pg.rep.cancelar()
    pg.rep.duracion = 4.0
    paso(pg, 1.0)
    assert pg.progreso == pytest.approx(0.25)
    pg._alternar()                                      # pausar congela
    antes = pg.progreso
    paso(pg, 50.0)
    assert not pg.reproduciendo and pg.progreso == antes
    pg._alternar()
    pg.rep.cancelar()
    paso(pg, 100.0)
    assert pg.progreso == 1.0
    # inversión manual de un bit de parada -> error de trama del receptor
    i = [k for k, (t, _) in enumerate(pg._win.campos) if t == cmp.PARADA][0]
    pg._clic(type("E", (), {"x": pg.osc.x_bit(i + 0.5), "y": 150})())
    assert pg.flips == {i}
    assert pg.progreso == 1.0                           # no repite la animación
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
    pg.rep.cancelar()
    assert cmp.bloque_sincrono(pg.mensaje[:12]).relleno == 2
    for clave in MEDIOS:
        app.columna.v_medio.set(MEDIOS[clave].nombre)
        app.columna._al_cambiar_medio()
        pg._aplicar()
        pg.rep.cancelar()
        app.update()
    pg._mover_bloque(1)
    pg._mover(1)
    pg.rep.cancelar()
    pg.v_ejemplo.set(False)
    app.columna.texto.delete("1.0", "end")
    app.update()
    pg._aplicar()
    pg.rep.cancelar()
    app.update()


def test_pestana_enlace_aviso_demo_y_simplex(app):
    from tele_ir_link.canal import Sentido
    pg = app.enlace
    assert "Datos demo" in pg.v_aviso.get() and "para UTP" not in pg.v_aviso.get()
    app.columna.v_medio.set(MEDIOS["fibra_monomodo"].nombre)
    app.columna._al_cambiar_medio()
    app.update()
    assert pg.v_aviso.get() == ("Datos demo para UTP a 100 m; la simulación real llega "
                                "con el ARQ")
    assert len(pg.esc.eventos) == 20                    # no se inventó otro escenario
    assert pg.esc.medio == "par_trenzado_utp"
    app.columna.v_medio.set(MEDIOS["par_trenzado_utp"].nombre)
    app.columna._al_cambiar_medio()
    app.update()
    assert "para UTP" not in pg.v_aviso.get()
    app.columna._elegir_sentido(Sentido.SIMPLEX)        # simplex: aviso en vez de diagrama
    app.update()
    assert pg._simplex and pg.f_simplex.winfo_ismapped() and not pg.cvd.winfo_ismapped()
    app.columna._elegir_sentido(Sentido.DUPLEX)
    app.update()
    assert not pg._simplex and pg.cvd.winfo_ismapped() and not pg.f_simplex.winfo_ismapped()


def test_enlace_ver_la_senal_abre_senal_y_errores_en_la_trama_3(app):
    pg = app.enlace
    pg.rep.saltar(pg.esc.eventos[11].t / pg.t_total)            # evento 12 (ACK 3)
    assert pg._link == 6
    pg._clic_bitacora(type("E", (), {"x": 1100, "y": 10})())
    app.update()
    assert app.pestana == "Señal y errores"
    e = app.senal.escena
    assert e.seq == 3 and e.evento == (7, 20) and len(e.volteados) == 8
    assert app.senal.v_titulo.get() == "Señal de la trama 3"
    assert app.senal.v_evento.get() == "Evento 7 de 20"
    app.columna._elegir_sentido(app.columna.sentido)            # un cambio de la columna
    assert app.senal._fija is None                              # vuelve a la escena normal


def test_senal_y_errores_usa_distancia_hamming_si_existe(app, monkeypatch):
    from tele_ir_link import hamming
    app.seleccionar("Señal y errores")
    monkeypatch.delattr(hamming, "distancia_hamming", raising=False)
    app.senal._aplicar()
    app.senal.rep.cancelar()
    app.update()
    assert "Pendiente" == app.senal.insignia_ham.cget("text")
    assert app.senal.insignia_ham.winfo_ismapped()
    monkeypatch.setattr(hamming, "distancia_hamming",
                        lambda a, b: sum((x ^ y).bit_count() for x, y in zip(a, b)),
                        raising=False)
    app.senal._aplicar()
    app.senal.rep.cancelar()
    app.update()
    assert "8 bits" in app.senal.v_ham_titulo.get()
    assert not app.senal.insignia_ham.winfo_ismapped()
