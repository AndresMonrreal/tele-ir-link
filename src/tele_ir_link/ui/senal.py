"""Señal ilustrativa de una trama, sin Tkinter.

canal.py trabaja con bits (voltea bits dentro de los bytes) y no con muestras, así que
la forma de onda que se dibuja es ILUSTRATIVA: se genera a partir de los bits enviados y
recibidos (atenuación + ruido, con semilla fija) y se construye de modo que muestrear al
centro de cada bit con el umbral del perfil reproduzca exactamente los bits recibidos.

Orden de bits: el mismo que canal.py (MSB primero dentro de cada byte).
"""

from __future__ import annotations

import random
from dataclasses import dataclass

MUESTRAS_POR_BIT = 30
GANANCIA = 19 / 24  # la señal recibida llega con ~79 % de la amplitud (valor ilustrativo)
TOPE_RUIDO = 50 / 24  # el ruido nunca se aleja más que esto de la escala nominal


@dataclass(frozen=True)
class Perfil:
    """Cómo se representa un bit en la línea. Cada medio elige uno."""

    nombre: str
    bajo: float      # nivel nominal del 0
    alto: float      # nivel nominal del 1
    regla: str       # texto de la regla de codificación
    umbral_txt: str
    eje: str
    nota: str = ""

    @property
    def medio(self) -> float:
        return (self.alto + self.bajo) / 2

    @property
    def mitad(self) -> float:
        return (self.alto - self.bajo) / 2


NRZ_L = Perfil("NRZ-L", -1.0, 1.0, "NRZ-L: 1 es +V, 0 es −V", "umbral 0 V", "tensión")
ENCENDIDO_APAGADO = Perfil("Encendido-apagado", 0.0, 1.0,
                           "Encendido-apagado: 1 es luz, 0 es sin luz",
                           "umbral a la mitad", "intensidad de luz")
NRZ_L_SATELITE = Perfil("NRZ-L (banda base)", -1.0, 1.0, NRZ_L.regla, NRZ_L.umbral_txt,
                        "tensión",
                        "señal en banda base; la modulación de la portadora no se simula")

PERFIL_POR_MEDIO: dict[str, Perfil] = {
    "enlace": NRZ_L,
    "par_trenzado_utp": NRZ_L,
    "par_trenzado_stp": NRZ_L,
    "coaxial": NRZ_L,
    "fibra_multimodo": ENCENDIDO_APAGADO,
    "fibra_monomodo": ENCENDIDO_APAGADO,
    "infrarrojo": ENCENDIDO_APAGADO,
    "satelite_geo": NRZ_L_SATELITE,
}


def perfil_de_medio(clave: str) -> Perfil:
    return PERFIL_POR_MEDIO.get(clave, NRZ_L)


# --- bits (mismo orden que canal.CanalSimulado._voltear_bit)

def bits_de_bytes(datos: bytes) -> list[int]:
    return [(b >> (7 - i)) & 1 for b in datos for i in range(8)]


def indices_volteados(enviados: bytes, recibidos: bytes) -> list[int]:
    """Posiciones de bit (0 = MSB del primer byte) que difieren."""
    return [i for i, (a, b) in enumerate(zip(bits_de_bytes(enviados), bits_de_bytes(recibidos)))
            if a != b]


def clasificar_ruido(volteados: list[int]) -> str | None:
    """'impulsivo' si los bits invertidos forman una ráfaga densa; 'aleatorio' si no."""
    if not volteados:
        return None
    if len(volteados) >= 3 and (volteados[-1] - volteados[0] + 1) <= 2 * len(volteados):
        return "impulsivo"
    return "aleatorio"


def zona_impulso(volteados: list[int]) -> tuple[int, int] | None:
    """(primer bit, último bit) de la ráfaga, o None si el ruido no es impulsivo."""
    if clasificar_ruido(volteados) != "impulsivo":
        return None
    return volteados[0], volteados[-1]


# --- niveles y muestreo

def niveles_recibidos(perfil: Perfil, ganancia: float = GANANCIA) -> tuple[float, float]:
    """(nivel del 0, nivel del 1) tal como llegan atenuados."""
    if perfil.bajo < 0:
        return perfil.bajo * ganancia, perfil.alto * ganancia
    return perfil.bajo, perfil.alto * ganancia


def umbral(perfil: Perfil, ganancia: float = GANANCIA) -> float:
    bajo, alto = niveles_recibidos(perfil, ganancia)
    return (bajo + alto) / 2


def nivel_nominal(bit: int, perfil: Perfil) -> float:
    return perfil.alto if bit else perfil.bajo


def muestrear(valor: float, perfil: Perfil, ganancia: float = GANANCIA) -> int:
    """Lo que lee el receptor: 1 si la señal está por encima del umbral."""
    return 1 if valor > umbral(perfil, ganancia) else 0


def ruido_sigma(snr_db: float | None) -> float:
    """Desviación del ruido ilustrativo según la S/N del canal (acotada para que se vea)."""
    if snr_db is None:
        return 0.05
    return min(max(0.5 * GANANCIA * 10 ** (-snr_db / 20), 0.03), 0.3)


# ruido ilustrativo con el medio de simulación: (desviación base, cuánto crece en la ráfaga)
FACTOR_ZONA = 2.6
SIGMA_BLANCO = {"bajo": 0.07, "medio": 0.11, "alto": 0.16}
SIGMA_QUIETO = 0.03
FACTOR_ZONA_IMPULSO = 11.0


def ruido_de_columna(tipo: str, nivel: str) -> tuple[float, float]:
    """El blanco ensucia toda la traza; el impulso la deja quieta salvo en la ráfaga."""
    if nivel == "sin ruido":
        return SIGMA_QUIETO, 1.0
    if tipo == "blanco":
        return SIGMA_BLANCO[nivel], FACTOR_ZONA
    return SIGMA_QUIETO, FACTOR_ZONA_IMPULSO


def _suave(x: float) -> float:
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


def senal_recibida(bits_rec: list[int], perfil: Perfil, *, sigma: float,
                   zona: tuple[int, int] | None = None, semilla: int = 0,
                   muestras_por_bit: int = MUESTRAS_POR_BIT,
                   factor_zona: float = FACTOR_ZONA) -> list[float]:
    """Muestras de la señal que llega a B (len = bits * muestras_por_bit).

    Sigue el nivel de cada bit recibido (con una rampa corta en cada flanco) más ruido.
    Alrededor del centro de cada bit el ruido se limita para no cruzar el umbral, así
    muestrear al centro devuelve exactamente ``bits_rec``. Dentro de ``zona`` (ráfaga) el
    ruido es mucho mayor. La semilla fija hace que el dibujo sea repetible.
    """
    rng = random.Random(semilla)
    bajo, alto = niveles_recibidos(perfil)
    um = (bajo + alto) / 2
    niveles = [alto if b else bajo for b in bits_rec]
    margen = (alto - bajo) / 2
    tope = TOPE_RUIDO * perfil.mitad
    muestras: list[float] = []
    for b, nivel in enumerate(niveles):
        previo = niveles[b - 1] if b else nivel
        en_zona = zona is not None and zona[0] <= b <= zona[1]
        s = sigma * (factor_zona if en_zona else 1.0) * perfil.mitad
        for k in range(muestras_por_bit):
            f = k / muestras_por_bit                      # 0..1 dentro del bit
            base = previo + (nivel - previo) * _suave(f / 0.12)
            ruido = rng.gauss(0.0, s)
            # alrededor del centro: ruido acotado a 0.85 del margen; hacia los bordes se libera
            d = abs(f - 0.5)
            lim = 0.85 * margen + (tope - 0.85 * margen) * _suave((d - 0.12) / 0.2)
            ruido = max(-lim, min(lim, ruido))
            v = base + ruido
            if k == muestras_por_bit // 2:                # muestra de decisión
                lado = 1 if bits_rec[b] else -1
                v = max(v, um + 0.05 * margen) if lado > 0 else min(v, um - 0.05 * margen)
            muestras.append(v)
    return muestras


def indice_centro(bit: int, muestras_por_bit: int = MUESTRAS_POR_BIT) -> int:
    return bit * muestras_por_bit + muestras_por_bit // 2


def leer_bits(muestras: list[float], perfil: Perfil, n_bits: int,
              muestras_por_bit: int = MUESTRAS_POR_BIT) -> list[int]:
    return [muestrear(muestras[indice_centro(b, muestras_por_bit)], perfil)
            for b in range(n_bits)]


# --- tiempo

def escala_tiempo(total_s: float) -> tuple[float, str]:
    """(factor, unidad) para mostrar tiempos del orden de ``total_s``."""
    if total_s >= 1:
        return 1.0, "s"
    if total_s >= 1e-3:
        return 1e3, "ms"
    if total_s >= 1e-6:
        return 1e6, "µs"
    return 1e9, "ns"


def etiquetas_eje(total_s: float, n_marcas: int) -> tuple[list[str], str]:
    """Textos de las marcas 0..n del eje de tiempo y su unidad."""
    factor, unidad = escala_tiempo(total_s)
    paso = total_s / n_marcas * factor
    return [f"{k * paso:.4g}" for k in range(n_marcas + 1)], unidad


def ventana_bits(primer_byte: int, n_bytes: int) -> tuple[int, int]:
    """Primer byte de la ventana de 2 bytes (16 bits), ajustado para que quepa."""
    return max(0, min(primer_byte, n_bytes - 2))


def duracion_bit_s(velocidad_bps: float) -> float:
    return 1.0 / velocidad_bps


def x_de_bit(t_bits: float, x0: float = 120.0, ancho_bit: float = 61.0) -> float:
    return x0 + ancho_bit * t_bits


def y_de_nivel(valor: float, perfil: Perfil, cy: float, amplitud: float = 24.0) -> float:
    """Coordenada y de un nivel físico (arriba = más alto), centrado en ``cy``."""
    return cy - (valor - perfil.medio) / perfil.mitad * amplitud

