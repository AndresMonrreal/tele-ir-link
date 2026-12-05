"""Pestaña "Hamming": corrección con Hamming (7,4) sobre la trama elegida.

Solo dibuja. El bloque y la distancia salen de ui/errores.py.
"""

from __future__ import annotations

import tkinter as tk

from tele_ir_link.ui import errores, theme
from tele_ir_link.ui import seleccion as S
from tele_ir_link.ui.tabs.comun_trama import PaginaTrama

ALTO_PAGINA = 800


def _lista_bytes(indices: list[int]) -> str:
    nums = [str(i + 1) for i in indices]
    if len(nums) == 1:
        return f"byte {nums[0]}"
    return "bytes " + ", ".join(nums[:-1]) + " y " + nums[-1]


class PestanaHamming(PaginaTrama):
    def __init__(self, master: tk.Misc, fuentes: theme.Fuentes,
                 seleccion: S.SeleccionTrama) -> None:
        super().__init__(master, fuentes, seleccion, ALTO_PAGINA)
        w = self.cuerpo
        fila = tk.Frame(w, bg=theme.PAPEL)
        fila.pack(fill="x", pady=(8, 0))
        self.v_ham_titulo = tk.StringVar()
        tk.Label(fila, textvariable=self.v_ham_titulo, font=self.f.cuerpo_medio,
                 fg=theme.TINTA, bg=theme.PAPEL).pack(side="left")
        self.insignia_ham = tk.Label(fila, text="Pendiente", font=self.f.etiqueta_medio,
                                     fg=theme.TINTA2, bg=theme.RESALTADOR, padx=6)
        self.v_ham = tk.StringVar()
        tk.Label(w, textvariable=self.v_ham, font=self.f.cuerpo, fg=theme.TINTA2,
                 bg=theme.PAPEL, justify="left", wraplength=1000,
                 anchor="w").pack(fill="x")
        self.ham = tk.Canvas(w, width=356, height=310, bg=theme.PAPEL, highlightthickness=0)
        self.ham.pack(anchor="w", pady=(14, 0))

    def vaciar(self) -> None:
        self.v_titulo.set("Hamming")
        self.v_ham_titulo.set("")
        self.v_ham.set("")
        self.insignia_ham.pack_forget()
        self.ham.delete("all")

    def dibujar(self, cambio: str) -> None:
        e = self.escena
        self.v_titulo.set(f"Hamming en la trama {e.seq}")
        self.v_sub.set("Corrección hacia adelante: B repara sin pedir reenvío")
        malos = e.bytes_danados
        donde = f" los {_lista_bytes(malos)}" if len(malos) > 1 else \
            (f" el {_lista_bytes(malos)}" if malos else " la trama")
        distancia = errores.distancia_hamming(e.enviada, e.recibida)
        titulo = "Distancia de Hamming entre lo enviado y lo recibido:"
        if distancia is None:            # hamming.py todavía no tiene distancia_hamming
            self.v_ham_titulo.set(titulo)
            self.insignia_ham.pack(side="left", padx=(8, 0))
            self.v_ham.set("Falta distancia_hamming(a, b) en hamming.py. Sería el número de "
                           f"posiciones de bit en las que difieren{donde}.")
        else:
            self.v_ham_titulo.set(f"{titulo} {distancia} bit{'s' if distancia != 1 else ''}.")
            self.insignia_ham.pack_forget()
            self.v_ham.set("Es el número de posiciones de bit en las que difieren"
                           f"{donde}.")
        self._dibujar_hamming()

    def _dibujar_hamming(self) -> None:
        e = self.escena
        h = self.ham
        h.delete("all")
        pan = errores.panel_hamming(e.enviada, e.recibida, e.metodo)
        titulo = "Corrección con Hamming (7,4)"
        if pan is not None and pan.hipotetico:
            titulo = "Si esta trama llevara Hamming (7,4)"
        h.create_text(0, 10, text=titulo, anchor="w", fill=theme.TINTA, font=self.f.cuerpo_medio)
        if pan is None:
            h.create_text(0, 40, anchor="nw", fill=theme.TINTA2, font=self.f.cuerpo, width=350,
                          text="Esta trama no se puede analizar con Hamming (7,4): el relleno "
                               "del CHECK no es válido.")
            return
        donde = (f"bloque {pan.indice} de {pan.n_bloques}: nibble {pan.nibble} del byte "
                 f"{pan.byte} de la trama")
        h.create_text(0, 32, text=donde[0].upper() + donde[1:], anchor="w", fill=theme.TINTA2,
                      font=self.f.etiqueta)
        h.create_text(0, 59, text="Se envía", anchor="w", fill=theme.TINTA, font=self.f.etiqueta)
        h.create_text(0, 125, text="Llega", anchor="w", fill=theme.TINTA, font=self.f.etiqueta)
        for i in range(7):
            x = i * 51
            h.create_rectangle(x, 72, x + 46, 106, fill=theme.PAPEL, outline=theme.REGLA)
            h.create_text(x + 23, 89, text=str(pan.enviado[i]), font=self.f.dato, fill=theme.TINTA)
            malo = i + 1 in pan.invertidos
            h.create_rectangle(x, 138, x + 46, 172, outline=theme.ERROR if malo else theme.REGLA,
                               fill=theme.ERROR if malo else theme.PAPEL)
            h.create_text(x + 23, 155, text=str(pan.recibido[i]), font=self.f.dato,
                          fill=theme.PAPEL if malo else theme.TINTA)
            h.create_text(x + 23, 185, text=errores.ETIQUETAS_HAMMING[i], font=self.f.etiqueta,
                          fill=theme.TINTA2)

        n = len(pan.invertidos)
        if pan.sindrome == 0 and n == 0:
            texto, color = f"Síndrome {pan.sindrome_bin}: sin error en este bloque.", theme.ACK
        elif pan.sindrome == 0:
            texto = (f"Síndrome {pan.sindrome_bin} con {n} bits invertidos: es otra palabra "
                     "válida, Hamming no lo nota.")
            color = theme.ERROR
        elif pan.corrige:
            texto = f"Síndrome {pan.sindrome_bin}: falla la posición {pan.sindrome} y se corrige."
            color = theme.ACK
        else:
            texto = (f"Síndrome {pan.sindrome_bin}: apunta a la posición {pan.sindrome}, pero "
                     f"hay {n} bits invertidos: la corrige mal.")
            color = theme.ERROR
        h.create_text(0, 205, text=texto, anchor="nw", fill=color, font=self.f.cuerpo_medio,
                      width=350)
        resumen = (f"{pan.n_con_sindrome} de {pan.n_bloques} bloques de la trama tienen "
                   "síndrome distinto de 0.")
        if pan.distancia_minima is not None:
            resumen += (f" Distancia mínima del código: {pan.distancia_minima} "
                        "(corrige 1 bit por bloque y detecta 2).")
        h.create_text(0, 252, text=resumen, anchor="nw", fill=theme.TINTA2, font=self.f.cuerpo,
                      width=350)
