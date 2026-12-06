"""Lógica de la pestaña "Comparar ARQ", sin Tkinter.

Los tres modos corren sobre el mismo enlace (mismos parámetros de la columna; solo cambia el
ARQ). Hay dos cálculos distintos y la pestaña los rotula así:

- La animación usa **una sola corrida** por modo, con la semilla de la transmisión; la del
  modo de la columna es la misma que muestra el Enlace.
- Las tarjetas y la conclusión usan el **promedio de varias corridas** con distintas semillas
  (``experimentos.comparar_modos``), para que una racha de suerte de una corrida no engañe.

El tiempo total (lo que tarda en confirmarse todo el mensaje) es lo que hace justa la
comparación: la eficiencia solo cuenta tramas, y pare y espere siempre repite menos.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace

from tele_ir_link.arq import MAX_REINTENTOS, MODOS
from tele_ir_link.canal import Sentido
from tele_ir_link.experimentos import ResumenModo, comparar_modos
from tele_ir_link.eventos import TipoEvento
from tele_ir_link.ui import enlace as E
from tele_ir_link.ui.parametros import NOMBRES_ARQ, Parametros, formato_tiempo, nombre_arq
from tele_ir_link.ui.simulacion import (SEMILLA, VENTANA_MAX_SELECTIVO, Resultado,
                                        simular_parametros)

CORRIDAS_PROMEDIO = 20
PRESUPUESTO_TRAMAS = 4000        # corridas x tramas: con mensajes largos se promedian menos
MIN_CORRIDAS = 5
UMBRAL_PARECIDO = 0.03           # menos de 3 % de diferencia en el tiempo: "casi lo mismo"


def motivo_sin_comparacion(p: Parametros) -> str | None:
    """Por qué no hay nada que comparar con estos parámetros (None si sí se puede)."""
    if p.sentido is Sentido.SIMPLEX:
        return ("Comparar ARQ necesita canal de regreso: en simplex no hay ACK ni NAK, así que "
                "los tres modos serían iguales. Elige Semidúplex o Dúplex en la columna.")
    if not p.mensaje:
        return "No hay mensaje que comparar: escribe uno en la columna."
    return None


def corridas_para(p: Parametros) -> int:
    """20 corridas, o menos si el mensaje tiene tantas tramas que tardaría demasiado."""
    tramas = max(1, -(-len(p.mensaje.encode("utf-8")) // max(p.fragmento, 1)))
    return max(MIN_CORRIDAS, min(CORRIDAS_PROMEDIO, PRESUPUESTO_TRAMAS // tramas))


def correr_modos(p: Parametros, semilla: int = SEMILLA,
                 principal: Resultado | None = None) -> dict[str, Resultado]:
    """Una corrida por modo (la que se anima), con los parámetros y la semilla de la
    transmisión. ``principal`` es la de la columna, ya calculada: se usa esa misma."""
    return {modo: principal if principal is not None and modo == p.arq
            else simular_parametros(replace(p, arq=modo), semilla) for modo in MODOS}


def promediar(p: Parametros, corridas: int | None = None,
              cancelado: Callable[[], bool] | None = None) -> dict[str, ResumenModo]:
    """Promedio de varias corridas por modo (``experimentos.comparar_modos``)."""
    ventana = min(p.ventana, VENTANA_MAX_SELECTIVO)     # el mismo límite que simulacion.py
    return comparar_modos(
        p.mensaje.encode("utf-8"), p.config_ruido, metodo=p.deteccion,
        corridas=corridas or corridas_para(p), medio=p.medio, distancia_m=p.distancia_m,
        sentido=p.sentido, ventana=ventana, tam_fragmento=p.fragmento,
        max_reintentos=MAX_REINTENTOS, cancelado=cancelado)


def tiempo_total(res: Resultado) -> float:
    return E.duracion_total(res.escenario)


@dataclass(frozen=True)
class CifrasCorrida:
    """Lo que dice la tarjeta de un modo: los números de **la corrida que se anima**."""

    modo: str
    tiempo_s: float
    eficiencia: float          # 0 si el enlace cayó, igual que en el promedio
    retransmisiones: int
    vencidos: int              # temporizadores vencidos (no son comparables entre modos)
    tramas_enviadas: int
    correcta: bool             # el mensaje llegó completo y correcto
    se_rinde: int | None       # trama en la que A se rindió (None si el enlace no cayó)


def cifras_corrida(res: Resultado, mensaje: bytes) -> CifrasCorrida:
    """Las cifras de una corrida. Los temporizadores se cuentan en la lista de eventos: en
    Rechazo selectivo hay uno por trama, así que no miden lo mismo que en los otros modos."""
    esc = res.escenario
    vencidos = sum(1 for e in esc.eventos if e.tipo is TipoEvento.TEMPORIZADOR)
    return CifrasCorrida(
        esc.modo, tiempo_total(res), 0.0 if res.caido else res.stats.eficiencia,
        res.stats.retransmisiones, vencidos, res.stats.tramas_enviadas,
        not res.caido and res.recibido == mensaje,
        E.trama_abandonada(esc) if res.caido else None)


def mas_rapido_corrida(cifras: dict[str, CifrasCorrida]) -> str | None:
    """El modo que termina antes en la corrida animada, entre los que entregan el mensaje
    correcto (uno que se rinde antes no es "más rápido")."""
    buenas = {m: c.tiempo_s for m, c in cifras.items() if c.correcta}
    return min(buenas, key=buenas.get) if buenas else None


def _comparables(resumen: dict[str, ResumenModo]) -> dict[str, float]:
    """Tiempo promedio de los modos con la mejor entrega (y que entregaron algo).

    El tiempo de una corrida caída cuenta hasta la caída, así que un modo que se rinde antes
    parecería más rápido; solo se compara el tiempo entre modos que entregan igual de bien.
    """
    mejor = max(r.entrega for r in resumen.values())
    if mejor <= 0:
        return {}
    return {m: r.tiempo_total_s for m, r in resumen.items() if r.entrega >= mejor - 1e-9}


def mas_rapido(resumen: dict[str, ResumenModo]) -> str | None:
    """Modo con menor tiempo total promedio entre los que mejor entregan el mensaje."""
    con_tiempo = _comparables(resumen)
    return min(con_tiempo, key=con_tiempo.get) if con_tiempo else None


def conclusion_corrida(cifras: dict[str, CifrasCorrida], ventana: int, semilla: int) -> str:
    """La frase de abajo, sacada de **la corrida animada** (la misma que "Más rápido" y las
    tarjetas), para que nunca se contradigan. El promedio vive aparte, en la línea al pie."""
    cierre = f"Corrida animada (semilla {semilla})."
    nombre = lambda m: nombre_arq(m, ventana)          # noqa: E731
    buenas = {m: c.tiempo_s for m, c in cifras.items() if c.correcta}
    if not buenas:
        return ("En esta corrida el mensaje no llegó completo con ningún modo: no hay tiempo "
                "que comparar. " + cierre)
    mejor = min(buenas, key=buenas.get)
    peor = max(buenas, key=buenas.get)
    partes: list[str] = []
    if len(buenas) == 1 and len(cifras) > 1:
        partes.append(f"{nombre(mejor)} es el único que entrega el mensaje en esta corrida "
                      f"({formato_tiempo(buenas[mejor])}); con los otros modos el tiempo no es "
                      "comparable.")
    elif buenas[peor] - buenas[mejor] < UMBRAL_PARECIDO * buenas[peor]:
        partes.append("Los modos tardan casi lo mismo con estos parámetros "
                      f"(la diferencia es menor a {UMBRAL_PARECIDO:.0%}).")
    else:
        menos = 1 - buenas[mejor] / buenas[peor]
        partes.append(f"{nombre(mejor)} termina primero: {formato_tiempo(buenas[mejor])}, "
                      f"{menos:.0%} menos que {nombre(peor)} ({formato_tiempo(buenas[peor])}).")
    frugal = max(cifras, key=lambda m: cifras[m].eficiencia)
    if (all(c.se_rinde is None for c in cifras.values()) and frugal != mejor
            and cifras[frugal].eficiencia > cifras[mejor].eficiencia):
        partes.append(f"{nombre(frugal)} repite menos tramas (eficiencia "
                      f"{cifras[frugal].eficiencia:.0%}) pero no es el más rápido.")
    rendidos = [f"{nombre(m)} en la trama {c.se_rinde}" for m, c in cifras.items()
                if c.se_rinde is not None]
    if rendidos:
        partes.append("A se rindió con " + ", ".join(rendidos) + ".")
    return " ".join(partes) + " " + cierre


def conclusion(resumen: dict[str, ResumenModo]) -> str:
    """La frase de abajo: quién termina primero y por cuánto. Dice que es un promedio."""
    corridas = next(iter(resumen.values())).corridas
    con_tiempo = _comparables(resumen)
    cierre = f"Promedio de {corridas} corridas con distintas semillas."
    if not con_tiempo:
        return (f"En las {corridas} corridas el mensaje no llegó completo con ningún modo: no hay "
                "tiempo que comparar. Baja el ruido o acerca los extremos.")
    mejor = min(con_tiempo, key=con_tiempo.get)
    peor = max(con_tiempo, key=con_tiempo.get)
    partes: list[str] = []
    if len(con_tiempo) == 1 and len(resumen) > 1:
        partes.append(f"{NOMBRES_ARQ[mejor]} es el que mejor entrega el mensaje "
                      f"({resumen[mejor].entrega:.0%} de las corridas, "
                      f"{formato_tiempo(con_tiempo[mejor])} en promedio); "
                      "con los otros modos el tiempo no es comparable.")
    elif (con_tiempo[peor] - con_tiempo[mejor]) < UMBRAL_PARECIDO * con_tiempo[peor]:
        partes.append("Los modos tardan casi lo mismo con estos parámetros "
                      f"(la diferencia es menor a {UMBRAL_PARECIDO:.0%}).")
    else:
        menos = 1 - con_tiempo[mejor] / con_tiempo[peor]
        partes.append(f"{NOMBRES_ARQ[mejor]} termina primero: {formato_tiempo(con_tiempo[mejor])} "
                      f"en promedio, {menos:.0%} menos que {NOMBRES_ARQ[peor]} "
                      f"({formato_tiempo(con_tiempo[peor])}).")
    frugal = max(resumen, key=lambda m: resumen[m].eficiencia)
    # con caídas la eficiencia promedia esas corridas como 0 y la comparación engaña
    if (not any(r.fallos for r in resumen.values()) and frugal != mejor
            and resumen[frugal].eficiencia > resumen[mejor].eficiencia):
        partes.append(f"{NOMBRES_ARQ[frugal]} repite menos tramas (eficiencia "
                      f"{resumen[frugal].eficiencia:.0%}) pero no es el más rápido.")
    caidos = [NOMBRES_ARQ[m] for m, r in resumen.items() if r.fallos]
    if caidos:
        total = sum(r.fallos for r in resumen.values())
        partes.append(f"El enlace cayó en {total} corridas ({', '.join(caidos)}); en el "
                      "promedio cuentan con el tiempo hasta la caída.")
    return " ".join(partes) + " " + cierre
