"""VRC, LRC y CRC-16: qué detecta cada uno (la lógica de la pestaña Detección)."""

import pytest

from tele_ir_link import deteccion
from tele_ir_link.tramas import TipoTrama, armar_trama, leer_trama
from tele_ir_link.ui.casos import invertir
from tele_ir_link.ui import redundancia as R


def _trama(metodo="crc", datos=b"abcdef"):
    return armar_trama(0, TipoTrama.DATOS, datos, metodo)


def _danar(trama, *posiciones):
    for pos in posiciones:
        trama = invertir(trama, (pos,))
    return trama


def _bit(byte, k):
    """Posición en la trama del bit ``k`` (0 = izquierda) del byte ``byte`` (0 = bandera)."""
    return 8 * byte + k


def _veredictos(enviada, recibida, metodo="crc", paridad="par"):
    return {v.clave: v for v in R.resumen(enviada, recibida, metodo, paridad)}


def test_nombres_de_los_bytes_que_cubre_el_check():
    assert R.nombres_contenido(_trama()) == ["SEQ", "TIPO", "LEN"] +         [f"dato {i}" for i in range(1, 7)]


# ------------------------------------------------------------------ VRC

@pytest.mark.parametrize("paridad", R.PARIDADES)
def test_vrc_bit_de_paridad_de_cada_byte(paridad):
    enviada = _trama()
    filas = R.filas_vrc(enviada, enviada, "crc", paridad)
    assert [f.numero for f in filas] == list(range(2, 11))
    for f, byte in zip(filas, enviada[1:10]):
        assert f.paridad_recibida == deteccion.vrc(byte, paridad)
        assert f.unos_recibidos % 2 == (paridad == "impar")
        assert f.cuadra and not f.no_se_nota


@pytest.mark.parametrize("paridad", R.PARIDADES)
def test_vrc_ve_un_bit_y_no_ve_dos_en_el_mismo_byte(paridad):
    enviada = _trama()
    uno = R.filas_vrc(enviada, _danar(enviada, _bit(4, 1)), "crc", paridad)[3]
    assert not uno.cuadra and uno.cambiados == (1,)
    dos = R.filas_vrc(enviada, _danar(enviada, _bit(4, 1), _bit(4, 6)), "crc", paridad)[3]
    assert dos.cuadra and dos.no_se_nota and dos.n_cambiados == 2
    v = _veredictos(enviada, _danar(enviada, _bit(4, 1), _bit(4, 6)), "crc", paridad)
    assert v["vrc"].detecta is False and "cambiaron 2 bits" in v["vrc"].porque
    assert v["crc"].detecta
    # uno en cada byte sí se ve
    assert _veredictos(enviada, _danar(enviada, _bit(4, 1), _bit(5, 1)), "crc",
                       paridad)["vrc"].detecta


def test_vrc_en_uso_toma_los_bits_p_del_check():
    enviada = _trama("vrc")
    n = 9                                              # bytes que cubre el CHECK
    # se daña el bit de paridad del cuarto byte cubierto (el CHECK empieza en el byte 10)
    recibida = _danar(enviada, 8 * 10 + 3)
    fila = R.filas_vrc(enviada, recibida, "vrc")[3]
    assert fila.paridad_enviada != fila.paridad_recibida and not fila.cuadra
    assert len(R.filas_vrc(enviada, recibida, "vrc")) == n
    # con paridad impar no se usa el CHECK de la simulación
    assert all(f.cuadra for f in R.filas_vrc(enviada, recibida, "vrc", "impar"))
    # un bit de relleno: no está en la tabla, pero B compara el campo completo
    relleno = _danar(enviada, 8 * len(enviada) - 1)
    assert leer_trama(relleno, "vrc") is None
    v = _veredictos(enviada, relleno, "vrc")["vrc"]
    assert v.detecta and "relleno" in v.porque


# ------------------------------------------------------------------ LRC

def test_lrc_marca_la_columna_que_no_cuadra():
    enviada = _trama()
    t = R.tabla_lrc(enviada, _danar(enviada, _bit(5, 2)), "crc")
    assert t.bcc_enviado == t.bcc_llegado == deteccion.lrc(enviada[1:10])
    assert t.columnas_malas == (2,) and t.detecta
    assert [f.numero for f in t.filas if f.cambiados] == [6]


def test_lrc_no_ve_dos_bits_en_la_misma_columna():
    enviada = _trama()
    recibida = _danar(enviada, _bit(4, 3), _bit(7, 3))
    t = R.tabla_lrc(enviada, recibida, "crc")
    assert not t.detecta and t.columnas_ciegas == (3,)
    v = _veredictos(enviada, recibida)
    assert v["lrc"].detecta is False and "b4" in v["lrc"].porque
    assert v["vrc"].detecta                     # cada byte tiene un solo bit cambiado


def test_lrc_en_uso_el_bcc_puede_llegar_danado():
    enviada = _trama("lrc")
    recibida = _danar(enviada, _bit(len(enviada) - 1, 0))
    t = R.tabla_lrc(enviada, recibida, "lrc")
    assert t.en_uso and t.bcc_llegado != t.bcc_enviado and t.columnas_malas == (0,)


# ------------------------------------------------------------------ resumen

def test_cuatro_bits_en_rectangulo_solo_los_ve_el_crc():
    enviada = _trama()
    recibida = _danar(enviada, _bit(4, 1), _bit(4, 5), _bit(7, 1), _bit(7, 5))
    v = _veredictos(enviada, recibida)
    assert (v["vrc"].detecta, v["lrc"].detecta, v["crc"].detecta) == (False, False, True)
    assert v["crc"].en_uso and not v["vrc"].en_uso


@pytest.mark.parametrize("metodo", ["ninguno", "vrc", "lrc", "crc"])
def test_trama_sin_dano(metodo):
    enviada = _trama(metodo)
    filas = R.resumen(enviada, enviada, metodo)
    assert [f.detecta for f in filas] == [None] * 3
    assert [f.clave for f in filas if f.en_uso] == ([] if metodo == "ninguno" else [metodo])


def test_dano_solo_en_la_bandera():
    enviada = _trama()
    v = _veredictos(enviada, _danar(enviada, 0))
    for fila in v.values():
        assert fila.detecta is False
        assert "bandera" in fila.porque and "descarta" in fila.porque


def test_en_uso_crc_compara_con_el_check_que_llego():
    enviada = _trama()
    recibida = _danar(enviada, 8 * len(enviada) - 1)
    c = R.crc16(enviada, recibida, "crc")
    assert c.en_uso and c.detecta and c.llegado != c.calculado
    v = _veredictos(enviada, recibida)
    assert v["crc"].detecta and f"{c.llegado:04X}" in v["crc"].porque
    assert v["vrc"].detecta is False and "CHECK" in v["vrc"].porque
