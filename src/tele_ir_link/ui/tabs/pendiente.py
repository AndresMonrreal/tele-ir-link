"""Pestaña de relleno para las fases que todavía no existen."""

from __future__ import annotations

import tkinter as tk

from tele_ir_link.ui import theme


class PestanaPendiente(tk.Frame):
    def __init__(self, master: tk.Misc, fuentes: theme.Fuentes, titulo: str, frase: str) -> None:
        super().__init__(master, bg=theme.PAPEL)
        tk.Label(self, text=titulo, font=fuentes.titulo, fg=theme.TINTA, bg=theme.PAPEL,
                 anchor="w").place(x=24, y=72)
        tk.Label(self, text="Pendiente", font=fuentes.etiqueta_medio, fg=theme.TINTA2,
                 bg=theme.RESALTADOR, padx=6, pady=1).place(x=24, y=108)
        tk.Label(self, text=frase, font=fuentes.cuerpo, fg=theme.TINTA2, bg=theme.PAPEL,
                 anchor="w", justify="left", wraplength=800).place(x=24, y=140)
