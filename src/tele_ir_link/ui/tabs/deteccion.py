"""Pestaña "Detección": qué métodos ven el error de la trama elegida.

Solo dibuja. La tabla sale de ui/errores.py.
"""

from __future__ import annotations

import tkinter as tk

from tele_ir_link.ui import errores, theme
from tele_ir_link.ui import seleccion as S
from tele_ir_link.ui.tabs.comun_trama import PaginaTrama

ALTO_PAGINA = 640
ANCHO_TABLA = 1112


class PestanaDeteccion(PaginaTrama):
    def __init__(self, master: tk.Misc, fuentes: theme.Fuentes,
                 seleccion: S.SeleccionTrama) -> None:
        super().__init__(master, fuentes, seleccion, ALTO_PAGINA)
        w = self.cuerpo
        tk.Label(w, text="¿Qué método detecta este error?", font=self.f.titulo,
                 fg=theme.TINTA, bg=theme.PAPEL, anchor="w").pack(fill="x", pady=(8, 6))
        self.tabla = tk.Canvas(w, width=ANCHO_TABLA, height=170, bg=theme.PAPEL,
                               highlightthickness=0)
        self.tabla.pack(anchor="w")

    def vaciar(self) -> None:
        self.v_titulo.set("Detección")
        self.tabla.delete("all")

    def dibujar(self, cambio: str) -> None:
        e = self.escena
        self.v_titulo.set(f"Detección en la trama {e.seq}")
        n = len(e.volteados)
        bits = "ningún bit dañado" if n == 0 else \
            f"{n} bit{'s' if n != 1 else ''} distinto{'s' if n != 1 else ''} de lo enviado"
        self.v_sub.set(bits[0].upper() + bits[1:])
        filas = errores.evaluar_metodos(e.enviada, e.recibida, e.metodo)
        t = self.tabla
        t.delete("all")
        t.create_text(8, 11, text="Método", anchor="w", fill=theme.TINTA2, font=self.f.etiqueta)
        t.create_text(150, 11, text="Qué pasa en esta trama", anchor="w", fill=theme.TINTA2,
                      font=self.f.etiqueta)
        t.create_text(ANCHO_TABLA - 8, 11, text="¿Lo detecta?", anchor="e", fill=theme.TINTA2,
                      font=self.f.etiqueta)
        t.create_line(0, 22, ANCHO_TABLA, 22, fill=theme.TINTA)
        for i, fila in enumerate(filas):
            y0 = 23 + 48 * i
            if fila.en_uso:
                t.create_rectangle(0, y0, ANCHO_TABLA, y0 + 48, fill=theme.RESALTADOR,
                                   outline="")
            t.create_text(8, y0 + 24, text=fila.nombre, anchor="w", fill=theme.TINTA,
                          font=self.f.cuerpo_medio)
            t.create_text(150, y0 + 24, text=fila.texto, anchor="w", fill=theme.TINTA,
                          font=self.f.cuerpo, width=840)
            t.create_text(ANCHO_TABLA - 8, y0 + 24, text="Sí" if fila.detecta else "No",
                          anchor="e", fill=theme.ACK if fila.detecta else theme.ERROR,
                          font=self.f.cifra)
            t.create_line(0, y0 + 48, ANCHO_TABLA, y0 + 48, fill=theme.REGLA)
