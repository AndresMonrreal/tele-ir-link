"""Lógica de la pestaña "Enlace", sin Tkinter: geometría del diagrama y estado en un instante.

Solo lee un ``Escenario`` (eventos.py); no sabe si viene de la demo o del ARQ real.

El diagrama mide el tiempo en "marcas" (una por línea de rejilla). Con UTP a 100 m una marca
es 1 µs, pero un medio más lento (infrarrojo) o con más retardo (satélite) necesita otra, así
que ``escala_de`` escoge la marca según el escenario y las funciones de geometría la reciben.
Sin ella usan 1 µs, que es la escala de la maqueta.
"""

from __future__ import annotations

import bisect
import math
from dataclasses import dataclass, replace

from tele_ir_link.arq import MAX_REINTENTOS
from tele_ir_link.canal import MEDIOS
from tele_ir_link.eventos import Escenario, Estado, Evento, TipoEvento
from tele_ir_link.tramas import TipoTrama, armar_trama, leer_trama

ENTREGADA_CON_ERROR = "entregada con error"

NOMBRES_CHECK = {"ninguno": "Sin detección", "vrc": "VRC", "lrc": "LRC",
                 "crc": "CRC", "hamming": "Hamming"}

# --- geometría del diagrama (coordenadas del Canvas de 1112x270)
X_BASE = 64
PX_POR_US = 57.0
US_VISIBLES = 18
Y_A, Y_B = 60, 180
Y_REJ = (36, 218)
EPS = 1e-12

ANCHO_MIN_PX = 5          # una trama muy corta frente a la propagación se dibuja al menos así
TRAMAS_VISIBLES = 12.5    # la vista abarca unas 12 tramas de largo...
IDAS_VUELTAS_VISIBLES = 1.5   # ...o 1.5 idas y vueltas, lo que sea mayor

Punto = tuple[float, float]

_PREFIJOS = ((1.0, "s"), (1e-3, "ms"), (1e-6, "µs"), (1e-9, "ns"))


@dataclass(frozen=True)
class Escala:
    """Qué dura una marca de la rejilla (``unidad_s``) y en qué unidad se rotula."""

    unidad_s: float = 1e-6
    prefijo_s: float = 1e-6      # 1 µs, 1 ms...: la unidad de los números del eje
    sufijo: str = "µs"

    @property
    def por_marca(self) -> int:
        """Cuántas unidades del rótulo vale una marca (1, 2, 5, 10, 20...)."""
        return round(self.unidad_s / self.prefijo_s)

    def marcas(self, t_s: float) -> float:
        """Segundos -> marcas (la unidad en que trabajan x_de_t y desplazamiento)."""
        return t_s / self.unidad_s

    def en_prefijo(self, t_s: float) -> float:
        """Segundos -> número que se escribe junto a la unidad (µs, ms...)."""
        return t_s / self.prefijo_s

    def texto(self, t_s: float) -> str:
        return f"{self.en_prefijo(t_s):.2f} {self.sufijo}"


ESCALA_US = Escala()


def escala_para(visible_s: float) -> Escala:
    """La marca 1-2-5 más chica con la que ``visible_s`` cabe en las ~18 marcas visibles."""
    objetivo = visible_s / US_VISIBLES
    if objetivo <= 0:
        return ESCALA_US
    for exponente in range(-10, 3):
        for base in (1, 2, 5):
            unidad = base * 10.0 ** exponente
            if unidad >= objetivo * (1 - 1e-6):
                prefijo, sufijo = next((p, n) for p, n in _PREFIJOS if unidad >= p * (1 - 1e-9))
                return Escala(unidad, prefijo, sufijo)
    return Escala(100.0, 1.0, "s")


def escala_de(esc: Escenario) -> Escala:
    """Escala del diagrama de un escenario: unas 12 tramas o 1.5 idas y vueltas."""
    medio = MEDIOS[esc.medio]
    largos = [len(e.enviada) for e in esc.eventos if e.enviada is not None]
    tf = medio.tiempo_transmision_s(max(largos) if largos else
                                    len(armar_trama(0, TipoTrama.DATOS, b"", esc.deteccion)))
    tm = tiempos(esc)
    ida_y_vuelta = tf + 2 * tm.tp + tm.ta
    return escala_para(max(TRAMAS_VISIBLES * tf, IDAS_VUELTAS_VISIBLES * ida_y_vuelta))


# Cámara lenta: segundos reales que dura una marca de la rejilla (la 2.ª es la de la maqueta:
# 1 µs de enlace en 0.5 s, o sea × 500 000).
SEG_POR_MARCA = (0.1, 0.5, 1.0, 5.0)
SEG_POR_MARCA_DEFECTO = 0.5
MAX_REPRODUCCION_S = 120.0     # un mensaje largo no tarda más: se acelera


def rotulos_factor(escala: Escala) -> dict[str, float]:
    """Rótulo "× N" de cada velocidad -> segundos reales por marca. N depende de la marca."""
    return {f"× {round(seg / escala.unidad_s):,}".replace(",", " "): seg
            for seg in SEG_POR_MARCA}


def duracion_reproduccion(escala: Escala, t_total_s: float, seg_por_marca: float) -> float:
    """Segundos de reproducción: marcas del escenario por segundos por marca (con tope)."""
    return min(max(escala.marcas(t_total_s) * seg_por_marca, 0.5), MAX_REPRODUCCION_S)


def x_de_t(t_us: float, desplazamiento_us: float = 0.0) -> float:
    """x(t) = 64 + 57 * t (t en marcas, 1 µs en la maqueta); ``desplazamiento_us`` mueve la vista."""
    return X_BASE + PX_POR_US * (t_us - desplazamiento_us)


def desplazamiento(cursor_us: float) -> float:
    """Si el cursor se sale de las 18 marcas visibles, la vista lo sigue."""
    return max(0.0, cursor_us - (US_VISIBLES - 1))


# --- tiempos del canal (de canal.py y tramas.py)

@dataclass(frozen=True)
class Tiempos:
    tp: float   # propagación (s)
    ta: float   # transmisión de un ACK/NAK (s)


def tiempos(esc: Escenario) -> Tiempos:
    medio = MEDIOS[esc.medio]
    ack = len(armar_trama(0, TipoTrama.ACK, b"", esc.deteccion))
    return Tiempos(medio.retardo_propagacion_s(esc.distancia_m), medio.tiempo_transmision_s(ack))


def duracion_trama(esc: Escenario, ev: Evento) -> float:
    """Tf de una trama de DATOS (según los bytes reales que salieron)."""
    return MEDIOS[esc.medio].tiempo_transmision_s(len(ev.enviada))


def duracion_dibujo(esc: Escenario, ev: Evento, escala: Escala = ESCALA_US) -> float:
    """Tf con el que se dibuja la trama: nunca menos de ``ANCHO_MIN_PX`` de ancho."""
    return max(duracion_trama(esc, ev), ANCHO_MIN_PX / PX_POR_US * escala.unidad_s)


def duracion_total(esc: Escenario) -> float:
    return max((e.t for e in esc.eventos), default=0.0)


# --- polígonos

def poligono_datos(ev: Evento, tf: float, tp: float, perdida: bool = False,
                   escala: Escala = ESCALA_US) -> list[Punto]:
    """(x(s),60) (x(s+Tf),60) (x(s+Tf+Tp),180) (x(s+Tp),180); la perdida llega a media altura."""
    s = escala.marcas(ev.t_salida)
    tf, tp = escala.marcas(tf), escala.marcas(tp)
    if perdida:
        y = (Y_A + Y_B) / 2
        return [(x_de_t(s), Y_A), (x_de_t(s + tf), Y_A),
                (x_de_t(s + tf + tp / 2), y), (x_de_t(s + tp / 2), y)]
    return [(x_de_t(s), Y_A), (x_de_t(s + tf), Y_A),
            (x_de_t(s + tf + tp), Y_B), (x_de_t(s + tp), Y_B)]


def recortar_poligono(pts: list[Punto], x: float) -> list[Punto]:
    """Parte del polígono convexo que queda a la izquierda de ``x`` (el cursor)."""
    salida: list[Punto] = []
    n = len(pts)
    for i in range(n):
        a, b = pts[i], pts[(i + 1) % n]
        a_in, b_in = a[0] <= x, b[0] <= x
        if a_in:
            salida.append(a)
        if a_in != b_in:
            k = (x - a[0]) / (b[0] - a[0])
            salida.append((x, a[1] + k * (b[1] - a[1])))
    return salida


def flecha_respuesta(ev: Evento, ta: float, tp: float,
                     escala: Escala = ESCALA_US) -> tuple[Punto, Punto]:
    """De (x(s+Ta),180) a (x(s+Ta+Tp),60)."""
    s, ta, tp = escala.marcas(ev.t_salida), escala.marcas(ta), escala.marcas(tp)
    return (x_de_t(s + ta), Y_B), (x_de_t(s + ta + tp), Y_A)


def recortar_segmento(a: Punto, b: Punto, x: float) -> tuple[Punto, Punto] | None:
    """Parte del segmento a→b a la izquierda de ``x`` (None si no queda nada)."""
    if a[0] > x:
        return None
    if b[0] <= x:
        return a, b
    k = (x - a[0]) / (b[0] - a[0])
    return a, (x, a[1] + k * (b[1] - a[1]))


# --- estado en un instante

def indice_evento(esc: Escenario, t: float) -> int:
    """Cuántos eventos han ocurrido hasta el instante ``t`` (0 = ninguno)."""
    return sum(1 for e in esc.eventos if e.t <= t + EPS)


def retransmisiones(esc: Escenario) -> set[int]:
    """Índices (en la lista) de los envíos de DATOS que repiten una seq ya enviada."""
    vistos: set[int] = set()
    repetidos: set[int] = set()
    envios = sorted((i for i, e in enumerate(esc.eventos) if e.tipo is TipoEvento.DATOS),
                    key=lambda i: esc.eventos[i].t_salida)
    for i in envios:
        seq = esc.eventos[i].seq
        if seq in vistos:
            repetidos.add(i)
        vistos.add(seq)
    return repetidos


def confirmadas(esc: Escenario, t: float) -> set[int]:
    """Fragmentos que A ya sabe confirmados en el instante ``t``.

    Solo cuentan las respuestas que A recibió bien (``Estado.OK``): un ACK perdido o dañado
    no confirma nada. En Retroceda N el ACK es acumulativo. Un NAK ``k`` también confirma todo
    lo anterior (B espera la ``k``, así que ya tiene las demás), pero solo si ``k`` cae en la
    ventana de lo ya enviado: fuera de ella A lo ignora, igual que ``arq``.
    """
    ok: set[int] = set()
    envios = sorted((e.t_salida, e.seq) for e in esc.eventos if e.tipo is TipoEvento.DATOS)
    salidas = [s for s, _ in envios]
    mayor_hasta: list[int] = []                    # mayor seq enviada hasta cada salida
    for _, seq in envios:
        mayor_hasta.append(max(seq, mayor_hasta[-1]) if mayor_hasta else seq)
    for e in esc.eventos:
        if e.estado is not Estado.OK or e.t > t + EPS:
            continue
        if e.tipo is TipoEvento.ACK:
            if esc.modo == "retroceda_n":
                ok.update(range(e.seq + 1))
            else:
                ok.add(e.seq)
        elif e.tipo is TipoEvento.NAK and esc.modo != "rechazo_selectivo":
            base = 0
            while base in ok:
                base += 1
            n = bisect.bisect_right(salidas, e.t + EPS)
            mayor = mayor_hasta[n - 1] if n else -1
            if base <= e.seq <= min(mayor, base + esc.ventana - 1):
                ok.update(range(e.seq))
    return {k for k in ok if k < esc.total}


def entregadas(esc: Escenario, t: float) -> set[int]:
    """Fragmentos que B ya aceptó (DATOS en ``Estado.OK``). En simplex es lo único que se sabe."""
    return {e.seq for e in esc.eventos
            if e.tipo is TipoEvento.DATOS and e.estado is Estado.OK and e.t <= t + EPS}


def con_error(esc: Escenario, t: float) -> list[int]:
    """Fragmentos que B ya aceptó con el contenido alterado (nadie lo detectó), en orden.

    Son las tramas de DATOS marcadas ``aceptada_con_error`` en el ARQ. Una trama dañada que B
    descartó (duplicada, fuera de orden) no cuenta: no es lo que B se quedó.
    """
    return sorted({e.seq for e in esc.eventos
                   if e.tipo is TipoEvento.DATOS and e.aceptada_con_error and e.t <= t + EPS})


def enviados_hasta(esc: Escenario, t: float) -> list[Evento]:
    return [e for e in esc.eventos if e.tipo is TipoEvento.DATOS and e.t_salida <= t + EPS]


def estados_fragmentos(esc: Escenario, t: float, simplex: bool = False) -> list[str]:
    """'confirmada' | 'en vuelo' | 'sin enviar' | 'entregada con error' para cada fragmento.

    'entregada con error': B aceptó la trama pero su contenido no es el que salió de A (la
    verificación no lo detectó). Pesa más que 'confirmada': el ACK existe, pero el dato es malo.
    En simplex nadie confirma: 'entregada' (B la aceptó), 'perdida' (llegó dañada, perdida o
    descartada y no hay otra copia que llegue) o 'en vuelo'.
    """
    enviados = {e.seq for e in enviados_hasta(esc, t)}
    malas = set(con_error(esc, t))
    if simplex:
        buenas = entregadas(esc, t)
        llegadas = {e.seq for e in esc.eventos
                    if e.tipo is TipoEvento.DATOS and e.t <= t + EPS}
        return [ENTREGADA_CON_ERROR if k in malas else "entregada" if k in buenas
                else "perdida" if k in llegadas
                else "en vuelo" if k in enviados else "sin enviar" for k in range(esc.total)]
    conf = confirmadas(esc, t)
    return [ENTREGADA_CON_ERROR if k in malas else "confirmada" if k in conf
            else "en vuelo" if k in enviados else "sin enviar" for k in range(esc.total)]


def ventana_emisor(esc: Escenario, t: float) -> tuple[int, int]:
    """(primero, último) fragmento de la ventana: desde el primero sin confirmar."""
    conf = confirmadas(esc, t)
    base = next((k for k in range(esc.total) if k not in conf), esc.total)
    return base, min(base + esc.ventana, esc.total) - 1


def recibido_simplex(esc: Escenario, t: float) -> tuple[int, int]:
    """(tramas, bytes) que B aceptó hasta ``t`` en un enlace simplex (no hay orden que esperar).

    Cuenta también las aceptadas con error: B se las quedó (ver ``con_error``).
    """
    aceptadas = entregadas(esc, t) | set(con_error(esc, t))
    return len(aceptadas), sum(len(esc.fragmentos[k]) for k in aceptadas)


def bytes_en_b(esc: Escenario, t: float) -> tuple[int, int | None]:
    """(bytes entregados en orden a B, siguiente trama que espera).

    Cuenta lo que B aceptó, también si llegó alterado (ver ``con_error``).
    """
    llegaron = {e.seq for e in esc.eventos
                if e.tipo is TipoEvento.DATOS and e.estado is Estado.OK and e.t <= t + EPS}
    llegaron |= set(con_error(esc, t))
    k = 0
    while k in llegaron:
        k += 1
    n = sum(len(f) for f in esc.fragmentos[:k])
    return n, (k if k < esc.total else None)


def frase_alteradas(seqs: list[int]) -> str:
    """"la trama 1 llegó alterada sin detectarse" (en plural si son varias)."""
    if len(seqs) == 1:
        return f"la trama {seqs[0]} llegó alterada sin detectarse"
    if len(seqs) <= 4:
        lista = ", ".join(str(s) for s in seqs[:-1]) + f" y {seqs[-1]}"
        return f"las tramas {lista} llegaron alteradas sin detectarse"
    return f"{len(seqs)} tramas llegaron alteradas sin detectarse"


def texto_receptor(esc: Escenario, t: float, simplex: bool = False) -> str:
    """La línea bajo "Mensaje fragmentado": lo que B aceptó, incluido lo que llegó alterado."""
    malas = con_error(esc, t)
    total = len(esc.mensaje)
    if simplex:
        tramas, n_bytes = recibido_simplex(esc, t)
        texto = f"B recibió {tramas} de {esc.total} tramas ({n_bytes} de {total} bytes)"
    else:
        entregados, espera = bytes_en_b(esc, t)
        if espera is None:
            texto = (f"B recibió {entregados} de {total} bytes" if malas
                     else f"B ya tiene los {total} bytes del mensaje")
        else:
            texto = f"B ya tiene {entregados} de {total} bytes y espera la trama {espera}"
    if malas:
        texto += f", pero {frase_alteradas(malas)}"
    return texto + "."


def veredicto_mensaje(mensaje: bytes, recibido: bytes, caido: str | None = None
                      ) -> tuple[bool, str]:
    """(¿llegó correcto?, texto del indicador) al terminar la transmisión.

    Compara lo que devolvió ``simular`` con el mensaje original: es la verdad, aunque la
    verificación no haya detectado un error y el emisor crea que todo salió bien.
    """
    if caido:
        return False, "Mensaje incompleto: el enlace cayó"
    if recibido == mensaje:
        return True, "Mensaje correcto"
    if len(recibido) < len(mensaje):
        return False, f"Mensaje incompleto: {len(recibido)} de {len(mensaje)} bytes"
    return False, "Mensaje con errores"


@dataclass(frozen=True)
class Cifras:
    enviadas: int
    utiles: int            # fragmentos confirmados (en simplex: entregados a B)
    total: int
    retrans: int
    danadas: int
    perdidas: int
    no_detectadas: int = 0     # dañadas cuyo CHECK dio bien: B las aceptó
    corregidas: int = 0        # llegaron con bits invertidos y el método las corrigió (Hamming)

    @property
    def eficiencia(self) -> float:
        return self.utiles / self.enviadas if self.enviadas else 0.0


def danada_sin_detectar(esc: Escenario, ev: Evento) -> bool:
    """Una trama de DATOS dañada que pasó la verificación (``tramas.leer_trama`` la acepta).

    Con un método débil (VRC, o ninguno) el ruido puede dejar un CHECK que sigue cuadrando.
    Los ACK y NAK no traen sus bytes en el evento: su descripción ya dice si se detectó.
    """
    return (ev.tipo is TipoEvento.DATOS and ev.estado is Estado.DANADA
            and ev.recibida is not None and leer_trama(ev.recibida, esc.deteccion) is not None)


def corregida_por_hamming(esc: Escenario, ev: Evento) -> bool:
    """Una trama de DATOS que llegó con bits invertidos y el método la corrigió.

    No tiene Estado propio: B la aceptó (no es ``DANADA``) pero lo recibido no es igual a lo
    enviado, y eso solo pasa si el método corrige. Si la corrección falla, la trama es
    ``DANADA`` ("no detectada"), no esto.
    """
    return (ev.tipo is TipoEvento.DATOS and ev.estado is not Estado.DANADA
            and ev.enviada is not None and ev.recibida is not None
            and ev.recibida != ev.enviada)


def cifras(esc: Escenario, t: float, simplex: bool = False) -> Cifras:
    rep = retransmisiones(esc)
    ocurridos = [e for e in esc.eventos if e.t <= t + EPS]
    enviados = [i for i, e in enumerate(esc.eventos)
                if e.tipo is TipoEvento.DATOS and e.t_salida <= t + EPS]
    utiles = len(entregadas(esc, t)) if simplex else len(confirmadas(esc, t))
    return Cifras(
        enviadas=len(enviados), utiles=utiles, total=esc.total,
        retrans=sum(1 for i in enviados if i in rep),
        danadas=sum(1 for e in ocurridos if e.estado is Estado.DANADA),
        perdidas=sum(1 for e in ocurridos if e.estado is Estado.PERDIDA),
        no_detectadas=sum(1 for e in ocurridos if danada_sin_detectar(esc, e)),
        corregidas=sum(1 for e in ocurridos if corregida_por_hamming(esc, e)))


def texto_errores(c: Cifras) -> str:
    partes = []
    if c.danadas:
        texto = f"{c.danadas} dañada{'s' if c.danadas != 1 else ''}"
        if c.no_detectadas:
            texto += f" ({c.no_detectadas} sin detectar)"
        partes.append(texto)
    if c.perdidas:
        partes.append(f"{c.perdidas} perdida{'s' if c.perdidas != 1 else ''}")
    if c.corregidas:
        partes.append(f"{c.corregidas} corregida{'s' if c.corregidas != 1 else ''}")
    return "Errores: " + (" y ".join(partes) if partes else "ninguno")


def grupo_reenvio(esc: Escenario, t: float) -> list[Evento]:
    """Envíos repetidos que ya salieron en el instante ``t`` (para el corchete "Reenvío de…")."""
    rep = retransmisiones(esc)
    return sorted((esc.eventos[i] for i in rep if esc.eventos[i].t_salida <= t + EPS),
                  key=lambda e: e.t_salida)


def frase_reenvio(seqs: list[int]) -> str:
    if len(seqs) == 1:
        return f"Reenvío de {seqs[0]}"
    return "Reenvío de " + ", ".join(str(s) for s in seqs[:-1]) + f" y {seqs[-1]}"


YA_EN_EL_CANAL = "Ya estaba en el canal cuando A se rindió."


@dataclass(frozen=True)
class Aborto:
    """El instante en que A se rinde (en su último temporizador) y por qué trama."""

    t: float
    seq: int
    maximo: int


def aborto(esc: Escenario, maximo: int, caido: bool) -> Aborto | None:
    """None si el enlace no cayó, o si la caída no vino de un temporizador (un NAK)."""
    i = se_rinde_en_temporizador(esc, caido)
    return None if i is None else Aborto(esc.eventos[i].t, esc.eventos[i].seq, maximo)


def ya_estaba_en_el_canal(e: Evento, ab: Aborto | None) -> bool:
    """Una trama o respuesta que salió antes de que A se rindiera y llega después: nadie la
    puede parar, aunque A ya no espere nada."""
    return (ab is not None and e.tipo is not TipoEvento.TEMPORIZADOR
            and e.t_salida < ab.t - EPS and e.t > ab.t + EPS)


def texto_evento(esc: Escenario, k: int, venc: Vencimiento | None = None,
                 ab: Aborto | None = None) -> str:
    """Línea de la reproducción para el evento número ``k`` (1..N); 0 = antes del primero.

    ``venc`` (de ``vencimientos``) añade a un temporizador su número de reintento o, si es el
    último, el aborto. ``ab`` (de ``aborto``) marca lo que ya estaba en el canal cuando A se
    rindió y cierra el último evento con el aborto."""
    texto = _texto_base(esc, k, venc)
    if ab is None or k <= 0:
        return texto
    e = esc.eventos[k - 1]
    if ya_estaba_en_el_canal(e, ab):
        texto += " " + YA_EN_EL_CANAL
    if k == len(esc.eventos) and e.tipo is not TipoEvento.TEMPORIZADOR:
        texto += f" {mensaje_aborto(ab.seq, ab.maximo)}."
    return texto


def descripcion_bitacora(esc: Escenario, i: int, venc: Vencimiento | None,
                         ab: Aborto | None) -> str:
    """"Qué pasó" del evento ``i`` (0..N-1) en la bitácora: la misma frase que la línea del
    evento, para los tres ARQ. La nota del máximo reducido va solo en esa línea."""
    e = esc.eventos[i]
    if e.tipo is TipoEvento.TEMPORIZADOR and venc is not None:
        return texto_evento(esc, i + 1, replace(venc, normal=venc.maximo))
    if ya_estaba_en_el_canal(e, ab):
        return f"{e.descripcion} · ya estaba en el canal cuando A se rindió"
    return e.descripcion


def _texto_base(esc: Escenario, k: int, venc: Vencimiento | None = None) -> str:
    if k <= 0:
        primero = next((e for e in esc.eventos if e.tipo is TipoEvento.DATOS), None)
        return (f"A empieza a enviar la trama {primero.seq}." if primero
                else "Sin eventos.")
    e = esc.eventos[k - 1]
    if e.tipo is TipoEvento.TEMPORIZADOR and venc is not None:
        if venc.se_rinde:
            return (f"Vence el temporizador de la trama {e.seq}. "
                    f"{mensaje_aborto(e.seq, venc.maximo)}.")
        accion = venc.reenvio if venc.reenvio.startswith("reenvía") else f"reenvía {venc.reenvio}"
        return (f"Vence el temporizador de la trama {e.seq} ({venc.reintento_con_nota}). "
                f"A {accion}.")
    if e.tipo is TipoEvento.TEMPORIZADOR:
        return (f"Vence el temporizador de la trama {e.seq}."
                + (f" {e.descripcion}." if e.descripcion else ""))
    nombre = e.tipo.value if e.tipo is not TipoEvento.DATOS else "Trama"
    destino = "B" if e.direccion.name == "A_B" else "A"
    if e.estado is Estado.PERDIDA:
        return f"{nombre} {e.seq} no llega a {destino}. {e.descripcion}."
    return f"{nombre} {e.seq} llega a {destino}. {e.descripcion}."


def etiqueta_anotacion(esc: Escenario, e: Evento, deteccion_nombre: str) -> str | None:
    """Texto bajo la línea B para una trama de DATOS con problemas.

    Una trama dañada puede haber pasado la verificación: entonces no se dice que el CHECK "no
    coincide", porque coincidió.
    """
    if e.estado is Estado.DANADA:
        if danada_sin_detectar(esc, e):
            return f"dañada, {deteccion_nombre} no la detectó"
        if esc.deteccion == "ninguno":
            return "formato inválido"
        return f"{deteccion_nombre} no coincide"
    if e.estado is Estado.OK and corregida_por_hamming(esc, e):
        return "corregida"
    return {Estado.PERDIDA: "perdida", Estado.DESCARTADA: "descartada"}.get(e.estado)


def texto_retroceso(esc: Escenario, seq: int) -> str:
    return f"A retrocede a la {seq}" if esc.modo == "retroceda_n" else f"A reenvía la {seq}"


# --- temporizador y aborto (solo se lee la lista de eventos: arq.py no cambia)

@dataclass(frozen=True)
class Vencimiento:
    """Un temporizador que vence, con lo que la pantalla necesita para explicarlo."""

    indice: int          # posición del evento TEMPORIZADOR en la lista
    seq: int
    t_inicio: float      # s: desde cuándo corría (el envío, o el ACK que lo reinició)
    t_vence: float
    n: int               # el n-ésimo vencimiento de esta trama
    maximo: int          # reintentos que A permite antes de rendirse
    se_rinde: bool       # el último: A no reenvía, abandona la trama
    reenvio: str         # "reenvía la 1" / "desde la 1"
    normal: int = MAX_REINTENTOS   # el máximo de reintentos de siempre (arq.MAX_REINTENTOS)

    @property
    def reintento(self) -> str:
        return f"reintento {self.n} de {self.maximo}"

    @property
    def reducido(self) -> bool:
        return self.maximo != self.normal

    @property
    def nota_maximo(self) -> str:
        """Se dice una vez por pantalla: este caso usa menos reintentos que el resto."""
        return f"máximo reducido para este caso; normal: {self.normal}"

    @property
    def reintento_con_nota(self) -> str:
        return f"{self.reintento}; {self.nota_maximo}" if self.reducido else self.reintento


def frase_reenvio_vencimiento(esc: Escenario, seq: int) -> str:
    """Lo que A reenvía al vencer: la trama, o todo desde ella en Retroceda N."""
    if esc.modo == "retroceda_n" and esc.ventana > 1:
        return f"desde la {seq}"
    return f"reenvía la {seq}"


def _inicio_del_temporizador(esc: Escenario, seq: int, t_vence: float) -> float:
    """Cuándo empezó a correr el temporizador que vence en ``t_vence``.

    Sale con el envío de la trama. En Pare y espere y Retroceda N el de la base se reinicia
    cuando un ACK (o NAK) mueve la base: ese instante pesa más que el envío. Se detecta
    mirando si ``confirmadas`` crece con esa respuesta.
    """
    envios = [e.t_salida for e in esc.eventos
              if e.tipo is TipoEvento.DATOS and e.seq == seq and e.t_salida < t_vence - EPS]
    inicio = max(envios, default=t_vence)
    if esc.modo == "rechazo_selectivo":
        return inicio
    antes = confirmadas(esc, inicio)
    for e in esc.eventos:
        if (e.tipo in (TipoEvento.ACK, TipoEvento.NAK) and e.estado is Estado.OK
                and inicio < e.t <= t_vence + EPS):
            ahora = confirmadas(esc, e.t)
            if ahora != antes:
                antes, inicio = ahora, e.t
    return inicio


def se_rinde_en_temporizador(esc: Escenario, caido: bool) -> int | None:
    """Índice del temporizador en el que A se rinde: el último de un enlace caído, si A no
    volvió a transmitir después (si lo hizo, la caída vino por otro lado: un NAK)."""
    if not caido:
        return None
    indices = [i for i, e in enumerate(esc.eventos) if e.tipo is TipoEvento.TEMPORIZADOR]
    if not indices:
        return None
    t = esc.eventos[indices[-1]].t
    if any(e.tipo is TipoEvento.DATOS and e.t_salida >= t - EPS for e in esc.eventos):
        return None
    return indices[-1]


def vencimientos(esc: Escenario, maximo: int, caido: bool = False) -> dict[int, Vencimiento]:
    """Cada temporizador de la lista (por su índice) con su número de reintento."""
    rinde = se_rinde_en_temporizador(esc, caido)
    cuenta: dict[int, int] = {}
    salida: dict[int, Vencimiento] = {}
    for i, e in enumerate(esc.eventos):
        if e.tipo is not TipoEvento.TEMPORIZADOR:
            continue
        cuenta[e.seq] = n = cuenta.get(e.seq, 0) + 1
        salida[i] = Vencimiento(i, e.seq, _inicio_del_temporizador(esc, e.seq, e.t), e.t,
                                min(n, maximo), maximo, i == rinde,
                                frase_reenvio_vencimiento(esc, e.seq))
    return salida


def rotulos_vencimiento(v: Vencimiento, con_nota: bool = False) -> list[str]:
    """Textos de la marca de un vencimiento, del más completo al más corto: se usa el primero
    que cabe en el diagrama (Rechazo selectivo junta muchos vencimientos)."""
    if v.se_rinde:
        return [f"A se rinde · trama {v.seq} · tras {_reintentos(v.maximo)}",
                f"A se rinde · trama {v.seq}", "A se rinde"]
    largo = ([f"vence · {v.reenvio} · {v.reintento} ({v.nota_maximo})"]
             if con_nota and v.reducido else [])        # la nota va en un solo rótulo
    return largo + [f"vence · {v.reenvio} · {v.reintento}", f"vence · {v.reenvio} ({v.n}/{v.maximo})",
            f"vence {v.n}/{v.maximo}", f"{v.n}/{v.maximo}"]


def carriles_vencimientos(venc: dict[int, Vencimiento]) -> dict[int, int]:
    """Carril (0 = el de abajo) de cada tramo punteado: los que se encimarían en el tiempo
    van en carriles distintos. Con una sola trama a la vez todos quedan en el 0."""
    libres: list[float] = []              # cuándo termina el último tramo de cada carril
    salida: dict[int, int] = {}
    for i, v in sorted(venc.items(), key=lambda kv: (kv[1].t_inicio, kv[0])):
        for c, fin in enumerate(libres):
            if fin <= v.t_inicio + EPS:
                libres[c], salida[i] = v.t_vence, c
                break
        else:
            libres.append(v.t_vence)
            salida[i] = len(libres) - 1
    return salida


def _reintentos(n: int) -> str:
    return f"{n} reintento{'s' if n != 1 else ''}"


def trama_abandonada(esc: Escenario) -> int | None:
    """La trama en la que A se rinde: la del último temporizador; si la caída vino de un NAK,
    la del último evento de DATOS."""
    for e in reversed(esc.eventos):
        if e.tipo is TipoEvento.TEMPORIZADOR:
            return e.seq
    return next((e.seq for e in reversed(esc.eventos) if e.tipo is TipoEvento.DATOS), None)


def mensaje_aborto(seq: int | None, maximo: int) -> str:
    """El aviso de aborto, igual en los tres ARQ: solo cambia la trama que nombra."""
    donde = "" if seq is None else f" la trama {seq}"
    return f"A se rinde:{donde or ' la trama'} no se confirmó tras {_reintentos(maximo)}"


# --- paso a las pestañas de la trama (Ruido, Detección y Hamming)

def evento_para_senal(esc: Escenario, k: int) -> int | None:
    """Índice (en la lista) del envío de DATOS cuya señal se abre desde el evento ``k``.

    Es el primer envío dañado de esa trama si lo hubo; si no, el último que llegó.
    Devuelve None si no hay ninguno con bytes enviados y recibidos.
    """
    if k <= 0:
        return None
    seq = esc.eventos[k - 1].seq
    candidatos = [i for i in range(k) if esc.eventos[i].tipo is TipoEvento.DATOS
                  and esc.eventos[i].seq == seq and esc.eventos[i].enviada is not None
                  and esc.eventos[i].recibida is not None]
    if not candidatos:
        return None
    dañados = [i for i in candidatos if esc.eventos[i].estado is Estado.DANADA
               or corregida_por_hamming(esc, esc.eventos[i])]
    return dañados[0] if dañados else candidatos[-1]


def escena_de_evento(esc: Escenario, i: int, repetidos: set[int] | None = None):
    """EscenaTrama de la transmisión (DATOS, ACK o NAK) número ``i`` de la lista."""
    from tele_ir_link.ui.escena import EscenaTrama

    e = esc.eventos[i]
    return EscenaTrama(
        seq=e.seq, metodo=esc.deteccion, enviada=e.enviada, recibida=e.recibida,
        medio=esc.medio, t_salida_s=e.t_salida,
        primer_envio=i not in (retransmisiones(esc) if repetidos is None else repetidos),
        distancia_m=esc.distancia_m, evento=(i + 1, len(esc.eventos)), tipo=e.tipo)
