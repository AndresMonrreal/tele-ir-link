"""Una trama tal como sale de A y como llega a B, lista para dibujar."""

from __future__ import annotations

from dataclasses import dataclass

from tele_ir_link.ui import senal


@dataclass(frozen=True)
class EscenaTrama:
    seq: int               # número de la trama (índice del fragmento), no el byte SEQ del cable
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

    @property
    def seq_cable(self) -> int | None:
        """El byte SEQ que va en la trama (de 8 bits: 0 a 255)."""
        return self.enviada[1] if len(self.enviada) > 1 else None

    @property
    def nota_seq(self) -> str | None:
        """Aviso cuando el número de trama y el byte SEQ del cable no son el mismo.

        Pasa con más de 256 fragmentos: el SEQ del cable da la vuelta (módulo 256).
        """
        cable = self.seq_cable
        if cable is None or cable == self.seq:
            return None
        return (f"Trama {self.seq}: el byte SEQ del cable vale {cable} "
                f"({self.seq} módulo 256, solo hay 8 bits)")
