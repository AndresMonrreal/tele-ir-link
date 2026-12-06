"""Ventana principal: encabezado, columna de parámetros, barra de la transmisión y pestañas.

Hay una sola transmisión (ui/transmision.py) y aquí vive su único ciclo after(). La
simulación corre en un hilo para no congelar la ventana. Solo se redibuja la pestaña a la
vista; las demás se ponen al día al abrirlas.
"""

from __future__ import annotations

import queue
import threading
import time
import tkinter as tk

from tele_ir_link.ui import enlace as E
from tele_ir_link.ui import parametros as P
from tele_ir_link.ui import theme
from tele_ir_link.ui import transmision as T
from tele_ir_link.ui.columna import Columna
from tele_ir_link.ui.parametros import Parametros
from tele_ir_link.ui.simulacion import simular_parametros
from tele_ir_link.ui.tabs.barra_transmision import BarraTransmision
from tele_ir_link.ui.tabs.comparar import PestanaComparar
from tele_ir_link.ui.tabs.deteccion import PestanaDeteccion
from tele_ir_link.ui.tabs.enlace import PestanaEnlace
from tele_ir_link.ui.tabs.hamming import PestanaHamming
from tele_ir_link.ui.tabs.ruido import PestanaRuido

PESTANAS: tuple[str, ...] = ("Enlace", "Ruido", "Detección", "Hamming", "Comparar ARQ")

# las pestañas con animación paso a paso: el reloj espera en cada trama dañada
GUIONES: dict[str, str] = {"Detección": T.DETECCION, "Hamming": T.HAMMING}

ESPERA_PARAMETROS_MS = 120     # al escribir no se simula en cada tecla
SONDEO_MS = 30
AVISO_SIMULANDO_S = 0.15       # "Simulando…" solo si tarda más que esto
CUADRO_MS = 16


class App(tk.Tk):
    def __init__(self) -> None:
        theme.activar_dpi_awareness()
        super().__init__()
        self.title("Trama")
        self.configure(bg=theme.PAPEL)
        self.fuentes = theme.crear_fuentes(self)
        theme.configurar_ttk(self, self.fuentes)
        self.parametros: Parametros | None = None
        self.transmision = T.Transmision()
        self.reloj = time.monotonic               # inyectable para probar sin esperar
        self._t = 0.0
        self._cuadro: str | None = None
        self._cerrada = False
        # simulación en un hilo: el hilo solo deja el resultado en la cola; Tk lo recoge
        self._cola: queue.Queue = queue.Queue()
        self._hilo: threading.Thread | None = None
        self._gen = 0                             # la simulación más reciente que se pidió
        self._aplicada = 0                        # la última que ya se puso en pantalla
        self._pedido: Parametros | None = None
        self._debounce: str | None = None
        self._sondeo: str | None = None
        self._inicio_simulacion = 0.0
        self._lista = False                       # la columna emite antes de que haya pestañas
        self._ajustar_tamano()

        self._construir_encabezado()
        self.cuerpo = tk.Frame(self, bg=theme.PAPEL)
        self.cuerpo.pack(side="top", fill="both", expand=True)
        self.columna = Columna(self.cuerpo, self.fuentes, self._al_cambiar, self.reiniciar)
        self.columna.pack(side="left", fill="y")
        tk.Frame(self.cuerpo, bg=theme.REGLA, width=1).pack(side="left", fill="y")
        derecha = tk.Frame(self.cuerpo, bg=theme.PAPEL)
        derecha.pack(side="left", fill="both", expand=True)
        self.barra = BarraTransmision(derecha, self.fuentes, self.transmision)
        self.barra.pack(side="top", fill="x")
        self.area = tk.Frame(derecha, bg=theme.PAPEL)
        self.area.pack(side="top", fill="both", expand=True)

        tr = self.transmision
        self.enlace = PestanaEnlace(self.area, self.fuentes, tr, self.abrir_senal)
        self.ruido = PestanaRuido(self.area, self.fuentes, tr)
        self.deteccion = PestanaDeteccion(self.area, self.fuentes, tr, self._usar_metodo)
        self.hamming = PestanaHamming(self.area, self.fuentes, tr, self._usar_hamming)
        self.comparar = PestanaComparar(self.area, self.fuentes, tr, self._extender_reloj,
                                         self._usar_arq)
        self.paginas: dict[str, tk.Frame] = dict(
            zip(PESTANAS, (self.enlace, self.ruido, self.deteccion, self.hamming,
                           self.comparar)))
        for pagina in (self.ruido, self.deteccion, self.hamming):
            pagina.al_marcar = self._marcar
        tr.suscribir(self._al_transmision)
        self._lista = True
        self.seleccionar(PESTANAS[0])
        if self.parametros is not None:
            self._programar()

    def destroy(self) -> None:
        """Cierra la ventana sin dejar ningún after() pendiente.

        Los temporizadores de Tcl viven en la cola del hilo, no en el intérprete: si queda uno
        (el reloj, el sondeo de la simulación, la espera de la columna o el de Comparar), se
        dispara después, con la ventana ya destruida, o dentro de otra App del mismo proceso,
        y falla con «invalid command name» o «application has been destroyed»."""
        if not self._cerrada:
            self._cerrada = True
            self._cuadro = self._debounce = self._sondeo = None
            try:
                pendientes = self.tk.splitlist(self.tk.call("after", "info"))
            except tk.TclError:
                pendientes = ()
            for id_ in pendientes:
                # sin after_cancel(): ese borra el comando de Python con el que se programó, que
                # es de otro widget (las pestañas) y que él mismo borra al destruirse
                self.tk.call("after", "cancel", id_)
        super().destroy()

    def _ajustar_tamano(self) -> None:
        """1440x960 si cabe; si la pantalla es más chica, se reduce y se centra."""
        self.geometry(theme.geometria_ventana(*theme.area_util(self)))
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

    # ------------------------------------------------------------------ pestañas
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
        guion = GUIONES.get(nombre)
        self.transmision.activar_pasos(guion is not None, guion or T.HAMMING)
        self._extender_reloj()
        self._refrescar_pagina()

    def _refrescar_pagina(self) -> None:
        self.paginas[self.pestana].refrescar()
        self._marcar()

    def _marcar(self) -> None:
        pagina = self.paginas[self.pestana]
        self.barra.marcar(getattr(pagina, "marcados", ()), getattr(pagina, "marcados_bits", ()))

    def _usar_metodo(self, clave: str) -> None:
        """Botón «Usar …» de Detección y Hamming: cambia el método de la columna y simula otra
        vez."""
        self.columna.v_deteccion.set(P.NOMBRES_DETECCION[clave])
        self.columna._emitir()

    def _usar_arq(self, clave: str) -> None:
        """Botón «Usar este método» de Comparar ARQ: pone ese ARQ en la columna y simula."""
        self.columna.v_arq.set(P.NOMBRES_ARQ[clave])
        self.columna._emitir()

    def _usar_hamming(self) -> None:
        self._usar_metodo("hamming")

    def _extender_reloj(self) -> None:
        """Con Comparar a la vista el reloj llega hasta que termina el modo más lento."""
        self.transmision.extender(self.comparar.t_total
                                  if self.pestana == "Comparar ARQ" else 0.0)

    def abrir_senal(self, indice: int) -> None:
        """Desde la bitácora del Enlace: va al evento de esa transmisión y abre "Ruido"."""
        self.transmision.ir_a(indice + 1)
        self.seleccionar("Ruido")

    # ------------------------------------------------------------------ simulación
    def _al_cambiar(self, parametros: Parametros) -> None:
        """Parámetros de la columna: se simula tras una breve espera, con la misma semilla."""
        self.parametros = parametros
        if self._lista and (parametros != self._pedido or self._debounce is not None):
            self._programar()

    def _programar(self) -> None:
        if self._debounce is not None:
            self.after_cancel(self._debounce)
        self._debounce = self.after(ESPERA_PARAMETROS_MS, self._lanzar)

    def reiniciar(self) -> None:
        """"Reiniciar transmisión": la misma configuración con la semilla siguiente."""
        self.transmision.nueva_semilla()
        if self._debounce is not None:
            self.after_cancel(self._debounce)
        self._lanzar()

    def _lanzar(self) -> None:
        """Pide la simulación con los parámetros actuales; las anteriores quedan obsoletas."""
        self._debounce = None
        if self.parametros is None:
            return
        self._gen += 1
        gen, p, semilla = self._gen, self.parametros, self.transmision.semilla
        self._pedido = p

        def trabajo() -> None:
            try:
                self._cola.put((gen, p, simular_parametros(p, semilla)))
            except BaseException as error:           # se muestra en el hilo de Tk
                self._cola.put((gen, p, error))

        self._inicio_simulacion = time.monotonic()
        self._hilo = threading.Thread(target=trabajo, daemon=True)
        self._hilo.start()
        if self._sondeo is None:
            self._sondeo = self.after(SONDEO_MS, self._sondear)

    def _sondear(self) -> None:
        self._sondeo = None
        self._recoger()
        if self._aplicada == self._gen:
            return
        if time.monotonic() - self._inicio_simulacion > AVISO_SIMULANDO_S:
            self.v_estado.set("Simulando…")
        self._sondeo = self.after(SONDEO_MS, self._sondear)

    def _recoger(self) -> None:
        """Carga el resultado de la simulación más reciente, si ya llegó."""
        while True:
            try:
                gen, p, salida = self._cola.get_nowait()
            except queue.Empty:
                return
            if gen != self._gen:
                continue                              # de parámetros que ya cambiaron
            self._aplicada = gen
            if isinstance(salida, BaseException):
                self.enlace.avisar_error(f"No se pudo simular: {salida}")
                self.v_estado.set("No se pudo simular")
            else:
                self.transmision.cargar(salida, p)

    def esperar_simulacion(self) -> None:
        """Termina ahora lo pendiente (para las pruebas y las capturas)."""
        if self._debounce is not None:
            self.after_cancel(self._debounce)
            self._lanzar()
        if self._hilo is not None:
            self._hilo.join()
        self._recoger()
        if self._sondeo is not None and self._aplicada == self._gen:
            self.after_cancel(self._sondeo)
            self._sondeo = None

    # ------------------------------------------------------------------ el único reloj
    def _al_transmision(self, cambio: str) -> None:
        tr = self.transmision
        if cambio == T.TRANSMISION:
            self.enlace.mostrar(tr.resultado)
            if tr.parametros is not None:
                self.comparar.actualizar(tr.parametros)
        if cambio == T.REPRODUCCION:
            self.barra.refrescar_controles()
        elif cambio not in (T.TIEMPO, T.PASO):
            self.barra.refrescar()
        self._refrescar_pagina()
        if cambio not in (T.TIEMPO, T.PASO):
            self._poner_estado()
            if cambio == T.TRANSMISION and tr.resultado.caido:
                self.v_estado.set("Enlace caído")
            self._reloj_al_dia()

    def _poner_estado(self) -> None:
        tr = self.transmision
        res = tr.resultado
        if res is None:
            return
        if tr.reproduciendo:
            texto = "Transmitiendo"
        elif not tr.terminada:
            texto = "En pausa"
        elif res.caido:
            texto = "Enlace caído"
        elif res.escenario.total and not res.escenario.es_demo and \
                not E.veredicto_mensaje(res.escenario.mensaje, res.recibido)[0]:
            texto = "Completo, con errores"
        else:
            texto = "Completo"
        self.v_estado.set(texto)

    def _reloj_al_dia(self) -> None:
        """Hay un ciclo programado solo mientras la transmisión se reproduce."""
        if self.transmision.reproduciendo:
            if self._cuadro is None:
                self._t = self.reloj()
                self._cuadro = self.after(CUADRO_MS, self._tick)
        else:
            self.detener_reloj()

    def detener_reloj(self) -> None:
        if self._cuadro is not None:
            self.after_cancel(self._cuadro)
            self._cuadro = None

    def _tick(self) -> None:
        self._cuadro = None
        ahora = self.reloj()
        segundos, self._t = ahora - self._t, ahora
        self.transmision.avanzar(segundos)
        if self.transmision.reproduciendo and self._cuadro is None:
            self._cuadro = self.after(CUADRO_MS, self._tick)


def main() -> None:
    App().mainloop()


if __name__ == "__main__":
    main()
