"""La tira con todos los bits de una trama: campos, ráfagas y geometría. Sin Tkinter."""

from __future__ import annotations

from tele_ir_link.tramas import TAM_ENCABEZADO

RAFAGA_MIN = 3          # desde 3 bits seguidos se dibuja como un bloque; 1 o 2 son sueltos

# geometría (px)
BYTES_POR_FILA = 8
ANCHO_BIT = 15
HUECO = 18              # entre bytes
ALTO_BIT = 22
ALTO_FILA = 52
X0 = 4
Y_BITS = 18             # de la parte alta de la fila a la parte alta de las celdas
ANCHO_BYTE = 8 * ANCHO_BIT


def campos(enviada: bytes) -> list[str]:
    """Nombre del campo de cada byte: 7E | SEQ TIPO LEN datos | CHECK."""
    n_datos = enviada[3]
    nombres = ["7E", "SEQ", "TIPO", "LEN"] + [f"dato {i + 1}" for i in range(n_datos)]
    return nombres + ["CHECK"] * (len(enviada) - TAM_ENCABEZADO - n_datos)


def rachas(posiciones: list[int]) -> list[tuple[int, int]]:
    """(primero, último) de cada grupo de posiciones seguidas."""
    grupos: list[tuple[int, int]] = []
    for p in sorted(posiciones):
        if grupos and p == grupos[-1][1] + 1:
            grupos[-1] = (grupos[-1][0], p)
        else:
            grupos.append((p, p))
    return grupos


def bloques(posiciones: list[int]) -> list[tuple[int, int]]:
    """Las rachas que cuentan como ráfaga."""
    return [(a, b) for a, b in rachas(posiciones) if b - a + 1 >= RAFAGA_MIN]


def describir(posiciones: list[int]) -> str:
    """Resumen de los bits dañados: ráfagas y bits sueltos."""
    if not posiciones:
        return "ningún bit dañado"
    rafagas = [b - a + 1 for a, b in bloques(posiciones)]
    sueltos = len(posiciones) - sum(rafagas)
    partes = []
    if len(rafagas) == 1:
        partes.append(f"1 bloque de {rafagas[0]} bits seguidos")
    elif rafagas:
        largos = " y ".join(str(n) for n in rafagas)
        partes.append(f"{len(rafagas)} bloques de {largos} bits seguidos")
    if sueltos:
        partes.append("1 bit suelto" if sueltos == 1 else f"{sueltos} bits sueltos")
    return " y ".join(partes)


def n_filas(n_bytes: int) -> int:
    return -(-n_bytes // BYTES_POR_FILA)


def celda(posicion: int) -> tuple[int, int]:
    """(x, y) de la esquina superior izquierda de la celda de un bit."""
    byte, bit = divmod(posicion, 8)
    fila, columna = divmod(byte, BYTES_POR_FILA)
    return X0 + columna * (ANCHO_BYTE + HUECO) + bit * ANCHO_BIT, fila * ALTO_FILA + Y_BITS


def bit_en(x: float, y: float, n_bytes: int) -> int | None:
    """Posición del bit bajo un punto de la tira, o None."""
    fila = int(y // ALTO_FILA)
    columna, dx = divmod(x - X0, ANCHO_BYTE + HUECO)
    if not (0 <= columna < BYTES_POR_FILA and dx < ANCHO_BYTE and x >= X0
            and Y_BITS <= y - fila * ALTO_FILA < Y_BITS + ALTO_BIT):
        return None
    byte = fila * BYTES_POR_FILA + int(columna)
    return byte * 8 + int(dx // ANCHO_BIT) if 0 <= byte < n_bytes else None


def tramos_por_fila(a: int, b: int) -> list[tuple[int, int]]:
    """Parte el tramo de bits [a, b] en los pedazos que caen en cada fila."""
    por_fila = 8 * BYTES_POR_FILA
    res = []
    while a <= b:
        fin = min(b, (a // por_fila + 1) * por_fila - 1)
        res.append((a, fin))
        a = fin + 1
    return res
