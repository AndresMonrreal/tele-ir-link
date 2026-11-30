from __future__ import annotations

from dataclasses import dataclass 
from enum import IntEnum
from functools import reduce
from operator import xor
from typing import Callable

from tele_ir_link import deteccion, hamming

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
    # Solo los métodos que corrigen (Hamming). Recibe (contenido, check recibido) y devuelve
    # (contenido corregido, bloques corregidos), o None si no se puede. None: solo detecta.
    corregir: Callable[[bytes, bytes], tuple[bytes, int] | None] | None = None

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
    # los datos viajan igual y el CHECK lleva solo la paridad de Hamming(7,4): 6 bits por byte
    "hamming": Metodo(hamming.tamano_check_hamming,
                      lambda contenido: int.from_bytes(hamming.paridad_hamming(contenido), "big"),
                      hamming.corregir_hamming_detalle),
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

@dataclass(frozen=True)
class Lectura:
    """Una trama aceptada y cuántos bloques tuvo que corregir el método (0 si llegó íntegra)."""
    trama: Trama
    corregidos: int = 0

def leer_trama_detalle(crudo: bytes, metodo: str) -> Lectura | None:
    """Como leer_trama, pero dice si la trama se aceptó después de corregirla.

    Si el CHECK no coincide y el método puede corregir (Hamming), intenta corregir antes de
    descartar. Un LEN distinto después de corregir invalida la corrección.
    """
    m = _obtener_metodo(metodo)

    if len(crudo) < TAM_ENCABEZADO or crudo[0] != INICIO:
        return None

    largo = crudo[3]
    n_contenido = TAM_ENCABEZADO - 1 + largo
    tam_check = m.tamano_check(n_contenido)

    if len(crudo) != TAM_ENCABEZADO + largo + tam_check:
        return None

    contenido = crudo[1 : TAM_ENCABEZADO + largo]
    check = crudo[TAM_ENCABEZADO + largo :]
    corregidos = 0
    if m.calcular(contenido) != int.from_bytes(check, "big"):
        if m.corregir is None:
            return None
        resultado = m.corregir(contenido, check)
        if resultado is None:
            return None
        contenido, corregidos = resultado
        if contenido[2] != largo:       # la corrección tocó el LEN: no se puede confiar
            return None

    try:
        tipo = TipoTrama(contenido[1])
    except ValueError:
        return None

    return Lectura(Trama(seq=contenido[0], tipo=tipo, datos=contenido[3:]), corregidos)

def leer_trama(crudo: bytes, metodo:str) -> Trama | None:
    lectura = leer_trama_detalle(crudo, metodo)
    return None if lectura is None else lectura.trama
