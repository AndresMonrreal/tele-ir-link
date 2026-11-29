import pytest

from tele_ir_link import transmision as tx
from tele_ir_link import tramas
from tele_ir_link.tramas import METODOS, TipoTrama, armar_trama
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


@pytest.mark.parametrize("metodo", list(METODOS))
@pytest.mark.parametrize("n_datos", [0, 1, 12, 90])
def test_bytes_control_sale_de_transmision(metodo, n_datos):
    c = cmp.bytes_control(metodo, n_datos)
    assert c.total == tx.bytes_control(metodo, n_datos)
    assert c.total == c.bandera + c.cabecera + c.check          # el desglose suma el total
    assert c.check == METODOS[metodo].tamano_check(3 + n_datos)
    assert c.bandera == len(bytes([tramas.INICIO]))
    trama = armar_trama(0, TipoTrama.DATOS, bytes(n_datos), metodo)
    assert len(trama) - n_datos == c.total                      # coincide con la trama real


def test_bytes_control_cambia_con_la_deteccion_y_se_muestra_desglosado():
    totales = {m: cmp.bytes_control(m).total for m in METODOS}
    assert totales["crc"] == tx.bytes_control("crc") == tx.BYTES_CONTROL_TRAMA
    assert totales["ninguno"] == min(totales.values()) < totales["crc"]
    c = cmp.bytes_control("crc", 12)
    assert c.texto == (f"{tx.bytes_control('crc', 12)} = bandera {c.bandera} + "
                       f"cabecera {c.cabecera} + CHECK {c.check}")


def test_barras_y_rendimientos_salen_del_repo():
    config = tx.ConfigAsincrona()
    ctrl = tx.bytes_control("crc", 12)
    a = cmp.barras_asincrona(MENSAJE, config)
    assert a.util == len(MENSAJE) * config.bits_datos
    assert a.total == len(tx.entramar_asincrono(MENSAJE, config))
    s = cmp.barras_sincrona(MENSAJE, 12, ctrl)
    n_bloques = len(cmp.bloques(MENSAJE, 12))
    assert s.util == 8 * len(MENSAJE) and s.control == 8 * ctrl * n_bloques and s.relleno == 0
    r = cmp.rendimientos(MENSAJE, config, 12, ctrl, tx.bytes_control("crc", len(MENSAJE)))
    assert r.asincrona == config.rendimiento
    assert r.sincrona_bloque == tx.rendimiento_sincrono(12, ctrl)
    assert r.sincrona_unico == tx.rendimiento_sincrono(len(MENSAJE),
                                                       tx.bytes_control("crc", len(MENSAJE)))
    assert a.util / a.total == pytest.approx(r.asincrona)


def test_barras_cuentan_el_relleno_aparte():
    s = cmp.barras_sincrona(cmp.MENSAJE_EJEMPLO, 12, tx.bytes_control("crc", 12))
    assert s.relleno == 8 * 2 and s.util == 8 * len(cmp.MENSAJE_EJEMPLO)


def _primer_cruce(control, config, maximo=1000):
    """Búsqueda independiente: primer tamaño en que la síncrona alcanza a la asíncrona."""
    for n in range(1, maximo + 1):
        if tx.rendimiento_sincrono(n, control) >= config.rendimiento:
            return n
    return None


def test_curva_y_cruce():
    config = tx.ConfigAsincrona()
    ctrl = tx.bytes_control("crc", 12)
    datos = cmp.curva(ctrl, config)
    assert datos == tx.comparar([n for n, _, _ in datos], ctrl, config)
    assert datos[0][0] == 1 and datos[-1][0] == 1000
    assert all(a == config.rendimiento for _, a, _ in datos)
    assert all(x[2] <= y[2] for x, y in zip(datos, datos[1:]))     # la síncrona crece
    assert cmp.cruce(ctrl, config) == _primer_cruce(ctrl, config)
    sin_check = tx.bytes_control("ninguno", 12)
    assert cmp.cruce(sin_check, config) < cmp.cruce(ctrl, config)  # menos control, cruza antes
    pesada = tx.ConfigAsincrona(8, "par", 2)
    assert cmp.cruce(ctrl, pesada) == _primer_cruce(ctrl, pesada) < cmp.cruce(ctrl, config)
