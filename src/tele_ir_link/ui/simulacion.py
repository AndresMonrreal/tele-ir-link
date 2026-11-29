"""Corre el ARQ con los parámetros de la columna y entrega lo que la pestaña Enlace dibuja.

Sin Tkinter: la pestaña lo llama en un hilo para no congelar la ventana. Si el enlace cae
(``arq.EnlaceCaido``) no es un error de la interfaz: se conserva el escenario parcial y el
motivo, y la pestaña avisa "Enlace caído".
"""

from __future__ import annotations

from dataclasses import dataclass, field

from tele_ir_link.arq import (MAX_REINTENTOS, RECHAZO_SELECTIVO, EnlaceCaido, Estadisticas,
                              simular)
from tele_ir_link.canal import Sentido
from tele_ir_link.eventos import Escenario
from tele_ir_link.ui.parametros import MAX_MENSAJE_BYTES, Parametros

SEMILLA = 2024               # misma semilla: los mismos parámetros dan siempre el mismo enlace
VENTANA_MAX_SELECTIVO = 128  # arq._validar: el SEQ de 8 bits solo deja 128 en rechazo selectivo


@dataclass(frozen=True)
class Resultado:
    escenario: Escenario
    stats: Estadisticas
    recibido: bytes
    sentido: Sentido
    caido: str | None = None                  # motivo si el enlace cayó (escenario parcial)
    notas: list[str] = field(default_factory=list)

    @property
    def simplex(self) -> bool:
        return self.sentido is Sentido.SIMPLEX


def simular_parametros(p: Parametros, semilla: int = SEMILLA,
                       max_reintentos: int = MAX_REINTENTOS) -> Resultado:
    """``arq.simular`` con medio, distancia, sentido, ruido, detección, ARQ, ventana, fragmento
    y mensaje de la columna."""
    notas: list[str] = []
    ventana = p.ventana
    if p.arq == RECHAZO_SELECTIVO and ventana > VENTANA_MAX_SELECTIVO:
        ventana = VENTANA_MAX_SELECTIVO
        notas.append(f"Ventana limitada a {VENTANA_MAX_SELECTIVO} en rechazo selectivo")
    if p.mensaje_recortado:
        notas.append(f"Mensaje recortado a {MAX_MENSAJE_BYTES} bytes")
    mensaje = p.mensaje.encode("utf-8")
    try:
        recibido, stats, esc = simular(
            mensaje, p.arq, p.deteccion, p.config_ruido, semilla, medio=p.medio,
            distancia_m=p.distancia_m, sentido=p.sentido, ventana=ventana,
            tam_fragmento=p.fragmento, max_reintentos=max_reintentos)
    except EnlaceCaido as caido:
        return Resultado(caido.escenario, caido.stats, b"", p.sentido, caido=str(caido),
                         notas=notas)
    return Resultado(esc, stats, recibido, p.sentido, notas=notas)
