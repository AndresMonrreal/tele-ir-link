"""La barra común a todas las pestañas: controles del reloj, el evento y la trama en foco.

Solo dibuja; todo sale de ui/transmision.py.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from tele_ir_link.ui import enlace as E
from tele_ir_link.ui import theme, tira
from tele_ir_link.ui.tabs.base import BotonIcono, al_girar_rueda, barra
from tele_ir_link.ui.transmision import Foco, Transmision

MARGEN = 23
ANCHO_TIRA = 1093        # mientras la ventana no diga el suyo
PASO_RUEDA = 60


class BarraTransmision(tk.Frame):
    def __init__(self, master: tk.Misc, fuentes: theme.Fuentes,
                 transmision: Transmision) -> None:
        super().__init__(master, bg=theme.PAPEL)
        self.f = fuentes
        self.tr = transmision
        self.marcados: tuple[int, ...] = ()       # bytes que subraya la pestaña a la vista
        self.marcados_bits: tuple[int, ...] = ()  # bits sueltos que subraya (las k del CHECK)
        self._clave: tuple | None = None          # (generación, índice) dibujado en la tira
        self.foco: Foco | None = None

        fila = tk.Frame(self, bg=theme.PAPEL)
        fila.pack(fill="x", padx=MARGEN, pady=(8, 0))
        self.b_ant = BotonIcono(fila, "anterior", transmision.anterior)
        self.b_play = BotonIcono(fila, "play", transmision.alternar, activo=True)
        self.b_sig = BotonIcono(fila, "siguiente", transmision.siguiente)
        for b in (self.b_ant, self.b_play, self.b_sig):
            b.pack(side="left", padx=(0, 4))
        # lo de la derecha se empaqueta antes: si no cabe todo, se recorta el encabezado
        self.v_factor = tk.StringVar()
        self.cb_factor = ttk.Combobox(fila, textvariable=self.v_factor, state="readonly",
                                      font=fuentes.etiqueta, width=14)
        self.cb_factor.pack(side="right")
        self.cb_factor.bind("<<ComboboxSelected>>", self._al_cambiar_factor)
        al_girar_rueda(self.cb_factor.bind, lambda _e, _d: "break")   # la rueda no la cambia
        tk.Label(fila, text="Cámara lenta", font=fuentes.etiqueta, fg=theme.TINTA2,
                 bg=theme.PAPEL).pack(side="right", padx=(14, 8))
        self.v_semilla = tk.StringVar()
        tk.Label(fila, textvariable=self.v_semilla, font=fuentes.etiqueta, fg=theme.TINTA2,
                 bg=theme.PAPEL).pack(side="right")
        self.v_encabezado = tk.StringVar()
        tk.Label(fila, textvariable=self.v_encabezado, font=fuentes.cuerpo_medio,
                 fg=theme.TINTA, bg=theme.PAPEL, anchor="w").pack(side="left", padx=(8, 0))

        fila = tk.Frame(self, bg=theme.PAPEL)
        fila.pack(fill="x", padx=MARGEN, pady=(4, 0))
        self.v_quien = tk.StringVar()
        tk.Label(fila, textvariable=self.v_quien, font=fuentes.etiqueta_medio, fg=theme.TINTA,
                 bg=theme.PAPEL).pack(side="left")
        self.v_decision = tk.StringVar()
        tk.Label(fila, textvariable=self.v_decision, font=fuentes.etiqueta, fg=theme.TINTA,
                 bg=theme.PAPEL).pack(side="left", padx=(8, 0))

        # avisos: qué daño elegido hay (o por qué no) y que el SEQ de la trama dio la vuelta
        self.v_caso = tk.StringVar()
        self.aviso_caso = tk.Label(self, textvariable=self.v_caso, font=fuentes.etiqueta,
                                   fg=theme.TINTA, bg=theme.RESALTADOR, padx=6, anchor="w",
                                   justify="left")

        self.marco = tk.Frame(self, bg=theme.PAPEL)
        self.marco.pack(fill="x", padx=MARGEN, pady=(4, 4))
        self.cv = tk.Canvas(self.marco, width=ANCHO_TIRA, height=tira.ALTO, bg=theme.PAPEL,
                            highlightthickness=0)
        self.cv.pack(side="top", anchor="w", fill="x")
        self.hsb = barra(self.marco, "horizontal", self.cv.xview)
        self.cv.configure(xscrollcommand=self.hsb.set)
        self.cv.bind("<Configure>", lambda _e: self._ubicar())
        al_girar_rueda(self.cv.bind, self._rueda)
        tk.Frame(self, bg=theme.REGLA, height=1).pack(fill="x")

    # ------------------------------------------------------------------ controles
    def _al_cambiar_factor(self, _e: object = None) -> None:
        self.cb_factor.selection_clear()
        self.tr.poner_camara(E.rotulos_factor(self.tr.escala)[self.v_factor.get()])

    def refrescar_controles(self) -> None:
        tr = self.tr
        self.b_play.poner_icono("pausa" if tr.reproduciendo else "play")
        self.b_ant.habilitar(tr.k > 0)
        self.b_sig.habilitar(tr.k < len(tr.eventos))
        factores = E.rotulos_factor(tr.escala)
        self.cb_factor.configure(values=list(factores))
        self.v_factor.set(next((r for r, s in factores.items() if s == tr.seg_por_marca),
                               list(factores)[1]))
        self.v_semilla.set(f"Semilla {tr.semilla}")

    # ------------------------------------------------------------------ contenido
    def refrescar(self) -> None:
        tr = self.tr
        self.refrescar_controles()
        self.v_encabezado.set("" if tr.resultado is None else tr.encabezado())
        self.foco = foco = tr.foco()
        quien, decision = "", ""
        if foco is not None:
            quien = f"Qué hace {foco.escena.destino}"
            if tr.k == 0:
                decision = "Todavía no le llega nada."
            else:
                texto = foco.decision.texto.removeprefix(foco.escena.destino + " ")
                decision = texto[0].upper() + texto[1:] + "."
        self.v_quien.set(quien)
        self.v_decision.set(decision)
        notas = ["" if tr.resultado is None else tr.resultado.nota_caso,
                 "" if foco is None else foco.escena.nota_seq or ""]
        nota = chr(10).join(n for n in notas if n)
        self.v_caso.set(nota)
        if nota:
            self.aviso_caso.pack(fill="x", padx=MARGEN, pady=(4, 0), before=self.marco)
        else:
            self.aviso_caso.pack_forget()
        clave = None if foco is None else (tr.generacion, foco.indice)
        if clave != self._clave:
            self._clave = clave
            self._dibujar_tira()
            self._ubicar()

    def marcar(self, marcados: tuple[int, ...], bits: tuple[int, ...] = ()) -> None:
        """Subraya en la tira los bytes (y los bits sueltos) que la pestaña está mirando."""
        if (tuple(marcados), tuple(bits)) != (self.marcados, self.marcados_bits):
            self.marcados, self.marcados_bits = tuple(marcados), tuple(bits)
            self._dibujar_tira()

    # ------------------------------------------------------------------ la tira
    def _ubicar(self) -> None:
        """La tira se desplaza sola para mostrar los bits dañados de la trama en foco."""
        foco = self.foco
        if foco is None:
            self.hsb.pack_forget()
            return
        n = len(foco.escena.enviada)
        visible = self.cv.winfo_width() if self.cv.winfo_width() > 1 else ANCHO_TIRA
        if tira.ancho_total(n) > visible:
            self.hsb.pack(side="top", fill="x")
        else:
            self.hsb.pack_forget()
        self.cv.xview_moveto(tira.desplazamiento(foco.escena.volteados, visible, n))

    def _rueda(self, _e: tk.Event, delta: int) -> str:
        if delta and self.hsb.winfo_manager():
            total = float(self.cv.cget("scrollregion").split()[2])
            self.cv.xview_moveto(self.cv.xview()[0] - delta / 120 * PASO_RUEDA / total)
        return "break"

    def _dibujar_tira(self) -> None:
        cv, f = self.cv, self.f
        cv.delete("all")
        if self.foco is None:
            cv.configure(scrollregion=(0, 0, 1, tira.ALTO))
            return
        escena = self.foco.escena
        perdida = escena.recibida is None
        bits = escena.enviada if perdida else escena.recibida   # perdida: lo que se mandó
        cv.configure(scrollregion=(0, 0, tira.ancho_total(len(bits)), tira.ALTO))
        danados = set(escena.volteados)
        # primero el bloque continuo de cada ráfaga: tapa también el hueco entre bytes
        en_bloque: set[int] = set()
        for a, b in tira.bloques(escena.volteados):
            en_bloque.update(range(a, b + 1))
            xa, y = tira.celda(a)
            xb, _ = tira.celda(b)
            cv.create_rectangle(xa - 3, y - 2, xb + tira.ANCHO_BIT + 3, y + tira.ALTO_BIT + 2,
                                fill=theme.ERROR, outline=theme.TINTA, width=2, tags=("bloque",))
        for i, nombre in enumerate(tira.campos(escena.enviada)):
            x, y = tira.celda(8 * i)
            cv.create_text(x, 8, anchor="w", text=f"{i + 1} · {nombre}", fill=theme.TINTA2,
                           font=f.etiqueta)
            if i in self.marcados:
                cv.create_line(x, y + tira.ALTO_BIT + 12, x + tira.ANCHO_BYTE,
                               y + tira.ALTO_BIT + 12, fill=theme.DATOS, width=3,
                               tags=("marca",))
            for j in range(8):
                pos = 8 * i + j
                x, y = tira.celda(pos)
                bit = (bits[i] >> (7 - j)) & 1
                if pos in self.marcados_bits:
                    cv.create_line(x, y + tira.ALTO_BIT + 12, x + tira.ANCHO_BIT,
                                   y + tira.ALTO_BIT + 12, fill=theme.DATOS, width=3,
                                   tags=("marca_bit",))
                malo = pos in danados
                if perdida:
                    cv.create_rectangle(x, y, x + tira.ANCHO_BIT, y + tira.ALTO_BIT,
                                        fill=theme.PAPEL, outline=theme.PERDIDA, dash=(2, 2),
                                        tags=("perdida",))
                elif pos not in en_bloque:
                    cv.create_rectangle(x, y, x + tira.ANCHO_BIT, y + tira.ALTO_BIT,
                                        fill=theme.ERROR if malo else theme.PANEL,
                                        outline=theme.ERROR if malo else theme.REGLA,
                                        tags=("malo",) if malo else ())
                    if malo:             # bit suelto: una punta debajo
                        cx, base = x + tira.ANCHO_BIT / 2, y + tira.ALTO_BIT
                        cv.create_polygon(cx, base + 2, cx - 5, base + 10, cx + 5, base + 10,
                                          fill=theme.ERROR, outline="", tags=("suelto",))
                cv.create_text(x + tira.ANCHO_BIT / 2, y + tira.ALTO_BIT / 2, text=str(bit),
                               fill=theme.PAPEL if malo else
                               theme.PERDIDA if perdida else theme.TINTA, font=f.dato)
