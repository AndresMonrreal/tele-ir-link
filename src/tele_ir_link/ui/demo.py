"""Datos de maqueta. Se reemplazan por los del repo cuando existan."""

from __future__ import annotations

from typing import TYPE_CHECKING

from tele_ir_link.canal import ConfigRuido

if TYPE_CHECKING:
    from tele_ir_link.ui.escena import EscenaTrama
    from tele_ir_link.ui.parametros import Parametros

MENSAJE_DEMO = ("Hola desde el simulador de enlace de datos de TELE U2, "
                "este es un mensaje de prueba final.")

# TODO: reemplazar por los de tele_ir_link.main cuando feat/arq llegue a main.
# Mismos nombres y valores que NIVELES_RUIDO de feat/arq (no se importa nada de esa rama).
NIVELES_RUIDO: dict[str, ConfigRuido] = {
    "sin ruido": ConfigRuido(),
    "bajo": ConfigRuido(prob_bit=0.0005),
    "medio": ConfigRuido(prob_bit=0.001, prob_rafaga=0.05),
    "alto": ConfigRuido(prob_bit=0.002, prob_rafaga=0.10, prob_perdida=0.05),
}
RUIDO_DEFECTO = "medio"

# TODO: reemplazar por arq.MODOS / NOMBRES_ARQ cuando feat/arq llegue a main.
NOMBRES_ARQ: dict[str, str] = {
    "pare_espera": "Pare y espere",
    "retroceda_n": "Retroceda N",
    "rechazo_selectivo": "Rechazo selectivo",
}
ARQ_DEFECTO = "retroceda_n"

NOMBRES_DETECCION: dict[str, str] = {
    "ninguno": "Ninguna", "vrc": "VRC", "lrc": "LRC", "checksum": "Checksum", "crc": "CRC-16",
}
DETECCION_DEFECTO = "crc"
VENTANA_DEFECTO = 4
FRAGMENTO_DEFECTO = 12


# --- escena de la pestaña "Señal y errores" (maqueta)
# TODO: la trama real (enviada y recibida) vendrá del ARQ cuando llegue a main.
EVENTO_DEMO = (7, 20)
SEQ_DEMO = 3
ERROR_DEMO = {4: 0x1E, 5: 0xF0}  # XOR sobre los datos[4] y datos[5]


def fragmento_de(mensaje: bytes, fragmento: int, indice: int) -> bytes:
    return mensaje[indice * fragmento:(indice + 1) * fragmento]


def escena_demo(p: "Parametros", seq: int = SEQ_DEMO) -> "EscenaTrama":
    """Trama ``seq`` del mensaje con el error de la maqueta, armada con tramas.py."""
    from tele_ir_link.canal import MEDIOS
    from tele_ir_link.tramas import TAM_ENCABEZADO, TipoTrama, armar_trama
    from tele_ir_link.ui.escena import EscenaTrama

    datos = fragmento_de(p.mensaje.encode("utf-8"), p.fragmento, seq)
    enviada = armar_trama(seq, TipoTrama.DATOS, datos, p.deteccion)
    recibida = bytearray(enviada)
    n = len(datos)
    for i, mascara in ERROR_DEMO.items():
        j = i if n >= 6 else i - (6 - n)   # con fragmentos cortos, los últimos dos bytes
        if 0 <= j < n:
            recibida[TAM_ENCABEZADO + j] ^= mascara
    t_salida = seq * MEDIOS[p.medio].tiempo_transmision_s(len(enviada))
    return EscenaTrama(seq, p.deteccion, enviada, bytes(recibida), p.medio, t_salida)
