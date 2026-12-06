"""Lógica de la columna de parámetros, sin Tkinter para poder probarla.

Todo el cálculo sale de canal.py y tramas.py; aquí solo se conecta y se da formato.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from tele_ir_link.canal import ConfigRuido, Medio, Sentido
from tele_ir_link.tramas import METODOS, TipoTrama, armar_trama

NOMBRES_ARQ: dict[str, str] = {
    "pare_espera": "Pare y espere",
    "retroceda_n": "Retroceda N",
    "rechazo_selectivo": "Rechazo selectivo",
}


def nombre_arq(arq: str, ventana: int) -> str:
    """El ARQ con su ventana donde importa: "Retroceda N (N = 4)". Con N = 2 recuerda el
    retroceda dos de clase. En el combobox de la columna va el nombre sin ventana."""
    if arq != "retroceda_n":
        return NOMBRES_ARQ[arq]
    extra = ": el retroceda dos de clase" if ventana == 2 else ""
    return f"{NOMBRES_ARQ[arq]} (N = {ventana}{extra})"


NOMBRES_DETECCION: dict[str, str] = {
    "ninguno": "Ninguna", "vrc": "VRC", "lrc": "LRC", "crc": "CRC-16",
    "hamming": "Hamming",
}

MEDIO_SIMULACION = "enlace"   # canal.MEDIOS: sin ruido propio; la distancia solo da retardo
SENTIDO = Sentido.DUPLEX      # la interfaz trabaja siempre en dúplex

TIPOS_RUIDO: dict[str, str] = {"blanco": "Blanco", "impulso": "Impulso"}
NIVELES: tuple[str, ...] = ("sin ruido", "bajo", "medio", "alto")
# blanco: probabilidad de voltear cada bit; impulso: probabilidad de ráfaga por transmisión
PROB_BIT_BLANCO: dict[str, float] = {"bajo": 0.0005, "medio": 0.001, "alto": 0.004}
PROB_RAFAGA_IMPULSO: dict[str, float] = {"bajo": 0.15, "medio": 0.25, "alto": 0.45}
LARGO_RAFAGA = 8

DISTANCIA_RETARDO: dict[str, float] = {"corto": 100.0, "largo": 2000.0}   # metros
NOMBRES_RETARDO: dict[str, str] = {"corto": "Corto (100 m)", "largo": "Largo (2 km)"}

TIPO_RUIDO_DEFECTO = "blanco"
RUIDO_DEFECTO = "medio"
RETARDO_DEFECTO = "corto"
ARQ_DEFECTO = "retroceda_n"
DETECCION_DEFECTO = "crc"
VENTANA_DEFECTO = 4
FRAGMENTO_DEFECTO = 12
MAX_MENSAJE_BYTES = 2048      # tope del mensaje (2 KB): la simulación y los diagramas siguen ágiles
MENSAJE_DEFECTO = ("Hola desde el simulador de enlace de datos de TELE U2, "
                   "este es un mensaje de prueba final.")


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
    mensaje_recortado: bool = False     # el texto escrito pasaba de MAX_MENSAJE_BYTES
    tipo_ruido: str = TIPO_RUIDO_DEFECTO
    retardo: str = RETARDO_DEFECTO
    caso: str = "aleatorio"             # clave de casos.NOMBRES_CASO


def config_de_ruido(tipo: str, nivel: str) -> ConfigRuido:
    """El ``canal.ConfigRuido`` de la columna: solo bits sueltos o solo ráfagas, nunca ambos."""
    if tipo not in TIPOS_RUIDO or nivel not in NIVELES:
        raise ValueError(f"Ruido desconocido: {tipo!r}, {nivel!r}")
    if nivel == "sin ruido":
        return ConfigRuido()
    if tipo == "blanco":
        return ConfigRuido(prob_bit=PROB_BIT_BLANCO[nivel])
    return ConfigRuido(prob_rafaga=PROB_RAFAGA_IMPULSO[nivel], largo_rafaga=LARGO_RAFAGA)


@dataclass(frozen=True)
class Calculado:
    propagacion_s: float
    transmision_s: float
    a: float  # propagación / transmisión


def limitar_mensaje(texto: str) -> tuple[str, bool]:
    """Recorta ``texto`` a ``MAX_MENSAJE_BYTES`` bytes de UTF-8 (sin partir un carácter).

    Devuelve (texto, True si hubo que recortar).
    """
    crudo = texto.encode("utf-8")
    if len(crudo) <= MAX_MENSAJE_BYTES:
        return texto, False
    return crudo[:MAX_MENSAJE_BYTES].decode("utf-8", errors="ignore"), True


def tamano_trama(fragmento: int, deteccion: str) -> int:
    """Bytes de una trama de datos: 7E, SEQ, TIPO, LEN, datos y CHECK (medida con armar_trama)."""
    return len(armar_trama(0, TipoTrama.DATOS, bytes(fragmento), deteccion))


def numero_tramas(n_bytes: int, fragmento: int) -> int:
    return math.ceil(n_bytes / fragmento) if fragmento > 0 else 0


def calcular_canal(medio: Medio, distancia_m: float, n_bytes_trama: int) -> Calculado:
    propagacion = medio.retardo_propagacion_s(distancia_m)
    transmision = medio.tiempo_transmision_s(n_bytes_trama)
    return Calculado(
        propagacion_s=propagacion,
        transmision_s=transmision,
        a=propagacion / transmision if transmision else 0.0,
    )


# --- formato

def formato_tiempo(s: float) -> str:
    if s >= 1:
        return f"{s:.2f} s"
    if s >= 1e-3:
        return f"{s * 1e3:.2f} ms"
    if s >= 1e-7:
        return f"{s * 1e6:.2f} µs"
    return f"{s * 1e9:.2f} ns"
