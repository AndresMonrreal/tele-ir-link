"""Experimentos de los temas 5 y 6: atenuación y ruido (blanco e impulsivo) contra el ARQ.

Todas las funciones devuelven datos (dataclasses con listas), no gráficas: la interfaz las
dibuja. Nada de aquí importa ui/.

- Atenuación: pérdida, S/N y BER contra la distancia, para cada medio (sale de ``Medio``).
- Ruido blanco: eficiencia y retransmisiones contra ``prob_bit``, para cada modo de ARQ.
- Ruido de impulso: lo mismo contra ``prob_rafaga``.

Los barridos de ruido usan ``arq.simular`` (tiempo virtual), con semilla fija y varias
corridas promediadas, así que dan siempre el mismo resultado. Las mismas semillas se usan
en los tres modos de ARQ para que la comparación sea pareada.
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Callable
from dataclasses import dataclass, field

from tele_ir_link.arq import MODOS, VENTANA, simular
from tele_ir_link.canal import MEDIOS, ConfigRuido, Medio, Sentido
from tele_ir_link.tramas import METODOS

# ------------------------------------------------------------------ atenuación

PUNTOS_DEFECTO = 60


@dataclass(frozen=True)
class CurvaAtenuacion:
    """Pérdida, S/N y BER de un medio en una lista de distancias."""

    medio: str                  # clave de canal.MEDIOS
    guiado: bool
    distancias_m: list[float]
    perdida_db: list[float]
    snr_db: list[float]
    ber: list[float]            # probabilidad de error por bit (0.0 si es despreciable)
    distancia_tipica_m: float


def _validar_medio(medio: str) -> Medio:
    """Devuelve el ``Medio`` o lanza ValueError (no KeyError) si la clave no existe."""
    if medio not in MEDIOS:
        raise ValueError(f"Medio desconocido: {medio!r}. Opciones: {list(MEDIOS)}")
    return MEDIOS[medio]


def rango_distancias(medio: str, puntos: int = PUNTOS_DEFECTO) -> list[float]:
    """Distancias a graficar para un medio.

    Guiados: de 0 al doble de la distancia típica (a escala lineal). No guiados: de una
    décima a diez veces la típica, en escala logarítmica (la pérdida en espacio libre
    es logarítmica).
    """
    m = _validar_medio(medio)
    if puntos < 2:
        raise ValueError("puntos debe ser al menos 2")
    if m.guiado:
        tope = 2 * m.distancia_tipica_m
        return [tope * i / (puntos - 1) for i in range(puntos)]
    ini, fin = m.distancia_tipica_m / 10, m.distancia_tipica_m * 10
    razon = (fin / ini) ** (1 / (puntos - 1))
    return [ini * razon ** i for i in range(puntos)]


def curva_atenuacion(medio: str, distancias_m: list[float] | None = None,
                     puntos: int = PUNTOS_DEFECTO) -> CurvaAtenuacion:
    """Pérdida (dB), S/N (dB) y BER contra distancia, calculados con ``Medio``."""
    m: Medio = _validar_medio(medio)
    d = list(distancias_m) if distancias_m is not None else rango_distancias(medio, puntos)
    return CurvaAtenuacion(
        medio=medio, guiado=m.guiado, distancias_m=d,
        perdida_db=[m.perdida_db(x) for x in d],
        snr_db=[m.snr_db(x) for x in d],
        ber=[m.prob_error_bit(x) for x in d],
        distancia_tipica_m=m.distancia_tipica_m)


def atenuacion_todos_los_medios(puntos: int = PUNTOS_DEFECTO) -> dict[str, CurvaAtenuacion]:
    return {clave: curva_atenuacion(clave, puntos=puntos) for clave in MEDIOS}


# ------------------------------------------------------------------- ruido y ARQ

MENSAJE_EXPERIMENTO = bytes((7 * i + 3) % 256 for i in range(640))   # 20 tramas de 32 bytes
SEMILLA_DEFECTO = 2024
CORRIDAS_DEFECTO = 10
PROB_BIT_DEFECTO = (0.0, 0.0001, 0.00025, 0.0005, 0.001, 0.002, 0.003, 0.005)
PROB_RAFAGA_DEFECTO = (0.0, 0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6)


@dataclass(frozen=True)
class SerieARQ:
    """Resultados de un modo de ARQ al variar un parámetro de ruido.

    Cada lista tiene un elemento por valor de ``valores`` (promedio de las corridas).
    Una corrida cuyo enlace se cae (se agotan los reintentos) cuenta con eficiencia 0,
    entrega 0 y throughput 0, y se anota en ``fallos``; sus retransmisiones y su tiempo
    (hasta que se cayó) sí se promedian.

    ``eficiencia`` solo cuenta tramas, así que no ve el tiempo: pare y espera puede salir
    con la misma eficiencia que otro modo y ser mucho más lento. Para comparar velocidad
    están ``tiempo_total_s`` y ``throughput_Bps``; para saber si el mensaje llegó bien,
    ``entrega`` (en simplex la eficiencia es 1.0 aunque llegue corrupto o incompleto).
    """

    modo: str
    parametro: str              # "prob_bit" | "prob_rafaga"
    valores: list[float]
    eficiencia: list[float]            # tramas útiles / tramas enviadas
    desviacion_eficiencia: list[float]
    retransmisiones: list[float]       # por mensaje
    timeouts: list[float]              # por mensaje
    tramas_enviadas: list[float]       # por mensaje
    fallos: list[int]                  # corridas con enlace caído
    corridas: int = 0
    tiempo_total_s: list[float] = field(default_factory=list)   # s virtuales por mensaje
    throughput_Bps: list[float] = field(default_factory=list)   # bytes del mensaje por s
    entrega: list[float] = field(default_factory=list)          # fracción de corridas con el
    #                                       mensaje completo y correcto (0.0 a 1.0)


@dataclass(frozen=True)
class BarridoRuido:
    parametro: str
    series: dict[str, SerieARQ] = field(default_factory=dict)   # por modo de ARQ


def _semilla(base: int, i_valor: int, i_corrida: int) -> int:
    return base * 1_000_003 + i_valor * 1009 + i_corrida


def barrido_ruido(parametro: str, valores: tuple[float, ...] | list[float], *,
                  modos: tuple[str, ...] = MODOS, metodo: str = "crc",
                  corridas: int = CORRIDAS_DEFECTO, semilla: int = SEMILLA_DEFECTO,
                  mensaje: bytes = MENSAJE_EXPERIMENTO, medio: str = "par_trenzado_utp",
                  distancia_m: float | None = None, sentido: Sentido = Sentido.DUPLEX,
                  ventana: int = VENTANA, tam_fragmento: int = 32,
                  largo_rafaga: int = 8, max_reintentos: int = 30) -> BarridoRuido:
    """Eficiencia y retransmisiones de cada modo de ARQ al variar ``parametro``.

    ``parametro`` es "prob_bit" (ruido blanco) o "prob_rafaga" (ruido de impulso). Para cada
    valor se corren ``corridas`` simulaciones con semillas fijas derivadas de ``semilla``.
    El ruido del medio (BER y ráfagas propios) se suma, como en ``canal.py``.

    Lanza ``ValueError`` si ``valores`` o ``modos`` están vacíos, si un valor no es una
    probabilidad (fuera de 0 a 1), o si el modo, el método o el medio no existen.
    """
    if parametro not in ("prob_bit", "prob_rafaga"):
        raise ValueError("parametro debe ser 'prob_bit' o 'prob_rafaga'")
    if corridas < 1:
        raise ValueError("corridas debe ser al menos 1")
    valores = list(valores)
    if not valores:
        raise ValueError("valores no puede estar vacío")
    for v in valores:
        if not 0.0 <= v <= 1.0:          # también rechaza NaN
            raise ValueError(f"{parametro} es una probabilidad: {v!r} no está entre 0 y 1")
    modos = tuple(modos)
    if not modos:
        raise ValueError("modos no puede estar vacío")
    for modo in modos:
        if modo not in MODOS:
            raise ValueError(f"Modo ARQ desconocido: {modo!r}. Opciones: {list(MODOS)}")
    if metodo not in METODOS:
        raise ValueError(f"Método desconocido: {metodo!r}. Opciones: {list(METODOS)}")
    _validar_medio(medio)
    if distancia_m is not None and distancia_m < 0:
        raise ValueError("distancia_m no puede ser negativa")
    series: dict[str, SerieARQ] = {}
    for modo in modos:
        efi, desv, ret, tmo, env, fal = [], [], [], [], [], []
        tie, thr, ent = [], [], []
        for j, valor in enumerate(valores):
            config = ConfigRuido(largo_rafaga=largo_rafaga, **{parametro: valor})
            e_run, r_run, t_run, n_run, caidas = [], [], [], [], 0
            s_run, g_run, d_run = [], [], []            # tiempo, throughput y entrega
            for i in range(corridas):
                try:
                    recibido, stats, _ = simular(
                        mensaje, modo, metodo, config, _semilla(semilla, j, i), medio=medio,
                        distancia_m=distancia_m, sentido=sentido, ventana=ventana,
                        tam_fragmento=tam_fragmento, max_reintentos=max_reintentos)
                    e_run.append(stats.eficiencia)
                    # llegó completo y correcto (en simplex puede no ser así)
                    bien = recibido == mensaje
                except ConnectionError as caido:
                    stats = caido.stats                      # EnlaceCaido
                    caidas += 1
                    e_run.append(0.0)
                    bien = False
                s_run.append(stats.tiempo_total_s)
                d_run.append(1.0 if bien else 0.0)
                g_run.append(len(mensaje) / stats.tiempo_total_s
                             if bien and stats.tiempo_total_s > 0 else 0.0)
                r_run.append(stats.retransmisiones)
                t_run.append(stats.timeouts)
                n_run.append(stats.tramas_enviadas)
            efi.append(statistics.fmean(e_run))
            desv.append(statistics.pstdev(e_run))
            ret.append(statistics.fmean(r_run))
            tmo.append(statistics.fmean(t_run))
            env.append(statistics.fmean(n_run))
            fal.append(caidas)
            tie.append(statistics.fmean(s_run))
            thr.append(statistics.fmean(g_run))
            ent.append(statistics.fmean(d_run))
        series[modo] = SerieARQ(modo, parametro, valores, efi, desv, ret, tmo, env, fal, corridas,
                                tie, thr, ent)
    return BarridoRuido(parametro, series)


def ruido_blanco(valores: tuple[float, ...] | list[float] = PROB_BIT_DEFECTO,
                 **opciones) -> BarridoRuido:
    """Eficiencia y retransmisiones contra ``prob_bit`` (ruido blanco), por modo de ARQ."""
    return barrido_ruido("prob_bit", valores, **opciones)


def ruido_impulso(valores: tuple[float, ...] | list[float] = PROB_RAFAGA_DEFECTO,
                  **opciones) -> BarridoRuido:
    """Eficiencia y retransmisiones contra ``prob_rafaga`` (ruido de impulso), por modo."""
    return barrido_ruido("prob_rafaga", valores, **opciones)


# ------------------------------------------------------------ los tres modos, mismo enlace

@dataclass(frozen=True)
class ResumenModo:
    """Promedio de varias corridas de un modo de ARQ con los mismos parámetros de enlace.

    ``tiempo_total_s`` es lo que tarda en entregar y confirmar todo el mensaje (tiempo
    virtual, ``Estadisticas.tiempo_total_s``): lo que hace justa la comparación, porque la
    eficiencia solo cuenta tramas. Mismo criterio que ``SerieARQ``: una corrida con el enlace
    caído cuenta con el tiempo que pasó hasta caerse, eficiencia 0 y entrega 0, y se anota en
    ``fallos``. Por eso un tiempo bajo con ``entrega`` baja no es "más rápido": es un modo que
    se rindió antes. ``entrega`` es la fracción de corridas con el mensaje completo y correcto.
    """

    modo: str
    corridas: int
    eficiencia: float
    desviacion_eficiencia: float
    retransmisiones: float
    timeouts: float
    tramas_enviadas: float
    tiempo_total_s: float
    desviacion_tiempo_s: float
    fallos: int
    entrega: float = 1.0


def comparar_modos(mensaje: bytes, config: ConfigRuido, *, modos: tuple[str, ...] = MODOS,
                   metodo: str = "crc", corridas: int = CORRIDAS_DEFECTO,
                   semilla: int = SEMILLA_DEFECTO, medio: str = "par_trenzado_utp",
                   distancia_m: float | None = None, sentido: Sentido = Sentido.DUPLEX,
                   ventana: int = VENTANA, tam_fragmento: int = 32,
                   max_reintentos: int = 30,
                   cancelado: Callable[[], bool] | None = None) -> dict[str, ResumenModo]:
    """Corre cada modo ``corridas`` veces con ``config`` y devuelve el promedio por modo.

    Las semillas son las mismas en los tres modos (comparación pareada) y fijas, así que el
    resultado es siempre el mismo. A diferencia de ``barrido_ruido``, aquí se da un
    ``ConfigRuido`` completo en vez de variar un solo parámetro.

    ``cancelado`` se consulta antes de cada corrida; si devuelve True se lanza
    ``InterruptedError`` (para dejar de calcular lo que ya nadie va a ver).
    """
    if corridas < 1:
        raise ValueError("corridas debe ser al menos 1")
    resumen: dict[str, ResumenModo] = {}
    for modo in modos:
        efi, ret, tmo, env, tiempos, entregas, caidas = [], [], [], [], [], [], 0
        for i in range(corridas):
            if cancelado is not None and cancelado():
                raise InterruptedError("comparación cancelada")
            try:
                recibido, stats, _ = simular(
                    mensaje, modo, metodo, config, _semilla(semilla, 0, i), medio=medio,
                    distancia_m=distancia_m, sentido=sentido, ventana=ventana,
                    tam_fragmento=tam_fragmento, max_reintentos=max_reintentos)
                efi.append(stats.eficiencia)
                bien = recibido == mensaje      # en simplex puede llegar incompleto o corrupto
            except ConnectionError as caido:             # EnlaceCaido
                stats = caido.stats
                caidas += 1
                efi.append(0.0)
                bien = False
            tiempos.append(stats.tiempo_total_s)         # si cayó: hasta la caída, como el barrido
            entregas.append(1.0 if bien else 0.0)
            ret.append(stats.retransmisiones)
            tmo.append(stats.timeouts)
            env.append(stats.tramas_enviadas)
        resumen[modo] = ResumenModo(
            modo, corridas, statistics.fmean(efi), statistics.pstdev(efi),
            statistics.fmean(ret), statistics.fmean(tmo), statistics.fmean(env),
            statistics.fmean(tiempos), statistics.pstdev(tiempos), caidas,
            statistics.fmean(entregas))
    return resumen
