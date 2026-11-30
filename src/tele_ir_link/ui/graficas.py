"""Lógica de la pestaña "Gráficas" (temas 5 y 6), sin Tkinter.

Aquí vive todo lo que se puede probar sin ventana: los ejes (escala lineal o logarítmica, marcas
y etiquetas), las series que se dibujan, las marcas verticales (distancia actual, distancia típica,
nivel de ruido de la columna) y los textos que explican cada gráfica. Los datos salen de
``experimentos.py`` (``curva_atenuacion``, ``rango_distancias`` y ``barrido_ruido``); el dibujo
en Canvas está en ``ui/tabs/graficas.py``.

Atenuación: pérdida (dB), S/N (dB) y BER contra la distancia, solo del medio de la columna. El
rango de distancias es el de ``rango_distancias`` ampliado para que la distancia actual siempre
quepa. El eje de la distancia es logarítmico en los medios no guiados; el de la BER, siempre, con
un piso de ``PISO_BER`` (lo que está por debajo se dibuja sobre la base).

Ruido: ``barrido_ruido`` con ruido blanco (``prob_bit``) y de impulso (``prob_rafaga``), una línea
por modo de ARQ. Las probabilidades van de 0 hasta donde los modos empiezan a caerse (con CRC,
alrededor de 0.005 y 0.6) e incluyen el nivel de la columna. El eje es lineal porque incluye el 0.
Simplex se superpone solo en Eficiencia y Entrega: en Tiempo y Rendimiento saldría como el más
rápido porque no espera ACK, y eso enseñaría lo contrario.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from tele_ir_link.arq import MODOS, RETROCEDA_N
from tele_ir_link.canal import MEDIOS, Sentido
from tele_ir_link.experimentos import (
    CORRIDAS_DEFECTO,
    MENSAJE_EXPERIMENTO,
    SerieARQ,
    barrido_ruido,
    curva_atenuacion,
    rango_distancias,
)
from tele_ir_link.ui.parametros import (
    NOMBRES_ARQ,
    NOMBRES_DETECCION,
    Parametros,
    etiqueta_perdida,
    formato_ber,
    formato_db,
    formato_distancia,
    formato_tiempo,
)

CORRIDAS = CORRIDAS_DEFECTO            # corridas promediadas en cada punto del barrido de ruido
TAM_FRAGMENTO = 32                     # el mensaje fijo del experimento: 640 bytes en 20 tramas
VENTANA_MAX = 128                      # tope del rechazo selectivo (como en simulacion.py)
PISO_BER = 1e-12                       # la BER por debajo de esto se dibuja sobre la base
PUNTOS = 60
UMBRAL_PEGADAS = 0.03                  # dos marcas más juntas que esto (de 0 a 1) se fusionan

# De 0 hasta donde los modos empiezan a caerse (con CRC: prob_bit ~0.005 y prob_rafaga ~0.6),
# con un poco más para que se vea la caída. Incluyen los niveles de arq.NIVELES_RUIDO.
PROB_BIT_BASE = (0.0, 0.0005, 0.001, 0.002, 0.003, 0.004, 0.005, 0.006, 0.008)
PROB_RAFAGA_BASE = (0.0, 0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8)

Vista = Literal["tiempo", "rendimiento"]
COLOR_SIMPLEX = "simplex"
SUPERINDICE = str.maketrans("-0123456789", "⁻⁰¹²³⁴⁵⁶⁷⁸⁹")


# ------------------------------------------------------------------------------ ejes

@dataclass(frozen=True)
class Eje:
    """Un eje: de ``minimo`` a ``maximo``, lineal o logarítmico, con sus marcas y etiquetas."""

    minimo: float
    maximo: float
    log: bool
    marcas: tuple[tuple[float, str], ...]      # (valor, etiqueta)
    titulo: str

    def pos(self, valor: float) -> float:
        """Posición de 0 a 1 de un valor en el eje; lo que se sale se pega al borde.

        En un eje logarítmico lo que está por debajo del mínimo (el piso) queda en 0.
        """
        if self.log:
            v = min(max(valor, self.minimo), self.maximo)
            lo, hi = math.log10(self.minimo), math.log10(self.maximo)
            return (math.log10(v) - lo) / (hi - lo)
        v = min(max(valor, self.minimo), self.maximo)
        return (v - self.minimo) / (self.maximo - self.minimo)


def _paso_bonito(rango: float, n: int = 5) -> float:
    """Un paso 1, 2 o 5 por una potencia de 10 que da unas ``n`` marcas en ``rango``."""
    bruto = rango / n
    exponente = math.floor(math.log10(bruto))
    fraccion = bruto / 10 ** exponente
    for m in (1, 2, 5, 10):
        if fraccion <= m:
            return m * 10.0 ** exponente
    return 10.0 ** (exponente + 1)


def formato_numero(valor: float) -> str:
    return f"{valor:g}"


def eje_lineal(minimo: float, maximo: float, titulo: str,
               formato: Callable[[float], str] = formato_numero, ajustar: bool = True) -> Eje:
    """Eje lineal con marcas "bonitas". Con ``ajustar``, los extremos se redondean a esas marcas."""
    if not maximo > minimo:
        maximo = minimo + 1.0
    paso = _paso_bonito(maximo - minimo)
    if ajustar:
        minimo = math.floor(minimo / paso + 1e-9) * paso
        maximo = math.ceil(maximo / paso - 1e-9) * paso
    k0, k1 = math.ceil(minimo / paso - 1e-9), math.floor(maximo / paso + 1e-9)
    valores = [round(k * paso, 12) for k in range(k0, k1 + 1)]
    return Eje(minimo, maximo, False, tuple((v, formato(v)) for v in valores), titulo)


def eje_log(minimo: float, maximo: float, titulo: str,
            formato: Callable[[float], str] = formato_numero, max_marcas: int = 7) -> Eje:
    """Eje logarítmico con una marca por década (cada ``paso`` décadas si son muchas)."""
    if not 0 < minimo < maximo:
        raise ValueError("un eje logarítmico necesita 0 < mínimo < máximo")
    d0, d1 = math.floor(math.log10(minimo) + 1e-9), math.ceil(math.log10(maximo) - 1e-9)
    paso = max(1, math.ceil((d1 - d0 + 1) / max_marcas))
    exponentes = list(range(d0, d1 + 1, paso))
    valores = [10.0 ** e for e in exponentes]
    return Eje(10.0 ** d0, 10.0 ** d1, True, tuple((v, formato(v)) for v in valores), titulo)


def formato_potencia(valor: float) -> str:
    """1e-12 -> "10⁻¹²", 1 -> "1"."""
    e = round(math.log10(valor))
    return "1" if e == 0 else "10" + str(e).translate(SUPERINDICE)


# --------------------------------------------------------------------- series y gráficas

@dataclass(frozen=True)
class Serie:
    nombre: str
    clave: str                                  # modo de ARQ, "simplex" o "medio"
    puntos: tuple[tuple[float, float], ...]     # (x, y) en unidades de los ejes
    punteada: bool = False
    caidas: tuple[int, ...] = ()                # índices de puntos donde algún enlace cayó


@dataclass(frozen=True)
class Marca:
    """Una línea vertical: la distancia actual, la típica o el nivel de ruido de la columna."""

    valor: float
    etiqueta: str
    estilo: Literal["actual", "tipica", "ruido"]


@dataclass(frozen=True)
class Grafica:
    titulo: str
    eje_x: Eje
    eje_y: Eje
    series: tuple[Serie, ...]
    marcas: tuple[Marca, ...]
    texto: str


# ------------------------------------------------------------------------- atenuación

def rango_ampliado(medio: str, distancia_m: float, puntos: int = PUNTOS) -> list[float]:
    """``rango_distancias`` ampliado para que ``distancia_m`` siempre quepa (con un margen).

    Si ya cabe, es exactamente ``rango_distancias``. En guiados (lineal) crece el tope; en no
    guiados (logarítmico) crece el tope o baja el inicio.
    """
    base = rango_distancias(medio, puntos)
    if base[0] <= distancia_m <= base[-1]:
        return base
    if MEDIOS[medio].guiado:
        tope = distancia_m * 1.1
        return [tope * i / (puntos - 1) for i in range(puntos)]
    ini, fin = min(base[0], distancia_m / 1.5), max(base[-1], distancia_m * 1.5)
    razon = (fin / ini) ** (1 / (puntos - 1))
    return [ini * razon ** i for i in range(puntos)]


def _marcas_distancia(eje: Eje, distancia_m: float, tipica_m: float) -> tuple[Marca, ...]:
    actual = f"actual: {formato_distancia(distancia_m)}"
    tipica = f"típica: {formato_distancia(tipica_m)}"
    if abs(eje.pos(distancia_m) - eje.pos(tipica_m)) < UMBRAL_PEGADAS:
        return (Marca(distancia_m, f"actual = típica: {formato_distancia(distancia_m)}",
                      "actual"),)
    return (Marca(distancia_m, actual, "actual"), Marca(tipica_m, tipica, "tipica"))


def _formato_marca_distancia(valor: float) -> str:
    return "0" if valor == 0 else formato_distancia(valor)


def _eje_distancia(distancias: list[float], guiado: bool) -> Eje:
    if guiado:
        return eje_lineal(0.0, distancias[-1], "Distancia", _formato_marca_distancia)
    return eje_log(distancias[0], distancias[-1], "Distancia", formato_distancia)


def _interp(xs: list[float], ys: list[float], x: float) -> float:
    """Valor de la curva en ``x`` (interpolación lineal; solo para los textos)."""
    for i in range(1, len(xs)):
        if x <= xs[i]:
            t = (x - xs[i - 1]) / (xs[i] - xs[i - 1]) if xs[i] != xs[i - 1] else 0.0
            return ys[i - 1] + t * (ys[i] - ys[i - 1])
    return ys[-1]


def graficas_atenuacion(medio: str, distancia_m: float) -> list[Grafica]:
    """Pérdida, S/N y BER contra la distancia, para el medio de la columna."""
    m = MEDIOS[medio]
    curva = curva_atenuacion(medio, rango_ampliado(medio, distancia_m))
    d = curva.distancias_m
    eje_x = _eje_distancia(d, curva.guiado)
    marcas = _marcas_distancia(eje_x, distancia_m, curva.distancia_tipica_m)

    def puntos(ys: list[float]) -> tuple[tuple[float, float], ...]:
        return tuple(zip(d, ys))

    nombre = medio.replace("_", " ")
    perdida_act = m.perdida_db(distancia_m)
    perdida_tip = m.perdida_db(curva.distancia_tipica_m)
    snr_act = m.snr_db(distancia_m)
    snr_tip = m.snr_db(curva.distancia_tipica_m)
    ber_act = m.prob_error_bit(distancia_m)
    ber_tip = m.prob_error_bit(curva.distancia_tipica_m)

    if curva.guiado:
        intro = ""
        forma = ("En un medio guiado la señal se atenúa de forma lineal con la distancia: "
                 f"cada {formato_distancia(curva.distancia_tipica_m)} pierde "
                 f"{formato_db(perdida_tip)}.")
    else:
        decada = m.perdida_db(10 * curva.distancia_tipica_m) - perdida_tip
        intro = ("Medio no guiado: es la pérdida respecto a la distancia de referencia "
                 f"({formato_distancia(m.distancia_ref_m)}), hasta donde vale 0 dB; no es la "
                 "atenuación total. ")
        forma = ("Después crece con el logaritmo de la distancia: cada vez que se multiplica "
                 f"por 10 suma {formato_db(decada)}. Por eso el eje es logarítmico.")
    titulo_perdida = (f"Pérdida de potencia · {nombre}" if curva.guiado
                      else etiqueta_perdida(m))          # el medio ya está en el título del bloque
    perdida = Grafica(
        titulo_perdida, eje_x,
        eje_lineal(0.0, max(curva.perdida_db), "Pérdida (dB)", lambda v: f"{v:g}"),
        (Serie("Pérdida", "medio", puntos(curva.perdida_db)),), marcas,
        f"{intro}A {formato_distancia(distancia_m)} la pérdida es {formato_db(perdida_act)}; a la "
        f"distancia típica ({formato_distancia(curva.distancia_tipica_m)}), "
        f"{formato_db(perdida_tip)}. {forma}")

    lo_snr, hi_snr = min(curva.snr_db), max(curva.snr_db)
    snr = Grafica(
        f"Relación señal a ruido · {nombre}", eje_x,
        eje_lineal(lo_snr, hi_snr, "S/N (dB)"),
        (Serie("S/N", "medio", puntos(curva.snr_db)),), marcas,
        f"S/N es cuánto sobresale la señal del ruido: a {formato_distancia(distancia_m)} vale "
        f"{formato_db(snr_act)} y a la típica, {formato_db(snr_tip)}. Al crecer la distancia la "
        "señal llega más débil y la S/N baja; con S/N negativa el ruido es mayor que la señal.")

    piso_aviso = ""
    if ber_act < PISO_BER:
        piso_aviso = (f" A esta distancia la BER real ({ber_act:.0e}) está bajo el piso y se "
                      "dibuja sobre la base.")
    ber = Grafica(
        f"Tasa de error por bit (BER) · {nombre}", eje_x,
        eje_log(PISO_BER, 1.0, "BER", formato_potencia),
        (Serie("BER", "medio", puntos([max(b, PISO_BER) for b in curva.ber])),), marcas,
        f"A {formato_distancia(distancia_m)} la BER es {formato_ber(ber_act)}; a la típica, "
        f"{formato_ber(ber_tip)}. Eje logarítmico: cada marca vale 10 veces la anterior. Piso de "
        f"{PISO_BER:.0e}: lo que está por debajo (hasta 0) se dibuja sobre la base, porque ahí el "
        f"medio es prácticamente libre de errores.{piso_aviso}")
    return [perdida, snr, ber]


# ------------------------------------------------------------------------------- ruido

@dataclass(frozen=True)
class EntradaRuido:
    """Lo que de la columna cambia el barrido: si es igual, no hace falta recalcular."""

    medio: str
    distancia_m: float
    sentido: Sentido
    metodo: str
    ventana: int
    corridas: int = CORRIDAS

    @classmethod
    def desde(cls, p: Parametros, corridas: int | None = None) -> "EntradaRuido":
        return cls(p.medio, p.distancia_m, p.sentido, p.deteccion,
                   min(max(p.ventana, 1), VENTANA_MAX), CORRIDAS if corridas is None else corridas)


@dataclass(frozen=True)
class ResultadoRuido:
    parametro: str                              # "prob_bit" | "prob_rafaga"
    valores: tuple[float, ...]
    series: dict[str, SerieARQ]                 # por modo de ARQ
    simplex: SerieARQ | None                    # None si la columna ya está en simplex
    entrada: EntradaRuido


def valores_barrido(parametro: str, nivel: float = 0.0) -> tuple[float, ...]:
    """Las probabilidades a barrer: la rejilla base más el nivel de ruido de la columna."""
    base = {"prob_bit": PROB_BIT_BASE, "prob_rafaga": PROB_RAFAGA_BASE}[parametro]
    return tuple(sorted({*base, round(nivel, 12)}))


def nivel_de_columna(p: Parametros, parametro: str) -> float:
    return getattr(p.config_ruido, parametro)


def correr_ruido(entrada: EntradaRuido, parametro: str, valores: tuple[float, ...],
                 cancelado: Callable[[], bool] | None = None,
                 barrido: Callable[..., object] = barrido_ruido) -> ResultadoRuido:
    """Barrido de ruido de cada modo de ARQ (y de simplex si la columna no lo es).

    Llama a ``barrido_ruido`` una vez por modo para poder cancelar entre una llamada y otra
    (``barrido_ruido`` no tiene cancelación). Las semillas no dependen del modo, así que el
    resultado es el mismo que con una sola llamada. Lanza ``InterruptedError`` si ``cancelado()``.
    """
    def una(modo: str, sentido: Sentido) -> SerieARQ:
        if cancelado is not None and cancelado():
            raise InterruptedError("barrido cancelado")
        return barrido(                                   # type: ignore[no-any-return]
            parametro, valores, modos=(modo,), metodo=entrada.metodo, corridas=entrada.corridas,
            mensaje=MENSAJE_EXPERIMENTO, medio=entrada.medio, distancia_m=entrada.distancia_m,
            sentido=sentido, ventana=entrada.ventana, tam_fragmento=TAM_FRAGMENTO,
        ).series[modo]

    series = {modo: una(modo, entrada.sentido) for modo in MODOS}
    simplex = None
    if entrada.sentido is not Sentido.SIMPLEX:
        simplex = una(RETROCEDA_N, Sentido.SIMPLEX)       # sin ACK, todos los modos son iguales
    return ResultadoRuido(parametro, valores, series, simplex, entrada)


def formato_tasa(bytes_por_s: float) -> str:
    for factor, sufijo in ((1e9, "GB/s"), (1e6, "MB/s"), (1e3, "kB/s")):
        if bytes_por_s >= factor:
            return f"{bytes_por_s / factor:.2f} {sufijo}"
    return f"{bytes_por_s:.0f} B/s"


def unidad_tiempo(maximo_s: float) -> tuple[float, str]:
    """(segundos por unidad, nombre) para rotular el eje del tiempo."""
    for factor, sufijo in ((1.0, "s"), (1e-3, "ms"), (1e-6, "µs")):
        if maximo_s >= factor:
            return factor, sufijo
    return 1e-9, "ns"


def unidad_tasa(maximo: float) -> tuple[float, str]:
    for factor, sufijo in ((1e9, "GB/s"), (1e6, "MB/s"), (1e3, "kB/s")):
        if maximo >= factor:
            return factor, sufijo
    return 1.0, "B/s"


def _indice_nivel(valores: tuple[float, ...], nivel: float) -> int:
    return min(range(len(valores)), key=lambda i: abs(valores[i] - nivel))


def _nombre_nivel(nombre: str, valor: float, parametro: str) -> str:
    return f"{nombre} ({parametro} = {valor:g})"


def _nota_caidas(series: dict[str, SerieARQ]) -> bool:
    return any(any(s.fallos) for s in series.values())


def _sin_caidas(s: SerieARQ, i: int) -> bool:
    return s.fallos[i] == 0


def _texto_simplex(simplex: SerieARQ | None) -> str:
    """Eficiencia 1.0 pero no entrega: es lo que hay que ver en las dos gráficas."""
    if simplex is None:
        return ""
    peor = min(simplex.entrega)
    if peor >= 1.0:
        return ("Simplex (gris, punteada) tiene eficiencia 1.0 y aquí todavía entrega todo: con "
                "más ruido dejaría de hacerlo.")
    return ("Simplex (gris, punteada) tiene eficiencia 1.0 pero no entrega: sin ACK ni reenvío "
            f"lo perdido no se recupera (su entrega cae hasta {peor:.0%}).")


def _explicacion_entrega(metodo: str, series: dict[str, SerieARQ]) -> str:
    """Por qué la entrega baja aunque no haya caídas: B aceptó tramas alteradas."""
    sin_caida_pero_mala = any(
        s.entrega[i] < 1.0 and s.fallos[i] == 0 for s in series.values()
        for i in range(len(s.entrega)))
    if not sin_caida_pero_mala:
        return ""
    if metodo == "hamming":
        return ("La entrega baja sin que el enlace caiga: el mensaje llegó completo pero "
                "alterado. Hamming corrige 1 bit por bloque de 7; con 2 bits corrige mal y con "
                "3 puede ni notarlo, y B acepta la trama con error.")
    nombre = NOMBRES_DETECCION.get(metodo, metodo)
    if metodo == "ninguno":
        return ("La entrega baja aunque el enlace no caiga: sin detección B acepta tramas "
                "alteradas.")
    return (f"La entrega baja aunque el enlace no caiga: {nombre} no detecta todos los errores "
            "y B acepta tramas alteradas.")


def _texto_eficiencia(res: ResultadoRuido, i: int, nombre_nivel: str) -> str:
    if res.entrada.sentido is Sentido.SIMPLEX:
        return ("En simplex no hay ACK ni reenvío: los tres modos dan lo mismo y la eficiencia "
                "vale 1.0 aunque el mensaje no llegue completo. Por eso la eficiencia sola "
                "engaña: mira la gráfica de entrega.")
    partes = ["Eficiencia = tramas útiles entre enviadas: 1.0 si no se repite nada. En "
              f"{nombre_nivel}: "
              + ", ".join(f"{NOMBRES_ARQ[m]} {s.eficiencia[i]:.2f}"
                          for m, s in res.series.items()) + "."]
    simplex = _texto_simplex(res.simplex)
    if simplex:
        partes.append(simplex)
    if _nota_caidas(res.series):
        partes.append("La × marca los niveles donde algún enlace cayó (esas corridas cuentan 0).")
    return " ".join(partes)


def _texto_tiempo(res: ResultadoRuido, i: int, vista: Vista, nombre_nivel: str) -> str:
    if vista == "tiempo":
        valor = {m: s.tiempo_total_s[i] for m, s in res.series.items() if _sin_caidas(s, i)}
        formato, mejor_es = formato_tiempo, min
    else:
        valor = {m: s.throughput_Bps[i] for m, s in res.series.items() if _sin_caidas(s, i)}
        formato, mejor_es = formato_tasa, max
    if len(valor) < 2:
        return (f"En {nombre_nivel} algún enlace cayó, así que el tiempo de esas corridas no es "
                "comparable.")
    mejor = mejor_es(valor, key=valor.get)
    peor = (max if mejor_es is min else min)(valor, key=valor.get)
    a, b = valor[mejor], valor[peor]
    veces = (b / a if mejor_es is min else a / b) if a and b else 0.0
    eficiencia = {m: res.series[m].eficiencia[i] for m in valor}
    cierre = ""
    if peor == "pare_espera" and eficiencia["pare_espera"] >= min(eficiencia.values()) - 0.05:
        cierre = (" Su eficiencia no lo delata: pare y espere manda una trama y espera su ACK, "
                  "así que puede repetir poco y aun así tardar más.")
    cola = ("Simplex no aparece aquí: como no espera ACK sería el más rápido sin haber "
            "entregado nada.")
    caidas = (" Una corrida caída cuenta solo hasta que cayó: esos puntos (×) no son "
              "comparables." if _nota_caidas(res.series) else "")
    return (f"En {nombre_nivel}: {NOMBRES_ARQ[peor]} es el más lento ({formato(b)}, "
            f"{veces:.1f} veces lo de {NOMBRES_ARQ[mejor]}, {formato(a)}), con eficiencia "
            f"{eficiencia[peor]:.2f} frente a {eficiencia[mejor]:.2f}.{cierre}{caidas} {cola}")


def _texto_entrega(res: ResultadoRuido, i: int, nombre_nivel: str) -> str:
    partes = [f"Entrega correcta = corridas (de {res.entrada.corridas}) en que el mensaje llegó "
              f"completo y sin errores. En {nombre_nivel}: "
              + ", ".join(f"{NOMBRES_ARQ[m]} {s.entrega[i]:.0%}" for m, s in res.series.items())
              + "."]
    simplex = _texto_simplex(res.simplex)
    if simplex:
        partes.append(simplex)
    explicacion = _explicacion_entrega(res.entrada.metodo, res.series)
    if explicacion:
        partes.append(explicacion)
        if res.valores[0] == 0.0 and any(s.entrega[0] < 1.0 for s in res.series.values()):
            partes.append("Aun sin ruido añadido el medio aporta el suyo.")
    if _nota_caidas(res.series):
        partes.append("La × marca los niveles donde algún enlace cayó.")
    return " ".join(partes)


def graficas_ruido(res: ResultadoRuido, nivel: float, nombre_ruido: str,
                   vista: Vista = "tiempo") -> list[Grafica]:
    """Eficiencia, tiempo total (o rendimiento) y entrega contra la probabilidad de ruido."""
    parametro = res.parametro
    titulo_ruido = ("Ruido blanco (prob_bit)" if parametro == "prob_bit"
                    else "Ruido de impulso (prob_rafaga)")
    eje_x = eje_lineal(0.0, res.valores[-1], parametro, ajustar=False)
    marcas = (Marca(nivel, f"columna: {nombre_ruido}", "ruido"),)
    i = _indice_nivel(res.valores, nivel)
    nombre_nivel = f"el nivel de la columna ({parametro} = {res.valores[i]:g})"

    def serie(modo: str, s: SerieARQ, ys: list[float]) -> Serie:
        return Serie(NOMBRES_ARQ.get(modo, "Simplex"), modo,
                     tuple(zip(res.valores, ys)), punteada=modo == COLOR_SIMPLEX,
                     caidas=tuple(k for k, f in enumerate(s.fallos) if f))

    efi = [serie(m, s, s.eficiencia) for m, s in res.series.items()]
    ent = [serie(m, s, s.entrega) for m, s in res.series.items()]
    if res.simplex is not None:
        efi.append(serie(COLOR_SIMPLEX, res.simplex, res.simplex.eficiencia))
        ent.append(serie(COLOR_SIMPLEX, res.simplex, res.simplex.entrega))

    def eje_unidad(titulo: str) -> Eje:
        return eje_lineal(0.0, 1.0, titulo, lambda v: f"{v:g}")

    if vista == "tiempo":
        maximo = max(max(s.tiempo_total_s) for s in res.series.values())
        factor, sufijo = unidad_tiempo(maximo)
        ys = {m: [t / factor for t in s.tiempo_total_s] for m, s in res.series.items()}
        titulo_medio, eje_medio = "Tiempo total", eje_lineal(0.0, maximo / factor,
                                                             f"Tiempo total ({sufijo})")
    else:
        maximo = max(max(s.throughput_Bps) for s in res.series.values())
        factor, sufijo = unidad_tasa(maximo)
        ys = {m: [t / factor for t in s.throughput_Bps] for m, s in res.series.items()}
        titulo_medio, eje_medio = "Rendimiento", eje_lineal(0.0, maximo / factor,
                                                            f"Rendimiento ({sufijo})")
    medio = tuple(serie(m, s, ys[m]) for m, s in res.series.items())

    return [
        Grafica(f"{titulo_ruido} · Eficiencia", eje_x, eje_unidad("Eficiencia"), tuple(efi),
                marcas, _texto_eficiencia(res, i, nombre_nivel)),
        Grafica(f"{titulo_ruido} · {titulo_medio}", eje_x, eje_medio, medio, marcas,
                _texto_tiempo(res, i, vista, nombre_nivel)),
        Grafica(f"{titulo_ruido} · Entrega correcta", eje_x, eje_unidad("Entrega correcta"),
                tuple(ent), marcas, _texto_entrega(res, i, nombre_nivel)),
    ]


def nota_corridas(entrada: EntradaRuido) -> str:
    """El pie de la pestaña: de cuántas corridas sale cada punto y con qué mensaje."""
    n_bytes = len(MENSAJE_EXPERIMENTO)
    return (f"Cada punto de las gráficas de ruido es el promedio de {entrada.corridas} corridas "
            f"con distintas semillas. Mensaje de prueba fijo de {n_bytes} bytes en "
            f"{-(-n_bytes // TAM_FRAGMENTO)} tramas de {TAM_FRAGMENTO} bytes; medio, distancia, "
            "sentido, detección y ventana son los de la columna. El ruido propio del medio se "
            "suma al que se barre.")
