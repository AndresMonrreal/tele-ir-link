"""Datos de maqueta. Se reemplazan por los del repo cuando existan."""

from __future__ import annotations

from tele_ir_link.canal import ConfigRuido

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
