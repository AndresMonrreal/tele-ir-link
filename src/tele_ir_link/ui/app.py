"""Ventana principal: encabezado, pestañas y columna de parámetros."""

from __future__ import annotations

import tkinter as tk

from tele_ir_link.ui import enlace as E
from tele_ir_link.ui import theme
from tele_ir_link.ui.columna import Columna
from tele_ir_link.ui.parametros import Parametros
from tele_ir_link.ui.seleccion import SeleccionTrama
from tele_ir_link.ui.tabs.comparar import PestanaComparar
from tele_ir_link.ui.tabs.deteccion import PestanaDeteccion
from tele_ir_link.ui.tabs.enlace import PestanaEnlace
from tele_ir_link.ui.tabs.hamming import PestanaHamming
from tele_ir_link.ui.tabs.ruido import PestanaRuido

PESTANAS: tuple[str, ...] = ("Ruido", "Detección", "Enlace", "Hamming", "Comparar ARQ")


class App(tk.Tk):
    def __init__(self) -> None:
        theme.activar_dpi_awareness()
        super().__init__()
        self.title("Trama")
        self.configure(bg=theme.PAPEL)
        self.fuentes = theme.crear_fuentes(self)
        theme.configurar_ttk(self, self.fuentes)
        self.parametros: Parametros | None = None
        self._ajustar_tamano()

        self._construir_encabezado()
        self.cuerpo = tk.Frame(self, bg=theme.PAPEL)
        self.cuerpo.pack(side="top", fill="both", expand=True)
        self.columna = Columna(self.cuerpo, self.fuentes, self._al_cambiar, self.reiniciar)
        self.columna.pack(side="left", fill="y")
        tk.Frame(self.cuerpo, bg=theme.REGLA, width=1).pack(side="left", fill="y")
        self.area = tk.Frame(self.cuerpo, bg=theme.PAPEL)
        self.area.pack(side="left", fill="both", expand=True)

        self.seleccion = SeleccionTrama()      # la comparten Ruido, Detección y Hamming
        self.ruido = PestanaRuido(self.area, self.fuentes, self.seleccion)
        self.deteccion = PestanaDeteccion(self.area, self.fuentes, self.seleccion)
        self.hamming = PestanaHamming(self.area, self.fuentes, self.seleccion)
        self.enlace = PestanaEnlace(self.area, self.fuentes, self.abrir_senal,
                                    self.v_estado.set, self._al_resultado_enlace)
        self.comparar = PestanaComparar(self.area, self.fuentes)
        self.paginas: dict[str, tk.Frame] = dict(
            zip(PESTANAS, (self.ruido, self.deteccion, self.enlace, self.hamming,
                           self.comparar)))
        if self.parametros is not None:
            self.comparar.actualizar(self.parametros)
            for pagina in (self.ruido, self.deteccion, self.hamming):
                pagina.actualizar(self.parametros)
            self.enlace.actualizar(self.parametros)
        self.seleccionar(PESTANAS[0])

    def _ajustar_tamano(self) -> None:
        """1440x960 si cabe; si la pantalla es más chica, se reduce y se centra."""
        ancho = min(theme.ANCHO_VENTANA, self.winfo_screenwidth())
        alto = min(theme.ALTO_VENTANA, self.winfo_screenheight() - 80)
        x = max((self.winfo_screenwidth() - ancho) // 2, 0)
        y = max((self.winfo_screenheight() - alto) // 2 - 20, 0)
        self.geometry(f"{ancho}x{alto}+{x}+{y}")
        self.minsize(900, 600)

    def _construir_encabezado(self) -> None:
        enc = tk.Frame(self, bg=theme.PAPEL, height=theme.ALTO_ENCABEZADO)
        enc.pack(side="top", fill="x")
        enc.pack_propagate(False)
        tk.Frame(self, bg=theme.REGLA, height=1).pack(side="top", fill="x")

        logo = tk.Canvas(enc, width=36, height=24, bg=theme.PAPEL, highlightthickness=0)
        logo.place(x=20, y=16)
        logo.create_line(8, 12, 28, 12, fill=theme.TINTA, width=3)
        for cx in (7, 29):
            logo.create_oval(cx - 5, 7, cx + 5, 17, fill=theme.DATOS, outline=theme.DATOS)
        logo.create_rectangle(15, 8, 21, 16, fill=theme.TINTA, outline=theme.TINTA)
        tk.Label(enc, text="Trama", font=self.fuentes.marca, fg=theme.TINTA,
                 bg=theme.PAPEL).place(x=62, y=11)

        self._etiquetas: dict[str, tk.Label] = {}
        self._subrayados: dict[str, tk.Frame] = {}
        x = theme.X_PRINCIPAL
        for nombre in PESTANAS:
            et = tk.Label(enc, text=nombre, font=self.fuentes.cuerpo, bg=theme.PAPEL,
                          cursor="hand2")
            et.place(x=x, y=0, height=theme.ALTO_ENCABEZADO - 2)
            et.update_idletasks()
            ancho = et.winfo_reqwidth()
            sub = tk.Frame(enc, bg=theme.TINTA, height=2, width=ancho)
            et.bind("<Button-1>", lambda _e, n=nombre: self.seleccionar(n))
            self._etiquetas[nombre], self._subrayados[nombre] = et, sub
            sub.place(x=x, y=theme.ALTO_ENCABEZADO - 2)
            x += ancho + 32

        self.v_estado = tk.StringVar(value="Listo")
        estado = tk.Frame(enc, bg=theme.PAPEL)
        estado.place(relx=1.0, x=-24, y=0, anchor="ne", height=theme.ALTO_ENCABEZADO)
        tk.Label(estado, textvariable=self.v_estado, font=self.fuentes.cuerpo_medio,
                 fg=theme.DATOS, bg=theme.PAPEL).pack(side="right", fill="y")
        tk.Frame(estado, bg=theme.DATOS, width=8, height=8).pack(side="right", padx=(0, 8))

    def seleccionar(self, nombre: str) -> None:
        for n, pagina in self.paginas.items():
            pagina.pack_forget()
            activo = n == nombre
            self._etiquetas[n].configure(fg=theme.TINTA if activo else theme.TINTA2,
                                         font=self.fuentes.cuerpo_medio if activo
                                         else self.fuentes.cuerpo)
            self._subrayados[n].configure(bg=theme.TINTA if activo else theme.PAPEL)
        self.paginas[nombre].pack(fill="both", expand=True)
        self.pestana = nombre

    def _al_cambiar(self, parametros: Parametros) -> None:
        self.parametros = parametros
        if getattr(self, "enlace", None) is not None:   # no existe mientras se arma la columna
            for pagina in (self.ruido, self.deteccion, self.hamming):
                pagina.actualizar(parametros)
            self.enlace.actualizar(parametros)
            self.comparar.actualizar(parametros)

    def _al_resultado_enlace(self, res) -> None:
        """Las pestañas de la trama usan las de este escenario; queda la primera dañada."""
        esc = res.escenario
        escenas = E.escenas_de(esc)
        i = E.indice_senal_inicial(esc)
        defecto = next((k for k, e in enumerate(escenas) if i is not None
                        and e.evento[0] == i + 1), 0)
        self.seleccion.cargar(escenas, defecto)

    def abrir_senal(self, escena) -> None:
        """Desde la bitácora del Enlace: abre "Ruido" en esa trama."""
        self.seleccion.abrir(escena)
        self.seleccionar("Ruido")

    def reiniciar(self) -> None:
        """"Reiniciar transmisión": repite el enlace desde el inicio."""
        if hasattr(self, "enlace"):
            self.enlace.reiniciar()
            self.comparar.reiniciar()


def main() -> None:
    App().mainloop()


if __name__ == "__main__":
    main()
