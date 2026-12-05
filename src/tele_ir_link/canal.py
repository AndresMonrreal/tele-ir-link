from __future__ import annotations

import math 
import random
import threading
import time
from abc import ABC,abstractmethod
from collections import deque
from dataclasses import dataclass
from enum import Enum

VELOCIDAD_LUZ = 299_792_458.0  # m/s

class Canal(ABC):
    @abstractmethod
    def enviar(self, datos:bytes) -> None:
        """Manda una secuencia de bytes al otro extremo"""

    @abstractmethod
    def recibir(self, timeout: float = 1.0) -> bytes | None:
        """Devuelve lo siguiente que llego, o None si no llego nada a tiempo"""

@dataclass
class ConfigRuido:
    """Perturbaciones extra, ademas de las que ya trae el medio"""

    # Ruido aleatorio (blanco): probabilidad de que cada bit se voltee
    prob_bit: float = 0.0
    # Ruido de impulso: probabilidad de que una transmisión sufra una ráfaga
    prob_rafaga: float = 0.0
    # Cuántos bits seguidos daña una ráfaga
    largo_rafaga: int = 8
    # Probabilidad de que una transmisión no llegue (señal perdida)
    prob_perdida: float = 0.0

@dataclass(frozen=True)
class Medio:
    nombre: str
    guiado: bool
    snr_ref_db: float             # S/N a distancia_ref_m
    distancia_ref_m: float        # guiado: 0 (salida del transmisor)
    atenuacion_db_por_m: float    # solo guiados
    velocidad_bps: float          # bits por segundo
    factor_velocidad: float       # velocidad de propagación / velocidad de la luz
    prob_rafaga: float            # qué tanto le afecta el ruido de impulso
    distancia_tipica_m: float     # distancia "normal" de uso

    def perdida_db(self, distancia_m: float) -> float:
        if self.guiado:
            return self.atenuacion_db_por_m * distancia_m
        if distancia_m <= self.distancia_ref_m:
            return 0.0
        return 20 * math.log10(distancia_m / self.distancia_ref_m)

    def snr_db(self, distancia_m: float) -> float:
        return self.snr_ref_db - self.perdida_db(distancia_m)

    def prob_error_bit(self, distancia_m: float) -> float:
        # [modelo] BER de BPSK, tomando Eb/N0 ≈ S/N
        snr_linea = 10 ** (self.snr_db(distancia_m) / 10)
        return 0.5 * math.erfc(math.sqrt(snr_linea))

    def retardo_propagacion_s(self, distancia_m: float) -> float:
        return distancia_m / (self.factor_velocidad * VELOCIDAD_LUZ)

    def tiempo_transmision_s(self, n_bytes: int) -> float:
        return n_bytes* 8 / self.velocidad_bps


MEDIOS: dict[str, Medio] = {
    # El de la interfaz: sin ruido propio, para que solo se vea el ruido que se elige y la
    # distancia cambie únicamente el retardo de propagación.
    "enlace": Medio(
        "Enlace de simulación", guiado=True,
        snr_ref_db=40,               # [modelo] BER propia nula
        distancia_ref_m=0,
        atenuacion_db_por_m=0.0,     # [modelo] la distancia no añade errores
        velocidad_bps=100e6,         # [802.3] 100BASE-TX
        factor_velocidad=0.65,       # [TIA-568] el del cable de cobre
        prob_rafaga=0.0,             # [modelo] las ráfagas solo salen del ruido elegido
        distancia_tipica_m=100,
    ),
    "par_trenzado_utp": Medio(
        "Par trenzado UTP", guiado=True,
        snr_ref_db=32,               # [modelo] a 100 m deja S/N = 10 dB
        distancia_ref_m=0,
        atenuacion_db_por_m=0.22,    # [TIA-568] Cat 5e: 22.0 dB/100 m a 100 MHz
        velocidad_bps=100e6,         # [802.3] 100BASE-TX
        factor_velocidad=0.65,       # [TIA-568] típico 0.65; la norma pide mínimo 0.62 (538 ns/100 m)
        prob_rafaga=0.02,            # [modelo] sin blindaje: el más expuesto
        distancia_tipica_m=100,      # [TIA-568] canal horizontal máximo
    ),
    "par_trenzado_stp": Medio(
        "Par trenzado STP", guiado=True,
        snr_ref_db=35,               # [modelo] +3 dB por el blindaje
        distancia_ref_m=0,
        atenuacion_db_por_m=0.22,    # [TIA-568] misma pérdida que la Cat 5e
        velocidad_bps=100e6,         # [802.3] 100BASE-TX
        factor_velocidad=0.65,       # [TIA-568] igual que UTP
        prob_rafaga=0.005,           # [modelo] el blindaje reduce los impulsos
        distancia_tipica_m=100,      # [TIA-568]
    ),
    "coaxial": Medio(
        "Coaxial (banda base, 50 Ω)", guiado=True,
        snr_ref_db=20,               # [modelo]
        distancia_ref_m=0,
        atenuacion_db_por_m=0.047,   # [Belden] RG-58: 4.7 dB/100 m a 10 MHz
        velocidad_bps=10e6,          # [802.3] 10BASE2
        factor_velocidad=0.66,       # [Belden] 66 %
        prob_rafaga=0.002,           # [modelo]
        distancia_tipica_m=185,      # [802.3] segmento máximo de 10BASE2
    ),
    "fibra_multimodo": Medio(
        "Fibra óptica multimodo", guiado=True,
        snr_ref_db=25,               # [modelo]
        distancia_ref_m=0,
        atenuacion_db_por_m=0.003,   # [fuente] multimodo 50 µm: 3.0 dB/km a 850 nm
        velocidad_bps=1e9,           # [802.3] 1000BASE-SX
        factor_velocidad=0.68,       # vidrio de sílice, índice ~1.47 (1/1.47 = 0.68)
        prob_rafaga=0.0,             # [modelo] la luz no capta ruido eléctrico
        distancia_tipica_m=550,      # [802.3] 1000BASE-SX en multimodo 50 µm (OM2)
    ),
    "fibra_monomodo": Medio(
        "Fibra óptica monomodo", guiado=True,
        snr_ref_db=25,               # [modelo]
        distancia_ref_m=0,
        atenuacion_db_por_m=0.00025, # [FOA] 0.25 dB/km a 1550 nm
        velocidad_bps=10e9,          # [802.3] 10GBASE-ER
        factor_velocidad=0.68,       # igual que la multimodo
        prob_rafaga=0.0,             # [modelo]
        distancia_tipica_m=40_000,   # [802.3] 10GBASE-ER
    ),
    "infrarrojo": Medio(
        "Infrarrojo (punto a punto)", guiado=False,
        snr_ref_db=30,               # [modelo] S/N a 10 cm
        distancia_ref_m=0.1,         # [modelo]
        atenuacion_db_por_m=0.0,     # no guiado: usa la pérdida en espacio libre
        velocidad_bps=115_200,       # [IrDA] SIR, el máximo de un UART estándar
        factor_velocidad=1.0,        # en el aire, prácticamente la de la luz
        prob_rafaga=0.01,            # [modelo] luz ambiental, obstáculos
        distancia_tipica_m=1,        # [IrDA] alcance mínimo de la norma
    ),
    "satelite_geo": Medio(
        "Satélite geoestacionario", guiado=False,
        snr_ref_db=12,               # [modelo] valor de ejemplo
        distancia_ref_m=2 * 35_786_000,  # [GEO] subida + bajada
        atenuacion_db_por_m=0.0,     # no guiado
        velocidad_bps=10e6,          # [modelo] valor de ejemplo
        factor_velocidad=1.0,        # en el vacío, la de la luz
        prob_rafaga=0.005,           # [modelo] lluvia, interferencia
        distancia_tipica_m=2 * 35_786_000,  # [GEO] ~0.239 s de ida
    ),
}

class Sentido(Enum):
    SIMPLEX = "simplex"        # solo A -> B
    SEMIDUPLEX = "semiduplex"  # ambos, pero uno a la vez (comparten el medio)
    DUPLEX = "duplex"  # ambos, simultáneamente

class _Enlace:
    def __init__(self, config: ConfigRuido, rng: random.Random, medio: Medio | None,
                distancia_m: float, sentido: Sentido, escala_tiempo: float) -> None:
        self.config = config
        self.rng = rng
        self.medio = medio
        self.distancia_m = distancia_m
        self.sentido = sentido
        self.escala_tiempo = escala_tiempo
        self.candado = threading.Lock()
        # instante (reloj real) en que el medio queda libre, por dirección
        self.libre_en: dict[str, float] = {"a": 0.0, "b": 0.0}

    def prob_error_bit(self) -> float:
        p_medio = self.medio.prob_error_bit(self.distancia_m) if self.medio else 0.0
        return min(self.config.prob_bit + p_medio, 1.0)

    def prob_rafaga(self) -> float:
        p_medio = self.medio.prob_rafaga if self.medio else 0.0
        return min(self.config.prob_rafaga + p_medio, 1.0)

    def reservar(self, lado: str, n_bytes: int) -> float:
        if self.medio is None:
            return 0.0
        clave = "a" if self.sentido is Sentido.SEMIDUPLEX else lado
        ahora = time.monotonic()
        inicio = max(ahora, self.libre_en[clave])
        fin = inicio + self.medio.tiempo_transmision_s(n_bytes) * self.escala_tiempo
        self.libre_en[clave] = fin
        return fin + self.medio.retardo_propagacion_s(self.distancia_m) * self.escala_tiempo

class CanalSimulado(Canal):
    def __init__(self, enlace: _Enlace, lado: str) -> None:
        self._enlace = enlace
        self._lado = lado
        self._entrada: deque[tuple[float, bytes]] = deque()
        self._otro: CanalSimulado | None = None
        self.bits_enviados = 0
        self.bits_volteados = 0

    @classmethod
    def crear_enlace(cls, config: ConfigRuido | None = None, semilla:int | None = None, * ,
                    medio: Medio | str | None = None,
                    distancia_m: float | None = None, sentido: Sentido = Sentido.DUPLEX,
                    escala_tiempo: float = 1.0) -> tuple[CanalSimulado, CanalSimulado]:
        if isinstance(medio, str):
            medio = MEDIOS[medio]
        if distancia_m is None:
            distancia_m = medio.distancia_tipica_m if medio else 0.0
        enlace = _Enlace(config or ConfigRuido(), random.Random(semilla), medio, distancia_m, sentido,
                        escala_tiempo)
        a = cls(enlace, "a")
        b = cls(enlace, "b")
        a._otro = b
        b._otro = a
        return a, b

    @property
    def prob_error_bit(self) -> float:
        return self._enlace.prob_error_bit()

    @property
    def snr_db(self) -> float | None:
        e = self._enlace
        return e.medio.snr_db(e.distancia_m) if e.medio else None

    @property
    def retardo_propagacion_s(self) -> float:
        e = self._enlace
        return e.medio.retardo_propagacion_s(e.distancia_m) if e.medio else 0.0

    def enviar(self, datos: bytes) -> None:
        if self._otro is None:
            raise RuntimeError("El otro extremo del canal no está conectado")
        e = self._enlace
        if e.sentido is Sentido.SIMPLEX and self._lado == "b":
            raise PermissionError("Enlace simplex: solo el extremo A puede transmitir")

        with e.candado:
            self.bits_enviados += len(datos) * 8
            llegada = e.reservar(self._lado, len(datos))
            if e.rng.random() < e.config.prob_perdida:
                return
            senal = bytearray(datos)
            self._aplicar_ruido_aleatorio(senal)
            self._aplicar_ruido_impulsivo(senal)
            self._otro._entrada.append((llegada, bytes(senal)))

    def recibir(self, timeout: float = 1.0) -> bytes | None:
        if not self._entrada:
            return None
        llegada, datos = self._entrada[0]
        espera = llegada - time.monotonic()
        if espera > timeout:
            time.sleep(max(timeout, 0.0))
            return None
        if espera > 0:
            time.sleep(espera)
        self._entrada.popleft()
        return datos

    def _voltear_bit(self, senal: bytearray, posicion: int) -> None:
        indice_byte, indice_bit = divmod(posicion, 8)
        senal[indice_byte] ^= 1 << (7 - indice_bit)
        self.bits_volteados += 1

    def _aplicar_ruido_aleatorio(self, senal: bytearray) -> None:
        p = self._enlace.prob_error_bit()
        if p == 0:
            return
        rng = self._enlace.rng
        for posicion in range(len(senal) * 8):
            if rng.random() < p:
                self._voltear_bit(senal, posicion)

    def _aplicar_ruido_impulsivo(self, senal: bytearray) -> None:
        rng = self._enlace.rng
        if not senal or rng.random() >= self._enlace.prob_rafaga():
            return
        total_bit = len(senal) * 8
        inicio = rng.randrange(total_bit)
        fin = min(inicio + self._enlace.config.largo_rafaga, total_bit)
        for posicion in range(inicio, fin):
            self._voltear_bit(senal, posicion)

        