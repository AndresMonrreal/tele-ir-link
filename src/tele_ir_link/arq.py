"""Protocolo ARQ (corrección hacia atrás) sobre un Canal.

Tres variantes, todas con la misma interfaz del contrato:

- ``pare_espera``: una trama a la vez; se espera su ACK antes de mandar la siguiente.
- ``retroceda_n``: ventana fija de N tramas; si una falla, se regresa a la primera
  sin confirmar y se reenvía todo desde ahí. El receptor solo acepta en orden.
- ``rechazo_selectivo``: ventana deslizante; solo se reenvían las tramas perdidas o
  dañadas. El receptor guarda las que llegan fuera de orden.

El mensaje se parte en fragmentos y al final se manda una trama de DATOS con 0 bytes
(FIN) para que el receptor sepa que el mensaje terminó.

El ACK lleva el SEQ de la trama confirmada (en retroceda N es acumulativo: confirma
todas hasta esa). El NACK lleva el SEQ de la trama que se pide de nuevo.

Hay dos formas de correrlo:

- ``enviar_mensaje`` / ``recibir_mensaje`` / ``transmitir_simulado``: en tiempo real, con
  hilos y un FIN al final del mensaje.
- ``simular``: en tiempo virtual (sin esperas ni hilos) y con semilla. Devuelve además de
  las ``Estadisticas`` un ``eventos.Escenario`` con todo lo que pasó (datos, respuestas y
  temporizadores) para que la interfaz lo dibuje. Los tiempos salen de ``canal.Medio``.

Detalles de ``simular`` que conviene saber al leer un Escenario:

- Retroceda N: un NAK puede mover la base. Un NAK de la trama k quiere decir que B ya tiene
  todas las anteriores (solo acepta en orden), así que A da por confirmadas las que van
  antes de k y la base pasa a k aunque no haya llegado ningún ACK. Después reenvía desde k.
  (Solo en ``simular``: en la versión en tiempo real el NAK no mueve la base.)
- ``EnlaceCaido``: la caída se declara cuando una trama supera ``max_reintentos``. Casi
  siempre pasa en un temporizador vencido, y ese último TEMPORIZADOR del escenario dice
  «A reenvía...» pero ya no hay reenvío: el emisor se rinde justo ahí. Después solo se
  registran las llegadas de lo que ya iba por el cable. Si la caída la provoca un NAK
  (retroceda N, rechazo selectivo), el escenario no trae ese temporizador y termina en
  la llegada de lo que ya estaba en camino.
"""

from __future__ import annotations

import heapq
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass

from tele_ir_link.canal import MEDIOS, Canal, CanalSimulado, ConfigRuido, Sentido
from tele_ir_link.eventos import Direccion, Escenario, Estado, Evento, TipoEvento
from tele_ir_link.hamming import distancia_hamming
from tele_ir_link.tramas import (
    MAX_DATOS,
    METODOS,
    TipoTrama,
    Trama,
    armar_trama,
    leer_trama,
    leer_trama_detalle,
)

PARE_ESPERA = "pare_espera"
RETROCEDA_N = "retroceda_n"
RECHAZO_SELECTIVO = "rechazo_selectivo"
MODOS = (PARE_ESPERA, RETROCEDA_N, RECHAZO_SELECTIVO)

NIVELES_RUIDO: dict[str, ConfigRuido] = {
    "sin ruido": ConfigRuido(),
    "bajo": ConfigRuido(prob_bit=0.0005),
    "medio": ConfigRuido(prob_bit=0.001, prob_rafaga=0.05),
    "alto": ConfigRuido(prob_bit=0.002, prob_rafaga=0.10, prob_perdida=0.05),
}

MEDIO_DEFECTO = "par_trenzado_utp"
TAM_FRAGMENTO = 32
VENTANA = 4
TIMEOUT = 0.2
MAX_REINTENTOS = 30
_PAUSA_SONDEO = 0.0005


@dataclass
class Estadisticas:
    tramas_enviadas: int = 0       # todas las tramas de DATOS que salieron (con repeticiones)
    retransmisiones: int = 0       # cuántas de esas fueron repeticiones
    errores_detectados: int = 0    # tramas de DATOS dañadas (CHECK falla) vistas por el receptor
    errores_corregidos: int = 0    # tramas dañadas o perdidas que al final se entregaron bien
    timeouts: int = 0              # veces que se agotó el temporizador
    tramas_utiles: int = 0         # tramas necesarias sin errores (fragmentos + FIN)
    respuestas_danadas: int = 0    # ACK/NAK dañados (CHECK falla) vistos por el emisor
    tiempo_total_s: float = 0.0    # simular: tiempo virtual hasta terminar (o hasta caerse)

    # ``errores_detectados`` y ``respuestas_danadas`` van separados a propósito: las tramas de
    # DATOS y las respuestas (ACK/NAK) son cosas distintas y sumarlas confunde las gráficas.
    #
    # ``errores_corregidos`` cuenta tramas (no copias): una trama cuenta si alguna de sus
    # copias llegó dañada (y se detectó) o se perdió mientras B aún no la tenía, y al final
    # B la entregó con el contenido correcto. No cuentan los reenvíos de tramas sanas (los
    # de retroceda N tras un fallo, o el de un ACK perdido), ni las tramas dañadas que el
    # CHECK no detectó (se entregan mal), ni nada en simplex por reenvío (no lo hay).
    # Hay dos vías de corrección: el reenvío (ARQ) y, con un método que corrige (Hamming), el
    # propio receptor: una trama que llegó con bits invertidos y se corrigió sin reenvío cuenta
    # aquí (también en simplex) y en ``errores_detectados``, porque su CHECK no coincidió. Si
    # Hamming "corrige" mal (2 o más errores en un bloque), la trama se entrega mal: no cuenta
    # como corregida, aunque su CHECK sí falló y suma en ``errores_detectados``.
    # En ``simular`` es exacto. En tiempo real el emisor no ve qué pasó con cada copia, así
    # que ahí es una cota superior: las tramas distintas que se reenviaron.

    @property
    def eficiencia(self) -> float:
        """Tramas útiles entre tramas enviadas (1.0 = nada repetido)."""
        if self.tramas_enviadas == 0:
            return 0.0
        return self.tramas_utiles / self.tramas_enviadas


# ---------------------------------------------------------------- utilidades

def _fragmentar(mensaje: bytes, tam: int) -> list[bytes]:
    if not 1 <= tam <= MAX_DATOS:
        raise ValueError(f"tam_fragmento debe estar entre 1 y {MAX_DATOS}")
    partes = [mensaje[i : i + tam] for i in range(0, len(mensaje), tam)]
    partes.append(b"")  # FIN
    return partes


def _validar(modo: str, ventana: int) -> None:
    if modo not in MODOS:
        raise ValueError(f"Modo ARQ desconocido: {modo!r}. Opciones: {list(MODOS)}")
    limite = 128 if modo == RECHAZO_SELECTIVO else 255
    if not 1 <= ventana <= limite:
        raise ValueError(f"ventana debe estar entre 1 y {limite} para {modo}")


def _leer(canal: Canal, metodo: str, timeout: float) -> tuple[str, Trama | None]:
    """Espera una trama hasta ``timeout`` segundos.

    Devuelve ("ok", trama), ("danada", None) o ("nada", None).
    """
    limite = time.monotonic() + timeout
    while True:
        restante = limite - time.monotonic()
        crudo = canal.recibir(max(0.0, min(restante, 0.05)))
        if crudo is not None:
            trama = leer_trama(crudo, metodo)
            return ("ok", trama) if trama is not None else ("danada", None)
        if restante <= 0:
            return "nada", None
        time.sleep(_PAUSA_SONDEO)


def _resolver(seq: int, base: int, siguiente: int) -> int | None:
    """Pasa un SEQ (0-255) al índice absoluto dentro de [base, siguiente)."""
    for k in range(base, siguiente):
        if k % 256 == seq:
            return k
    return None


# ------------------------------------------------------------------- emisor

class _Emisor:
    def __init__(self, canal: Canal, mensaje: bytes, metodo: str, *,
                 ventana: int, timeout: float, max_reintentos: int, tam_fragmento: int) -> None:
        self.canal = canal
        self.metodo = metodo
        self.ventana = ventana
        self.timeout = timeout
        self.max_reintentos = max_reintentos
        self.fragmentos = _fragmentar(mensaje, tam_fragmento)
        self.total = len(self.fragmentos)
        self.stats = Estadisticas(tramas_utiles=self.total)
        self._ya_enviadas: set[int] = set()
        self._reenviadas: set[int] = set()

    def _enviar(self, idx: int) -> None:
        trama = armar_trama(idx % 256, TipoTrama.DATOS, self.fragmentos[idx], self.metodo)
        self.canal.enviar(trama)
        self.stats.tramas_enviadas += 1
        if idx in self._ya_enviadas:
            self.stats.retransmisiones += 1
            self._reenviadas.add(idx)
        self._ya_enviadas.add(idx)

    def _fallo(self, intentos: int) -> None:
        if intentos > self.max_reintentos:
            raise ConnectionError(
                f"Se superó el máximo de {self.max_reintentos} reintentos sin respuesta"
            )

    def correr(self, modo: str) -> Estadisticas:
        if modo == PARE_ESPERA:
            self._pare_espera()
        elif modo == RETROCEDA_N:
            self._retroceda_n()
        else:
            self._rechazo_selectivo()
        self.stats.errores_corregidos = len(self._reenviadas)
        return self.stats

    # -- pare y espere
    def _pare_espera(self) -> None:
        for idx in range(self.total):
            intentos = 0
            while True:
                self._enviar(idx)
                resultado = self._esperar_confirmacion(idx)
                if resultado == "ack":
                    break
                if resultado == "timeout":
                    self.stats.timeouts += 1
                intentos += 1
                self._fallo(intentos)

    def _esperar_confirmacion(self, idx: int) -> str:
        limite = time.monotonic() + self.timeout
        while True:
            estado, t = _leer(self.canal, self.metodo, max(0.0, limite - time.monotonic()))
            if estado == "nada":
                return "timeout"
            if estado == "danada":
                self.stats.respuestas_danadas += 1
                continue
            if t.seq != idx % 256:
                continue  # confirmación vieja o repetida
            if t.tipo == TipoTrama.ACK:
                return "ack"
            if t.tipo == TipoTrama.NACK:
                return "nack"

    # -- retroceda N
    def _retroceda_n(self) -> None:
        base = siguiente = 0
        intentos = 0
        limite = time.monotonic() + self.timeout
        while base < self.total:
            while siguiente < min(base + self.ventana, self.total):
                self._enviar(siguiente)
                siguiente += 1
            estado, t = _leer(self.canal, self.metodo, max(0.0, limite - time.monotonic()))
            if estado == "danada":
                self.stats.respuestas_danadas += 1
                continue
            if estado == "ok":
                k = _resolver(t.seq, base, siguiente)
                if k is None:
                    continue
                if t.tipo == TipoTrama.ACK:
                    base = k + 1
                    intentos = 0
                    limite = time.monotonic() + self.timeout
                elif t.tipo == TipoTrama.NACK and k == base:
                    # no cuenta como reintento: varias tramas dañadas de una misma
                    # ventana generan varios NACK seguidos
                    siguiente = base  # regresar y reenviar desde la fallida
                    limite = time.monotonic() + self.timeout
                continue
            # temporizador vencido
            self.stats.timeouts += 1
            intentos += 1
            self._fallo(intentos)
            siguiente = base
            limite = time.monotonic() + self.timeout

    # -- rechazo selectivo
    def _rechazo_selectivo(self) -> None:
        base = siguiente = 0
        confirmadas: set[int] = set()
        limites: dict[int, float] = {}
        intentos: dict[int, int] = {}

        def reenviar(k: int) -> None:
            intentos[k] += 1
            self._fallo(intentos[k])
            self._enviar(k)
            limites[k] = time.monotonic() + self.timeout

        while base < self.total:
            while siguiente < min(base + self.ventana, self.total):
                self._enviar(siguiente)
                limites[siguiente] = time.monotonic() + self.timeout
                intentos[siguiente] = 0
                siguiente += 1

            proximo = min(limites[k] for k in range(base, siguiente) if k not in confirmadas)
            estado, t = _leer(self.canal, self.metodo, max(0.0, proximo - time.monotonic()))
            if estado == "danada":
                self.stats.respuestas_danadas += 1
            elif estado == "ok":
                k = _resolver(t.seq, base, siguiente)
                if k is not None and k not in confirmadas:
                    if t.tipo == TipoTrama.ACK:
                        confirmadas.add(k)
                        while base in confirmadas:
                            base += 1
                    elif t.tipo == TipoTrama.NACK:
                        reenviar(k)

            ahora = time.monotonic()
            for k in range(base, siguiente):
                if k not in confirmadas and limites[k] <= ahora:
                    self.stats.timeouts += 1
                    reenviar(k)


def enviar_mensaje(canal: Canal, mensaje: bytes, modo: str, metodo: str, *,
                   ventana: int = VENTANA, timeout: float = TIMEOUT,
                   max_reintentos: int = MAX_REINTENTOS,
                   tam_fragmento: int = TAM_FRAGMENTO) -> Estadisticas:
    """Manda ``mensaje`` por ``canal`` con el ARQ ``modo`` y devuelve las estadísticas.

    Lanza ConnectionError si una trama supera ``max_reintentos`` sin confirmarse.
    """
    _validar(modo, ventana)
    emisor = _Emisor(canal, mensaje, metodo, ventana=ventana, timeout=timeout,
                     max_reintentos=max_reintentos, tam_fragmento=tam_fragmento)
    return emisor.correr(modo)


# ----------------------------------------------------------------- receptor

def _responder(canal: Canal, metodo: str, tipo: TipoTrama, seq: int) -> None:
    canal.enviar(armar_trama(seq % 256, tipo, b"", metodo))


def _despedida(canal: Canal, metodo: str, espera: float,
               terminado: threading.Event | None) -> None:
    """Tras el FIN sigue confirmando repeticiones por si el emisor no recibió el último ACK.

    Dura ``espera`` segundos, o menos si ``terminado`` se activa (el emisor ya acabó).
    """
    limite = time.monotonic() + espera
    while time.monotonic() < limite and not (terminado is not None and terminado.is_set()):
        estado, t = _leer(canal, metodo, min(0.05, max(0.0, limite - time.monotonic())))
        if estado == "ok" and t.tipo == TipoTrama.DATOS:
            _responder(canal, metodo, TipoTrama.ACK, t.seq)


def _recibir_en_orden(canal: Canal, metodo: str, inactividad: float, espera_final: float,
                      terminado: threading.Event | None, stats: Estadisticas) -> bytes:
    """Receptor de pare y espere y de retroceda N (solo acepta la trama esperada)."""
    esperada = 0
    partes: list[bytes] = []
    while True:
        estado, t = _leer(canal, metodo, inactividad)
        if estado == "nada":
            raise TimeoutError("El emisor dejó de mandar tramas")
        if estado == "danada":
            stats.errores_detectados += 1
            _responder(canal, metodo, TipoTrama.NACK, esperada)
            continue
        if t.tipo != TipoTrama.DATOS:
            continue
        if t.seq == esperada % 256:
            _responder(canal, metodo, TipoTrama.ACK, t.seq)
            esperada += 1
            if not t.datos:
                break
            partes.append(t.datos)
        elif esperada > 0:
            # repetida o fuera de orden: se vuelve a confirmar la última en orden
            _responder(canal, metodo, TipoTrama.ACK, esperada - 1)
    _despedida(canal, metodo, espera_final, terminado)
    return b"".join(partes)


def _recibir_selectivo(canal: Canal, metodo: str, inactividad: float, espera_final: float,
                       terminado: threading.Event | None, ventana: int,
                       stats: Estadisticas) -> bytes:
    """Receptor de rechazo selectivo: guarda las tramas fuera de orden dentro de la ventana."""
    base = 0
    guardadas: dict[int, bytes] = {}
    partes: list[bytes] = []
    fin = False
    while not fin:
        estado, t = _leer(canal, metodo, inactividad)
        if estado == "nada":
            raise TimeoutError("El emisor dejó de mandar tramas")
        if estado == "danada":
            stats.errores_detectados += 1
            continue  # sin SEQ confiable; el temporizador del emisor la repone
        if t.tipo != TipoTrama.DATOS:
            continue
        desfase = (t.seq - base) % 256
        if desfase < ventana:
            guardadas.setdefault(base + desfase, t.datos)
            _responder(canal, metodo, TipoTrama.ACK, t.seq)
            while base in guardadas:
                datos = guardadas.pop(base)
                base += 1
                if not datos:
                    fin = True
                    break
                partes.append(datos)
        elif desfase >= 256 - ventana:
            _responder(canal, metodo, TipoTrama.ACK, t.seq)  # ya entregada: reconfirmar
    _despedida(canal, metodo, espera_final, terminado)
    return b"".join(partes)


def recibir_mensaje(canal: Canal, modo: str, metodo: str, *,
                    ventana: int = VENTANA, timeout: float = TIMEOUT,
                    max_reintentos: int = MAX_REINTENTOS,
                    stats: Estadisticas | None = None,
                    terminado: threading.Event | None = None) -> bytes:
    """Recibe un mensaje completo mandado con ``enviar_mensaje`` y devuelve sus bytes.

    ``ventana`` y ``timeout`` deben coincidir con los del emisor. Si se pasa ``stats``,
    se le suman las tramas de DATOS dañadas que detectó el receptor. Lanza TimeoutError si el
    emisor deja de mandar tramas.

    Al recibir el FIN, el receptor sigue confirmando repeticiones hasta
    ``timeout * max_reintentos`` segundos (el máximo que el emisor puede seguir
    reintentando), salvo que se active ``terminado``.
    """
    _validar(modo, ventana)
    stats = stats if stats is not None else Estadisticas()
    inactividad = timeout * max_reintentos
    if modo == RECHAZO_SELECTIVO:
        return _recibir_selectivo(canal, metodo, inactividad, inactividad, terminado, ventana, stats)
    return _recibir_en_orden(canal, metodo, inactividad, inactividad, terminado, stats)


# ------------------------------------------------------- simulación completa

def transmitir_simulado(mensaje: bytes, modo: str, metodo: str,
                        config: ConfigRuido | None = None, semilla: int | None = None,
                        **opciones) -> tuple[bytes, Estadisticas]:
    """Corre emisor y receptor en dos hilos sobre un CanalSimulado.

    Devuelve (mensaje recibido, estadísticas). ``opciones`` se pasa a ambos lados
    (ventana, timeout, max_reintentos); ``tam_fragmento`` solo al emisor.
    Con hilos, el orden del ruido no es del todo repetible aunque se fije la semilla.
    """
    emisor_canal, receptor_canal = CanalSimulado.crear_enlace(config, semilla)
    opciones_rx = {k: v for k, v in opciones.items() if k != "tam_fragmento"}
    stats_rx = Estadisticas()
    terminado = threading.Event()
    resultado: dict[str, object] = {}

    def lado_receptor() -> None:
        try:
            resultado["datos"] = recibir_mensaje(receptor_canal, modo, metodo,
                                                 stats=stats_rx, terminado=terminado,
                                                 **opciones_rx)
        except Exception as error:  # se reporta en el hilo principal
            resultado["error"] = error

    hilo = threading.Thread(target=lado_receptor, daemon=True)
    hilo.start()
    try:
        stats = enviar_mensaje(emisor_canal, mensaje, modo, metodo, **opciones)
    finally:
        terminado.set()  # el receptor ya no tiene a quién reconfirmar
    hilo.join()
    if "error" in resultado:
        raise resultado["error"]  # type: ignore[misc]
    stats.errores_detectados += stats_rx.errores_detectados   # DATOS dañadas, vistas por B
    return resultado["datos"], stats  # type: ignore[return-value]


# ======================================================================================
# Simulación en tiempo virtual: devuelve el Escenario (lista de eventos) para la interfaz
# ======================================================================================
#
# No hay hilos ni esperas: una cola de eventos avanza un reloj virtual. Los tiempos salen
# de canal.Medio (tiempo de transmisión y retardo de propagación). El ruido lo pone
# CanalSimulado (con escala_tiempo=0, así su reloj real no estorba): aquí solo se usa su
# generador con semilla, la pérdida, los bits volteados y el ruido propio del medio.
#
# Diferencias con la versión en tiempo real:
# - No hay trama FIN: el receptor sabe cuántos fragmentos son. Un mensaje vacío no manda nada.
# - El SEQ de la trama en el cable es de 8 bits (0-255); en los eventos ``seq`` es el índice
#   del fragmento (0 a total-1), que es lo que dibuja la interfaz.

EPS_NAK = 1e-12   # tolerancia para decidir si un NAK es de una copia vieja (s)

# (trama enviada, trama que salió del canal o None) -> trama que llega o None si se pierde
Alterar = Callable[[bytes, "bytes | None"], "bytes | None"]

_NOMBRE_VERIFICACION = {"ninguno": "Sin verificación", "vrc": "VRC", "lrc": "LRC",
                        "checksum": "Checksum", "crc": "CRC", "hamming": "Hamming"}

# prioridad de los eventos que ocurren en el mismo instante
_LLEGA_DATOS, _LLEGA_RESPUESTA, _TEMPORIZADOR, _FIN_TX = range(4)


class EnlaceCaido(ConnectionError):
    """Se agotaron los reintentos. Conserva lo ocurrido hasta ese momento."""

    def __init__(self, motivo: str, stats: Estadisticas, escenario: Escenario) -> None:
        super().__init__(motivo)
        self.stats = stats
        self.escenario = escenario


@dataclass
class _Respuesta:
    """Una respuesta de B (ACK o NAK) en espera de que el medio esté libre."""

    tipo: TipoTrama
    seq: int            # índice del fragmento al que se refiere


class _Simulador:
    def __init__(self, mensaje: bytes, modo: str, metodo: str, config: ConfigRuido | None,
                 semilla: int | None, medio: str, distancia_m: float | None, sentido: Sentido,
                 ventana: int, tam_fragmento: int, max_reintentos: int,
                 margen_s: float | None, alterar: Alterar | None = None) -> None:
        self.alterar = alterar
        self.modo = modo
        self.metodo = metodo
        self.sentido = sentido
        self.simplex = sentido is Sentido.SIMPLEX
        self.selectivo = modo == RECHAZO_SELECTIVO
        self.W = 1 if modo == PARE_ESPERA else ventana
        self.max_reintentos = max_reintentos
        self.medio_clave = medio
        self.medio = MEDIOS[medio]
        self.distancia_m = self.medio.distancia_tipica_m if distancia_m is None else distancia_m
        self.mensaje = mensaje
        self.tam_fragmento = tam_fragmento
        self.frag = [mensaje[i:i + tam_fragmento] for i in range(0, len(mensaje), tam_fragmento)]
        self.total = len(self.frag)

        # el canal solo aporta el ruido; el tiempo lo llevamos nosotros
        self.canal_a, self.canal_b = CanalSimulado.crear_enlace(
            config, semilla, medio=self.medio, distancia_m=self.distancia_m, sentido=sentido,
            escala_tiempo=0.0)

        # tiempos, todos de Medio
        # el largo de cada trama se mide de la trama real: el CHECK puede crecer con los datos
        self.tf = [self.medio.tiempo_transmision_s(
                       len(armar_trama(0, TipoTrama.DATOS, f, metodo))) for f in self.frag]
        self.tf_resp = self.medio.tiempo_transmision_s(
            len(armar_trama(0, TipoTrama.ACK, b"", metodo)))
        self.tp = self.medio.retardo_propagacion_s(self.distancia_m)
        self.ida_vuelta = [tf + 2 * self.tp + self.tf_resp for tf in self.tf]
        if margen_s is None:
            # Con medio compartido (semidúplex) la respuesta puede esperar detrás de las
            # tramas de la ventana, así que el margen crece con ella.
            margen_s = (max(self.tf, default=0.0) + self.tf_resp)
            if sentido is Sentido.SEMIDUPLEX:
                margen_s *= self.W
        self.margen = margen_s
        self.temporizador = [rtt + margen_s for rtt in self.ida_vuelta]

        # reloj y cola de eventos
        self.cola: list[tuple[float, int, int, int, tuple]] = []
        self._orden = 0
        self.libre = {"a": 0.0, "b": 0.0, "m": 0.0}     # cuándo queda libre cada transmisor

        # salida
        self.eventos: list[Evento] = []
        self.stats = Estadisticas(tramas_utiles=self.total)
        self.error: str | None = None
        self.t = 0.0                                     # instante del evento en curso
        self.t_fin = 0.0                                 # cuándo terminó (o se cayó) el envío
        self.afectadas: set[int] = set()                 # tramas con una copia dañada o perdida
        self.corregidas_fec: set[int] = set()            # tramas que el propio B corrigió (Hamming)

        # emisor (A)
        self.activo = self.total > 0
        self.base = 0
        self.siguiente = 0
        self.mayor = -1                                  # mayor índice enviado
        self.fallos = 0                                  # retroceda N: fallos sin avanzar
        self.gen = 0                                     # retroceda N: temporizador vigente
        self.envio_id = [0] * self.total
        self.ultimo_envio = [0.0] * self.total
        self.enviadas: set[int] = set()
        self.reenviadas: set[int] = set()
        self.confirmadas: set[int] = set()               # rechazo selectivo
        self.cola_reenvio: deque[int] = deque()
        self.en_cola: set[int] = set()
        self.reenvios = [0] * self.total

        # receptor (B)
        self.cola_b: deque[_Respuesta] = deque()
        self.esperada = 0
        self.partes: list[bytes] = []
        self.rbase = 0
        self.guardadas: dict[int, bytes] = {}
        self.nak_base = -1

    # ------------------------------------------------------------------ utilidades

    @staticmethod
    def _por_canal(origen: CanalSimulado, destino: CanalSimulado, trama: bytes) -> bytes | None:
        """Pasa ``trama`` por el canal: lo que llega (con ruido), o None si se perdió."""
        origen.enviar(trama)
        return destino.recibir(0.0)

    def _programar(self, t: float, tipo: int, datos: tuple) -> None:
        self._orden += 1
        heapq.heappush(self.cola, (t, tipo, self._orden, tipo, datos))

    def _registrar(self, t: float, t_salida: float, direccion: Direccion, tipo: TipoEvento,
                   seq: int, estado: Estado, descripcion: str,
                   enviada: bytes | None = None, recibida: bytes | None = None,
                   aceptada_con_error: bool = False) -> None:
        self.eventos.append(Evento(t, t_salida, direccion, tipo, seq, estado, descripcion,
                                   enviada, recibida, aceptada_con_error))

    def _fallar(self, motivo: str) -> None:
        self.error = motivo
        self.activo = False
        self.t_fin = self.t

    @property
    def _nombre(self) -> str:
        return _NOMBRE_VERIFICACION[self.metodo]

    def _clave(self, lado: str) -> str:
        return "m" if self.sentido is Sentido.SEMIDUPLEX else lado

    # -------------------------------------------------------------- ciclo principal

    def correr(self) -> bytes:
        self._bombear(0.0)
        while self.cola:
            t = self.cola[0][0]
            while self.cola and self.cola[0][0] == t:
                _, _, _, tipo, datos = heapq.heappop(self.cola)
                self._atender(t, tipo, datos)
            self._bombear(t)
        if self.activo and not self.simplex and self.error is None:
            self.t_fin = self.t
            self._fallar("El enlace dejó de responder")
        self.stats.errores_corregidos = self._contar_corregidas()
        self.stats.tiempo_total_s = self.t_fin
        return b"".join(self.partes)

    def _contar_corregidas(self) -> int:
        """Tramas dañadas o perdidas que B terminó entregando bien.

        Dos vías: el reenvío (``afectadas``; sin retorno no hay) y la corrección del propio
        receptor (``corregidas_fec``, también en simplex). Se cuenta por trama, no por copia.
        """
        if self.simplex:
            return len(self.corregidas_fec)   # simplex acepta todo lo que lee: ya van bien
        return sum(1 for k in self.afectadas | self.corregidas_fec
                   if k < len(self.partes) and self.partes[k] == self.frag[k])

    def escenario(self) -> Escenario:
        self.eventos.sort(key=lambda e: e.t)
        return Escenario(self.eventos, self.mensaje, self.tam_fragmento, self.metodo, self.modo,
                         self.W, self.medio_clave, self.distancia_m, es_demo=False)

    def _atender(self, t: float, tipo: int, datos: tuple) -> None:
        self.t = t
        if tipo == _LLEGA_DATOS:
            self._datos_llegan(t, *datos)
        elif tipo == _LLEGA_RESPUESTA:
            self._respuesta_llega(t, *datos)
        elif tipo == _TEMPORIZADOR:
            self._vence(t, datos)
        # _FIN_TX solo despierta al transmisor

    # ------------------------------------------------------------------ transmisión

    def _bombear(self, ahora: float) -> None:
        """Si un transmisor está libre y tiene algo que mandar, lo manda ahora."""
        if self.sentido is Sentido.SEMIDUPLEX:
            if self.libre["m"] <= ahora:
                if self.cola_b:
                    self._empezar_respuesta(ahora)
                elif self.activo or self.simplex:
                    self._empezar_datos_si_hay(ahora)
            return
        if self.libre["a"] <= ahora:
            self._empezar_datos_si_hay(ahora)
        if self.libre["b"] <= ahora and self.cola_b:
            self._empezar_respuesta(ahora)

    def _proximo_a_enviar(self) -> int | None:
        if self.selectivo:
            while self.cola_reenvio:
                k = self.cola_reenvio.popleft()
                self.en_cola.discard(k)
                if k not in self.confirmadas:
                    return k
        limite = self.total if self.simplex else min(self.base + self.W, self.total)
        if self.siguiente < limite:
            self.siguiente += 1
            return self.siguiente - 1
        return None

    def _empezar_datos_si_hay(self, s: float) -> None:
        if not self.activo and not self.simplex:
            return
        k = self._proximo_a_enviar()
        if k is None:
            return
        trama = armar_trama(k % 256, TipoTrama.DATOS, self.frag[k], self.metodo)
        fin = s + self.tf[k]
        self.libre[self._clave("a")] = fin
        self._programar(fin, _FIN_TX, ())
        reenvio = k in self.enviadas
        self.stats.tramas_enviadas += 1
        if reenvio:
            self.stats.retransmisiones += 1
            self.reenviadas.add(k)
        self.enviadas.add(k)
        self.mayor = max(self.mayor, k)
        self.envio_id[k] += 1
        self.ultimo_envio[k] = s
        recibida = self._por_canal(self.canal_a, self.canal_b, trama)
        if self.alterar is not None:
            recibida = self.alterar(trama, recibida)
        self._programar(fin + self.tp, _LLEGA_DATOS, (k, s, trama, recibida, reenvio))
        if self.simplex:
            return
        if self.selectivo:
            self._programar(s + self.temporizador[k], _TEMPORIZADOR, (k, self.envio_id[k]))
        elif k == self.base:
            self._armar(s + self.temporizador[k])

    def _armar(self, vence: float) -> None:
        """Retroceda N / pare y espere: reinicia el temporizador de la trama base."""
        self.gen += 1
        self._programar(vence, _TEMPORIZADOR, (self.gen,))

    def _empezar_respuesta(self, s: float) -> None:
        r = self.cola_b.popleft()
        trama = armar_trama(r.seq % 256, r.tipo, b"", self.metodo)
        fin = s + self.tf_resp
        self.libre[self._clave("b")] = fin
        self._programar(fin, _FIN_TX, ())
        recibida = self._por_canal(self.canal_b, self.canal_a, trama)
        if self.alterar is not None:
            recibida = self.alterar(trama, recibida)
        self._programar(fin + self.tp, _LLEGA_RESPUESTA, (r.tipo, r.seq, s, trama, recibida))

    def _responder(self, tipo: TipoTrama, seq: int) -> None:
        if not self.simplex and 0 <= seq < self.total:
            self.cola_b.append(_Respuesta(tipo, seq))

    # ------------------------------------------------------------ receptor (lado B)

    def _pendiente(self, k: int) -> bool:
        """¿B todavía no tiene la trama k? (solo entonces un daño o pérdida hay que corregirlo)"""
        if self.selectivo:
            return k >= self.rbase and k not in self.guardadas
        return k >= self.esperada

    def _datos_llegan(self, t: float, k: int, s: float, enviada: bytes,
                      recibida: bytes | None, reenvio: bool) -> None:
        if self.simplex:
            self.t_fin = t                  # sin ACK, termina cuando llega (o se pierde) la última
        elif recibida is None or leer_trama(recibida, self.metodo) is None:
            if self._pendiente(k):
                self.afectadas.add(k)
        if recibida is None:
            sin = "; sin retorno, no se recupera" if self.simplex else ""
            self._registrar(t, s, Direccion.A_B, TipoEvento.DATOS, k, Estado.PERDIDA,
                            "Perdida en el canal" + sin, enviada, None)
            return
        lectura = leer_trama_detalle(recibida, self.metodo)
        if lectura is None:
            self.stats.errores_detectados += 1
            accion = self._nak_por_danada()
            sin = "se descarta (sin retorno)" if self.simplex else accion
            self._registrar(t, s, Direccion.A_B, TipoEvento.DATOS, k, Estado.DANADA,
                            f"{self._nombre} incorrecto, {sin}", enviada, recibida)
            return
        trama = lectura.trama
        if lectura.corregidos:
            self.stats.errores_detectados += 1      # el CHECK no coincidió, aunque se corrigió
        # ¿la corrección dejó exactamente la trama que salió de A?
        reparada = (lectura.corregidos > 0 and
                    armar_trama(trama.seq, trama.tipo, trama.datos, self.metodo) == enviada)
        if reparada and self._pendiente(k):
            self.corregidas_fec.add(k)
        if self.simplex:
            estado, accion = self._aceptar_simplex(trama)
        elif self.selectivo:
            estado, accion = self._aceptar_selectivo(trama, k)
        else:
            estado, accion = self._aceptar_en_orden(trama, k)
        danada = recibida != enviada
        aceptada = estado is Estado.OK         # B se la quedó (no la descartó por duplicada...)
        con_error = False
        if danada and reparada:
            # llegó con bits invertidos y se corrigió: sigue el estado de la aceptación (OK)
            n = distancia_hamming(enviada, recibida)
            previo = "Reenvío recibido, llegó" if reenvio else "Llegó"
            desc = (f"{previo} con {n} bit{'s' if n != 1 else ''} "
                    f"invertido{'s' if n != 1 else ''} y {self._nombre} la corrigió, {accion}")
        elif danada:
            estado = Estado.DANADA
            con_error = aceptada               # B aceptó una trama que no es la que salió de A
            if lectura.corregidos:
                desc = f"Dañada y {self._nombre} la corrigió mal, {accion}"
            else:
                desc = f"Dañada y {self._nombre} no la detectó, {accion}"
        else:
            previo = "Reenvío recibido, " if reenvio else ""
            desc = f"{previo}{self._nombre} correcto, {accion}"
        self._registrar(t, s, Direccion.A_B, TipoEvento.DATOS, k, estado, desc, enviada, recibida,
                        con_error)

    def _nak_por_danada(self) -> str:
        """Una trama dañada no tiene SEQ confiable: B pide la que espera."""
        if self.selectivo:
            if self.rbase < self.total and self.nak_base != self.rbase:
                self.nak_base = self.rbase
                self._responder(TipoTrama.NACK, self.rbase)
                return f"B pide la {self.rbase} (NAK)"
            return "se descarta"
        if self.esperada < self.total:
            self._responder(TipoTrama.NACK, self.esperada)
            return f"B pide la {self.esperada} (NAK)"
        return "se ignora"

    def _aceptar_simplex(self, trama: Trama) -> tuple[Estado, str]:
        if trama.tipo != TipoTrama.DATOS:
            return Estado.DESCARTADA, "no es de datos, se ignora"
        self.partes.append(trama.datos)
        return Estado.OK, "B la acepta (sin respuesta)"

    def _aceptar_en_orden(self, trama: Trama, k: int) -> tuple[Estado, str]:
        """Pare y espere y retroceda N: solo se acepta la trama que toca."""
        if trama.tipo != TipoTrama.DATOS:
            return Estado.DESCARTADA, "no es de datos, se ignora"
        if self.esperada < self.total and trama.seq == self.esperada % 256:
            self._responder(TipoTrama.ACK, self.esperada)
            self.partes.append(trama.datos)
            self.esperada += 1
            return Estado.OK, f"entregada, B responde ACK {self.esperada - 1}"
        nombre = "Duplicada" if k < self.esperada else "Fuera de orden"
        if self.esperada > 0:
            self._responder(TipoTrama.ACK, self.esperada - 1)
            return Estado.DESCARTADA, (f"{nombre.lower()}, se descarta y se repite "
                                       f"ACK {self.esperada - 1}")
        return Estado.DESCARTADA, f"{nombre.lower()}, se descarta"

    def _aceptar_selectivo(self, trama: Trama, k: int) -> tuple[Estado, str]:
        if trama.tipo != TipoTrama.DATOS:
            return Estado.DESCARTADA, "no es de datos, se ignora"
        desfase = (trama.seq - self.rbase) % 256
        if desfase < self.W:
            ind = self.rbase + desfase
            if ind >= self.total:
                return Estado.DESCARTADA, "SEQ fuera de rango, se ignora"
            self._responder(TipoTrama.ACK, ind)
            if ind in self.guardadas:
                return Estado.DESCARTADA, f"duplicada, se repite ACK {ind}"
            self.guardadas[ind] = trama.datos
            en_orden = ind == self.rbase
            while self.rbase in self.guardadas:
                self.partes.append(self.guardadas.pop(self.rbase))
                self.rbase += 1
            if en_orden:
                return Estado.OK, f"entregada, B responde ACK {ind}"
            return Estado.OK, f"fuera de orden, B la guarda y responde ACK {ind}"
        if desfase >= 256 - self.W:
            ind = self.rbase - (256 - desfase)
            self._responder(TipoTrama.ACK, ind)
            return Estado.DESCARTADA, f"ya entregada, se repite ACK {ind}"
        return Estado.DESCARTADA, "fuera de la ventana, se ignora"

    # ------------------------------------------------------------ emisor (lado A)

    def _respuesta_llega(self, t: float, tipo: TipoTrama, seq: int, s: float,
                         enviada: bytes, recibida: bytes | None) -> None:
        nombre = "ACK" if tipo is TipoTrama.ACK else "NAK"
        tipo_ev = TipoEvento.ACK if tipo is TipoTrama.ACK else TipoEvento.NAK
        if tipo is TipoTrama.ACK:
            texto = (f"ACK acumulativo hasta la {seq}" if self.modo == RETROCEDA_N
                     else f"ACK de la {seq}")
        else:
            texto = f"NAK: B pide la {seq}"
        lectura = leer_trama_detalle(recibida, self.metodo) if recibida is not None else None
        leida = lectura.trama if lectura is not None else None
        if recibida is None:
            estado, desc = Estado.PERDIDA, f"{nombre} perdido en el canal"
        elif leida is None:
            self.stats.respuestas_danadas += 1
            estado, desc = Estado.DANADA, f"{nombre} dañado, {self._nombre} incorrecto: A lo descarta"
        elif recibida != enviada:
            reparada = (lectura.corregidos > 0 and
                        armar_trama(leida.seq, leida.tipo, leida.datos, self.metodo) == enviada)
            if reparada:
                n = distancia_hamming(enviada, recibida)
                estado = Estado.OK
                desc = (f"{nombre} llegó con {n} bit{'s' if n != 1 else ''} "
                        f"invertido{'s' if n != 1 else ''} y {self._nombre} lo corrigió")
            elif lectura.corregidos:
                estado, desc = Estado.DANADA, f"{nombre} dañado y {self._nombre} lo corrigió mal"
            else:
                estado, desc = Estado.DANADA, f"{nombre} dañado y {self._nombre} no lo detectó"
        else:
            estado, desc = Estado.OK, texto
        self._registrar(t, s, Direccion.B_A, tipo_ev, seq, estado, desc, enviada, recibida)
        if leida is None or not self.activo:
            return
        k = self._resolver(leida.seq)
        if k is None:
            return
        if leida.tipo == TipoTrama.ACK:
            self._ack(t, k)
        elif leida.tipo == TipoTrama.NACK:
            self._nak(t, k)

    def _resolver(self, seq: int) -> int | None:
        """Pasa un SEQ de 8 bits al índice dentro de lo ya enviado de la ventana."""
        for k in range(self.base, min(self.mayor, self.base + self.W - 1) + 1):
            if k % 256 == seq:
                return k
        return None

    def _ack(self, t: float, k: int) -> None:
        if self.selectivo:
            self.confirmadas.add(k)
            while self.base in self.confirmadas:
                self.base += 1
        else:                                        # acumulativo
            self._avanzar(t, k + 1)
        if self.base >= self.total:
            self.activo = False
            self.t_fin = t
            self.gen += 1                            # cancela el temporizador

    def _avanzar(self, t: float, nueva_base: int) -> None:
        if nueva_base <= self.base:
            return
        self.base = nueva_base
        self.siguiente = max(self.siguiente, self.base)
        self.fallos = 0
        if self.base < self.siguiente:               # la nueva base ya va en camino
            self._armar(t + self.temporizador[self.base])
        else:
            self.gen += 1

    def _nak_viejo(self, t: float, k: int) -> bool:
        """Un NAK que llega antes de que pudiera responder a la última copia es de una vieja."""
        return t < self.ultimo_envio[k] + self.ida_vuelta[k] - EPS_NAK

    def _nak(self, t: float, k: int) -> None:
        if self.selectivo:
            if k in self.confirmadas or k in self.en_cola or self._nak_viejo(t, k):
                return
            self._pedir_reenvio(k)
            return
        # Retroceda N / pare y espere. B espera la k, así que todo lo anterior ya llegó: el NAK
        # equivale a un ACK acumulativo hasta k-1 y puede mover la base hasta k.
        self._avanzar(t, k)
        if k != self.base or self._nak_viejo(t, k):
            return
        self.fallos += 1
        if self.fallos > self.max_reintentos:
            self._fallar(f"Se superó el máximo de {self.max_reintentos} reintentos")
            return
        self.siguiente = self.base                   # regresar y reenviar desde la fallida
        self.gen += 1

    def _pedir_reenvio(self, k: int) -> None:
        self.reenvios[k] += 1
        if self.reenvios[k] > self.max_reintentos:
            self._fallar(f"La trama {k} superó el máximo de {self.max_reintentos} reintentos")
            return
        self.en_cola.add(k)
        self.cola_reenvio.append(k)

    def _vence(self, t: float, datos: tuple) -> None:
        if not self.activo:
            return
        if self.selectivo:
            k, envio = datos
            if k in self.confirmadas or envio != self.envio_id[k] or k in self.en_cola:
                return
            self.stats.timeouts += 1
            self._registrar(t, t, Direccion.A_B, TipoEvento.TEMPORIZADOR, k, Estado.OK,
                            f"Vence el temporizador de la {k}: A la reenvía")
            self._pedir_reenvio(k)
            return
        (gen,) = datos
        if gen != self.gen or self.base >= self.total:
            return
        k = self.base
        self.stats.timeouts += 1
        # Ojo: si este vencimiento agota los reintentos, el evento de abajo dice «A reenvía»
        # pero _fallar corta antes de reenviar nada: es el último temporizador de un EnlaceCaido.
        accion = (f"A reenvía la {k}" if self.W == 1
                  else f"A reenvía desde la {k} (retroceda N)")
        self._registrar(t, t, Direccion.A_B, TipoEvento.TEMPORIZADOR, k, Estado.OK,
                        f"Vence el temporizador de la {k}: {accion}")
        self.gen += 1
        self.fallos += 1
        if self.fallos > self.max_reintentos:
            self._fallar(f"Se superó el máximo de {self.max_reintentos} reintentos sin respuesta")
            return
        self.siguiente = self.base


def simular(mensaje: bytes, modo: str, metodo: str, config: ConfigRuido | None = None,
            semilla: int | None = None, *, medio: str = MEDIO_DEFECTO,
            distancia_m: float | None = None, sentido: Sentido = Sentido.DUPLEX,
            ventana: int = VENTANA, tam_fragmento: int = TAM_FRAGMENTO,
            max_reintentos: int = MAX_REINTENTOS,
            margen_s: float | None = None,
            alterar: Alterar | None = None) -> tuple[bytes, Estadisticas, Escenario]:
    """Corre el ARQ ``modo`` en tiempo virtual y devuelve (recibido, estadísticas, escenario).

    - ``medio`` y ``distancia_m`` (por defecto la típica del medio) fijan los tiempos de
      transmisión y propagación y el ruido propio del medio; ``config`` suma ruido extra.
    - ``sentido``: DUPLEX (A y B transmiten a la vez), SEMIDUPLEX (comparten el medio: no
      transmiten al mismo tiempo) o SIMPLEX (solo A→B: sin ACK ni NAK, nada se reenvía).
    - Temporizador de cada trama: su transmisión + ida y vuelta + ``margen_s``. Si no se da,
      el margen es lo que tardan una trama y su respuesta (por la ventana en semidúplex).
    - Con la misma ``semilla`` el resultado es siempre el mismo.
    - ``alterar(enviada, recibida)``: si se da, se llama con cada trama (datos, ACK y NAK) justo
      después de pasar por el canal y su resultado es lo que llega (None: se pierde). Sirve para
      meter un daño elegido; sin ella no cambia nada.

    Lanza ``EnlaceCaido`` (una ``ConnectionError``) si una trama supera ``max_reintentos``;
    esa excepción trae ``stats`` y ``escenario`` con lo ocurrido hasta ahí.
    """
    _validar(modo, ventana)
    if metodo not in METODOS:
        raise ValueError(f"Método desconocido: {metodo!r}. Opciones: {list(METODOS)}")
    if medio not in MEDIOS:
        raise ValueError(f"Medio desconocido: {medio!r}. Opciones: {list(MEDIOS)}")
    if not 1 <= tam_fragmento <= MAX_DATOS:
        raise ValueError(f"tam_fragmento debe estar entre 1 y {MAX_DATOS}")
    if distancia_m is not None and distancia_m < 0:
        raise ValueError("distancia_m no puede ser negativa")
    if margen_s is not None and margen_s < 0:
        raise ValueError("margen_s no puede ser negativo")

    sim = _Simulador(mensaje, modo, metodo, config, semilla, medio, distancia_m, sentido,
                     ventana, tam_fragmento, max_reintentos, margen_s, alterar)
    recibido = sim.correr()
    escenario = sim.escenario()
    if sim.error is not None:
        raise EnlaceCaido(sim.error, sim.stats, escenario)
    return recibido, sim.stats, escenario
