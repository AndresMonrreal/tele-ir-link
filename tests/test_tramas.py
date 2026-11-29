import pytest

from tele_ir_link.tramas import METODOS, Trama, TipoTrama, armar_trama, leer_trama


def test_vrc_agrega_un_bit_por_byte():
    trama = armar_trama(0, TipoTrama.DATOS, bytes(12), "vrc")
    # contenido = 3 + 12 = 15 bytes -> 15 bits -> 2 bytes de CHECK
    assert len(trama) == 4 + 12 + 2


@pytest.mark.parametrize("metodo", list(METODOS))
@pytest.mark.parametrize("n", [0, 1, 7, 8, 12, 255])
def test_ida_y_vuelta_con_cualquier_largo(metodo, n):
    datos = bytes(range(n))
    trama = armar_trama(5, TipoTrama.DATOS, datos, metodo)
    assert leer_trama(trama, metodo) == Trama(5, TipoTrama.DATOS, datos)


def test_vrc_detecta_un_bit_en_cualquier_byte():
    trama = armar_trama(3, TipoTrama.DATOS, b"Hola mundo", "vrc")
    for i in range(1, len(trama) - 2):          # bytes del contenido
        mala = bytearray(trama)
        mala[i] ^= 0x01
        assert leer_trama(bytes(mala), "vrc") is None


def test_vrc_detecta_dos_bits_en_bytes_distintos():
    # Con la paridad de bloque anterior esto pasaba sin detectarse
    mala = bytearray(armar_trama(3, TipoTrama.DATOS, b"Hola mundo", "vrc"))
    mala[5] ^= 0x01
    mala[8] ^= 0x01
    assert leer_trama(bytes(mala), "vrc") is None


def test_vrc_no_detecta_dos_bits_en_el_mismo_byte():
    # Limitación del VRC: un número par de bits en el mismo byte no cambia su paridad
    mala = bytearray(armar_trama(3, TipoTrama.DATOS, b"Hola mundo", "vrc"))
    mala[5] ^= 0x03
    assert leer_trama(bytes(mala), "vrc") is not None