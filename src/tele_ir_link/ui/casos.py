"""Casos de daño elegido: qué se daña, en qué trama y con qué función se mete. Sin Tkinter.

El daño va en el primer envío de la trama de datos 1. Si esa trama no existe o no tiene bytes
suficientes, en la 0; si tampoco, el caso se desactiva y se avisa. Se mete en la simulación real
con ``arq.simular(..., alterar=...)``, así el Enlace vive la consecuencia completa.

Las posiciones son bits de la trama contados desde 0 (el 0 es el bit más alto de la bandera):
los datos empiezan en el bit 32.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from tele_ir_link.tramas import TAM_ENCABEZADO, TipoTrama

ALEATORIO = "aleatorio"
SIN_ERRORES = "sin_errores"
UN_BIT = "un_bit"
DOS_BITS = "dos_bits"
COLUMNA = "columna"
RAFAGA = "rafaga"
PERDIDA = "perdida"
CORTADO = "cortado"

NOMBRES_CASO: dict[str, str] = {
    ALEATORIO: "Ruido aleatorio",
    SIN_ERRORES: "Sin errores",
    UN_BIT: "1 bit suelto",
    DOS_BITS: "2 bits en un byte",
    COLUMNA: "Misma columna",
    RAFAGA: "Ráfaga",
    PERDIDA: "Trama perdida",
    CORTADO: "Enlace cortado",
}

POSICIONES: dict[str, tuple[int, ...]] = {
    UN_BIT: (33,),
    DOS_BITS: (33, 34),                       # mismo byte: el VRC no lo ve
    COLUMNA: (33, 41),                        # misma columna en 2 bytes: el LRC no lo ve
    RAFAGA: tuple(range(37, 45)),             # 8 bits seguidos entre dos bytes
}

TRAMA_OBJETIVO = 1
REINTENTOS_CORTADO = 3        # con 30 (el de arq.py) habría cientos de eventos iguales


@dataclass(frozen=True)
class Plan:
    caso: str
    objetivo: int | None = None               # trama que se daña (None: ninguna)
    posiciones: tuple[int, ...] = ()
    nota: str = ""                            # lo que se dice en pantalla
    disponible: bool = True


def _bytes_necesarios(caso: str) -> int:
    """Bytes de datos que debe tener la trama para que el daño caiga en ellos."""
    posiciones = POSICIONES.get(caso)
    return max(posiciones) // 8 + 1 - TAM_ENCABEZADO if posiciones else 1


def planear(caso: str, mensaje: bytes, fragmento: int) -> Plan:
    if caso not in NOMBRES_CASO:
        raise ValueError(f"Caso desconocido: {caso!r}")
    if caso == ALEATORIO:
        return Plan(caso)
    nombre = NOMBRES_CASO[caso]
    if caso == SIN_ERRORES:
        return Plan(caso, nota="Caso «Sin errores»: ruido apagado, no se daña nada.")
    f = max(fragmento, 1)
    necesarios = _bytes_necesarios(caso)
    objetivo = next((k for k in (TRAMA_OBJETIVO, 0)
                     if len(mensaje[k * f:(k + 1) * f]) >= necesarios), None)
    if objetivo is None:
        cuantos = f"{necesarios} byte{'s' if necesarios != 1 else ''}"
        return Plan(caso, disponible=False,
                    nota=f"Caso «{nombre}» no disponible: ni la trama 1 ni la 0 tienen "
                         f"{cuantos} de datos. No se daña nada.")
    cambio = "" if objetivo == TRAMA_OBJETIVO else " (la 1 no alcanza: se usa la 0)"
    donde = f"en el primer envío de la trama {objetivo}{cambio}"
    if caso == PERDIDA:
        detalle = f"se pierde {donde}."
    elif caso == CORTADO:
        detalle = (f"el canal se corta {donde} y desde ahí no pasa nada en ningún sentido. "
                   f"Máximo de reintentos reducido a {REINTENTOS_CORTADO} para este caso "
                   "(normal: 30).")
    else:
        posiciones = POSICIONES[caso]
        bits = (f"el bit {posiciones[0]}" if len(posiciones) == 1 else
                f"los bits {posiciones[0]} a {posiciones[-1]}" if caso == RAFAGA else
                f"los bits {posiciones[0]} y {posiciones[1]}")
        detalle = f"se invierten {bits} {donde}."
        if len(posiciones) == 1:
            detalle = f"se invierte {bits} {donde}."
    return Plan(caso, objetivo, POSICIONES.get(caso, ()), f"Caso «{nombre}»: {detalle}")


def invertir(datos: bytes, posiciones: tuple[int, ...]) -> bytes:
    copia = bytearray(datos)
    for p in posiciones:
        copia[p // 8] ^= 0x80 >> (p % 8)
    return bytes(copia)


def alterador(plan: Plan) -> Callable[[bytes, bytes | None], bytes | None] | None:
    """La función para ``arq.simular(alterar=...)``. Una nueva por simulación: recuerda si ya
    pasó la trama objetivo."""
    if plan.objetivo is None:
        return None
    hecho = False

    def alterar(enviada: bytes, recibida: bytes | None) -> bytes | None:
        nonlocal hecho
        if hecho:
            return None if plan.caso == CORTADO else recibida
        if enviada[2] != TipoTrama.DATOS or enviada[1] != plan.objetivo:
            return recibida
        hecho = True
        if plan.caso in (PERDIDA, CORTADO) or recibida is None:
            return None
        return invertir(recibida, plan.posiciones)

    return alterar
