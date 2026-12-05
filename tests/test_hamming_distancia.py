from tele_ir_link.hamming import codificar, decodificar, distancia_hamming, distancia_minima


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
