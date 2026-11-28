"""Lógica de la pestaña "Enlace", sin Tkinter: geometría del diagrama y estado en un instante.

Solo lee un ``Escenario`` (eventos.py); no sabe si viene de la demo o del ARQ real.
"""

from __future__ import annotations

from dataclasses import dataclass

from tele_ir_link.canal import MEDIOS
from tele_ir_link.tramas import TipoTrama, armar_trama
from tele_ir_link.eventos import Escenario, Estado, Evento, TipoEvento

# --- geometría del diagrama (coordenadas del Canvas de 1112x270)
X_BASE = 64
PX_POR_US = 57.0
US_VISIBLES = 18
Y_A, Y_B = 60, 180
Y_REJ = (36, 218)
EPS = 1e-12

Punto = tuple[float, float]


def x_de_t(t_us: float, desplazamiento_us: float = 0.0) -> float:
    """x(t) = 64 + 57 * t (t en µs); ``desplazamiento_us`` mueve la vista."""
    return X_BASE + PX_POR_US * (t_us - desplazamiento_us)


def desplazamiento(cursor_us: float) -> float:
    """Si el cursor se sale de los 18 µs visibles, la vista lo sigue."""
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


def duracion_total(esc: Escenario) -> float:
    return max((e.t for e in esc.eventos), default=0.0)


# --- polígonos

def poligono_datos(ev: Evento, tf: float, tp: float, perdida: bool = False) -> list[Punto]:
    """(x(s),60) (x(s+Tf),60) (x(s+Tf+Tp),180) (x(s+Tp),180); la perdida llega a media altura."""
    s = ev.t_salida * 1e6
    tf, tp = tf * 1e6, tp * 1e6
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


def flecha_respuesta(ev: Evento, ta: float, tp: float) -> tuple[Punto, Punto]:
    """De (x(s+Ta),180) a (x(s+Ta+Tp),60)."""
    s, ta, tp = ev.t_salida * 1e6, ta * 1e6, tp * 1e6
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
    """Fragmentos confirmados por ACK ya recibidos por A (acumulativo en Retroceda N)."""
    ok: set[int] = set()
    for e in esc.eventos:
        if e.tipo is TipoEvento.ACK and e.t <= t + EPS:
            if esc.modo == "retroceda_n":
                ok.update(range(e.seq + 1))
            else:
                ok.add(e.seq)
    return {k for k in ok if k < esc.total}


def enviados_hasta(esc: Escenario, t: float) -> list[Evento]:
    return [e for e in esc.eventos if e.tipo is TipoEvento.DATOS and e.t_salida <= t + EPS]


def estados_fragmentos(esc: Escenario, t: float) -> list[str]:
    """'confirmada' | 'en vuelo' | 'sin enviar' para cada fragmento."""
    conf = confirmadas(esc, t)
    enviados = {e.seq for e in enviados_hasta(esc, t)}
    return ["confirmada" if k in conf else "en vuelo" if k in enviados else "sin enviar"
            for k in range(esc.total)]


def ventana_emisor(esc: Escenario, t: float) -> tuple[int, int]:
    """(primero, último) fragmento de la ventana: desde el primero sin confirmar."""
    conf = confirmadas(esc, t)
    base = next((k for k in range(esc.total) if k not in conf), esc.total)
    return base, min(base + esc.ventana, esc.total) - 1


def bytes_en_b(esc: Escenario, t: float) -> tuple[int, int | None]:
    """(bytes entregados en orden a B, siguiente trama que espera)."""
    llegaron = {e.seq for e in esc.eventos
                if e.tipo is TipoEvento.DATOS and e.estado is Estado.OK and e.t <= t + EPS}
    k = 0
    while k in llegaron:
        k += 1
    n = sum(len(f) for f in esc.fragmentos[:k])
    return n, (k if k < esc.total else None)


@dataclass(frozen=True)
class Cifras:
    enviadas: int
    utiles: int            # fragmentos confirmados
    total: int
    retrans: int
    danadas: int
    perdidas: int

    @property
    def eficiencia(self) -> float:
        return self.utiles / self.enviadas if self.enviadas else 0.0


def cifras(esc: Escenario, t: float) -> Cifras:
    rep = retransmisiones(esc)
    ocurridos = [e for e in esc.eventos if e.t <= t + EPS]
    enviados = [i for i, e in enumerate(esc.eventos)
                if e.tipo is TipoEvento.DATOS and e.t_salida <= t + EPS]
    return Cifras(
        enviadas=len(enviados), utiles=len(confirmadas(esc, t)), total=esc.total,
        retrans=sum(1 for i in enviados if i in rep),
        danadas=sum(1 for e in ocurridos if e.estado is Estado.DANADA),
        perdidas=sum(1 for e in ocurridos if e.estado is Estado.PERDIDA))


def texto_errores(c: Cifras) -> str:
    partes = []
    if c.danadas:
        partes.append(f"{c.danadas} dañada{'s' if c.danadas != 1 else ''}")
    if c.perdidas:
        partes.append(f"{c.perdidas} perdida{'s' if c.perdidas != 1 else ''}")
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


def texto_evento(esc: Escenario, k: int) -> str:
    """Línea de la reproducción para el evento número ``k`` (1..N); 0 = antes del primero."""
    if k <= 0:
        primero = next((e for e in esc.eventos if e.tipo is TipoEvento.DATOS), None)
        return (f"A empieza a enviar la trama {primero.seq}." if primero
                else "Sin eventos.")
    e = esc.eventos[k - 1]
    if e.tipo is TipoEvento.TEMPORIZADOR:
        return (f"Vence el temporizador de la trama {e.seq}."
                + (f" {e.descripcion}." if e.descripcion else ""))
    nombre = e.tipo.value if e.tipo is not TipoEvento.DATOS else "Trama"
    if e.estado is Estado.PERDIDA:
        return f"{nombre} {e.seq} no llega a B. {e.descripcion}."
    destino = "B" if e.direccion.name == "A_B" else "A"
    return f"{nombre} {e.seq} llega a {destino}. {e.descripcion}."


def etiqueta_anotacion(esc: Escenario, e: Evento, deteccion_nombre: str) -> str | None:
    """Texto bajo la línea B para una trama de DATOS con problemas."""
    return {Estado.DANADA: f"{deteccion_nombre} no coincide", Estado.PERDIDA: "perdida",
            Estado.DESCARTADA: "descartada"}.get(e.estado)


def texto_retroceso(esc: Escenario, seq: int) -> str:
    return f"A retrocede a la {seq}" if esc.modo == "retroceda_n" else f"A reenvía la {seq}"


# --- enlace a "Señal y errores"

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
    dañados = [i for i in candidatos if esc.eventos[i].estado is Estado.DANADA]
    return dañados[0] if dañados else candidatos[-1]


def escena_de_evento(esc: Escenario, i: int):
    """EscenaTrama (para "Señal y errores") del envío de DATOS número ``i`` de la lista."""
    from tele_ir_link.ui.escena import EscenaTrama

    e = esc.eventos[i]
    return EscenaTrama(
        seq=e.seq, metodo=esc.deteccion, enviada=e.enviada, recibida=e.recibida,
        medio=esc.medio, t_salida_s=e.t_salida, primer_envio=i not in retransmisiones(esc),
        distancia_m=esc.distancia_m, evento=(i + 1, len(esc.eventos)))
