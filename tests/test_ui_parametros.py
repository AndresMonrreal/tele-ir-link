import math

import pytest

from tele_ir_link.canal import MEDIOS, ConfigRuido, Sentido
from tele_ir_link.eventos import Estado, TipoEvento
from tele_ir_link.tramas import METODOS, TipoTrama, armar_trama
from tele_ir_link.ui import demo
from tele_ir_link.ui import parametros as P
from tele_ir_link.ui.simulacion import simular_parametros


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
    assert c.propagacion_s == pytest.approx(medio.retardo_propagacion_s(distancia))
    assert c.transmision_s == pytest.approx(medio.tiempo_transmision_s(n))
    assert c.a == pytest.approx(c.propagacion_s / c.transmision_s)


def test_formatos():
    assert P.formato_tiempo(1.44e-6) == "1.44 µs"
    assert P.formato_tiempo(0.2387) == "238.70 ms"


def test_mensaje_y_conteo_de_tramas():
    n = len(demo.MENSAJE_DEMO.encode())
    assert P.numero_tramas(n, demo.FRAGMENTO_DEFECTO) == math.ceil(n / 12)


def test_nombres_de_la_columna():
    assert list(P.TIPOS_RUIDO) == ["blanco", "impulso"]
    assert P.RUIDO_DEFECTO in P.NIVELES and P.TIPO_RUIDO_DEFECTO in P.TIPOS_RUIDO
    assert set(P.NOMBRES_RETARDO) == set(P.DISTANCIA_RETARDO)
    assert set(P.NOMBRES_DETECCION) == set(METODOS) and "checksum" not in METODOS


@pytest.mark.parametrize("tipo", list(P.TIPOS_RUIDO))
def test_cada_tipo_de_ruido_usa_solo_su_mecanismo(tipo):
    configs = [P.config_de_ruido(tipo, n) for n in P.NIVELES]
    assert configs[0] == ConfigRuido()                          # sin ruido
    propio, ajeno = (("prob_bit", "prob_rafaga") if tipo == "blanco"
                     else ("prob_rafaga", "prob_bit"))
    valores = [getattr(c, propio) for c in configs]
    assert valores == sorted(set(valores))                      # sube con cada nivel
    assert all(getattr(c, ajeno) == 0 and c.prob_perdida == 0 for c in configs)


@pytest.mark.parametrize("retardo", list(P.DISTANCIA_RETARDO))
def test_el_medio_de_simulacion_no_anade_ruido(retardo):
    medio = MEDIOS[P.MEDIO_SIMULACION]
    distancia = P.DISTANCIA_RETARDO[retardo]
    assert medio.prob_error_bit(distancia) == 0.0 and medio.prob_rafaga == 0.0


def test_el_retardo_largo_hace_la_propagacion_mayor_que_la_trama():
    medio = MEDIOS[P.MEDIO_SIMULACION]
    n = P.tamano_trama(P.FRAGMENTO_DEFECTO, P.DETECCION_DEFECTO)
    a = {r: P.calcular_canal(medio, d, n).a for r, d in P.DISTANCIA_RETARDO.items()}
    assert a["corto"] < 1 < 5 < a["largo"]


@pytest.mark.parametrize("nivel", P.NIVELES[1:])
@pytest.mark.parametrize("tipo", list(P.TIPOS_RUIDO))
def test_con_los_valores_por_defecto_hay_una_trama_danada(tipo, nivel):
    """Con la semilla fija de la interfaz, cada ruido deja al menos una trama que mirar."""
    p = P.Parametros(P.MEDIO_SIMULACION, 100.0, Sentido.DUPLEX, nivel,
                     P.config_de_ruido(tipo, nivel), P.DETECCION_DEFECTO, P.ARQ_DEFECTO,
                     P.VENTANA_DEFECTO, P.FRAGMENTO_DEFECTO, P.MENSAJE_DEFECTO,
                     tipo_ruido=tipo)
    res = simular_parametros(p)
    assert res.caido is None and res.recibido == p.mensaje.encode("utf-8")
    assert any(e.estado is Estado.DANADA and e.tipo is TipoEvento.DATOS
               for e in res.escenario.eventos)


def test_la_columna_traduce_sus_controles(app):
    c = app.columna
    p = c.parametros()
    assert (p.medio, p.distancia_m, p.sentido) == (P.MEDIO_SIMULACION, 100.0, Sentido.DUPLEX)
    assert p.config_ruido == P.config_de_ruido("blanco", "medio")
    c.v_tipo_ruido.set(P.TIPOS_RUIDO["impulso"])
    c.v_ruido.set("Alto")
    c.v_retardo.set(P.NOMBRES_RETARDO["largo"])
    c._emitir()
    p = c.parametros()
    assert (p.tipo_ruido, p.ruido, p.retardo, p.distancia_m) == ("impulso", "alto", "largo",
                                                                 2000.0)
    assert p.config_ruido == P.config_de_ruido("impulso", "alto")
    assert float(c.v_calc["a"].get()) > 5
    assert app.parametros == p


def test_ventana_se_construye_si_hay_pantalla(app):
    p = app.columna.parametros()
    assert p.medio == P.MEDIO_SIMULACION and p.deteccion == "crc" and p.ventana == 4
    assert app.parametros is not None


def test_pestana_senal_pausar_congela_y_cubre_los_dos_ruidos(app, reloj, paso, usar_reloj):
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
    for tipo in P.TIPOS_RUIDO.values():                 # cada ruido de la columna se dibuja
        app.columna.v_tipo_ruido.set(tipo)
        app.columna._emitir()
        app.enlace.esperar_simulacion()
        pg._aplicar()
        pg.rep.cancelar()
        pg._dibujar_progreso()
        app.update()


def test_enlace_ver_la_senal_abre_senal_y_errores_en_la_trama_3(app, poner_demo):
    pg = app.enlace
    poner_demo(pg)
    pg.rep.saltar(pg.esc.eventos[11].t / pg.t_total)            # evento 12 (ACK 3)
    assert pg._link == 6
    pg._clic_bitacora(type("E", (), {"x": 1100, "y": 10})())
    app.update()
    assert app.pestana == "Señal y errores"
    e = app.senal.escena
    assert e.seq == 3 and e.evento == (7, 20) and len(e.volteados) == 8
    assert app.senal.v_titulo.get() == "Señal de la trama 3"
    assert app.senal.v_evento.get() == "Evento 7 de 20"
    app.columna._emitir()                                       # un cambio de la columna
    assert app.senal._fija is None                              # vuelve a la escena normal


def test_senal_y_errores_usa_distancia_hamming_si_existe(app, monkeypatch):
    from tele_ir_link import hamming
    app.seleccionar("Señal y errores")
    app.senal.fijar_defecto(demo.escena_demo(app.columna.parametros()))   # 8 bits invertidos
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
