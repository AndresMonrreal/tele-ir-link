import random

import pytest

from tele_ir_link.canal import MEDIOS, CanalSimulado, ConfigRuido
from tele_ir_link.ui import senal

PERFILES = list(set(senal.PERFIL_POR_MEDIO.values()))


def test_todos_los_medios_tienen_perfil():
    assert set(senal.PERFIL_POR_MEDIO) == set(MEDIOS)


def test_perfiles_por_medio():
    assert senal.perfil_de_medio("par_trenzado_utp") is senal.NRZ_L
    assert senal.perfil_de_medio("coaxial") is senal.NRZ_L
    assert senal.perfil_de_medio("fibra_monomodo") is senal.ENCENDIDO_APAGADO
    assert senal.perfil_de_medio("infrarrojo") is senal.ENCENDIDO_APAGADO
    sat = senal.perfil_de_medio("satelite_geo")
    assert sat.bajo < 0 and "portadora" in sat.nota
    assert senal.ENCENDIDO_APAGADO.bajo == 0          # sin valores negativos


def test_bits_msb_primero_como_canal():
    assert senal.bits_de_bytes(b"\x80\x01") == [1] + [0] * 14 + [1]


def test_volteados_coinciden_con_lo_que_volteo_el_canal():
    """Los bits que la UI marca en rojo son los que canal.py volteó."""
    a, b = CanalSimulado.crear_enlace(
        ConfigRuido(prob_rafaga=1.0, largo_rafaga=8), semilla=3, medio="par_trenzado_utp",
        escala_tiempo=0)
    datos = bytes(range(18))
    a.enviar(datos)
    llego = b.recibir(timeout=0)
    marcados = senal.indices_volteados(datos, llego)
    assert len(marcados) == a.bits_volteados
    assert senal.clasificar_ruido(marcados) in ("impulsivo", "aleatorio")


def test_clasificar_ruido():
    assert senal.clasificar_ruido([]) is None
    assert senal.clasificar_ruido([5]) == "aleatorio"
    assert senal.clasificar_ruido([3, 40]) == "aleatorio"
    assert senal.clasificar_ruido(list(range(10, 18))) == "impulsivo"
    assert senal.zona_impulso([5]) is None
    assert senal.zona_impulso(list(range(10, 18))) == (10, 17)


@pytest.mark.parametrize("perfil", PERFILES)
def test_muestrear_al_centro_reproduce_los_bits_recibidos(perfil):
    for semilla in range(200):
        rng = random.Random(semilla)
        bits = [rng.randint(0, 1) for _ in range(16)]
        zona = (3, 11) if semilla % 2 else None
        muestras = senal.senal_recibida(bits, perfil, sigma=0.3, zona=zona, semilla=semilla)
        assert len(muestras) == 16 * senal.MUESTRAS_POR_BIT
        assert senal.leer_bits(muestras, perfil, 16) == bits


def test_senal_repetible_con_semilla_fija():
    bits = [1, 0, 1, 1, 0, 0, 1, 0]
    a = senal.senal_recibida(bits, senal.NRZ_L, sigma=0.2, semilla=9)
    b = senal.senal_recibida(bits, senal.NRZ_L, sigma=0.2, semilla=9)
    c = senal.senal_recibida(bits, senal.NRZ_L, sigma=0.2, semilla=10)
    assert a == b and a != c


def test_umbrales_y_niveles():
    assert senal.umbral(senal.NRZ_L) == pytest.approx(0)
    assert senal.umbral(senal.ENCENDIDO_APAGADO) == pytest.approx(senal.GANANCIA / 2)
    assert senal.muestrear(0.1, senal.NRZ_L) == 1
    assert senal.muestrear(-0.1, senal.NRZ_L) == 0
    assert senal.y_de_nivel(1, senal.NRZ_L, 150) == 126
    assert senal.y_de_nivel(0, senal.ENCENDIDO_APAGADO, 150) == 174


def test_eje_de_tiempo_100mbps():
    marcas, unidad = senal.etiquetas_eje(16 * senal.duracion_bit_s(100e6), 8)
    assert unidad == "ns"
    assert marcas == ["0", "20", "40", "60", "80", "100", "120", "140", "160"]
    assert senal.etiquetas_eje(16 / 115_200, 8)[1] == "µs"


def test_x_de_bit_y_ventana():
    assert senal.x_de_bit(0) == 120 and senal.x_de_bit(16) == 1096
    assert senal.ventana_bits(17, 18) == 16
    assert senal.ventana_bits(-3, 18) == 0
