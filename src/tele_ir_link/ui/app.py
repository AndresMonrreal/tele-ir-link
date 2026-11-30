"""Ventana principal: encabezado, pestañas y columna de parámetros."""

from __future__ import annotations

import tkinter as tk

from tele_ir_link.ui import enlace as E
from tele_ir_link.ui import theme
from tele_ir_link.ui.columna import Columna
from tele_ir_link.ui.parametros import Parametros
from tele_ir_link.ui.tabs.asincrona_sincrona import PestanaAsincrona
from tele_ir_link.ui.tabs.comparar import PestanaComparar
from tele_ir_link.ui.tabs.enlace import PestanaEnlace
from tele_ir_link.ui.tabs.graficas import PestanaGraficas
from tele_ir_link.ui.tabs.pendiente import PestanaPendiente
from tele_ir_link.ui.tabs.senal_errores import PestanaSenal

PESTANAS: list[tuple[str, str]] = [
    ("Enlace", "Fase 5: simulación real con arq.simular."),
    ("Señal y errores", "Fase 2: osciloscopio, tabla VRC/LRC/CRC/Checksum y Hamming (7,4)."),
    ("Gráficas", "Fase 6: atenuación y ruido, calculados con experimentos.py."),
    ("Comparar ARQ", "Fase 5: los tres modos sobre el mismo enlace."),
    ("Asíncrona vs síncrona", "Fase 3: se conectará con transmision.py."),
]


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

        self.paginas: dict[str, tk.Frame] = {}
        for nombre, frase in PESTANAS:
            self.paginas[nombre] = PestanaPendiente(self.area, self.fuentes, nombre, frase)
        self.senal = PestanaSenal(self.area, self.fuentes)
        self.paginas["Señal y errores"] = self.senal
        self.enlace = PestanaEnlace(self.area, self.fuentes, self.abrir_senal,
                                    self.v_estado.set, self._al_resultado_enlace)
        self.paginas["Enlace"] = self.enlace
        self.comparar = PestanaComparar(self.area, self.fuentes)
        self.paginas["Comparar ARQ"] = self.comparar
        self.asincrona = PestanaAsincrona(self.area, self.fuentes)
        self.paginas["Asíncrona vs síncrona"] = self.asincrona
        self.graficas = PestanaGraficas(self.area, self.fuentes)
        self.paginas["Gráficas"] = self.graficas
        if self.parametros is not None:
            self.comparar.actualizar(self.parametros)
            self.senal.actualizar(self.parametros)
            self.asincrona.actualizar(self.parametros)
            self.graficas.actualizar(self.parametros)
            self.enlace.actualizar(self.parametros)
        self.seleccionar("Enlace")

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
        for nombre, _ in PESTANAS:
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
        senal = getattr(self, "senal", None)  # aún no existe mientras se arma la columna
        if senal is not None:
            senal.actualizar(parametros)
            self.asincrona.actualizar(parametros)
            self.enlace.actualizar(parametros)
            self.comparar.actualizar(parametros)
            self.graficas.actualizar(parametros)

    def _al_resultado_enlace(self, res) -> None:
        """Señal y errores abre, por defecto, la primera trama dañada de este escenario."""
        esc = res.escenario
        i = E.indice_senal_inicial(esc)
        self.senal.fijar_defecto(None if i is None else E.escena_de_evento(esc, i))

    def abrir_senal(self, escena) -> None:
        """Desde la bitácora del Enlace: abre "Señal y errores" en esa trama."""
        self.senal.mostrar_escena(escena)
        self.seleccionar("Señal y errores")

    def reiniciar(self) -> None:
        """"Reiniciar transmisión": repite el enlace desde el inicio."""
        if hasattr(self, "enlace"):
            self.enlace.reiniciar()
            self.comparar.reiniciar()


def main() -> None:
    App().mainloop()


if __name__ == "__main__":
    main()
