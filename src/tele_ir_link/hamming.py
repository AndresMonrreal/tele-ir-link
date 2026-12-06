# Corrección de errores: código Hamming de 7 bits (4 de datos + 3 de paridad)
#
# Notación de clase: las posiciones van de 7 a 1, de izquierda a derecha:
#
#   posición:  7    6    5    4    3    2    1
#   bit:       b4   b3   b2   k3   b1   k2   k1
#
# b4 b3 b2 b1 son los datos (b4 es el bit más significativo del nibble)
# k1 revisa las posiciones 1, 3, 5, 7
# k2 revisa las posiciones 2, 3, 6, 7
# k3 revisa las posiciones 4, 5, 6, 7
# La posición p es el bit p - 1 del número de 7 bits.

from __future__ import annotations

from dataclasses import dataclass


def codificar(nibble):
    # nibble = número de 4 bits (de 0 a 15)
    # sacamos cada bit de los datos
    b4 = (nibble >> 3) & 1
    b3 = (nibble >> 2) & 1
    b2 = (nibble >> 1) & 1
    b1 = nibble & 1

    # bits de paridad (paridad par, se calculan con XOR)
    k1 = b1 ^ b2 ^ b4
    k2 = b1 ^ b3 ^ b4
    k3 = b2 ^ b3 ^ b4

    # los acomodamos de la posición 7 a la 1 y armamos el número de 7 bits
    lista_bits = [b4, b3, b2, k3, b1, k2, k1]
    codigo = 0
    for bit in lista_bits:
        codigo = codigo * 2 + bit
    return codigo


def decodificar(codigo):
    # codigo = número de 7 bits
    # lo pasamos a una lista de bits
    # (la posición 1 es el bit de la derecha, por eso se lee al revés;
    # agregamos un 0 al inicio para que lista_bits[1] sea la posición 1)
    texto_bits = format(codigo, "07b")
    lista_bits = [0]
    for caracter in reversed(texto_bits):
        lista_bits.append(int(caracter))

    # revisamos cada grupo de paridad
    revision1 = lista_bits[1] ^ lista_bits[3] ^ lista_bits[5] ^ lista_bits[7]
    revision2 = lista_bits[2] ^ lista_bits[3] ^ lista_bits[6] ^ lista_bits[7]
    revision4 = lista_bits[4] ^ lista_bits[5] ^ lista_bits[6] ^ lista_bits[7]

    # juntando las 3 revisiones nos da la posición del error (0 = no hubo error)
    posicion_error = revision4 * 4 + revision2 * 2 + revision1

    # si hubo error, volteamos ese bit para corregirlo
    if posicion_error != 0:
        lista_bits[posicion_error] = 1 - lista_bits[posicion_error]

    # los datos están en las posiciones 7, 6, 5 y 3
    datos = lista_bits[7] * 8 + lista_bits[6] * 4 + lista_bits[5] * 2 + lista_bits[3]

    return datos, posicion_error


def distancia_hamming(a: bytes, b: bytes) -> int:
    # Cuenta cuántos bits son distintos entre a y b
    # si no miden lo mismo no se pueden comparar bit por bit
    if len(a) != len(b):
        raise ValueError("a y b deben medir lo mismo")

    distintos = 0
    for i in range(len(a)):
        # el XOR da 1 justo en los bits que son diferentes
        diferencias = a[i] ^ b[i]
        # contamos esos unos
        distintos = distintos + bin(diferencias).count("1")
    return distintos


def distancia_minima() -> int:
    # Distancia mínima del código (7,4):
    # comparamos cada palabra de codificar() contra todas las demás
    # y nos quedamos con la distancia más chica
    palabras = []
    for numero in range(16):
        palabras.append(bytes([codificar(numero)]))

    minima = 8  # empezamos con un valor grande (un byte tiene 8 bits)
    for i in range(16):
        for j in range(i + 1, 16):
            distancia = distancia_hamming(palabras[i], palabras[j])
            if distancia < minima:
                minima = distancia
    return minima


# ---------------------------------------------------------------------------
# Hamming aplicado a tramas
#
# Idea: los datos viajan tal cual y el CHECK lleva solo los bits de paridad.
# Cada byte se parte en 2 nibbles; cada nibble genera 3 bits de paridad
# (k3, k2, k1), o sea 6 bits por byte. Los bits de paridad de todo el
# contenido se empacan de corrido (primero el nibble alto de cada byte) y el
# último byte del CHECK se rellena con ceros.
#
# Con el CHECK de 6 bits por byte, el receptor puede reconstruir cada
# palabra de 7 bits (datos recibidos + paridad recibida) y corregir 1 error
# por bloque, esté en los datos o en la propia paridad.
# ---------------------------------------------------------------------------

_BITS_PARIDAD_POR_BYTE = 6


def _paridad_de_nibble(nibble: int) -> int:
    """Los 3 bits de paridad de un nibble, empacados como k3 k2 k1."""
    codigo = codificar(nibble)
    k3, k2, k1 = (codigo >> 3) & 1, (codigo >> 1) & 1, codigo & 1
    return (k3 << 2) | (k2 << 1) | k1


_TABLA_PARIDAD = tuple(_paridad_de_nibble(n) for n in range(16))


def _armar_codigo(nibble: int, paridad: int) -> int:
    """Reconstruye la palabra de 7 bits (b4 b3 b2 k3 b1 k2 k1)."""
    k3, k2, k1 = (paridad >> 2) & 1, (paridad >> 1) & 1, paridad & 1
    return (((nibble & 0b1110) << 3) | (k3 << 3) | ((nibble & 0b0001) << 2) | (k2 << 1) | k1)


def tamano_check_hamming(n_contenido: int) -> int:
    """Bytes de CHECK para un contenido de n bytes: ceil(6 * n / 8)."""
    if n_contenido < 0:
        raise ValueError("n_contenido no puede ser negativo")
    return (_BITS_PARIDAD_POR_BYTE * n_contenido + 7) // 8


def paridad_hamming(contenido: bytes) -> bytes:
    """CHECK de Hamming: solo los bits de paridad de cada nibble, empacados."""
    acumulado = 0
    for byte in contenido:
        acumulado = (acumulado << 6) | (_TABLA_PARIDAD[byte >> 4] << 3) | _TABLA_PARIDAD[byte & 0xF]
    tamano = tamano_check_hamming(len(contenido))
    relleno = tamano * 8 - _BITS_PARIDAD_POR_BYTE * len(contenido)
    return (acumulado << relleno).to_bytes(tamano, "big")


def corregir_hamming_detalle(contenido: bytes, check: bytes) -> tuple[bytes, int] | None:
    """Corrige el contenido con el CHECK recibido.

    Devuelve (contenido_corregido, bloques_corregidos), o None si el CHECK no
    tiene el tamaño esperado o sus bits de relleno no son cero (en esos casos
    la trama está dañada de una forma que Hamming sí puede notar).

    Límite del código (distancia mínima 3): con 1 error por bloque de 7 bits
    corrige; con 2 errores en el mismo bloque "corrige" al lugar equivocado y
    el resultado sale mal sin que nadie lo note.
    """
    n = len(contenido)
    tamano = tamano_check_hamming(n)
    if len(check) != tamano:
        return None

    relleno = tamano * 8 - _BITS_PARIDAD_POR_BYTE * n
    valor = int.from_bytes(check, "big")
    if valor & ((1 << relleno) - 1):
        return None
    valor >>= relleno

    corregido = bytearray()
    bloques_corregidos = 0
    for i, byte in enumerate(contenido):
        grupo = (valor >> (_BITS_PARIDAD_POR_BYTE * (n - 1 - i))) & 0x3F
        nibbles = []
        for nibble, paridad in ((byte >> 4, grupo >> 3), (byte & 0xF, grupo & 0b111)):
            datos, posicion_error = decodificar(_armar_codigo(nibble, paridad))
            bloques_corregidos += posicion_error != 0
            nibbles.append(datos)
        corregido.append((nibbles[0] << 4) | nibbles[1])
    return bytes(corregido), bloques_corregidos


def corregir_hamming(contenido: bytes, check: bytes) -> bytes | None:
    """Contenido corregido, o None si no se puede (ver corregir_hamming_detalle)."""
    resultado = corregir_hamming_detalle(contenido, check)
    return None if resultado is None else resultado[0]


# ---------------------------------------------------------------------------
# Detalle por bloque (para mostrar la corrección en la interfaz)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class BloqueHamming:
    """Un bloque de 7 bits (un nibble del contenido más sus 3 bits de paridad)."""

    indice: int                # 0 = nibble alto del primer byte; 1 = su nibble bajo; ...
    byte: int                  # índice del byte del contenido al que pertenece
    alto: bool                 # True si es el nibble alto del byte
    recibido: tuple[int, ...]  # 7 bits b4 b3 b2 k3 b1 k2 k1, tal como llegaron
    sindrome: int              # 0 = sin error; 1 a 7 = posición que Hamming corrige
    corregido: tuple[int, ...] # los 7 bits después de corregir
    datos: int                 # el nibble corregido


def bloques_hamming(contenido: bytes, check: bytes) -> list[BloqueHamming] | None:
    """Un BloqueHamming por nibble del contenido, con su síndrome y su corrección.

    Usa los mismos bloques que corregir_hamming_detalle. Devuelve None si el CHECK no
    tiene el tamaño esperado o sus bits de relleno no son cero.
    """
    n = len(contenido)
    tamano = tamano_check_hamming(n)
    if len(check) != tamano:
        return None
    relleno = tamano * 8 - _BITS_PARIDAD_POR_BYTE * n
    valor = int.from_bytes(check, "big")
    if valor & ((1 << relleno) - 1):
        return None
    valor >>= relleno

    bloques = []
    for i, byte in enumerate(contenido):
        grupo = (valor >> (_BITS_PARIDAD_POR_BYTE * (n - 1 - i))) & 0x3F
        for alto, nibble, paridad in ((True, byte >> 4, grupo >> 3),
                                      (False, byte & 0xF, grupo & 0b111)):
            codigo = _armar_codigo(nibble, paridad)
            datos, sindrome = decodificar(codigo)
            corregido = codigo ^ (1 << (sindrome - 1)) if sindrome else codigo
            bloques.append(BloqueHamming(
                indice=2 * i + (0 if alto else 1), byte=i, alto=alto,
                recibido=tuple(int(c) for c in format(codigo, "07b")),
                sindrome=sindrome,
                corregido=tuple(int(c) for c in format(corregido, "07b")),
                datos=datos))
    return bloques
