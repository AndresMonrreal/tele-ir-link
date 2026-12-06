"""La tira con todos los bits de una trama, en una sola fila: campos, ráfagas y geometría.

Sin Tkinter.
"""

from __future__ import annotations

from tele_ir_link.tramas import TAM_ENCABEZADO

RAFAGA_MIN = 3          # desde 3 bits seguidos se dibuja como un bloque; 1 o 2 son sueltos

# geometría (px)
ANCHO_BIT = 15
HUECO = 18              # entre bytes
ALTO_BIT = 22
X0 = 4
Y_BITS = 18             # de arriba (donde van los nombres de los campos) a las celdas
ALTO = 54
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


def celda(posicion: int) -> tuple[int, int]:
    """(x, y) de la esquina superior izquierda de la celda de un bit."""
    byte, bit = divmod(posicion, 8)
    return X0 + byte * (ANCHO_BYTE + HUECO) + bit * ANCHO_BIT, Y_BITS


def ancho_total(n_bytes: int) -> int:
    return 2 * X0 + n_bytes * (ANCHO_BYTE + HUECO) - HUECO


def desplazamiento(posiciones: list[int], visible: int, n_bytes: int) -> float:
    """Fracción (para ``xview_moveto``) que deja a la vista los bits dañados.

    Si caben todos, quedan centrados; si no, el primero queda a un cuarto de la izquierda.
    El borde izquierdo cae al inicio de un byte, para no partirlo. Sin daño, va al principio.
    """
    total = ancho_total(n_bytes)
    if not posiciones or total <= visible:
        return 0.0
    ini = celda(min(posiciones))[0]
    fin = celda(max(posiciones))[0] + ANCHO_BIT
    izquierda = (ini + fin) / 2 - visible / 2 if fin - ini <= visible / 2 else ini - visible / 4
    paso = ANCHO_BYTE + HUECO
    izquierda = max(izquierda, 0) // paso * paso
    return min(izquierda, total - visible) / total
