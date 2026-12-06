from tele_ir_link import hamming
from tele_ir_link.tramas import METODOS, TipoTrama, armar_trama
from tele_ir_link.ui import demo, errores, redundancia
from tele_ir_link.ui import enlace as E


def _escena():
    """La trama 3 del escenario demo (evento 7), dañada en los bytes 9 y 10."""
    return E.escena_de_evento(demo.escenario_demo(), 6)


def test_la_escena_demo_trae_el_error_de_la_maqueta():
    e = _escena()
    assert e.seq == 3 and len(e.enviada) == 18
    assert e.bytes_danados == [8, 9]                  # "bytes 9 y 10"
    assert e.enviada[8] ^ e.recibida[8] == 0x1E
    assert e.enviada[9] ^ e.recibida[9] == 0xF0
    assert len(e.volteados) == 8                      # distancia de Hamming 8
    assert e.enviada == armar_trama(3, TipoTrama.DATOS, e.enviada[4:16], "crc")


def test_resumen_vrc_no_detecta_lrc_y_crc_si():
    e = _escena()
    filas = {f.clave: f for f in redundancia.resumen(e.enviada, e.recibida, "crc")}
    assert list(filas) == ["vrc", "lrc", "crc"]
    assert not filas["vrc"].detecta
    assert filas["lrc"].detecta and         redundancia.tabla_lrc(e.enviada, e.recibida, "crc").columnas_malas == (0, 1, 2, 4, 5, 6)
    assert filas["crc"].detecta and filas["crc"].en_uso
    assert sum(f.en_uso for f in filas.values()) == 1


def test_resumen_usa_los_valores_del_repo():
    e = _escena()
    cont_env, cont_rec = e.enviada[1:-2], e.recibida[1:-2]
    crc = METODOS["crc"].calcular
    filas = {f.clave: f for f in redundancia.resumen(e.enviada, e.recibida, "crc")}
    assert f"llegó {crc(cont_env):04X}" in filas["crc"].porque
    assert f"B calcula {crc(cont_rec):04X}" in filas["crc"].porque


def test_distancia_de_hamming_pendiente_si_la_funcion_falta(monkeypatch):
    """Simula que hamming.py aún no tiene distancia_hamming, sea cual sea el estado del repo."""
    monkeypatch.delattr(hamming, "distancia_hamming", raising=False)
    e = _escena()
    assert errores.distancia_hamming(e.enviada, e.recibida) is None


def test_distancia_de_hamming_usa_la_funcion_real():
    e = _escena()
    assert errores.distancia_hamming(e.enviada, e.recibida) == 8
    assert errores.distancia_hamming(e.enviada, e.recibida) ==         hamming.distancia_hamming(e.enviada, e.recibida)
