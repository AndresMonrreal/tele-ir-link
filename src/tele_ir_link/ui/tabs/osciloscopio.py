"""Osciloscopio reutilizable (señal ilustrativa) y reproductor con after().

Lo usan "Señal y errores" (16 bits, 3 trazas) y "Asíncrona vs síncrona" (n bits, 2 trazas).
La lógica de la señal vive en ui/senal.py; aquí solo se dibuja.
"""

from __future__ import annotations

import time
import tkinter as tk
from bisect import bisect_right
from dataclasses import dataclass, field
from typing import Callable

from tele_ir_link.ui import senal, theme

FRAME_MS = 16


@dataclass(frozen=True)
class Geometria:
    """Dónde se dibuja cada cosa dentro del Canvas (px)."""

    n_bits: int = 16
    x0: float = 120
    x1: float = 1096
    cy: tuple[int, ...] = (150, 262, 374)   # A envía, [llega a B], B interpreta
    amp: float = 24
    rej: tuple[int, int] = (102, 432)
    y_env: int = 112                        # dígitos enviados
    y_rec: int = 419                        # dígitos leídos
    y_eje: int = 448
    con_ruido: bool = True                  # con la traza intermedia "Llega a B"

    @property
    def ancho_bit(self) -> float:
        return (self.x1 - self.x0) / self.n_bits


GEOM_ERRORES = Geometria()
GEOM_ASINCRONA = Geometria(cy=(138, 206), amp=20, rej=(102, 246), y_rec=233, y_eje=262,
                           con_ruido=False)


@dataclass
class Rotulo:
    """Texto sobre un bit (inicio, D0, paridad, parada, reposo…)."""

    texto: str
    color: str
    ilustrativo: bool = False


@dataclass
class DatosOsc:
    env: list[int]
    rec: list[int]
    perfil: senal.Perfil
    t_bit: float
    vol: list[int] = field(default_factory=list)        # bits invertidos (índices del tramo)
    zona: tuple[int, int] | None = None                 # ráfaga (índices del tramo)
    muestras: list[float] | None = None                 # señal de "Llega a B"
    rotulos: list[Rotulo] | None = None


class Osciloscopio:
    def __init__(self, cv: tk.Canvas, fuentes: theme.Fuentes) -> None:
        self.cv = cv
        self.f = fuentes
        self.g = GEOM_ERRORES
        self.d: DatosOsc | None = None
        self._bits_hechos = 0

    # ------------------------------------------------------------------ geometría
    def x_bit(self, t_bits: float) -> float:
        return self.g.x0 + self.g.ancho_bit * t_bits

    def bit_en(self, x: float, y: float) -> int | None:
        """Índice del bit bajo un clic dentro de la rejilla, o None."""
        if not (self.g.rej[0] <= y <= self.g.rej[1] and self.g.x0 <= x < self.g.x1):
            return None
        return int((x - self.g.x0) // self.g.ancho_bit)

    def _y(self, valor: float, fila: int) -> float:
        return senal.y_de_nivel(valor, self.d.perfil, self.g.cy[fila], self.g.amp)

    # ------------------------------------------------------------------ dibujo estático
    def dibujar(self, d: DatosOsc, g: Geometria) -> None:
        """Dibuja rejilla, eje, etiquetas y prepara las trazas (se revelan con pintar())."""
        self.d, self.g = d, g
        cv, f = self.cv, self.f
        perfil = d.perfil
        n = g.n_bits
        ultima = len(g.cy) - 1

        for k in range(n + 1):
            cv.create_line(self.x_bit(k), g.rej[0], self.x_bit(k), g.rej[1],
                           fill=theme.OSC_REJILLA)
        marcas, unidad = senal.etiquetas_eje(n * d.t_bit, n // 2)
        for k, txt in enumerate(marcas):
            x = self.x_bit(2 * k)
            if k == len(marcas) - 1:
                cv.create_text(g.x1 + 3, g.y_eje, text=f"{txt} {unidad}", anchor="e",
                               fill=theme.OSC_TENUE, font=f.etiqueta)
            else:
                cv.create_text(x, g.y_eje, text=txt, fill=theme.OSC_TENUE, font=f.etiqueta)

        if d.rotulos:
            self._rotulos(d.rotulos)

        sub_a = "señal limpia" if perfil.eje == "tensión" else "señal limpia\nintensidad de luz"
        cv.create_text(16, g.cy[0] - 8, text="A envía", anchor="w", fill=theme.OSC_ENVIA,
                       font=f.cuerpo_medio)
        cv.create_text(16, g.cy[0] + 8, text=sub_a, anchor="nw", fill=theme.OSC_TENUE,
                       font=f.etiqueta)
        if g.con_ruido:
            cv.create_text(16, g.cy[1] - 8, text="Llega a B", anchor="w",
                           fill=theme.OSC_CANAL, font=f.cuerpo_medio)
            cv.create_text(16, g.cy[1] + 8, anchor="nw", fill=theme.OSC_TENUE, font=f.etiqueta,
                           text=f"con ruido\nseñal ilustrativa\n{perfil.umbral_txt}")
        cv.create_text(16, g.cy[ultima] - 8, text="B interpreta", anchor="w",
                       fill=theme.OSC_RECIBE, font=f.cuerpo_medio)
        cv.create_text(16, g.cy[ultima] + 8, text="bits leídos", anchor="nw",
                       fill=theme.OSC_TENUE, font=f.etiqueta)

        if d.zona and g.con_ruido:
            ini, fin = d.zona
            xa, xb = self.x_bit(ini), self.x_bit(fin + 1)
            cv.create_rectangle(xa, g.cy[1] - 56, xb, g.cy[1] + 58, fill=theme.OSC_RAFAGA,
                                outline="")
            cv.create_text(xb - 8, g.cy[1] - 45, text="ruido impulsivo", anchor="e",
                           fill=theme.OSC_ERROR, font=f.etiqueta)
        if g.con_ruido:
            yu = senal.y_de_nivel(senal.umbral(perfil), perfil, g.cy[1], g.amp)
            cv.create_line(g.x0, yu, g.x1, yu, fill=theme.OSC_TENUE, dash=(3, 4))

        # trazas completas (se recortan según el progreso)
        y_env = [self._y(senal.nivel_nominal(b, perfil), 0) for b in d.env]
        y_rec = [self._y(senal.nivel_nominal(b, perfil), ultima) for b in d.rec]
        self._pts = {"a": self._escalones_x(y_env), "c": self._escalones_x(y_rec)}
        self._y_rec = y_rec
        self._id_a = cv.create_line(g.x0, g.cy[0], g.x0, g.cy[0], fill=theme.OSC_ENVIA,
                                    width=2.5)
        self._id_b = None
        if g.con_ruido and d.muestras is not None:
            mpb = senal.MUESTRAS_POR_BIT
            self._pts["b"] = [(self.x_bit(i / mpb), self._y(v, 1))
                              for i, v in enumerate(d.muestras)]
            self._id_b = cv.create_line(g.x0, g.cy[1], g.x0, g.cy[1], fill=theme.OSC_CANAL,
                                        width=1.5)
        self._id_c = cv.create_line(g.x0, g.cy[ultima], g.x0, g.cy[ultima],
                                    fill=theme.OSC_RECIBE, width=2.5)
        self._xs = {k: [x for x, _ in v] for k, v in self._pts.items()}
        self._id_barrido = cv.create_line(g.x0, g.rej[0], g.x0, g.rej[1], fill=theme.OSC_TEXTO,
                                          dash=(2, 3), state="hidden")
        self._bits_hechos = 0

    def _rotulos(self, rotulos: list[Rotulo]) -> None:
        """Franja de color y nombre sobre cada bit; el reposo se marca como ilustrativo."""
        cv, g = self.cv, self.g
        ancho = g.ancho_bit
        corto = ancho < 40
        i = 0
        while i < len(rotulos):
            r = rotulos[i]
            if r.ilustrativo:                      # agrupa el tramo de reposo
                j = i
                while j + 1 < len(rotulos) and rotulos[j + 1].ilustrativo:
                    j += 1
                xa, xb = self.x_bit(i) + 2, self.x_bit(j + 1) - 2
                cv.create_rectangle(xa, g.rej[0] - 16, xb, g.rej[0] - 2, outline=theme.OSC_TENUE,
                                    dash=(2, 2))
                ancho_tramo = xb - xa
                txt = "reposo (ilustrativo)" if ancho_tramo >= 130 else (
                    "reposo*" if ancho_tramo >= 50 else "·")
                cv.create_text((xa + xb) / 2, g.rej[0] - 9, text=txt, fill=theme.OSC_TENUE,
                               font=self.f.etiqueta)
                i = j + 1
                continue
            xa, xb = self.x_bit(i) + 1, self.x_bit(i + 1) - 1
            cv.create_rectangle(xa, g.rej[0] - 16, xb, g.rej[0] - 2, fill=r.color, outline="")
            txt = r.texto
            if corto:
                txt = {"inicio": "ini", "parada": "paro"}.get(txt, txt)
            cv.create_text((xa + xb) / 2, g.rej[0] - 9, text=txt, fill=theme.OSC_FONDO,
                           font=self.f.etiqueta)
            i += 1

    # ------------------------------------------------------------------ progreso
    def _escalones_x(self, ys: list[float]) -> list[tuple[float, float]]:
        pts: list[tuple[float, float]] = []
        for b, y in enumerate(ys):
            xb = self.x_bit(b)
            pts.append((xb, ys[b - 1] if b else y))
            pts.append((xb, y))
            pts.append((self.x_bit(b + 1), y))
        return pts

    @staticmethod
    def _cortar(pts: list[tuple[float, float]], xs: list[float], x: float) -> list[float]:
        k = bisect_right(xs, x)
        plano = [c for p in pts[:k] for c in p]
        if 0 < k < len(pts):
            (xa, ya), (xb, yb) = pts[k - 1], pts[k]
            if xb > xa:
                plano += [x, ya + (yb - ya) * (x - xa) / (xb - xa)]
        if len(plano) < 4:
            plano = [pts[0][0], pts[0][1], pts[0][0], pts[0][1]]
        return plano

    def pintar(self, progreso: float) -> None:
        if self.d is None:
            return
        g, cv = self.g, self.cv
        x = g.x0 + (g.x1 - g.x0) * progreso
        cv.coords(self._id_a, *self._cortar(self._pts["a"], self._xs["a"], x))
        if self._id_b is not None:
            cv.coords(self._id_b, *self._cortar(self._pts["b"], self._xs["b"], x))
        cv.coords(self._id_c, *self._cortar(self._pts["c"], self._xs["c"], x))
        fin = progreso >= 1.0
        cv.itemconfigure(self._id_barrido, state="hidden" if fin or progreso <= 0 else "normal")
        cv.coords(self._id_barrido, x, g.rej[0], x, g.rej[1])
        while self._bits_hechos < g.n_bits:             # cada bit aparece al muestrearse
            b = self._bits_hechos
            xc = self.x_bit(b + 0.5)
            if xc > x and not fin:
                break
            self._mostrar_bit(b, xc)
            self._bits_hechos += 1

    def _mostrar_bit(self, b: int, xc: float) -> None:
        d, g, cv = self.d, self.g, self.cv
        malo = b in d.vol
        ilus = bool(d.rotulos and d.rotulos[b].ilustrativo)
        cv.create_text(xc, g.y_env, text=str(d.env[b]), font=self.f.dato,
                       fill=theme.OSC_TENUE if ilus else theme.OSC_ENVIA)
        cv.create_text(xc, g.y_rec, text=str(d.rec[b]), font=self.f.dato,
                       fill=theme.OSC_ERROR if malo else theme.OSC_RECIBE)
        if g.con_ruido and d.muestras is not None:
            v = d.muestras[senal.indice_centro(b)]
            y = senal.y_de_nivel(v, d.perfil, g.cy[1], g.amp)
            cv.create_oval(xc - 3, y - 3, xc + 3, y + 3, outline="",
                           fill=theme.OSC_ERROR if malo else theme.OSC_TEXTO)
        if malo:
            yr = self._y_rec[b]
            cv.create_line(self.x_bit(b), yr, self.x_bit(b + 1), yr, fill=theme.OSC_ERROR,
                           width=4)


class Reproductor:
    """Progreso 0..1 animado con after(). Pausar congela y no programa más ciclos."""

    def __init__(self, widget: tk.Misc, dibujar: Callable[[float], None],
                 iconos: Callable[[], None], duracion: float = 5.0,
                 reloj: Callable[[], float] = time.monotonic) -> None:
        self.widget, self.dibujar, self.iconos = widget, dibujar, iconos
        self.reloj = reloj                  # inyectable para probar sin depender del tiempo real
        self.duracion = duracion
        self.progreso = 0.0
        self.reproduciendo = True
        self.iniciado = False
        self._t = 0.0
        self._after: str | None = None

    def arrancar(self) -> None:
        self.cancelar()
        self.progreso = 0.0
        self.reproduciendo = True
        self.dibujar(0.0)
        self.iconos()
        self._t = self.reloj()
        if self.widget.winfo_ismapped():
            self.iniciado = True
            self._programar()

    def saltar(self, progreso: float) -> None:
        """Va a un punto concreto y se queda en pausa (anterior / siguiente evento)."""
        self.cancelar()
        self.progreso = min(max(progreso, 0.0), 1.0)
        self.reproduciendo = False
        self.dibujar(self.progreso)
        self.iconos()

    def alternar(self) -> None:
        self.reproduciendo = not self.reproduciendo
        self.iconos()
        if self.reproduciendo:
            self._t = self.reloj()
            self._programar()
        else:
            self.cancelar()

    def reanudar(self) -> None:
        if self.reproduciendo:
            self._t = self.reloj()
            self._programar()

    def cancelar(self) -> None:
        if self._after is not None:
            self.widget.after_cancel(self._after)
            self._after = None

    def _programar(self) -> None:
        if self._after is None:
            self._after = self.widget.after(FRAME_MS, self._tick)

    def _tick(self) -> None:
        self._after = None
        ahora = self.reloj()
        if self.reproduciendo:
            self.progreso = min(1.0, self.progreso + (ahora - self._t) / self.duracion)
        self._t = ahora
        self.dibujar(self.progreso)
        if self.progreso >= 1.0:
            self.reproduciendo = False
            self.iconos()
        elif self.reproduciendo:
            self._programar()
