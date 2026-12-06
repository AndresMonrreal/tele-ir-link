"""Formato de los eventos del enlace: lo que produce el ARQ y lee la interfaz.

No importa nada de ui/: la simulación no depende de la interfaz.

Cuando el ARQ real entregue su lista de eventos con esta misma forma (fase 5), solo cambia
la fuente: ``demo.escenario_demo()`` se reemplaza por lo que devuelva el ARQ.

Convención de tiempos (segundos):
- ``t_salida``: cuando el emisor de ese paquete empieza a transmitirlo.
- ``t``: cuando el evento queda registrado: la llegada al destino (también para las tramas
  perdidas, que habrían llegado en ese instante) o el instante en que vence un temporizador.
  La lista va ordenada por ``t``.

Un temporizador que vence es un evento propio (``TipoEvento.TEMPORIZADOR``): ``seq`` es la
trama cuyo temporizador venció, ``direccion`` es A_B, ``t == t_salida`` (el instante en que
vence), no lleva bytes y su ``estado`` es OK porque no describe el destino de una trama.
El reenvío que provoca es un evento de DATOS aparte, con ``t_salida`` >= ``t`` del
temporizador. En Retroceda N basta un temporizador, el de la trama base.

Escenario parcial (enlace caído): si el ARQ se rinde por exceso de reintentos
(``arq.EnlaceCaido``), el escenario que trae la excepción llega hasta ese momento. Ahí el
último temporizador puede no tener reenvío: la regla anterior no se cumple para ese
evento, porque A ya no volvió a transmitir. El escenario no marca que el enlace cayó; quien lo
use debe atrapar la excepción y avisar con su ``str()`` (el motivo).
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
    TEMPORIZADOR = "Temporizador"


class Estado(Enum):
    """Destino de una trama (o de una respuesta). No hay un estado para el temporizador:
    eso ya lo dice el tipo del evento."""

    OK = "ok"
    DANADA = "dañada"
    PERDIDA = "perdida"
    DESCARTADA = "descartada"


@dataclass(frozen=True)
class Evento:
    t: float                    # s: llegada, o instante en que vence el temporizador
    t_salida: float             # s: cuando empezó a transmitirse
    direccion: Direccion
    tipo: TipoEvento
    seq: int
    estado: Estado
    descripcion: str            # frase corta para la bitácora
    enviada: bytes | None = None    # trama (DATOS, ACK o NAK) tal como salió de su emisor
    recibida: bytes | None = None   # tal como llegó al otro extremo (None si se perdió)
    # Solo DATOS: B la aceptó (la verificación no la detectó, o Hamming la corrigió mal) y su
    # contenido no es el que salió de A. Su ``estado`` sigue siendo DANADA; este campo dice que,
    # además, B se la quedó. Una trama dañada que B descartó (fuera de orden) no lo lleva.
    aceptada_con_error: bool = False

    def __post_init__(self) -> None:
        if self.tipo is TipoEvento.TEMPORIZADOR:
            if self.direccion is not Direccion.A_B:
                raise ValueError("Un temporizador vence en A: direccion debe ser A_B")
            if self.t != self.t_salida:
                raise ValueError("Un temporizador tiene t == t_salida (el instante en que vence)")
            if self.enviada is not None or self.recibida is not None:
                raise ValueError("Un temporizador no lleva bytes")
            if self.estado is not Estado.OK:
                raise ValueError("Un temporizador usa Estado.OK: el estado no aplica")
        if self.aceptada_con_error and self.tipo is not TipoEvento.DATOS:
            raise ValueError("Solo una trama de DATOS puede ser aceptada con error")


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
