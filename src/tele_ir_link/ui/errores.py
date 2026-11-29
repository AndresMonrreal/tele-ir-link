"""Qué método detecta un error, y el ejemplo de Hamming. Sin Tkinter.

Todo se calcula con deteccion.py, tramas.METODOS y hamming.py.
"""

from __future__ import annotations

from dataclasses import dataclass

from tele_ir_link import deteccion, hamming
from tele_ir_link.tramas import METODOS, TAM_ENCABEZADO

ORDEN = ("vrc", "lrc", "crc", "checksum")
NOMBRES = {"vrc": "VRC", "lrc": "LRC", "crc": "CRC-16", "checksum": "Checksum"}


@dataclass(frozen=True)
class FilaMetodo:
    clave: str
    nombre: str
    detecta: bool
    texto: str
    en_uso: bool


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


def _lista(items: list[str]) -> str:
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " y " + items[-1]


def _hex(valor: int, clave: str, n_contenido: int) -> str:
    return f"{valor:0{2 * METODOS[clave].tamano_check(n_contenido) or 2}X}"


def _vrc(env: bytes, rec: bytes) -> tuple[bool, str]:
    """VRC: paridad par de cada byte (deteccion.vrc), comparada byte a byte."""
    cambiados = [i for i, (a, b) in enumerate(zip(env, rec)) if a != b]
    if not cambiados:
        return False, "Ningún byte cambió: la paridad de cada byte coincide."
    con_paridad = [i for i in cambiados if deteccion.vrc(env[i]) != deteccion.vrc(rec[i])]
    if con_paridad:
        pos = _lista([str(i + 2) for i in con_paridad])  # +1 por la bandera, +1 por base 1
        return True, f"La paridad cambia en el byte {pos}." if len(con_paridad) == 1 \
            else f"La paridad cambia en los bytes {pos}."
    bits = _lista([str((env[i] ^ rec[i]).bit_count()) for i in cambiados])
    pos = _lista([str(i + 2) for i in cambiados])
    return False, (f"Cambian {bits} bits en los bytes {pos}: cantidad par, "
                   "la paridad de cada byte queda igual.")


def evaluar_metodos(enviada: bytes, recibida: bytes, en_uso: str) -> list[FilaMetodo]:
    """Una fila por método (VRC, LRC, CRC, Checksum) con lo que pasa en esta trama."""
    tam = tam_check(enviada, en_uso)
    cont_env = contenido(enviada, en_uso, tam)
    cont_rec = contenido(recibida, en_uso, tam)
    n = len(cont_env)
    campo_rx = int.from_bytes(recibida[len(recibida) - tam:], "big") if tam else None
    filas = []
    for clave in ORDEN:
        usado = clave == en_uso
        esperado = campo_rx if usado else METODOS[clave].calcular(cont_env)
        calcula = METODOS[clave].calcular(cont_rec)
        distinto = esperado != calcula
        if clave == "vrc":
            detecta, texto = _vrc(cont_env, cont_rec)
            detecta = detecta or (usado and distinto)
        elif clave == "lrc" and not usado:
            diff = deteccion.lrc(cont_env) ^ deteccion.lrc(cont_rec)
            detecta = diff != 0
            texto = (f"XOR de los bytes: el recibido difiere en {diff:02X}." if detecta
                     else "XOR de los bytes: coincide con el enviado.")
        else:
            detecta = distinto
            if usado:
                texto = f"Llegó {_hex(esperado, clave, n)} y B calcula {_hex(calcula, clave, n)}."
            else:
                texto = f"A calcula {_hex(esperado, clave, n)} y B calcula {_hex(calcula, clave, n)}."
        if usado:
            texto = "En uso. " + texto
        filas.append(FilaMetodo(clave, NOMBRES[clave], detecta, texto, usado))
    return filas


def distancia_hamming(enviada: bytes, recibida: bytes) -> int | None:
    """Distancia de Hamming entre lo enviado y lo recibido, o None ("Pendiente").

    Usa ``hamming.distancia_hamming(a, b)`` si existe; el módulo se consulta en cada
    llamada, así que empieza a funcionar solo cuando esa función llegue al repo.
    """
    funcion = getattr(hamming, "distancia_hamming", None)
    return None if funcion is None else funcion(enviada, recibida)


# --- ejemplo de corrección con Hamming (7,4)

ETIQUETAS_HAMMING = ("p1", "p2", "d1", "p4", "d2", "d3", "d4")


@dataclass(frozen=True)
class EjemploHamming:
    nibble: int
    enviado: list[int]      # 7 bits, posición 1 a la izquierda (orden de hamming.py)
    recibido: list[int]
    posicion_invertida: int
    sindrome: int
    datos_corregidos: int

    @property
    def sindrome_bin(self) -> str:
        return format(self.sindrome, "03b")

    @property
    def corrige(self) -> bool:
        return self.datos_corregidos == self.nibble


def ejemplo_hamming(nibble: int = 0b0110, posicion: int = 5) -> EjemploHamming:
    codigo = hamming.codificar(nibble)
    recibido = codigo ^ (1 << (7 - posicion))
    datos, sindrome = hamming.decodificar(recibido)
    return EjemploHamming(
        nibble=nibble,
        enviado=[int(c) for c in format(codigo, "07b")],
        recibido=[int(c) for c in format(recibido, "07b")],
        posicion_invertida=posicion, sindrome=sindrome, datos_corregidos=datos)
