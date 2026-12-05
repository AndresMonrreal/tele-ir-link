"""La trama elegida, compartida por Ruido, Detección y Hamming. Sin Tkinter.

Guarda la trama tal como la dejó la simulación (``original``) y una copia a la que se le
pueden invertir bits a mano (``escena``). La copia nunca toca el escenario del Enlace.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Callable, Sequence

from tele_ir_link.ui.escena import EscenaTrama

CAMBIO_TRAMA = "trama"      # se eligió otra trama (o llegó otra simulación)
CAMBIO_BITS = "bits"        # se invirtió un bit de la copia o se volvió a la original


def voltear_bit(datos: bytes, posicion: int) -> bytes:
    """Invierte el bit ``posicion`` (0 = bit más alto del primer byte)."""
    copia = bytearray(datos)
    copia[posicion // 8] ^= 0x80 >> (posicion % 8)
    return bytes(copia)


def rotulo(escena: EscenaTrama) -> str:
    """Cómo se nombra una trama en el selector."""
    n = len(escena.volteados)
    estado = "sin daño" if n == 0 else f"{n} bit{'s' if n != 1 else ''} dañado{'s' if n != 1 else ''}"
    partes = [f"Trama {escena.seq}"]
    if escena.evento:
        partes.append(f"evento {escena.evento[0]} de {escena.evento[1]}")
    partes.append(estado)
    if not escena.primer_envio:
        partes.append("reenvío")
    return " · ".join(partes)


class SeleccionTrama:
    def __init__(self) -> None:
        self.escenas: tuple[EscenaTrama, ...] = ()      # los envíos que llegaron a B
        self.original: EscenaTrama | None = None
        self._copia: bytes = b""
        self._oyentes: list[Callable[[str], None]] = []

    def suscribir(self, oyente: Callable[[str], None]) -> None:
        self._oyentes.append(oyente)

    def _avisar(self, cambio: str) -> None:
        for oyente in self._oyentes:
            oyente(cambio)

    def _poner(self, escena: EscenaTrama | None) -> None:
        self.original = escena
        self._copia = b"" if escena is None else escena.recibida
        self._avisar(CAMBIO_TRAMA)

    # ------------------------------------------------------------------ elegir
    def cargar(self, escenas: Sequence[EscenaTrama], defecto: int | None = 0) -> None:
        """Tramas de una simulación; queda elegida ``escenas[defecto]``.

        Si son las mismas que ya había (la columna emitió sin cambiar nada), se conservan la
        trama elegida y los bits invertidos a mano.
        """
        nuevas = tuple(escenas)
        if nuevas == self.escenas and self.original is not None:
            return
        self.escenas = nuevas
        self._poner(nuevas[defecto or 0] if nuevas else None)

    def abrir(self, escena: EscenaTrama) -> None:
        """Elige una trama concreta (la que se abre desde la bitácora del Enlace)."""
        self._poner(escena)

    @property
    def posicion(self) -> int | None:
        """Índice de la trama elegida en ``escenas``, o None si no está en la lista."""
        try:
            return self.escenas.index(self.original)
        except ValueError:
            return None

    def elegir(self, i: int) -> None:
        if 0 <= i < len(self.escenas) and i != self.posicion:
            self._poner(self.escenas[i])

    def mover(self, delta: int) -> None:
        i = self.posicion
        self.elegir(0 if i is None else i + delta)

    # ------------------------------------------------------------------ copia editable
    @property
    def escena(self) -> EscenaTrama | None:
        """La trama que se analiza: la original con la copia como bytes recibidos."""
        if self.original is None:
            return None
        return replace(self.original, recibida=self._copia)

    @property
    def modificada(self) -> bool:
        return self.original is not None and self._copia != self.original.recibida

    @property
    def bits_a_mano(self) -> list[int]:
        """Bits en que la copia difiere de lo que entregó la simulación."""
        if self.original is None:
            return []
        return replace(self.original, enviada=self.original.recibida,
                       recibida=self._copia).volteados

    def voltear(self, posicion: int) -> None:
        if self.original is None or not 0 <= posicion < 8 * len(self._copia):
            return
        self._copia = voltear_bit(self._copia, posicion)
        self._avisar(CAMBIO_BITS)

    def restaurar(self) -> None:
        if self.modificada:
            self._copia = self.original.recibida
            self._avisar(CAMBIO_BITS)
