"""Piezas comunes de las pestañas: página desplazable y botones de reproducción."""

from __future__ import annotations

import tkinter as tk
from typing import Callable

from tele_ir_link.ui import theme

# La pestaña se diseña con coordenadas de ventana (1440x960). El área principal empieza
# en x=281 (columna de 280 + regla) y y=57 (encabezado de 56 + regla).
ORIGEN_X = 281
ORIGEN_Y = 57


def local(x: float, y: float) -> tuple[int, int]:
    """Pasa una coordenada de la maqueta (ventana) a la de la página."""
    return int(x - ORIGEN_X), int(y - ORIGEN_Y)


class PaginaDesplazable(tk.Frame):
    """Marco de tamaño fijo que se desplaza si la ventana es más chica que la maqueta."""

    def __init__(self, master: tk.Misc, ancho: int, alto: int) -> None:
        super().__init__(master, bg=theme.PAPEL)
        self._alto, self._ancho = alto, ancho
        self.lienzo = tk.Canvas(self, bg=theme.PAPEL, highlightthickness=0, bd=0)
        self.vsb = tk.Scrollbar(self, orient="vertical", command=self.lienzo.yview)
        self.hsb = tk.Scrollbar(self, orient="horizontal", command=self.lienzo.xview)
        self.lienzo.configure(yscrollcommand=self.vsb.set, xscrollcommand=self.hsb.set,
                              scrollregion=(0, 0, ancho, alto))
        self.lienzo.pack(side="left", fill="both", expand=True)
        self.interior = tk.Frame(self.lienzo, bg=theme.PAPEL, width=ancho, height=alto)
        self.interior.pack_propagate(False)
        self.lienzo.create_window(0, 0, window=self.interior, anchor="nw")
        self.lienzo.bind("<Configure>", self._ajustar)
        self.bind_all("<MouseWheel>", self._rueda, add="+")

    def _ajustar(self, e: tk.Event) -> None:
        # barras solo cuando hace falta
        if e.height < self._alto:
            self.vsb.pack(side="right", fill="y", before=self.lienzo)
        else:
            self.vsb.pack_forget()
        if e.width < self._ancho:
            self.hsb.pack(side="bottom", fill="x", before=self.lienzo)
        else:
            self.hsb.pack_forget()

    def ajustar_alto(self, margen: int = 20) -> None:
        """Da a la página el alto de lo que contiene (para páginas que crecen con la trama)."""
        self.interior.update_idletasks()
        alto = margen
        for hijo in self.interior.pack_slaves():
            v = hijo.pack_info()["pady"]        # un número, o (arriba, abajo)
            pady = [int(str(x)) for x in (v if isinstance(v, tuple) else str(v).split())]
            alto += hijo.winfo_reqheight() + sum(pady) * (2 if len(pady) == 1 else 1)
        if alto == self._alto:
            return
        self._alto = alto
        self.interior.configure(height=alto)
        self.lienzo.configure(scrollregion=(0, 0, self._ancho, alto))
        if 1 < self.lienzo.winfo_height() < alto:
            self.vsb.pack(side="right", fill="y", before=self.lienzo)
        else:
            self.vsb.pack_forget()
            self.lienzo.yview_moveto(0)

    def _rueda(self, e: tk.Event) -> None:
        if not str(e.widget).startswith(str(self)) or self.lienzo.winfo_height() >= self._alto:
            return
        self.lienzo.yview_scroll(-1 if e.delta > 0 else 1, "units")

    def poner(self, widget: tk.Widget, x: float, y: float, **kw: object) -> None:
        """Coloca un widget con coordenadas de la maqueta."""
        lx, ly = local(x, y)
        widget.place(in_=self.interior, x=lx, y=ly, **kw)


class BotonIcono(tk.Canvas):
    """Botón cuadrado de 34 px con un icono dibujado (anterior, pausa, reproducir, siguiente)."""

    def __init__(self, master: tk.Misc, icono: str, comando: Callable[[], None],
                 activo: bool = False) -> None:
        super().__init__(master, width=34, height=34, highlightthickness=1,
                         highlightbackground=theme.REGLA, bd=0, cursor="hand2")
        self.comando = comando
        self.icono = icono
        self.activo = activo
        self.habilitado = True
        self.bind("<Button-1>", lambda _e: self.habilitado and self.comando())
        self._pintar()

    def poner_icono(self, icono: str) -> None:
        self.icono = icono
        self._pintar()

    def habilitar(self, si: bool) -> None:
        self.habilitado = si
        self.configure(cursor="hand2" if si else "arrow")
        self._pintar()

    def _pintar(self) -> None:
        self.delete("all")
        fondo = theme.TINTA if self.activo else theme.PAPEL
        color = theme.PAPEL if self.activo else (theme.TINTA if self.habilitado else theme.REGLA)
        self.configure(bg=fondo)
        k = self.icono
        if k == "pausa":
            self.create_rectangle(11, 10, 15, 24, fill=color, outline=color)
            self.create_rectangle(19, 10, 23, 24, fill=color, outline=color)
        elif k == "play":
            self.create_polygon(12, 9, 12, 25, 25, 17, fill=color, outline=color)
        elif k == "anterior":
            self.create_rectangle(10, 10, 12, 24, fill=color, outline=color)
            self.create_polygon(24, 10, 24, 24, 13, 17, fill=color, outline=color)
        elif k == "siguiente":
            self.create_rectangle(22, 10, 24, 24, fill=color, outline=color)
            self.create_polygon(10, 10, 10, 24, 21, 17, fill=color, outline=color)
