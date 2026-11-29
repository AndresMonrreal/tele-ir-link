from __future__ import annotations

from dataclasses import dataclass 
from enum import IntEnum
from functools import reduce
from operator import xor
from typing import Callable

from tele_ir_link import deteccion

INICIO = 0x7E
TAM_ENCABEZADO = 4
MAX_DATOS = 255
POLINOMIO_CRC16 = 0x11021

class TipoTrama(IntEnum):
    DATOS = 0
    ACK = 1
    NACK = 2

@dataclass(frozen = True)
class Trama:
    seq: int
    tipo: TipoTrama
    datos: bytes

@dataclass(frozen = True)
class Metodo:
    """Cómo se calcula el CHECK y cuántos bytes ocupa.

    tamano_check recibe cuántos bytes tiene el contenido (SEQ, TIPO, LEN y datos)
    y devuelve cuántos bytes ocupa el CHECK. Así un método puede crecer con los datos.
    """
    tamano_check: Callable[[int], int]
    calcular: Callable[[bytes], int]

def _fijo(n_bytes: int ) -> Callable[[int], int]:
    """CHECK de tamaño fijo, sin importar el largo del contenido."""
    return lambda _n_contenido: n_bytes

def _bytes_para_bits(n_bits: int) -> int:
    """Cuántos bytes hacen falta para guardar n_bits."""
    return (n_bits + 7) // 8

def _vrc_por_byte(contenido: bytes) -> int:
    """VRC: un bit de paridad por cada byte del contenido.

    Los bits van en orden (el del primer byte queda en el bit más alto) y se
    rellenan con ceros a la derecha hasta completar el último byte.
    """
    valor = 0
    for byte in contenido:
        valor = (valor << 1) | deteccion.vrc(byte)
        relleno = _bytes_para_bits(len(contenido)) * 8 - len(contenido)
    return valor << relleno

METODOS: dict[str, Metodo] = {
    "ninguno": Metodo(_fijo(0), lambda contenido: 0),
    # un bit por byte del contenido: n bytes -> n bits
    "vrc": Metodo(_bytes_para_bits, _vrc_por_byte),
    "lrc": Metodo(_fijo(1), lambda contenido: deteccion.lrc(contenido)),
    "checksum": Metodo(_fijo(1), lambda contenido: deteccion.checksum(contenido)),
    "crc": Metodo(_fijo(2), lambda contenido: deteccion.crc(contenido, POLINOMIO_CRC16)),
}

def _obtener_metodo(metodo: str) -> Metodo:
    try:
        return METODOS[metodo]
    except KeyError:
        raise ValueError(f"Metodo desconocido: {metodo!r}. Opciones: {list(METODOS)}") from None

def armar_trama(seq: int, tipo: TipoTrama, datos: bytes, metodos: str) -> bytes:
    if not 0 <= seq <= 255:
        raise ValueError(f"SEQ debe estar entre 0 y 255, llegó {seq}")
    if len(datos) > MAX_DATOS:
        raise ValueError(f"Máximo {MAX_DATOS} bytes de datos por trama, llegaron {len(datos)}")
    m = _obtener_metodo(metodos)
    contenido = bytes([seq, tipo, len(datos)]) + datos
    check = m.calcular(contenido).to_bytes(m.tamano_check(len(contenido)), "big")
    return bytes([INICIO]) + contenido + check

def leer_trama(crudo: bytes, metodo:str) -> Trama | None:
    m = _obtener_metodo(metodo)

    if len(crudo) < TAM_ENCABEZADO or crudo[0] != INICIO:
        return None

    largo = crudo[3]
    n_contenido = TAM_ENCABEZADO - 1 + largo
    tam_check = m.tamano_check(n_contenido)

    if len(crudo) != TAM_ENCABEZADO + largo + tam_check:
        return None

    contenido = crudo[1 : TAM_ENCABEZADO + largo]
    check_recibido = int.from_bytes(crudo[TAM_ENCABEZADO + largo :], "big")
    if m.calcular(contenido) != check_recibido:
        return None

    try:
        tipo = TipoTrama(crudo[2])
    except ValueError:
        return None

    return Trama(
        seq=crudo[1],
        tipo=tipo,
        datos=crudo[TAM_ENCABEZADO : TAM_ENCABEZADO + largo],
    )