"""Lógica de la columna de parámetros, sin Tkinter para poder probarla.

Todo el cálculo sale de canal.py y tramas.py; aquí solo se conecta y se da formato.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from tele_ir_link.canal import MEDIOS, ConfigRuido, Medio, Sentido
from tele_ir_link.tramas import TAM_ENCABEZADO, METODOS

NOMBRES_SENTIDO = {
    Sentido.SIMPLEX: "Simplex",
    Sentido.SEMIDUPLEX: "Semidúplex",
    Sentido.DUPLEX: "Dúplex",
}
PASOS_SLIDER = 1000
_SUPERINDICE = str.maketrans("-0123456789", "⁻⁰¹²³⁴⁵⁶⁷⁸⁹")


@dataclass
class Parametros:
    medio: str
    distancia_m: float
    sentido: Sentido
    ruido: str
    config_ruido: ConfigRuido
    deteccion: str
    arq: str
    ventana: int
    fragmento: int
    mensaje: str


@dataclass(frozen=True)
class Calculado:
    snr_db: float
    perdida_db: float
    ber: float
    propagacion_s: float
    transmision_s: float
    a: float  # propagación / transmisión


def tamano_trama(fragmento: int, deteccion: str) -> int:
    """Bytes de una trama de datos: 7E, SEQ, TIPO, LEN, datos y CHECK."""
    return TAM_ENCABEZADO + fragmento + METODOS[deteccion].tamano


def numero_tramas(n_bytes: int, fragmento: int) -> int:
    return math.ceil(n_bytes / fragmento) if fragmento > 0 else 0


def calcular_canal(medio: Medio, distancia_m: float, n_bytes_trama: int) -> Calculado:
    propagacion = medio.retardo_propagacion_s(distancia_m)
    transmision = medio.tiempo_transmision_s(n_bytes_trama)
    return Calculado(
        snr_db=medio.snr_db(distancia_m),
        perdida_db=medio.perdida_db(distancia_m),
        ber=medio.prob_error_bit(distancia_m),
        propagacion_s=propagacion,
        transmision_s=transmision,
        a=propagacion / transmision if transmision else 0.0,
    )


def claves_medios() -> list[str]:
    return list(MEDIOS)


# --- deslizador de distancia (escala logarítmica alrededor de la distancia típica)

def limites_distancia(medio: Medio) -> tuple[float, float]:
    tipica = medio.distancia_tipica_m
    return max(tipica / 100, 0.01), tipica * 10


def distancia_desde_slider(posicion: float, medio: Medio) -> float:
    lo, hi = limites_distancia(medio)
    return lo * (hi / lo) ** (posicion / PASOS_SLIDER)


def slider_desde_distancia(distancia_m: float, medio: Medio) -> float:
    lo, hi = limites_distancia(medio)
    d = min(max(distancia_m, lo), hi)
    return PASOS_SLIDER * math.log(d / lo) / math.log(hi / lo)


# --- formato

def _cifras(valor: float, dec: int = 3) -> str:
    texto = f"{valor:.{dec}g}"
    return texto


def formato_distancia(m: float) -> str:
    if m >= 1000:
        return f"{_cifras(m / 1000)} km"
    if m >= 1:
        return f"{_cifras(m)} m"
    return f"{_cifras(m * 100)} cm"


def formato_tiempo(s: float) -> str:
    if s >= 1:
        return f"{s:.2f} s"
    if s >= 1e-3:
        return f"{s * 1e3:.2f} ms"
    if s >= 1e-7:
        return f"{s * 1e6:.2f} µs"
    return f"{s * 1e9:.2f} ns"


def formato_db(db: float) -> str:
    return f"{db:.1f} dB"


def formato_ber(p: float) -> str:
    if p <= 0:
        return "0"
    if p >= 0.1:
        return f"{p:.2f}"
    mantisa, exponente = f"{p:.1e}".split("e")
    return f"{mantisa} × 10{str(int(exponente)).translate(_SUPERINDICE)}"
