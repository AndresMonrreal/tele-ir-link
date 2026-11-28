import pytest

from tele_ir_link import hamming
from tele_ir_link.canal import Sentido
from tele_ir_link.tramas import METODOS, TipoTrama, armar_trama
from tele_ir_link.ui import demo, errores
from tele_ir_link.ui.parametros import Parametros


def _params(metodo="crc", fragmento=12):
    return Parametros("par_trenzado_utp", 100, Sentido.DUPLEX, "medio",
                      demo.NIVELES_RUIDO["medio"], metodo, "retroceda_n", 4, fragmento,
                      demo.MENSAJE_DEMO)


def test_escena_demo_aplica_el_error_de_la_maqueta():
    e = demo.escena_demo(_params())
    assert e.seq == 3 and len(e.enviada) == 18
    assert e.bytes_danados == [8, 9]                  # "bytes 9 y 10"
    assert e.enviada[8] ^ e.recibida[8] == 0x1E
    assert e.enviada[9] ^ e.recibida[9] == 0xF0
    assert len(e.volteados) == 8                      # distancia de Hamming 8
    assert e.enviada == armar_trama(3, TipoTrama.DATOS, e.enviada[4:16], "crc")


def test_tabla_vrc_no_detecta_lrc_y_crc_si():
    e = demo.escena_demo(_params())
    filas = {f.clave: f for f in errores.evaluar_metodos(e.enviada, e.recibida, "crc")}
    assert list(filas) == ["vrc", "lrc", "crc", "checksum"]
    assert not filas["vrc"].detecta
    assert filas["lrc"].detecta and "EE" in filas["lrc"].texto
    assert filas["crc"].detecta and filas["crc"].en_uso
    assert filas["checksum"].detecta
    assert sum(f.en_uso for f in filas.values()) == 1


def test_tabla_usa_los_valores_del_repo():
    e = demo.escena_demo(_params())
    cont_env, cont_rec = e.enviada[1:-2], e.recibida[1:-2]
    crc = METODOS["crc"].calcular
    filas = {f.clave: f for f in errores.evaluar_metodos(e.enviada, e.recibida, "crc")}
    assert f"Llegó {crc(cont_env):04X}" in filas["crc"].texto
    assert f"B calcula {crc(cont_rec):04X}" in filas["crc"].texto
    sc = METODOS["checksum"].calcular
    assert f"A calcula {sc(cont_env):02X} y B calcula {sc(cont_rec):02X}" \
        in filas["checksum"].texto


@pytest.mark.parametrize("metodo", ["vrc", "lrc", "checksum", "crc"])
def test_metodo_en_uso_marcado_y_trama_sin_error(metodo):
    e = demo.escena_demo(_params(metodo))
    filas = errores.evaluar_metodos(e.enviada, e.enviada, metodo)
    assert not any(f.detecta for f in filas)
    assert [f.clave for f in filas if f.en_uso] == [metodo]


def test_en_uso_ninguno_no_marca_filas():
    e = demo.escena_demo(_params("ninguno"))
    filas = errores.evaluar_metodos(e.enviada, e.recibida, "ninguno")
    assert not any(f.en_uso for f in filas)
    assert filas[1].detecta                       # LRC calculado sobre lo recibido


def test_error_en_el_check_lo_detecta_el_metodo_en_uso():
    enviada = armar_trama(0, TipoTrama.DATOS, b"abcdef", "crc")
    rec = bytearray(enviada)
    rec[-1] ^= 0x01
    filas = {f.clave: f for f in errores.evaluar_metodos(enviada, bytes(rec), "crc")}
    assert filas["crc"].detecta


def test_distancia_de_hamming_pendiente_si_la_funcion_falta(monkeypatch):
    """Simula que hamming.py aún no tiene distancia_hamming, sea cual sea el estado del repo."""
    monkeypatch.delattr(hamming, "distancia_hamming", raising=False)
    e = demo.escena_demo(_params())
    assert errores.distancia_hamming(e.enviada, e.recibida) is None


def test_distancia_de_hamming_usa_la_funcion_real():
    e = demo.escena_demo(_params())
    assert errores.distancia_hamming(e.enviada, e.recibida) == 8
    assert errores.distancia_hamming(e.enviada, e.recibida) ==         hamming.distancia_hamming(e.enviada, e.recibida)


def test_ejemplo_hamming_usa_hamming_py():
    ej = errores.ejemplo_hamming()
    assert ej.enviado == [1, 1, 0, 0, 1, 1, 0]       # 0110 -> p1 p2 d1 p4 d2 d3 d4
    assert ej.recibido[4] == 0 and ej.sindrome_bin == "101" and ej.corrige
    assert hamming.decodificar(int("".join(map(str, ej.recibido)), 2)) == (0b0110, 5)


def test_fragmento_corto_no_rompe_la_escena():
    for frag in (1, 2, 5):
        e = demo.escena_demo(_params(fragmento=frag))
        assert len(e.enviada) == len(e.recibida)
