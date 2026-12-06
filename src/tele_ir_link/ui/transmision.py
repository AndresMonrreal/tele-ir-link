"""La única transmisión de la app: su resultado, su reloj y la trama en foco. Sin Tkinter.

Todas las pestañas leen de aquí. ``Transmision`` avisa a quien se suscriba:

- ``TRANSMISION``: hay una simulación nueva (el reloj vuelve a 0).
- ``EVENTO``: cambió el número de evento (por la reproducción o por anterior/siguiente).
- ``TIEMPO``: avanzó el reloj dentro del mismo evento.
- ``REPRODUCCION``: se pausó, se reanudó o cambió la cámara lenta.
- ``PASO``: cambió el paso de la animación (Hamming o Detección) dentro del mismo evento, o
  avanzó el progreso dentro de un paso de Detección.

El reloj no usa after() ni mira la hora: la ventana le pasa cuánto tiempo real transcurrió.

La trama en foco es la del evento actual si lleva bytes (DATOS, ACK o NAK). Si es un
temporizador, y la última copia de la trama que venció se perdió, es esa copia perdida (solo
el temporizador la salva); si no, la última trama que llegó a B. ``que_hace`` dice qué hace
el receptor con ella.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from tele_ir_link.eventos import Estado, Evento, TipoEvento
from tele_ir_link.hamming import distancia_hamming
from tele_ir_link.tramas import (INICIO, METODOS, TAM_ENCABEZADO, TipoTrama, armar_trama,
                                 leer_trama_detalle)
from tele_ir_link.ui import deteccion_anim as D
from tele_ir_link.ui import enlace as E
from tele_ir_link.ui import hamming_anim as A
from tele_ir_link.ui import hamming_pasos as H
from tele_ir_link.ui.escena import EscenaTrama
from tele_ir_link.ui.parametros import Parametros
from tele_ir_link.ui.simulacion import SEMILLA, Resultado, simular_parametros

TRANSMISION = "transmision"
EVENTO = "evento"
TIEMPO = "tiempo"
REPRODUCCION = "reproduccion"
PASO = "paso"

# las animaciones paso a paso: la pestaña a la vista pide su guion y el reloj la espera
HAMMING = "hamming"
DETECCION = "deteccion"


# ------------------------------------------------------------------ qué hace el receptor

NO_LLEGO = "no llegó"
CORRECTA = "correcta"
FORMATO = "descartada por formato"
CHECK = "detectada por el CHECK"
CORREGIDA = "corregida"
CON_ERROR = "entregada con error"
FUERA_DE_ORDEN = "descartada por fuera de orden"

_VERIFICACION = {"ninguno": "sin verificación", "vrc": "VRC", "lrc": "LRC", "crc": "CRC-16",
                 "hamming": "Hamming"}


@dataclass(frozen=True)
class Decision:
    clave: str          # una de las constantes de arriba
    texto: str          # la frase completa para la pantalla


def que_hace(escena: EscenaTrama, evento: Evento) -> Decision:
    """Qué hace el receptor (B con los datos, A con un ACK o NAK) con la trama en foco.

    La lectura es la de ``tramas.leer_trama_detalle``, la misma que usa el ARQ. Lo único que se
    toma del evento es si la trama se descartó por llegar fuera de orden (o repetida).
    """
    quien = escena.destino
    metodo = escena.metodo
    nombre = _VERIFICACION[metodo]
    enviada, recibida = escena.enviada, escena.recibida
    if recibida is None:
        return Decision(NO_LLEGO, f"{quien} no recibió nada que revisar")
    lectura = leer_trama_detalle(recibida, metodo)
    if lectura is None:
        return _por_que_no_la_lee(quien, nombre, metodo, recibida)

    datos = evento.tipo is TipoEvento.DATOS
    trama = lectura.trama
    reparada = (lectura.corregidos > 0 and
                armar_trama(trama.seq, trama.tipo, trama.datos, metodo) == enviada)
    if datos and trama.tipo != TipoTrama.DATOS:
        return Decision(FORMATO, f"{quien} la descarta por formato: el TIPO ya no es de datos")
    danada = recibida != enviada
    descartada = datos and (evento.estado is Estado.DESCARTADA or
                            (danada and not reparada and not evento.aceptada_con_error))
    if descartada:
        antes = ("Hamming la corrige, pero " if reparada else
                 f"pasa la verificación ({nombre}) con error, pero " if danada else
                 "llega sin daño, pero ")
        return Decision(FUERA_DE_ORDEN,
                        f"{antes}{quien} la descarta por fuera de orden o repetida")
    if reparada:
        n = distancia_hamming(enviada, recibida)
        return Decision(CORREGIDA, f"Hamming corrige {n} bit{'s' if n != 1 else ''} y "
                                   f"{quien} la acepta")
    if danada:
        causa = ("Hamming corrige mal" if lectura.corregidos else
                 "no hay verificación" if metodo == "ninguno" else f"{nombre} no lo detecta")
        return Decision(CON_ERROR, f"{quien} la acepta con error: {causa}")
    return Decision(CORRECTA, f"{quien} la acepta: llegó igual que salió")


def _por_que_no_la_lee(quien: str, nombre: str, metodo: str, recibida: bytes) -> Decision:
    """En el mismo orden en que revisa ``leer_trama_detalle``: 7E, LEN, CHECK y TIPO."""
    formato = f"{quien} la descarta por formato"
    if len(recibida) < TAM_ENCABEZADO or recibida[0] != INICIO:
        return Decision(FORMATO, f"{formato}: la bandera no es 7E (no llega a mirar el CHECK)")
    m = METODOS[metodo]
    largo = recibida[3]
    tam = m.tamano_check(TAM_ENCABEZADO - 1 + largo)
    if len(recibida) != TAM_ENCABEZADO + largo + tam:
        return Decision(FORMATO, f"{formato}: el LEN no cuadra con el largo de la trama")
    contenido = recibida[1:TAM_ENCABEZADO + largo]
    check = recibida[TAM_ENCABEZADO + largo:]
    cuadra = m.calcular(contenido) == int.from_bytes(check, "big")
    if not cuadra and m.corregir is not None:
        resultado = m.corregir(contenido, check)
        cuadra = resultado is not None and resultado[0][2] == largo
    if not cuadra:
        causa = ("Hamming no puede corregirla" if m.corregir is not None
                 else f"el CHECK no coincide ({nombre} detecta el error)")
        return Decision(CHECK, f"{quien} la descarta: {causa}")
    return Decision(FORMATO, f"{formato}: el TIPO no existe")


# ------------------------------------------------------------------ trama en foco

@dataclass(frozen=True)
class Foco:
    indice: int                   # posición de esa transmisión en la lista de eventos
    evento: Evento                # la transmisión que se ve
    escena: EscenaTrama           # sus bytes enviados y recibidos
    prestado: bool = False        # el evento actual no lleva bytes: se ve otra trama
    vencimiento: E.Vencimiento | None = None   # el evento actual es un temporizador

    @property
    def decision(self) -> Decision:
        d = que_hace(self.escena, self.evento)
        v = self.vencimiento
        if v is None or d.clave != NO_LLEGO:
            return d
        if v.se_rinde:                       # A ya no reenvía: la trama queda abandonada
            return Decision(d.clave, f"{d.texto}: la trama {v.seq} quedó abandonada")
        return Decision(d.clave, f"{d.texto} ({v.reintento_con_nota})")


def indice_en_foco(eventos: list[Evento], k: int) -> int | None:
    """Índice de la transmisión que se ve en el evento ``k`` (1..N; 0 = antes del primero)."""
    if not eventos:
        return None
    if k <= 0:
        return next((i for i, e in enumerate(eventos) if e.enviada is not None), None)
    actual = eventos[k - 1]
    if actual.enviada is not None:
        return k - 1
    previas = [i for i in range(k - 1)
               if eventos[i].tipo is TipoEvento.DATOS and eventos[i].enviada is not None]
    propia = next((i for i in reversed(previas) if eventos[i].seq == actual.seq), None)
    if propia is not None and eventos[propia].recibida is None:
        return propia                                  # se perdió: solo el temporizador la salva
    llegada = next((i for i in reversed(previas) if eventos[i].recibida is not None), None)
    return llegada if llegada is not None else propia


# ------------------------------------------------------------------ la transmisión

class Transmision:
    def __init__(self, semilla: int = SEMILLA) -> None:
        self.semilla = semilla
        self.parametros: Parametros | None = None
        self.resultado: Resultado | None = None
        self.corridas: dict[str, Resultado] = {}      # los 3 modos de ARQ (Comparar)
        self.escala = E.ESCALA_US
        self.t = 0.0                                  # reloj: s de la transmisión
        self.k = 0                                    # número de evento (0 = antes del primero)
        self.reproduciendo = False
        self.saltado = False                          # se llegó con anterior / siguiente
        self.seg_por_marca = E.SEG_POR_MARCA_DEFECTO  # cámara lenta
        self.t_extra = 0.0                            # el modo más lento, con Comparar a la vista
        self.generacion = 0                           # cuántas simulaciones se han cargado
        # animación paso a paso (Hamming o Detección): con la pestaña a la vista, el reloj
        # espera en cada trama de datos dañada mientras corren los 7 pasos
        self.guion: str | None = None
        self.paso = A.PASOS                           # paso que se ve (7: el resultado)
        self.retenido = False                         # el reloj espera a que acaben los pasos
        self._seg_paso = 0.0
        self._duraciones: tuple[float, ...] = ()      # lo que dura cada paso del evento retenido
        self._oyentes: list[Callable[[str], None]] = []
        self._venc_de: Resultado | None = None
        self._venc: dict[int, E.Vencimiento] = {}

    def suscribir(self, oyente: Callable[[str], None]) -> None:
        self._oyentes.append(oyente)

    def _avisar(self, cambio: str) -> None:
        for oyente in self._oyentes:
            oyente(cambio)

    # -------------------------------------------------------------- datos
    def cargar(self, resultado: Resultado, parametros: Parametros | None = None) -> None:
        """Pone una simulación nueva y la reproduce desde el inicio."""
        self.resultado = resultado
        self.parametros = parametros
        self.corridas = {}
        self.escala = E.escala_de(resultado.escenario)
        self.generacion += 1
        self.t, self.k, self.t_extra = 0.0, 0, 0.0
        self.saltado = False
        self._soltar_pasos()
        self.reproduciendo = bool(self.eventos)
        self._avisar(TRANSMISION)

    def regenerar(self, parametros: Parametros) -> None:
        """Simula con los parámetros y la semilla actual, y la carga."""
        self.cargar(simular_parametros(parametros, self.semilla), parametros)

    def nueva_semilla(self) -> int:
        self.semilla += 1
        return self.semilla

    @property
    def eventos(self) -> list[Evento]:
        return [] if self.resultado is None else self.resultado.escenario.eventos

    @property
    def total(self) -> float:
        """Duración de la transmisión (s)."""
        return max((e.t for e in self.eventos), default=0.0)

    @property
    def fin(self) -> float:
        """Hasta dónde corre el reloj."""
        return max(self.total, self.t_extra)

    # -------------------------------------------------------------- reloj
    @property
    def duracion_real(self) -> float:
        """Segundos reales que tarda la reproducción completa con la cámara lenta actual."""
        return E.duracion_reproduccion(self.escala, self.total, self.seg_por_marca)

    def avanzar(self, segundos: float) -> None:
        """Pasan ``segundos`` reales: el reloj corre a la velocidad de la cámara lenta."""
        if not self.reproduciendo:
            return
        if self.retenido:
            self._correr_pasos(segundos)
            return
        velocidad = self.total / self.duracion_real
        t = self.t + segundos * velocidad
        if t >= self.fin - E.EPS:
            t = self.fin
        self.t = t
        k = max(self.k, E.indice_evento(self.resultado.escenario, t))
        cambio = EVENTO if k != self.k else TIEMPO
        self.k = k
        if cambio == EVENTO and self._hay_pasos():
            self.t = self.eventos[k - 1].t              # el reloj se queda en el evento
            self._empezar_pasos()
        self._avisar(cambio)
        if t >= self.fin and not self.retenido:
            self.reproduciendo = False
            self._avisar(REPRODUCCION)

    def ir_a(self, k: int) -> None:
        """Salta al evento ``k`` y se queda en pausa."""
        self.k = max(0, min(k, len(self.eventos)))
        self.t = 0.0 if self.k == 0 else self.eventos[self.k - 1].t
        self.saltado = True
        self._soltar_pasos()
        estaba, self.reproduciendo = self.reproduciendo, False
        self._avisar(EVENTO)
        if estaba:
            self._avisar(REPRODUCCION)

    def anterior(self) -> None:
        self.ir_a(self.k - 1)

    def siguiente(self) -> None:
        self.ir_a(self.k + 1)

    @property
    def terminada(self) -> bool:
        return self.k >= len(self.eventos) and self.t >= self.fin - E.EPS

    def alternar(self) -> None:
        """Pausa o reanuda; al final, repite desde el inicio."""
        if not self.eventos:
            return
        if not self.reproduciendo and self.terminada:
            self.repetir()
            return
        self.reproduciendo = not self.reproduciendo
        if self.reproduciendo:
            self.saltado = False
            if not self.retenido and self._hay_pasos():   # volver a ver el evento paso a paso
                self._empezar_pasos()
                self._avisar(PASO)
        self._avisar(REPRODUCCION)

    def repetir(self) -> None:
        """La misma transmisión desde el inicio."""
        self.t, self.k, self.saltado = 0.0, 0, False
        self._soltar_pasos()
        self.reproduciendo = bool(self.eventos)
        self._avisar(EVENTO)
        self._avisar(REPRODUCCION)

    def poner_camara(self, seg_por_marca: float) -> None:
        self.seg_por_marca = seg_por_marca
        self._avisar(REPRODUCCION)

    def extender(self, t_extra: float) -> None:
        """Alarga el reloj hasta ``t_extra`` (el modo más lento); 0 vuelve a lo normal."""
        self.t_extra = t_extra
        if self.t > self.fin:
            self.t = self.fin
            self._avisar(TIEMPO)

    @property
    def progreso_evento(self) -> float:
        """Cuánto va (0 a 1) del evento actual al siguiente: el barrido del osciloscopio."""
        if self.saltado or self.k >= len(self.eventos):
            return 1.0
        desde = 0.0 if self.k == 0 else self.eventos[self.k - 1].t
        hasta = self.eventos[self.k].t
        if hasta - desde <= E.EPS:
            return 1.0
        return min(max((self.t - desde) / (hasta - desde), 0.0), 1.0)

    # -------------------------------------------------------------- pasos de las animaciones
    @property
    def pasos_activos(self) -> bool:
        return self.guion is not None

    def activar_pasos(self, si: bool, guion: str = HAMMING) -> None:
        """Una pestaña con animación se ve (o ya no): con ella a la vista el reloj espera los
        pasos de su ``guion``."""
        nuevo = guion if si else None
        cambia = nuevo != self.guion
        self.guion = nuevo
        if cambia and self.retenido:
            self._soltar_pasos()
            self._avisar(PASO)

    def _hay_pasos(self) -> bool:
        """El evento actual es una trama de datos que llegó con bits dañados y la animación puede
        analizar. Las demás (ACK, NAK, tramas sin daño) muestran el resultado y el reloj sigue."""
        if self.guion is None or self.k == 0:
            return False
        foco = self.foco()
        if (foco is None or foco.indice != self.k - 1 or foco.evento.tipo is not TipoEvento.DATOS
                or not foco.escena.volteados):
            return False
        e = foco.escena
        return self.guion != HAMMING or bool(H.bloques_de(e.enviada, e.recibida, e.metodo))

    def _empezar_pasos(self) -> None:
        self.retenido, self.paso, self._seg_paso = True, 1, 0.0
        self._duraciones = ()
        if self.guion == DETECCION:
            e = self.foco().escena
            self._duraciones = D.analizar(e.enviada, e.recibida, e.metodo).duraciones

    def _soltar_pasos(self) -> None:
        self.retenido, self.paso, self._seg_paso = False, A.PASOS, 0.0

    def duracion_paso(self, paso: int) -> float:
        """Segundos reales que dura ese paso con la reproducción corriendo."""
        return self._duraciones[paso - 1] if self._duraciones else A.SEG_PASO

    @property
    def progreso_paso(self) -> float:
        """Cuánto va (0 a 1) del paso que se ve: con la reproducción corriendo, lo que lleva; a
        mano o en pausa, el paso ya completo."""
        if not (self.retenido and self.reproduciendo):
            return 1.0
        return min(self._seg_paso / self.duracion_paso(self.paso), 1.0)

    def _correr_pasos(self, segundos: float) -> None:
        self._seg_paso += segundos
        if self._seg_paso < self.duracion_paso(self.paso):
            if self.guion == DETECCION:                 # el progreso dentro del paso se anima
                self._avisar(PASO)
            return
        self._seg_paso = 0.0
        if self.paso < A.PASOS:
            self.paso += 1
        else:
            self.retenido = False                       # acabó: el reloj sigue
            if self.t >= self.fin - E.EPS:
                self.reproduciendo = False
                self._avisar(PASO)
                self._avisar(REPRODUCCION)
                return
        self._avisar(PASO)

    def poner_paso(self, paso: int) -> None:
        """Va al paso ``paso`` (1 a 7) del evento actual, a mano."""
        paso = max(1, min(paso, A.PASOS))
        if paso != self.paso:
            self.paso, self._seg_paso = paso, 0.0
            self._avisar(PASO)

    # -------------------------------------------------------------- foco
    def foco(self) -> Foco | None:
        eventos = self.eventos
        i = indice_en_foco(eventos, self.k)
        if i is None:
            return None
        prestado = self.k > 0 and i != self.k - 1
        venc = self.vencimientos().get(self.k - 1) if self.k > 0 else None
        return Foco(i, eventos[i], E.escena_de_evento(self.resultado.escenario, i), prestado,
                    venc)

    def vencimientos(self) -> dict[int, E.Vencimiento]:
        """Los temporizadores de esta transmisión (se calculan una vez por resultado)."""
        res = self.resultado
        if res is None:
            return {}
        if self._venc_de is not res:
            self._venc_de = res
            self._venc = E.vencimientos(res.escenario, res.max_reintentos, bool(res.caido))
        return self._venc

    # -------------------------------------------------------------- textos
    def encabezado(self) -> str:
        """"Evento N/M · Trama k · A→B · estado"."""
        total = len(self.eventos)
        foco = self.foco()
        if foco is None:
            return f"Evento 0/{total} · Sin tramas"
        partes = [f"Evento {self.k}/{total}"]
        if self.k > 0 and self.eventos[self.k - 1].tipo is TipoEvento.TEMPORIZADOR:
            partes.append(f"Vence el temporizador de la trama {self.eventos[self.k - 1].seq}")
            partes.append("en foco: " + nombre_trama(foco.escena))
        else:
            partes.append(nombre_trama(foco.escena))
        partes.append(foco.escena.sentido)
        if self.k > 0:
            partes.append(estado(foco.escena))
        else:                                  # la tira ya marca el daño que traerá la trama
            partes.append("todavía en camino")
            if foco.escena.volteados:
                partes.append(estado(foco.escena))
        return " · ".join(partes)


def nombre_trama(escena: EscenaTrama) -> str:
    if escena.tipo is TipoEvento.DATOS:
        return f"Trama {escena.seq}" + ("" if escena.primer_envio else " (reenvío)")
    return f"{escena.tipo.value} {escena.seq}"


def estado(escena: EscenaTrama) -> str:
    if escena.recibida is None:
        return "no llegó"
    n = len(escena.volteados)
    if n == 0:
        return "sin bits dañados"
    return f"{n} bit{'s' if n != 1 else ''} dañado{'s' if n != 1 else ''}"
