import random

from tele_ir_link.hamming import (
    codificar,
    corregir_hamming,
    corregir_hamming_detalle,
    decodificar,
    distancia_hamming,
    distancia_minima,
    paridad_hamming,
    tamano_check_hamming,
)


def test_codificar():
    # datos 1011 -> b4 b3 b2 k3 b1 k2 k1 = 1010101
    assert codificar(0b1011) == 0b1010101


def test_sin_error():
    for numero in range(16):
        assert decodificar(codificar(numero)) == (numero, 0)


def test_corrige_un_error():
    # probamos con todos los datos y volteando cada una de las 7 posiciones
    for numero in range(16):
        codigo = codificar(numero)
        for posicion in range(1, 8):
            codigo_danado = codigo ^ (1 << (posicion - 1))
            assert decodificar(codigo_danado) == (numero, posicion)


def test_limite_dos_errores():
    # Hamming solo corrige 1 error, con 2 se equivoca
    codigo = codificar(0b1011)
    codigo_danado = codigo ^ (1 << 4) ^ (1 << 1)  # volteamos las posiciones 5 y 2
    datos, posicion_error = decodificar(codigo_danado)
    assert datos != 0b1011


def test_distancia_hamming_todos_distintos():
    assert distancia_hamming(b"\x00", b"\xff") == 8


def test_distancia_hamming_iguales():
    assert distancia_hamming(b"hola", b"hola") == 0


def test_distancia_hamming_un_bit():
    trama = b"\x7e\x01\x00\x03abc"
    trama_danada = bytearray(trama)
    trama_danada[4] = trama_danada[4] ^ 0b00000100  # volteamos 1 bit
    assert distancia_hamming(trama, bytes(trama_danada)) == 1


def test_distancia_hamming_varios_bytes():
    assert distancia_hamming(b"\x0f\xf0", b"\x00\x00") == 8


def test_distancia_hamming_distinto_largo():
    # si no miden lo mismo debe lanzar ValueError
    try:
        distancia_hamming(b"\x00", b"\x00\x00")
        lanzo_error = False
    except ValueError:
        lanzo_error = True
    assert lanzo_error


def test_distancia_minima():
    # con distancia 3 se corrige 1 bit o se detectan 2, no las dos cosas
    assert distancia_minima() == 3


# ---------------------------------------------------------------------------
# Hamming aplicado a tramas (CHECK = solo bits de paridad)
# ---------------------------------------------------------------------------

def _voltear_bit(datos: bytes, posicion: int) -> bytes:
    """Invierte el bit `posicion` (0 = bit más alto del primer byte)."""
    copia = bytearray(datos)
    copia[posicion // 8] ^= 0x80 >> (posicion % 8)
    return bytes(copia)


def _contenido_aleatorio(rng: random.Random, n: int) -> bytes:
    return bytes(rng.randrange(256) for _ in range(n))


def _paridad_referencia(nibble: int) -> int:
    """k3 k2 k1 calculados directo de las fórmulas, sin usar codificar()."""
    b4, b3, b2, b1 = (nibble >> 3) & 1, (nibble >> 2) & 1, (nibble >> 1) & 1, nibble & 1
    return ((b2 ^ b3 ^ b4) << 2) | ((b1 ^ b3 ^ b4) << 1) | (b1 ^ b2 ^ b4)


def test_tamano_check_hamming():
    esperados = {0: 0, 1: 1, 2: 2, 3: 3, 4: 3, 8: 6, 255: 192}
    for n, tamano in esperados.items():
        assert tamano_check_hamming(n) == tamano
    for n in range(300):
        assert tamano_check_hamming(n) == -(-6 * n // 8)  # ceil(6n/8)


def test_paridad_hamming_un_byte():
    for byte in range(256):
        esperado = (_paridad_referencia(byte >> 4) << 3) | _paridad_referencia(byte & 0xF)
        # 6 bits de paridad + 2 bits de relleno en cero
        assert paridad_hamming(bytes([byte])) == bytes([esperado << 2])


def test_paridad_hamming_longitud_y_relleno_en_cero():
    rng = random.Random(1)
    for n in range(1, 40):
        check = paridad_hamming(_contenido_aleatorio(rng, n))
        assert len(check) == tamano_check_hamming(n)
        relleno = len(check) * 8 - 6 * n
        assert int.from_bytes(check, "big") & ((1 << relleno) - 1) == 0


def test_hamming_sin_errores_no_cambia_nada():
    rng = random.Random(2)
    for n in range(0, 40):
        contenido = _contenido_aleatorio(rng, n)
        assert corregir_hamming_detalle(contenido, paridad_hamming(contenido)) == (contenido, 0)


def test_un_bit_invertido_en_el_contenido_se_corrige():
    rng = random.Random(3)
    contenido = _contenido_aleatorio(rng, 12)
    check = paridad_hamming(contenido)
    for posicion in range(8 * len(contenido)):
        dañado = _voltear_bit(contenido, posicion)
        assert dañado != contenido
        assert corregir_hamming_detalle(dañado, check) == (contenido, 1)


def test_un_bit_invertido_en_el_check_tambien_se_corrige():
    rng = random.Random(4)
    contenido = _contenido_aleatorio(rng, 5)  # 30 bits de paridad + 2 de relleno
    check = paridad_hamming(contenido)
    for posicion in range(8 * len(check)):
        resultado = corregir_hamming(contenido, _voltear_bit(check, posicion))
        if posicion < 30:
            assert resultado == contenido  # el dato estaba bien, la paridad era la dañada
        else:
            assert resultado is None  # bit de relleno distinto de cero: se rechaza


def test_un_error_por_bloque_se_corrige_aunque_haya_varios_en_el_byte():
    contenido = b"\xa5"
    check = paridad_hamming(contenido)
    for alto in range(0, 4):
        for bajo in range(4, 8):
            dañado = _voltear_bit(_voltear_bit(contenido, alto), bajo)
            assert corregir_hamming_detalle(dañado, check) == (contenido, 2)


def test_dos_bits_en_el_mismo_bloque_no_se_corrigen():
    # Distancia mínima 3: con 2 errores en la palabra de 7 bits, el síndrome
    # apunta a un tercer bit y Hamming "corrige" mal, sin avisar.
    # (posiciones de datos y de paridad de cada nibble dentro de 1 byte)
    bloques = [(range(0, 4), range(0, 3)), (range(4, 8), range(3, 6))]
    rng = random.Random(5)
    for _ in range(50):
        contenido = _contenido_aleatorio(rng, 1)
        check = paridad_hamming(contenido)
        for posiciones_datos, posiciones_paridad in bloques:
            casos = [
                (_voltear_bit(_voltear_bit(contenido, a), b), check)
                for a in posiciones_datos for b in posiciones_datos if a < b
            ] + [
                (_voltear_bit(contenido, a), _voltear_bit(check, b))
                for a in posiciones_datos for b in posiciones_paridad
            ]
            for dañado, check_dañado in casos:
                resultado = corregir_hamming(dañado, check_dañado)
                assert resultado is not None and resultado != contenido


def test_check_de_tamano_incorrecto_se_rechaza():
    contenido = b"abc"
    check = paridad_hamming(contenido)
    assert corregir_hamming(contenido, b"") is None
    assert corregir_hamming(contenido, check + b"\x00") is None
    assert corregir_hamming(contenido, check[:-1]) is None


def test_contenido_vacio():
    assert paridad_hamming(b"") == b""
    assert corregir_hamming(b"", b"") == b""
