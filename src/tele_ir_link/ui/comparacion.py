"""Lógica de "Asíncrona vs síncrona", sin Tkinter. Todo sale de transmision.py y tramas.py.

- Asíncrona: bits de cada carácter con ``entramar_asincrono`` (LSB primero, como UART).
- Síncrona: bloque con ``entramar_sincrono`` (banderas + relleno) y ``separar_bloques``.
- Rendimiento: ``ConfigAsincrona.rendimiento``, ``rendimiento_sincrono`` y ``comparar``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from tele_ir_link import transmision as tx
from tele_ir_link import tramas

MENSAJE_EJEMPLO = b"Hola~mundo}fin"   # contiene 0x7E y 0x7D: necesita relleno

# tipos de bit de un carácter asíncrono
INICIO, DATO, PARIDAD, PARADA, REPOSO = "inicio", "dato", "paridad", "parada", "reposo"


# --------------------------------------------------------------------------- asíncrona

def campos_caracter(config: tx.ConfigAsincrona) -> list[tuple[str, str]]:
    """(tipo, etiqueta) de cada bit de un carácter, en el orden de transmision.py."""
    campos = [(INICIO, "inicio")]
    campos += [(DATO, f"D{i}") for i in range(config.bits_datos)]   # D0 es el LSB
    if config.paridad:
        campos.append((PARIDAD, "P"))
    campos += [(PARADA, "parada")] * config.bits_paro
    return campos


@dataclass
class VentanaAsincrona:
    bits: list[int]                 # lo que sale de A (con reposo ilustrativo)
    campos: list[tuple[str, str]]   # (tipo, etiqueta) por bit
    caracteres: bytes               # los caracteres de la ventana
    idx: int                        # índice del primer carácter en el mensaje

    @property
    def ilustrativo(self) -> list[bool]:
        return [t == REPOSO for t, _ in self.campos]


def ventana_asincrona(mensaje: bytes, idx: int, config: tx.ConfigAsincrona,
                      reposo: int = 1, n_caracteres: int = 2) -> VentanaAsincrona:
    """``n_caracteres`` seguidos desde ``idx`` con ``reposo`` bits en reposo entre ellos.

    transmision.py pone los caracteres pegados; los bits de reposo (1) se agregan solo para
    dibujar y el receptor del repo los salta. El total se completa a un número par de bits.
    """
    chars = mensaje[idx:idx + n_caracteres]
    bits: list[int] = []
    campos: list[tuple[str, str]] = []
    idle = [(REPOSO, "reposo")]
    for byte in chars:
        bits += [1] * reposo
        campos += idle * reposo
        bits += tx.entramar_asincrono(bytes([byte]), config)
        campos += campos_caracter(config)
    bits += [1] * reposo
    campos += idle * reposo
    if len(bits) % 2:
        bits.append(1)
        campos.append((REPOSO, "reposo"))
    return VentanaAsincrona(bits, campos, chars, idx)


def decodificar(bits: list[int], config: tx.ConfigAsincrona) -> tx.ResultadoAsincrono:
    return tx.desentramar_asincrono(bits, config)


def invertir(bits: list[int], posiciones: set[int]) -> list[int]:
    return [b ^ 1 if i in posiciones else b for i, b in enumerate(bits)]


def describir_resultado(esperado: bytes, r: tx.ResultadoAsincrono, config: tx.ConfigAsincrona,
                        invertidos: int) -> list[str]:
    """Frases sobre lo que reporta el receptor (errores_paridad y errores_trama del repo)."""
    frases = []
    if r.errores_paridad:
        frases.append(f"Error de paridad ({r.errores_paridad}): el bit de paridad no coincide.")
    if r.errores_trama:
        frases.append(f"Error de trama ({r.errores_trama}): el bit de parada no era 1.")
    esperado = bytes(b & ((1 << config.bits_datos) - 1) for b in esperado)
    if not frases and invertidos:
        if r.datos == esperado:
            frases.append("El bit invertido no cambió nada que el receptor pueda ver.")
        else:
            frases.append("El receptor no ve error, pero el dato llegó distinto "
                          "(la paridad no detecta 2 bits invertidos).")
    return frases


def texto_caracter(byte: int) -> str:
    return chr(byte) if 32 <= byte < 127 else f"\\x{byte:02X}"


# --------------------------------------------------------------------------- síncrona

def bloques(mensaje: bytes, tam: int) -> list[bytes]:
    return [mensaje[i:i + tam] for i in range(0, len(mensaje), tam)] or [b""]


@dataclass
class BloqueSincrono:
    celdas: list[tuple[int, str]]            # (byte, "bandera" | "dato" | "escape" | "escapado")
    pares: list[tuple[int, int, int]]        # (índice de celda del 7D, byte original, byte enviado)
    relleno: int                             # bytes extra por relleno
    recuperado: bytes                        # lo que separar_bloques devuelve en B


def bloque_sincrono(datos: bytes) -> BloqueSincrono:
    flujo = tx.entramar_sincrono(datos)
    celdas: list[tuple[int, str]] = []
    pares: list[tuple[int, int, int]] = []
    escapado = False
    for i, byte in enumerate(flujo):
        if i in (0, len(flujo) - 1):
            celdas.append((byte, "bandera"))
        elif escapado:
            celdas.append((byte, "escapado"))
            escapado = False
        elif byte == tx.ESCAPE:
            celdas.append((byte, "escape"))
            escapado = True
            pares.append((i, flujo[i + 1] ^ tx.MASCARA_ESCAPE, flujo[i + 1]))
        else:
            celdas.append((byte, "dato"))
    sobra = len(tx.rellenar(datos)) - len(datos)
    recibidos = tx.separar_bloques(flujo)
    return BloqueSincrono(celdas, pares, sobra, recibidos[0] if recibidos else b"")


# --------------------------------------------------------------------------- rendimiento

@dataclass(frozen=True)
class Control:
    """Bytes de control de una trama, con su desglose."""

    total: int
    bandera: int
    cabecera: int
    check: int

    @property
    def texto(self) -> str:
        return (f"{self.total} = bandera {self.bandera} + cabecera {self.cabecera} "
                f"+ CHECK {self.check}")


def bytes_control(metodo: str, n_datos: int = 0) -> Control:
    """Bytes de control por bloque según el método de "Detección".

    El total sale de ``transmision.bytes_control`` (medido con armar_trama). El desglose se
    obtiene con la misma función: el CHECK es lo que agrega el método frente a "ninguno", la
    bandera es el byte de inicio de tramas.py y la cabecera es el resto (SEQ, TIPO y LEN).
    """
    total = tx.bytes_control(metodo, n_datos)
    sin_check = tx.bytes_control("ninguno", n_datos)
    bandera = len(bytes([tramas.INICIO]))
    return Control(total, bandera, sin_check - bandera, total - sin_check)


@dataclass
class Barras:
    util: int
    extra: int            # asíncrona: inicio + paridad + parada
    relleno: int = 0
    control: int = 0

    @property
    def total(self) -> int:
        return self.util + self.extra + self.relleno + self.control


def barras_asincrona(mensaje: bytes, config: tx.ConfigAsincrona) -> Barras:
    total = len(tx.entramar_asincrono(mensaje, config))
    util = len(mensaje) * config.bits_datos
    return Barras(util=util, extra=total - util)


def barras_sincrona(mensaje: bytes, tam_bloque: int, control: int) -> Barras:
    partes = bloques(mensaje, tam_bloque)
    util = 8 * len(mensaje)
    relleno = 8 * sum(len(tx.rellenar(p)) - len(p) for p in partes)
    return Barras(util=util, extra=0, relleno=relleno, control=8 * control * len(partes))


@dataclass
class Rendimientos:
    asincrona: float
    sincrona_bloque: float      # con bloques del tamaño del fragmento
    sincrona_unico: float       # el mensaje completo en un solo bloque


def rendimientos(mensaje: bytes, config: tx.ConfigAsincrona, tam_bloque: int,
                 control: int, control_unico: int | None = None) -> Rendimientos:
    """``control`` son los bytes de control de un bloque de ``tam_bloque``; ``control_unico``
    los del mensaje completo como un solo bloque (por defecto, los mismos)."""
    n = max(len(mensaje), 1)
    return Rendimientos(config.rendimiento,
                        tx.rendimiento_sincrono(min(tam_bloque, n), control),
                        tx.rendimiento_sincrono(n, control if control_unico is None
                                                else control_unico))


def tamanos_curva(maximo: int = 1000, puntos: int = 60) -> list[int]:
    """Tamaños de bloque (bytes) espaciados en escala logarítmica, de 1 a ``maximo``."""
    vistos = sorted({max(1, round(math.exp(math.log(maximo) * i / (puntos - 1))))
                     for i in range(puntos)})
    return vistos


def curva(control: int, config: tx.ConfigAsincrona,
          tamanos: list[int] | None = None) -> list[tuple[int, float, float]]:
    return tx.comparar(tamanos or tamanos_curva(), control, config)


def cruce(control: int, config: tx.ConfigAsincrona, maximo: int = 1000) -> int | None:
    """Primer tamaño (bytes) en que la síncrona iguala o supera a la asíncrona."""
    datos = tx.comparar(list(range(1, maximo + 1)), control, config)
    return next((n for n, a, s in datos if s >= a), None)
