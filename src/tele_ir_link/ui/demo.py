"""Datos de maqueta. Se reemplazan por los del repo cuando existan."""

from __future__ import annotations

from typing import TYPE_CHECKING

from tele_ir_link.canal import ConfigRuido

if TYPE_CHECKING:
    from tele_ir_link.ui.escena import EscenaTrama
    from tele_ir_link.eventos import Escenario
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


def aplicar_error_demo(enviada: bytes) -> bytes:
    """La ráfaga de la maqueta: XOR sobre datos[4] y datos[5] (o los últimos si hay pocos)."""
    from tele_ir_link.tramas import TAM_ENCABEZADO

    recibida = bytearray(enviada)
    n = enviada[3]                                   # LEN de la trama
    for i, mascara in ERROR_DEMO.items():
        j = i if n >= 6 else i - (6 - n)
        if 0 <= j < n:
            recibida[TAM_ENCABEZADO + j] ^= mascara
    return bytes(recibida)


def escena_demo(p: "Parametros", seq: int = SEQ_DEMO) -> "EscenaTrama":
    """Trama ``seq`` del mensaje con el error de la maqueta, armada con tramas.py."""
    from tele_ir_link.canal import MEDIOS
    from tele_ir_link.tramas import TipoTrama, armar_trama
    from tele_ir_link.ui.escena import EscenaTrama

    datos = fragmento_de(p.mensaje.encode("utf-8"), p.fragmento, seq)
    enviada = armar_trama(seq, TipoTrama.DATOS, datos, p.deteccion)
    t_salida = seq * MEDIOS[p.medio].tiempo_transmision_s(len(enviada))
    return EscenaTrama(seq, p.deteccion, enviada, aplicar_error_demo(enviada), p.medio,
                       t_salida)


# --- escenario fijo de la pestaña "Enlace" (maqueta)
# TODO (fase 5): reemplazar escenario_demo() por los eventos que entregue el ARQ real; la
# pestaña solo lee un Escenario (ver eventos.py).
MEDIO_DEMO = "par_trenzado_utp"
DISTANCIA_DEMO = 100.0
ARQ_DEMO = "retroceda_n"
VENTANA_DEMO = 4
FRAGMENTO_DEMO = 12
DETECCION_DEMO = "crc"
ETIQUETA_CHECK = {"ninguno": "Sin detección", "vrc": "VRC", "lrc": "LRC",
                  "checksum": "Checksum", "crc": "CRC"}

# (seq, estado) en orden de salida, ranuras seguidas: 3 dañada, 4 perdida, 5 descartada
ENVIOS_DEMO = [(0, "ok"), (1, "ok"), (2, "ok"), (3, "danada"), (4, "perdida"),
               (5, "descartada"), (3, "ok"), (4, "ok"), (5, "ok"), (6, "ok"), (7, "ok")]


def diferencias_con_demo(p: "Parametros") -> list[str]:
    """Nombres de los parámetros de la columna que no coinciden con el escenario demo."""
    from tele_ir_link.canal import Sentido

    dif = []
    if p.medio != MEDIO_DEMO or abs(p.distancia_m - DISTANCIA_DEMO) > 1.0:
        dif.append("medio")
    if p.sentido is not Sentido.DUPLEX:
        dif.append("sentido")
    if p.arq != ARQ_DEMO:
        dif.append("ARQ")
    if p.ventana != VENTANA_DEMO:
        dif.append("ventana")
    if p.fragmento != FRAGMENTO_DEMO:
        dif.append("fragmento")
    if p.deteccion != DETECCION_DEMO:
        dif.append("detección")
    if p.mensaje != MENSAJE_DEMO:
        dif.append("mensaje")
    return dif


def escenario_demo() -> "Escenario":
    """Retroceda N, ventana 4, trama 3 dañada, 4 perdida y 5 descartada; UTP a 100 m.

    Todos los tiempos salen de canal.py (Medio) y todas las tramas de tramas.py.
    """
    from tele_ir_link.canal import MEDIOS
    from tele_ir_link.tramas import TipoTrama, armar_trama, leer_trama
    from tele_ir_link.ui import senal
    from tele_ir_link.eventos import Direccion, Escenario, Estado, Evento, TipoEvento

    medio = MEDIOS[MEDIO_DEMO]
    mensaje = MENSAJE_DEMO.encode("utf-8")
    esc = Escenario([], mensaje, FRAGMENTO_DEMO, DETECCION_DEMO, ARQ_DEMO, VENTANA_DEMO,
                    MEDIO_DEMO, DISTANCIA_DEMO, es_demo=True)
    etiqueta = ETIQUETA_CHECK[DETECCION_DEMO]
    tp = medio.retardo_propagacion_s(DISTANCIA_DEMO)
    ta = medio.tiempo_transmision_s(
        len(armar_trama(0, TipoTrama.ACK, b"", DETECCION_DEMO)))
    tf_ranura = medio.tiempo_transmision_s(
        len(armar_trama(0, TipoTrama.DATOS, esc.fragmentos[0], DETECCION_DEMO)))

    eventos: list[Evento] = []
    enviadas: set[int] = set()
    esperada = 0
    for i, (seq, estado) in enumerate(ENVIOS_DEMO):
        s = i * tf_ranura
        trama = armar_trama(seq, TipoTrama.DATOS, esc.fragmentos[seq], DETECCION_DEMO)
        llegada = s + medio.tiempo_transmision_s(len(trama)) + tp
        reenvio = seq in enviadas
        enviadas.add(seq)

        def respuesta(tipo: TipoEvento, texto: str) -> Evento:
            return Evento(llegada + ta + tp, llegada, Direccion.B_A, tipo, seq, Estado.OK,
                          texto)

        if estado == "ok":
            assert leer_trama(trama, DETECCION_DEMO) is not None
            texto = f"{'Reenvío recibido, ' if reenvio else ''}{etiqueta} correcto"
            eventos.append(Evento(llegada, s, Direccion.A_B, TipoEvento.DATOS, seq, Estado.OK,
                                  texto[0].upper() + texto[1:], trama, trama))
            a = seq + 1
            b = min(a + VENTANA_DEMO - 1, esc.total - 1)
            ventana = ("Todas las tramas quedan confirmadas" if a >= esc.total else
                       f"La ventana avanza a {a}–{b}" if a < b else
                       f"La ventana avanza a la trama {a}")
            eventos.append(respuesta(TipoEvento.ACK, ventana))
            if seq == esperada:
                esperada += 1
        elif estado == "danada":
            rec = aplicar_error_demo(trama)
            assert leer_trama(rec, DETECCION_DEMO) is None
            vol = senal.indices_volteados(trama, rec)
            ruido = "Ruido impulsivo" if senal.clasificar_ruido(vol) == "impulsivo"                 else "Ruido aleatorio"
            eventos.append(Evento(llegada, s, Direccion.A_B, TipoEvento.DATOS, seq,
                                  Estado.DANADA,
                                  f"{ruido}: {len(vol)} bits invertidos, {etiqueta} no coincide",
                                  trama, rec))
            eventos.append(respuesta(TipoEvento.NAK, f"A retrocede y reenvía desde la {seq}"))
        elif estado == "perdida":
            eventos.append(Evento(llegada, s, Direccion.A_B, TipoEvento.DATOS, seq,
                                  Estado.PERDIDA, "Perdida en el canal", trama, None))
        else:
            eventos.append(Evento(llegada, s, Direccion.A_B, TipoEvento.DATOS, seq,
                                  Estado.DESCARTADA,
                                  f"B la descarta porque espera la {esperada}", trama, trama))
    esc.eventos = sorted(eventos, key=lambda e: e.t)
    return esc
