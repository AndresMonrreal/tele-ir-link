import pytest

from tele_ir_link import transmision as tx
from tele_ir_link.tramas import METODOS, TAM_ENCABEZADO
from tele_ir_link.ui import comparacion as cmp

MENSAJE = (b"Hola desde el simulador de enlace de datos de TELE U2, "
           b"este es un mensaje de prueba final.")
CONFIGS = [tx.ConfigAsincrona(), tx.ConfigAsincrona(7, "par", 2), tx.ConfigAsincrona(5, "impar", 1)]


@pytest.mark.parametrize("config", CONFIGS)
def test_campos_coinciden_con_los_bits_de_transmision(config):
    campos = cmp.campos_caracter(config)
    assert len(campos) == len(tx.entramar_asincrono(b"A", config)) == config.bits_por_caracter
    assert campos[0][0] == cmp.INICIO and campos[-1][0] == cmp.PARADA
    assert [t for t, _ in campos].count(cmp.DATO) == config.bits_datos
    assert [e for _, e in campos if e.startswith("D")][0] == "D0"   # LSB primero


def test_orden_lsb_primero_como_uart():
    bits = tx.entramar_asincrono(b"\x01", tx.ConfigAsincrona())
    assert bits[:3] == [0, 1, 0]                 # inicio, D0 = 1, D1 = 0


@pytest.mark.parametrize("config", CONFIGS)
def test_ventana_asincrona_se_decodifica_con_el_repo(config):
    for reposo in (1, 3):
        win = cmp.ventana_asincrona(MENSAJE, 0, config, reposo)
        assert len(win.bits) % 2 == 0 and len(win.bits) == len(win.campos)
        assert win.ilustrativo.count(True) >= 2 * reposo + 1
        esperado = bytes(b & ((1 << config.bits_datos) - 1) for b in win.caracteres)
        r = cmp.decodificar(win.bits, config)
        assert r.datos == esperado and r.errores_paridad == 0 and r.errores_trama == 0


def test_invertir_paridad_da_error_de_paridad():
    config = tx.ConfigAsincrona(8, "par", 1)
    win = cmp.ventana_asincrona(MENSAJE, 0, config, 1)
    i = [k for k, (t, _) in enumerate(win.campos) if t == cmp.PARIDAD][0]
    r = cmp.decodificar(cmp.invertir(win.bits, {i}), config)
    assert r.errores_paridad == 1 and r.errores_trama == 0
    assert r.datos == win.caracteres
    frases = cmp.describir_resultado(win.caracteres, r, config, 1)
    assert "paridad" in frases[0]


def test_invertir_parada_da_error_de_trama():
    config = tx.ConfigAsincrona()
    win = cmp.ventana_asincrona(MENSAJE, 0, config, 1)
    i = [k for k, (t, _) in enumerate(win.campos) if t == cmp.PARADA][0]
    r = cmp.decodificar(cmp.invertir(win.bits, {i}), config)
    assert r.errores_trama >= 1
    assert "trama" in " ".join(cmp.describir_resultado(win.caracteres, r, config, 1))


def test_dos_bits_invertidos_con_paridad_no_se_detectan():
    config = tx.ConfigAsincrona(8, "par", 1)
    win = cmp.ventana_asincrona(MENSAJE, 0, config, 1)
    datos = [k for k, (t, _) in enumerate(win.campos) if t == cmp.DATO][:2]
    r = cmp.decodificar(cmp.invertir(win.bits, set(datos)), config)
    assert r.errores_paridad == 0 and r.datos != win.caracteres
    assert "no ve error" in cmp.describir_resultado(win.caracteres, r, config, 2)[0]


def test_bloque_sincrono_resalta_el_relleno():
    b = cmp.bloque_sincrono(cmp.MENSAJE_EJEMPLO[:12])          # b"Hola~mundo}f"
    assert b.celdas[0] == (0x7E, "bandera") and b.celdas[-1] == (0x7E, "bandera")
    assert b.relleno == 2 and len(b.celdas) == 12 + 2 + 2
    assert [(o, e) for _, o, e in b.pares] == [(0x7E, 0x5E), (0x7D, 0x5D)]
    assert [t for _, t in b.celdas].count("escape") == 2
    assert b.recuperado == cmp.MENSAJE_EJEMPLO[:12]
    assert tx.entramar_sincrono(cmp.MENSAJE_EJEMPLO[:12]) == bytes(c for c, _ in b.celdas)


def test_bloque_sincrono_sin_relleno():
    b = cmp.bloque_sincrono(b"abc")
    assert b.relleno == 0 and b.pares == [] and b.recuperado == b"abc"


def test_bytes_control_cambia_con_la_deteccion():
    assert cmp.bytes_control("crc") == (7, 3, 2, 2)
    assert cmp.bytes_control("ninguno")[0] == 5
    for metodo in METODOS:
        total, cab, chk, banderas = cmp.bytes_control(metodo)
        assert cab == TAM_ENCABEZADO - 1 and chk == METODOS[metodo].tamano
        assert total == cab + chk + banderas


def test_barras_y_rendimientos_salen_del_repo():
    config = tx.ConfigAsincrona()
    a = cmp.barras_asincrona(MENSAJE, config)
    assert (a.util, a.extra, a.total) == (720, 180, 900)
    s = cmp.barras_sincrona(MENSAJE, 12, 7)
    assert s.util == 720 and s.control == 8 * 7 * 8 and s.relleno == 0
    r = cmp.rendimientos(MENSAJE, config, 12, 7)
    assert r.asincrona == config.rendimiento == 0.8
    assert r.sincrona_bloque == tx.rendimiento_sincrono(12, 7)
    assert r.sincrona_unico == tx.rendimiento_sincrono(90, 7)
    assert a.util / a.total == pytest.approx(r.asincrona)


def test_barras_cuentan_el_relleno_aparte():
    s = cmp.barras_sincrona(cmp.MENSAJE_EJEMPLO, 12, 7)
    assert s.relleno == 8 * 2 and s.util == 8 * len(cmp.MENSAJE_EJEMPLO)


def test_curva_y_cruce():
    config = tx.ConfigAsincrona()
    datos = cmp.curva(7, config)
    assert datos == tx.comparar([n for n, _, _ in datos], 7, config)
    assert datos[0][0] == 1 and datos[-1][0] == 1000
    assert all(a == config.rendimiento for _, a, _ in datos)
    assert all(x[2] <= y[2] for x, y in zip(datos, datos[1:]))     # la síncrona crece
    assert cmp.cruce(7, config) == 28 and cmp.cruce(10, config) == 40
    assert cmp.cruce(7, tx.ConfigAsincrona(8, "par", 2)) < 28
