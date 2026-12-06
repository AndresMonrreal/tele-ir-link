"""Los 7 pasos de la animación de Hamming (7,4) y la diana de distancia. Sin Tkinter.

Todo sale de un ``hamming_pasos.Pasos`` (la palabra que armó A y la que llegó a B): aquí solo
se decide qué se ve en cada paso y qué dice la línea de texto.
"""

from __future__ import annotations

from dataclasses import dataclass

from tele_ir_link.ui import hamming_pasos as H

PASOS = 7
SEG_PASO = 1.4                      # lo que dura cada paso con la reproducción corriendo
NOMBRES = ("Datos", "Cada k", "Viaja", "Daño", "Revisa", "Síndrome", "Corrige")
CIRCULOS = ("k1", "k2", "k3")
DATOS = ("b4", "b3", "b2", "b1")
KS = ("k3", "k2", "k1")
# en qué círculos está cada bit: la zona del diagrama de Venn donde se dibuja
ZONAS = {n: tuple(k for k in CIRCULOS if n == k or n in H.SUMAS[k]) for n in H.ETIQUETAS}


def valor(bits: tuple[int, ...], nombre: str) -> int:
    return bits[H.columna(nombre)]


def _lista(nombres: list[str]) -> str:
    if len(nombres) <= 1:
        return "".join(nombres)
    return ", ".join(nombres[:-1]) + " y " + nombres[-1]


def paridad_del_circulo(bits: tuple[int, ...], k: str) -> int:
    """Suma módulo 2 de los bits que caen dentro del círculo ``k`` (0: cantidad par de unos)."""
    return sum(valor(bits, n) for n in H.ETIQUETAS if k in ZONAS[n]) % 2


@dataclass(frozen=True)
class Vista:
    paso: int
    bits: dict[str, int | None]            # lo que muestra cada zona (None: todavía vacía)
    rojos: frozenset[str]                  # bits dañados (o mal corregidos, en el último paso)
    verdes: frozenset[str]                 # bit bien corregido
    circulos: dict[str, str | None]        # "ok" / "mal" tras la revisión de B
    calculando: bool                       # los círculos están sumando (paso 2)
    viaja: bool                            # la palabra va por el canal (paso 3)
    sindrome: tuple[int, ...] | None       # k3 k2 k1 de los círculos rojos (desde el paso 6)
    senalado: str | None                   # el bit que el síndrome señala
    corregido: str | None                  # el bit que B invierte (paso 7)
    texto: str


def vista(p: H.Pasos, paso: int) -> Vista:
    """Lo que se ve en el paso ``paso`` (1 a 7)."""
    paso = max(1, min(paso, PASOS))
    nombre_en = {pos: n for n, pos in zip(H.ETIQUETAS, H.POSICIONES)}
    danados = frozenset(nombre_en[q] for q in p.invertidas)
    palabra = p.recibida if paso >= 4 else p.enviada
    if paso == 7:
        palabra = p.corregida
    bits: dict[str, int | None] = {n: valor(palabra, n) for n in H.ETIQUETAS}
    if paso == 1:
        bits.update({k: None for k in CIRCULOS})
    rojos: frozenset[str] = danados if 4 <= paso <= 6 else frozenset()
    verdes: frozenset[str] = frozenset()
    circulos: dict[str, str | None] = {k: None for k in CIRCULOS}
    if paso >= 5:                       # en el último paso, con la palabra que B ya corrigió
        revisada = p.corregida if paso == 7 else p.recibida
        circulos = {k: "mal" if paridad_del_circulo(revisada, k) else "ok" for k in CIRCULOS}
    sindrome = p.xor if paso >= 6 else None
    pos = p.posicion
    senalado = nombre_en[pos] if pos and paso >= 6 else None
    corregido = senalado if paso == 7 else None

    sent = p.dato(p.enviada)
    if paso == 1:
        texto = (f"A coloca los 4 bits de datos, {sent}, en las zonas b4 b3 b2 b1 del diagrama; "
                 "las k siguen vacías.")
    elif paso == 2:
        valores = ", ".join(f"{s.constante} = {s.resultado}" for s in p.emisor)
        texto = (f"Cada círculo calcula su k para quedar con una cantidad par de unos: "
                 f"{valores}.")
    elif paso == 3:
        texto = (f"La palabra {''.join(map(str, p.enviada))} (b4 b3 b2 k3 b1 k2 k1) sale de A "
                 "y viaja por el canal.")
    elif paso == 4:
        if not danados:
            texto = "Llegó igual que salió: ningún bit dañado."
        else:
            n = len(danados)
            lugares = list(reversed(p.invertidas))
            texto = (f"Llegó con {n} bit{'s' if n != 1 else ''} dañado{'s' if n != 1 else ''}: "
                     f"{_lista([nombre_en[q] for q in lugares])} "
                     f"(posici{'ones' if n != 1 else 'ón'} {_lista([str(q) for q in lugares])}).")
    elif paso == 5:
        mal = [k for k in CIRCULOS if circulos[k] == "mal"]
        if not mal:
            texto = "B revisa los tres círculos: todos cuadran (cantidad par de unos, en verde)."
        else:
            bien = [k for k in CIRCULOS if circulos[k] == "ok"]
            texto = (f"B revisa cada círculo: {_lista(mal)} no "
                     f"{'cuadra' if len(mal) == 1 else 'cuadran'} (cantidad impar, en rojo)"
                     + (f"; {_lista(bien)} sí." if bien else "."))
    elif paso == 6:
        rojos_k = [k for k in KS if circulos[k] == "mal"]
        binario = "".join(map(str, p.xor))
        if not pos:
            texto = "Ningún círculo en rojo: síndrome 000, B cree que no hay error."
        else:
            uno = len(rojos_k) == 1
            texto = (f"{'El rojo es' if uno else 'Los rojos son'} {_lista(rojos_k)}: síndrome "
                     f"{binario} = {pos}, {'señala' if uno else 'señalan'} la posición {pos} "
                     f"({nombre_en[pos]}).")
    else:
        escogido = "".join(str(b) for b in (valor(p.corregida, n) for n in DATOS))
        if p.estado == "sin error":
            texto = f"No hay nada que corregir: B entrega {escogido}, igual que A."
        elif p.estado == "no lo nota":
            texto = (f"Ningún círculo se enciende: lo que llegó es otra palabra válida y B no "
                     f"cambia nada. Entrega {escogido}; A mandó {sent}.")
        elif p.estado == "corrige":
            texto = f"B invierte {nombre_en[pos]} y entrega {escogido}: es lo que mandó A."
        else:
            texto = (f"B invierte {nombre_en[pos]}, que "
                     f"{'estaba bien' if pos not in p.invertidas else 'sí estaba dañado'}, "
                     f"y entrega {escogido}; A mandó {sent}. Corrige el bit equivocado, "
                     "sin avisar.")
        mal_final = frozenset(n for n in H.ETIQUETAS if valor(p.corregida, n) != valor(p.enviada, n))
        rojos = mal_final
        if senalado is not None and senalado in danados:
            verdes = frozenset({senalado}) - mal_final
    return Vista(paso, bits, rojos, verdes, circulos, paso == 2, paso == 3, sindrome,
                 senalado, corregido, texto)


# ------------------------------------------------------------------ la diana

@dataclass(frozen=True)
class PuntoDiana:
    dato: str                             # los 4 bits de datos de esa palabra válida
    palabra: tuple[int, ...]
    d: int                                # a cuántos bits está de la palabra recibida
    mando: bool                           # es la que mandó A
    elige: bool                           # es la que elige B tras corregir


@dataclass(frozen=True)
class Diana:
    centro: tuple[int, ...]               # la palabra recibida
    anillos: dict[int, list[PuntoDiana]]  # distancia -> las palabras válidas a esa distancia

    @property
    def puntos(self) -> list[PuntoDiana]:
        return [pt for d in sorted(self.anillos) for pt in self.anillos[d]]

    @property
    def mando(self) -> PuntoDiana:
        return next(pt for pt in self.puntos if pt.mando)

    @property
    def elige(self) -> PuntoDiana:
        return next(pt for pt in self.puntos if pt.elige)


def diana(p: H.Pasos) -> Diana:
    """Las 16 palabras válidas en anillos según su distancia a la palabra recibida.

    Hamming (7,4) es perfecto: toda palabra recibida está a 0 o 1 bit de exactamente una válida,
    y esa es la que elige B al corregir.
    """
    anillos: dict[int, list[PuntoDiana]] = {}
    for dato, palabra in H.palabras():
        pt = PuntoDiana(dato, palabra, H.distancia(p.recibida, palabra),
                        palabra == p.enviada, palabra == p.corregida)
        anillos.setdefault(pt.d, []).append(pt)
    return Diana(p.recibida, anillos)
