"""Qué cubre el CHECK, la distancia de Hamming y los nombres de la palabra. Sin Tkinter.

Todo se calcula con deteccion.py, tramas.METODOS y hamming.py.
"""

from __future__ import annotations

from tele_ir_link import hamming
from tele_ir_link.tramas import METODOS, TAM_ENCABEZADO

def tam_check(enviada: bytes, metodo: str) -> int:
    """Bytes del CHECK de una trama bien formada (la enviada): puede crecer con los datos.

    Se calcula con el LEN de la trama que salió de A; en la recibida ese byte pudo cambiar.
    """
    return METODOS[metodo].tamano_check(TAM_ENCABEZADO - 1 + enviada[3])


def contenido(trama: bytes, metodo: str, tam: int | None = None) -> bytes:
    """Lo que cubre el CHECK: SEQ, TIPO, LEN y datos (sin la bandera ni el CHECK).

    ``tam`` es el largo del CHECK; para una trama recibida se pasa el de la enviada.
    """
    tam = tam_check(trama, metodo) if tam is None else tam
    return trama[1:len(trama) - tam]


def distancia_hamming(enviada: bytes, recibida: bytes) -> int | None:
    """Distancia de Hamming entre lo enviado y lo recibido, o None ("Pendiente").

    Usa ``hamming.distancia_hamming(a, b)`` si existe; el módulo se consulta en cada
    llamada, así que empieza a funcionar solo cuando esa función llegue al repo.
    """
    funcion = getattr(hamming, "distancia_hamming", None)
    return None if funcion is None else funcion(enviada, recibida)


def distancia_minima() -> int | None:
    """Distancia mínima del código (7,4): ``hamming.distancia_minima()``, o None si falta.

    Esa función usa ``distancia_hamming``, así que sin ella tampoco hay mínima.
    """
    if getattr(hamming, "distancia_hamming", None) is None:
        return None
    return hamming.distancia_minima()


# la palabra de 7 bits, de izquierda (posición 7) a derecha (posición 1)
ETIQUETAS_HAMMING = ("b4", "b3", "b2", "k3", "b1", "k2", "k1")
