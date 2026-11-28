"""Formato de los eventos del enlace: lo que produce el ARQ y lee la interfaz.

No importa nada de ui/: la simulación no depende de la interfaz.

Cuando el ARQ real entregue su lista de eventos con esta misma forma (fase 5), solo cambia
la fuente: ``demo.escenario_demo()`` se reemplaza por lo que devuelva el ARQ.

Convención de tiempos (segundos):
- ``t_salida``: cuando el emisor de ese paquete empieza a transmitirlo.
- ``t``: cuando el evento queda registrado: la llegada al destino (también para las tramas
  perdidas, que habrían llegado en ese instante), el descarte o el vencimiento del
  temporizador. La lista va ordenada por ``t``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class Direccion(Enum):
    A_B = "A → B"
    B_A = "B → A"


class TipoEvento(Enum):
    DATOS = "Datos"
    ACK = "ACK"
    NAK = "NAK"


class Estado(Enum):
    OK = "ok"
    DANADA = "dañada"
    PERDIDA = "perdida"
    DESCARTADA = "descartada"
    TEMPORIZADOR = "temporizador"


@dataclass(frozen=True)
class Evento:
    t: float                    # s: llegada / descarte / vencimiento
    t_salida: float             # s: cuando empezó a transmitirse
    direccion: Direccion
    tipo: TipoEvento
    seq: int
    estado: Estado
    descripcion: str            # frase corta para la bitácora
    enviada: bytes | None = None    # trama de DATOS tal como salió de A
    recibida: bytes | None = None   # trama de DATOS tal como llegó a B (None si se perdió)


@dataclass
class Escenario:
    """Eventos más el contexto necesario para dibujarlos."""

    eventos: list[Evento]
    mensaje: bytes
    fragmento: int              # bytes por trama
    deteccion: str              # clave de tramas.METODOS
    modo: str                   # "pare_espera" | "retroceda_n" | "rechazo_selectivo"
    ventana: int
    medio: str                  # clave de canal.MEDIOS
    distancia_m: float
    es_demo: bool = False
    fragmentos: list[bytes] = field(init=False)

    def __post_init__(self) -> None:
        f = max(self.fragmento, 1)
        self.fragmentos = [self.mensaje[i:i + f] for i in range(0, len(self.mensaje), f)]

    @property
    def total(self) -> int:
        return len(self.fragmentos)
