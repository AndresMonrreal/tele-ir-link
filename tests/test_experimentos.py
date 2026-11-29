"""Experimentos (experimentos.py): atenuación y barridos de ruido contra el ARQ."""

import math

import pytest

from tele_ir_link import experimentos as X
from tele_ir_link.arq import MODOS
from tele_ir_link.canal import MEDIOS, Sentido

RAPIDO = dict(corridas=3, mensaje=bytes(range(200)), semilla=7)


# ------------------------------------------------------------------- atenuación

@pytest.mark.parametrize("medio", list(MEDIOS))
def test_curva_de_atenuacion_sale_de_medio(medio):
    m = MEDIOS[medio]
    c = X.curva_atenuacion(medio)
    n = len(c.distancias_m)
    assert n == X.PUNTOS_DEFECTO and len(c.perdida_db) == len(c.snr_db) == len(c.ber) == n
    assert c.guiado == m.guiado and c.medio == medio
    for d, p, s, b in zip(c.distancias_m, c.perdida_db, c.snr_db, c.ber):
        assert p == m.perdida_db(d) and s == m.snr_db(d) and b == m.prob_error_bit(d)
        assert s == pytest.approx(m.snr_ref_db - p)


@pytest.mark.parametrize("medio", list(MEDIOS))
def test_la_perdida_no_baja_y_el_ber_no_baja_con_la_distancia(medio):
    c = X.curva_atenuacion(medio)
    assert c.distancias_m == sorted(c.distancias_m)
    assert all(b >= a for a, b in zip(c.perdida_db, c.perdida_db[1:]))
    assert all(b <= a for a, b in zip(c.snr_db, c.snr_db[1:]))
    assert all(b >= a for a, b in zip(c.ber, c.ber[1:]))
    assert all(0.0 <= b <= 0.5 for b in c.ber)


def test_rangos_de_distancia():
    utp = X.rango_distancias("par_trenzado_utp")
    assert utp[0] == 0 and utp[-1] == 2 * MEDIOS["par_trenzado_utp"].distancia_tipica_m
    ir = X.rango_distancias("infrarrojo", puntos=5)
    assert ir[0] == pytest.approx(0.1) and ir[-1] == pytest.approx(10.0)
    assert ir[1] / ir[0] == pytest.approx(ir[2] / ir[1])           # escala logarítmica
    with pytest.raises(ValueError):
        X.rango_distancias("coaxial", puntos=1)


def test_distancias_propias_y_todos_los_medios():
    c = X.curva_atenuacion("coaxial", [0.0, 100.0, 200.0])
    assert c.distancias_m == [0.0, 100.0, 200.0]
    assert c.perdida_db[1] == pytest.approx(0.047 * 100)
    todos = X.atenuacion_todos_los_medios(puntos=10)
    assert set(todos) == set(MEDIOS) and all(len(c.ber) == 10 for c in todos.values())


# --------------------------------------------------------------------- ruido y ARQ

@pytest.mark.parametrize("funcion, parametro, valores", [
    (X.ruido_blanco, "prob_bit", [0.0, 0.0005, 0.002]),
    (X.ruido_impulso, "prob_rafaga", [0.0, 0.1, 0.3]),
])
def test_forma_de_los_resultados(funcion, parametro, valores):
    r = funcion(valores, **RAPIDO)
    assert r.parametro == parametro and set(r.series) == set(MODOS)
    for modo, s in r.series.items():
        n = len(valores)
        assert s.modo == modo and s.parametro == parametro and s.valores == valores
        assert s.corridas == 3
        for lista in (s.eficiencia, s.desviacion_eficiencia, s.retransmisiones, s.timeouts,
                      s.tramas_enviadas, s.fallos):
            assert len(lista) == n
        assert all(0.0 <= e <= 1.0 for e in s.eficiencia)
        assert all(x >= 0 for x in s.retransmisiones)
        assert all(not math.isnan(x) for x in s.eficiencia + s.retransmisiones)


def test_mas_ruido_blanco_baja_la_eficiencia_y_sube_las_retransmisiones():
    r = X.ruido_blanco([0.0, 0.001, 0.004], corridas=6, semilla=11)
    for s in r.series.values():
        assert s.eficiencia[0] > s.eficiencia[1] > s.eficiencia[2]
        assert s.retransmisiones[0] < s.retransmisiones[1] < s.retransmisiones[2]


def test_mas_ruido_de_impulso_baja_la_eficiencia():
    r = X.ruido_impulso([0.0, 0.2, 0.5], corridas=6, semilla=11)
    for s in r.series.values():
        assert s.eficiencia[0] > s.eficiencia[1] > s.eficiencia[2]
        assert s.retransmisiones[0] < s.retransmisiones[2]


def test_con_ruido_alto_retroceda_n_reenvia_mas_que_rechazo_selectivo():
    r = X.ruido_blanco([0.003], corridas=8, semilla=5, ventana=8)
    assert (r.series["retroceda_n"].retransmisiones[0]
            > r.series["rechazo_selectivo"].retransmisiones[0])


def test_resultados_repetibles_con_semilla_fija():
    a = X.ruido_blanco([0.0, 0.002], **RAPIDO)
    b = X.ruido_blanco([0.0, 0.002], **RAPIDO)
    assert a == b
    c = X.ruido_blanco([0.0, 0.002], **{**RAPIDO, "semilla": 8})
    assert c != a


def test_cada_modo_usa_las_mismas_semillas():
    # con ventana 1 el retroceda N y el pare y espera ven exactamente el mismo ruido
    r = X.ruido_blanco([0.002], modos=("pare_espera", "retroceda_n"), ventana=1, **RAPIDO)
    assert r.series["pare_espera"].tramas_enviadas == r.series["retroceda_n"].tramas_enviadas


def test_enlace_caido_cuenta_como_fallo_con_eficiencia_cero():
    r = X.ruido_blanco([0.5], modos=("pare_espera",), max_reintentos=2, **RAPIDO)
    s = r.series["pare_espera"]
    assert s.fallos == [3] and s.eficiencia == [0.0]
    assert s.retransmisiones[0] > 0


def test_parametros_invalidos():
    with pytest.raises(ValueError):
        X.barrido_ruido("prob_perdida", [0.1])
    with pytest.raises(ValueError):
        X.ruido_blanco([0.0], corridas=0)


def test_entradas_invalidas_lanzan_value_error():
    malas = [dict(valores=[]), dict(valores=[1.5]), dict(valores=[-0.1]),
             dict(valores=[float("nan")]), dict(valores=[0.1], medio="no_existe"),
             dict(valores=[0.1], modos=()), dict(valores=[0.1], modos=("otro",)),
             dict(valores=[0.1], metodo="otro"), dict(valores=[0.1], distancia_m=-1.0)]
    for mala in malas:
        with pytest.raises(ValueError):
            X.barrido_ruido("prob_bit", **mala)
    with pytest.raises(ValueError):
        X.ruido_impulso([0.2, 1.01])


def test_medio_invalido_es_value_error_y_no_key_error():
    for llamada in (lambda: X.curva_atenuacion("no_existe"),
                    lambda: X.curva_atenuacion("no_existe", [1.0, 2.0]),
                    lambda: X.rango_distancias("no_existe")):
        with pytest.raises(ValueError):
            llamada()


def test_probabilidades_en_los_limites_se_aceptan():
    r = X.ruido_blanco([0.0, 1.0], modos=("pare_espera",), max_reintentos=2, **RAPIDO)
    assert r.series["pare_espera"].fallos == [0, 3]


# ----------------------------------------------- tiempo, throughput y entrega

def test_la_serie_trae_tiempo_throughput_y_entrega():
    r = X.ruido_blanco([0.0, 0.002], **RAPIDO)
    for s in r.series.values():
        for lista in (s.tiempo_total_s, s.throughput_Bps, s.entrega):
            assert len(lista) == 2 and all(not math.isnan(x) for x in lista)
        assert all(t > 0 for t in s.tiempo_total_s)
        assert s.tiempo_total_s[0] < s.tiempo_total_s[1]       # el ruido alarga el envío
        assert s.throughput_Bps[0] > s.throughput_Bps[1] > 0
        assert s.entrega == [1.0, 1.0]                         # CRC: llega completo y correcto


def test_pare_y_espera_no_pierde_en_eficiencia_pero_es_el_mas_lento():
    # sin ruido: misma eficiencia (1.0) y pare y espera tarda varias veces más
    r = X.ruido_blanco([0.0], medio="fibra_monomodo", **RAPIDO)
    pe, rn = r.series["pare_espera"], r.series["retroceda_n"]
    assert pe.eficiencia == rn.eficiencia == [1.0]
    assert pe.tiempo_total_s[0] > 2 * rn.tiempo_total_s[0]
    assert pe.throughput_Bps[0] < rn.throughput_Bps[0] / 2
    # con ruido "gana" a retroceda N en eficiencia (reenvía menos) y sigue siendo más lento
    r = X.ruido_blanco([0.002], medio="fibra_monomodo", ventana=8, **RAPIDO)
    pe, rn = r.series["pare_espera"], r.series["retroceda_n"]
    assert pe.eficiencia[0] > rn.eficiencia[0]
    assert pe.tiempo_total_s[0] > rn.tiempo_total_s[0]
    assert pe.throughput_Bps[0] < rn.throughput_Bps[0]


def test_simplex_con_ruido_tiene_eficiencia_1_pero_no_entrega():
    r = X.ruido_blanco([0.0, 0.004], sentido=Sentido.SIMPLEX, **RAPIDO)
    for s in r.series.values():
        assert s.eficiencia == [1.0, 1.0]                 # nada se reenvía: parece perfecto
        assert s.entrega[1] == 0.0                        # y el mensaje llega corrupto
        assert s.throughput_Bps[1] == 0.0


def test_enlace_caido_no_entrega_ni_tiene_throughput():
    r = X.ruido_blanco([0.5], modos=("pare_espera",), max_reintentos=2, **RAPIDO)
    s = r.series["pare_espera"]
    assert s.entrega == [0.0] and s.throughput_Bps == [0.0] and s.tiempo_total_s[0] > 0

