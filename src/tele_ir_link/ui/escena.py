"""Una trama tal como sale de A y como llega a B, lista para dibujar."""

from __future__ import annotations

from dataclasses import dataclass

from tele_ir_link.ui import senal


@dataclass(frozen=True)
class EscenaTrama:
    seq: int
    metodo: str            # método de detección en uso (clave de tramas.METODOS)
    enviada: bytes
    recibida: bytes
    medio: str             # clave en canal.MEDIOS
    t_salida_s: float      # instante en que A empieza a transmitir la trama
    primer_envio: bool = True
    distancia_m: float | None = None      # None: la de la columna
    evento: tuple[int, int] | None = None  # (n, total) en la lista de eventos del enlace

    @property
    def volteados(self) -> list[int]:
        return senal.indices_volteados(self.enviada, self.recibida)

    @property
    def bytes_danados(self) -> list[int]:
        return [i for i, (a, b) in enumerate(zip(self.enviada, self.recibida)) if a != b]
