"""Lo que comparten Ruido, Detección y Hamming: mostrar siempre la trama en foco."""

from __future__ import annotations

import tkinter as tk

from tele_ir_link.eventos import TipoEvento
from tele_ir_link.ui import theme
from tele_ir_link.ui.escena import EscenaTrama
from tele_ir_link.ui.tabs.base import PaginaDesplazable
from tele_ir_link.ui.transmision import Foco, Transmision

ANCHO_PAGINA = 1135
MARGEN = 23
SIN_TRAMAS = "No hay ninguna trama que mostrar"


def la_trama(escena: EscenaTrama) -> str:
    """"la trama 1", "el ACK 1"."""
    if escena.tipo is TipoEvento.DATOS:
        return f"la trama {escena.seq}"
    return f"el {escena.tipo.value} {escena.seq}"


def de_la_trama(escena: EscenaTrama) -> str:
    """"de la trama 1", "del ACK 1"."""
    texto = la_trama(escena)
    return f"del {texto[3:]}" if texto.startswith("el ") else f"de {texto}"


class PaginaTrama(PaginaDesplazable):
    """Título, un aviso para cuando no hay nada que analizar, un hueco arriba y el resto."""

    necesita_llegada = True      # sin lo recibido no hay nada que analizar

    def __init__(self, master: tk.Misc, fuentes: theme.Fuentes, transmision: Transmision,
                 alto: int) -> None:
        super().__init__(master, ANCHO_PAGINA, alto)
        self.f = fuentes
        self.tr = transmision
        self.foco: Foco | None = None
        self.marcados: tuple[int, ...] = ()          # bytes que se subrayan en la tira común
        self.marcados_bits: tuple[int, ...] = ()     # bits sueltos que también se subrayan
        self.al_marcar = lambda: None                # lo pone la ventana
        self._clave: object = ()                     # qué transmisión está dibujada
        w = self.interior
        cab = tk.Frame(w, bg=theme.PAPEL)
        cab.pack(fill="x", padx=MARGEN, pady=(11, 4))
        self.v_titulo = tk.StringVar()
        self.v_sub = tk.StringVar()
        tk.Label(cab, textvariable=self.v_titulo, font=fuentes.titulo, fg=theme.TINTA,
                 bg=theme.PAPEL).pack(side="left", anchor="s")
        tk.Label(cab, textvariable=self.v_sub, font=fuentes.cuerpo, fg=theme.TINTA2,
                 bg=theme.PAPEL).pack(side="left", anchor="s", padx=(14, 0))
        self.v_sin = tk.StringVar()
        self.aviso_sin = tk.Label(w, textvariable=self.v_sin, font=fuentes.titulo,
                                  fg=theme.TINTA, bg=theme.RESALTADOR, padx=14, pady=12)
        self.sobre = tk.Frame(w, bg=theme.PAPEL)
        self.cuerpo = tk.Frame(w, bg=theme.PAPEL)
        self._mostrar_cuerpo(True)

    def _mostrar_cuerpo(self, si: bool) -> None:
        for widget in (self.aviso_sin, self.sobre, self.cuerpo):
            widget.pack_forget()
        if si:
            self.sobre.pack(fill="x", padx=MARGEN)
            self.cuerpo.pack(fill="both", expand=True, padx=(MARGEN, 0))
        else:
            self.aviso_sin.pack(anchor="w", padx=MARGEN, pady=(12, 0))

    @property
    def escena(self) -> EscenaTrama | None:
        return None if self.foco is None else self.foco.escena

    def refrescar(self) -> None:
        """Se pone al día con el reloj: redibuja solo si cambió la trama en foco."""
        foco = self.tr.foco()
        # el reintento solo cambia lo que se ve cuando la trama no llegó (el texto "sin nada")
        clave = (None if foco is None else
                 (self.tr.generacion, foco.indice,
                  foco.vencimiento if foco.escena.recibida is None else None))
        if clave == self._clave:
            self.foco = foco
            self.al_avanzar()
            return
        self._clave, self.foco = clave, foco
        escena = self.escena
        if escena is None:
            self._sin_datos(self.nombre_pestana, SIN_TRAMAS)
        elif escena.recibida is None and self.necesita_llegada:
            self._sin_datos(f"{self.nombre_pestana} en {la_trama(escena)}",
                            self.foco.decision.texto)
        else:
            self._mostrar_cuerpo(True)
            self.dibujar(True)

    def _sin_datos(self, titulo: str, texto: str) -> None:
        self.v_titulo.set(titulo)
        self.v_sub.set("")
        self.v_sin.set(texto)
        self.marcados, self.marcados_bits = (), ()
        self._mostrar_cuerpo(False)
        self.vaciar()
        self.ajustar_alto()
        self.lienzo.yview_moveto(0)

    def al_avanzar(self) -> None:
        """El reloj avanzó pero la trama en foco es la misma."""

    nombre_pestana = ""

    def dibujar(self, nuevo: bool) -> None:
        """``nuevo``: es otra trama (False: el usuario cambió una opción)."""
        raise NotImplementedError

    def vaciar(self) -> None:
        raise NotImplementedError
