"""Lo que comparten Ruido, Detección y Hamming: el selector de trama y la tira de bits."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from tele_ir_link.ui import theme, tira
from tele_ir_link.ui import seleccion as S
from tele_ir_link.ui.parametros import Parametros
from tele_ir_link.ui.tabs.base import BotonIcono, PaginaDesplazable

ANCHO_PAGINA = 1135
MARGEN = 23
FILAS_VISIBLES = 4
ANCHO_TIRA = 1093
SIN_TRAMAS = "Ninguna trama llegó a B: no hay nada que mostrar"


class BarraTrama(tk.Frame):
    """◀ trama ▶, el aviso de copia modificada y el botón para volver a la original."""

    def __init__(self, master: tk.Misc, fuentes: theme.Fuentes,
                 seleccion: S.SeleccionTrama) -> None:
        super().__init__(master, bg=theme.PAPEL)
        self.seleccion = seleccion
        self._mostradas: tuple = ()
        fila = tk.Frame(self, bg=theme.PAPEL)
        fila.pack(fill="x")
        tk.Label(fila, text="Trama", font=fuentes.etiqueta, fg=theme.TINTA2,
                 bg=theme.PAPEL).pack(side="left", padx=(0, 8))
        self.b_ant = BotonIcono(fila, "anterior", lambda: seleccion.mover(-1))
        self.b_ant.pack(side="left")
        self.v_trama = tk.StringVar()
        self.combo = ttk.Combobox(fila, textvariable=self.v_trama, state="readonly",
                                  font=fuentes.cuerpo, width=52)
        self.combo.pack(side="left", padx=6)
        self.combo.bind("<<ComboboxSelected>>", self._al_elegir)
        self.b_sig = BotonIcono(fila, "siguiente", lambda: seleccion.mover(1))
        self.b_sig.pack(side="left")
        self.marca = tk.Label(fila, text="trama modificada a mano", font=fuentes.etiqueta_medio,
                              fg=theme.TINTA, bg=theme.RESALTADOR, padx=8, pady=3)
        self.b_original = tk.Button(
            fila, text="Volver a la original", command=seleccion.restaurar, bg=theme.TINTA,
            fg=theme.PAPEL, activebackground=theme.TINTA2, activeforeground=theme.PAPEL,
            relief="flat", bd=0, font=fuentes.cuerpo_medio, cursor="hand2", padx=10)
        pie = tk.Frame(self, bg=theme.PAPEL)
        pie.pack(fill="x", pady=(4, 0))
        tk.Label(pie, text="Haz clic en un bit para invertirlo en una copia de la trama. "
                           "El Enlace no cambia.", font=fuentes.etiqueta, fg=theme.TINTA2,
                 bg=theme.PAPEL).pack(side="left")
        # cuando el número de trama y el byte SEQ del cable no coinciden (más de 256 tramas)
        self.v_seq = tk.StringVar()
        self.aviso_seq = tk.Label(pie, textvariable=self.v_seq, font=fuentes.etiqueta,
                                  fg=theme.TINTA, bg=theme.RESALTADOR, padx=6)

    def _al_elegir(self, _e: object = None) -> None:
        self.combo.selection_clear()
        self.seleccion.elegir(self.combo.current())

    def refrescar(self) -> None:
        sel = self.seleccion
        if sel.escenas != self._mostradas:
            self._mostradas = sel.escenas
            self.combo.configure(values=[S.rotulo(e) for e in sel.escenas])
        self.v_trama.set("" if sel.original is None else S.rotulo(sel.original))
        i = sel.posicion
        self.b_ant.habilitar(i is not None and i > 0)
        self.b_sig.habilitar(i is not None and i < len(sel.escenas) - 1)
        if sel.modificada:
            self.marca.pack(side="left", padx=(16, 8))
            self.b_original.pack(side="left")
        else:
            self.marca.pack_forget()
            self.b_original.pack_forget()
        nota = None if sel.original is None else sel.original.nota_seq
        self.v_seq.set(nota or "")
        if nota:
            self.aviso_seq.pack(side="left", padx=(14, 0))
        else:
            self.aviso_seq.pack_forget()


class TiraBits(tk.Frame):
    """Todos los bits de la trama. Los dañados en rojo: sueltos o fundidos en un bloque."""

    def __init__(self, master: tk.Misc, fuentes: theme.Fuentes,
                 seleccion: S.SeleccionTrama) -> None:
        super().__init__(master, bg=theme.PAPEL)
        self.f = fuentes
        self.seleccion = seleccion
        self.marcados: tuple[int, ...] = ()       # bytes que se subrayan (los del osciloscopio)
        self._trama = None
        self.cv = tk.Canvas(self, width=ANCHO_TIRA, height=tira.ALTO_FILA, bg=theme.PAPEL,
                            highlightthickness=0, cursor="hand2",
                            yscrollincrement=tira.ALTO_FILA)
        self.cv.pack(side="left")
        self.vsb = tk.Scrollbar(self, orient="vertical", command=self.cv.yview)
        self.cv.configure(yscrollcommand=self.vsb.set)
        self.cv.bind("<Button-1>", self._clic)
        self.cv.bind("<MouseWheel>", self._rueda)

    def _clic(self, e: tk.Event) -> None:
        escena = self.seleccion.escena
        if escena is None:
            return
        pos = tira.bit_en(self.cv.canvasx(e.x), self.cv.canvasy(e.y), len(escena.recibida))
        if pos is not None:
            self.seleccion.voltear(pos)

    def _rueda(self, e: tk.Event) -> str | None:
        if not self.vsb.winfo_manager():
            return None                         # sin desplazamiento propio: que ruede la página
        self.cv.yview_scroll(-1 if e.delta > 0 else 1, "units")
        return "break"

    def dibujar(self) -> None:
        cv, f = self.cv, self.f
        cv.delete("all")
        escena = self.seleccion.escena
        if escena is None:
            cv.configure(height=tira.ALTO_FILA, scrollregion=(0, 0, 1, tira.ALTO_FILA))
            self.vsb.pack_forget()
            return
        filas = tira.n_filas(len(escena.recibida))
        total = filas * tira.ALTO_FILA
        cv.configure(height=min(filas, FILAS_VISIBLES) * tira.ALTO_FILA,
                     scrollregion=(0, 0, ANCHO_TIRA, total))
        if filas > FILAS_VISIBLES:
            self.vsb.pack(side="left", fill="y")
        else:
            self.vsb.pack_forget()

        danados = set(escena.volteados)
        a_mano = set(self.seleccion.bits_a_mano)
        # primero el bloque continuo de cada ráfaga: tapa también el hueco entre bytes
        en_bloque: set[int] = set()
        continua: dict[int, str] = {}     # bytes donde un bloque pasa al renglón siguiente
        for a, b in tira.bloques(escena.volteados):
            en_bloque.update(range(a, b + 1))
            tramos = tira.tramos_por_fila(a, b)
            for (_, fin), (ini, _) in zip(tramos, tramos[1:]):
                continua[fin // 8] = "sigue ↓"
                continua[ini // 8] = "↳ sigue"
            for ini, fin in tramos:
                xa, ya = tira.celda(ini)
                xb, _ = tira.celda(fin)
                cv.create_rectangle(xa - 3, ya - 3, xb + tira.ANCHO_BIT + 3,
                                    ya + tira.ALTO_BIT + 3, fill=theme.ERROR,
                                    outline=theme.TINTA, width=2, tags=("bloque",))

        for i, nombre in enumerate(tira.campos(escena.enviada)):
            x, y = tira.celda(8 * i)
            sigue = continua.get(i)
            cv.create_text(x, y - 10, anchor="w",
                           text=f"{i + 1} · {nombre}" + (f" · {sigue}" if sigue else ""),
                           fill=theme.ERROR if sigue else theme.TINTA2,
                           font=f.etiqueta_medio if sigue else f.etiqueta,
                           tags=("sigue",) if sigue else ())
            if i in self.marcados:
                cv.create_line(x, y + tira.ALTO_BIT + 5, x + tira.ANCHO_BYTE,
                               y + tira.ALTO_BIT + 5, fill=theme.DATOS, width=3)
            for j in range(8):
                pos = 8 * i + j
                x, y = tira.celda(pos)
                bit = (escena.recibida[i] >> (7 - j)) & 1
                malo = pos in danados
                if pos not in en_bloque:
                    cv.create_rectangle(x, y, x + tira.ANCHO_BIT, y + tira.ALTO_BIT,
                                        fill=theme.ERROR if malo else theme.PANEL,
                                        outline=theme.ERROR if malo else theme.REGLA)
                    if malo:             # bit suelto: una punta debajo
                        cx, base = x + tira.ANCHO_BIT / 2, y + tira.ALTO_BIT
                        cv.create_polygon(cx, base + 2, cx - 5, base + 10, cx + 5, base + 10,
                                          fill=theme.ERROR, outline="", tags=("suelto",))
                cv.create_text(x + tira.ANCHO_BIT / 2, y + tira.ALTO_BIT / 2, text=str(bit),
                               fill=theme.PAPEL if malo else theme.TINTA, font=f.dato)
                if pos in a_mano:        # invertido a mano
                    cv.create_rectangle(x + 2, y + tira.ALTO_BIT - 4, x + tira.ANCHO_BIT - 2,
                                        y + tira.ALTO_BIT - 1, fill=theme.RESALTADOR,
                                        outline="", tags=("a_mano",))

    def ver(self, posicion: int) -> None:
        """Desplaza la tira para que se vea la fila de ese bit."""
        escena = self.seleccion.escena
        if escena is not None and self.vsb.winfo_manager():
            fila = posicion // (8 * tira.BYTES_POR_FILA)
            self.cv.yview_moveto(max(fila - 1, 0) / tira.n_filas(len(escena.recibida)))


class PaginaTrama(PaginaDesplazable):
    """Base de las tres pestañas: título, selector, un hueco arriba, la tira y el resto."""

    def __init__(self, master: tk.Misc, fuentes: theme.Fuentes, seleccion: S.SeleccionTrama,
                 alto: int) -> None:
        super().__init__(master, ANCHO_PAGINA, alto)
        self.f = fuentes
        self.seleccion = seleccion
        self.p: Parametros | None = None
        w = self.interior
        cab = tk.Frame(w, bg=theme.PAPEL)
        cab.pack(fill="x", padx=MARGEN, pady=(11, 8))
        self.v_titulo = tk.StringVar()
        self.v_sub = tk.StringVar()
        tk.Label(cab, textvariable=self.v_titulo, font=fuentes.titulo, fg=theme.TINTA,
                 bg=theme.PAPEL).pack(side="left", anchor="s")
        tk.Label(cab, textvariable=self.v_sub, font=fuentes.cuerpo, fg=theme.TINTA2,
                 bg=theme.PAPEL).pack(side="left", anchor="s", padx=(14, 0))
        self.barra = BarraTrama(w, fuentes, seleccion)
        self.barra.pack(fill="x", padx=MARGEN)
        self.sobre_tira = tk.Frame(w, bg=theme.PAPEL)
        self.sobre_tira.pack(fill="x", padx=MARGEN, pady=(10, 0))
        self.tira = TiraBits(w, fuentes, seleccion)
        self.tira.pack(anchor="w", padx=(MARGEN, 0), pady=(4, 0))
        self.cuerpo = tk.Frame(w, bg=theme.PAPEL)
        self.cuerpo.pack(fill="both", expand=True, padx=(MARGEN, 0), pady=(10, 0))
        seleccion.suscribir(self._al_seleccion)

    @property
    def escena(self):
        return self.seleccion.escena

    def actualizar(self, p: Parametros) -> None:
        """Parámetros nuevos de la columna; la trama cambia cuando llega la simulación."""
        self.p = p

    def _al_seleccion(self, cambio: str) -> None:
        self.barra.refrescar()
        self.tira.dibujar()
        if cambio == S.CAMBIO_TRAMA and self.escena is not None:
            self.tira.ver(next(iter(self.escena.volteados), 0))
        if self.escena is None:
            self.v_sub.set(SIN_TRAMAS)
            self.vaciar()
        else:
            self.dibujar(cambio)

    def dibujar(self, cambio: str) -> None:
        raise NotImplementedError

    def vaciar(self) -> None:
        raise NotImplementedError
