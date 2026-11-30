"""Pestaña "Gráficas": atenuación (tema 6) y ruido (tema 5), dibujadas en Canvas de Tk.

Solo dibuja. Los ejes, las series y los textos salen de ``ui/graficas.py`` (sin Tkinter), y los
datos de ``experimentos.py``.

La atenuación es analítica y se calcula en el momento. Los barridos de ruido tardan unos
segundos, así que corren en un hilo: se lanzan solo cuando la pestaña se ve (o al abrirla si los
parámetros cambiaron mientras no se veía), tras una pequeña espera para no recalcular al
arrastrar la columna, y se cancelan si los parámetros cambian. Si lo único que cambia es el nivel
de ruido de la columna, no se recalcula nada: solo se mueven las marcas y los textos.
"""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from tkinter import ttk

from tele_ir_link.arq import MODOS
from tele_ir_link.ui import graficas as G
from tele_ir_link.ui import theme
from tele_ir_link.ui.parametros import NOMBRES_ARQ, Parametros
from tele_ir_link.ui.tabs.base import PaginaDesplazable

ANCHO_PAGINA = 1135
X0 = 23
ANCHO_G, ALTO_G = 360, 214               # una gráfica
SEPARACION = 16
ALTO_TEXTO = 172                         # el texto bajo cada gráfica (hasta diez líneas)
ALTO_BLOQUE = 34 + ALTO_G + 6 + ALTO_TEXTO + 16
Y_ATENUACION = 56
Y_BLANCO = Y_ATENUACION + ALTO_BLOQUE
Y_IMPULSO = Y_BLANCO + ALTO_BLOQUE
Y_NOTA = Y_IMPULSO + ALTO_BLOQUE
ALTO_PAGINA = Y_NOTA + 70
ESPERA_PARAMETROS_MS = 250
SONDEO_MS = 30

PARAMETROS_RUIDO = ("prob_bit", "prob_rafaga")
VISTAS = {"Tiempo total": "tiempo", "Rendimiento (B/s)": "rendimiento"}

COLOR_SERIE = {"pare_espera": theme.DATOS, "retroceda_n": theme.ACK,
               "rechazo_selectivo": theme.AMBAR, G.COLOR_SIMPLEX: theme.PERDIDA,
               "medio": theme.DATOS}
MARCADOR = {"pare_espera": "circulo", "retroceda_n": "cuadrado", "rechazo_selectivo": "triangulo",
            G.COLOR_SIMPLEX: "rombo", "medio": "ninguno"}

# plano de cada gráfica dentro de su Canvas
IZQ, DER, ARRIBA, ABAJO = 56, ANCHO_G - 14, 46, ALTO_G - 44


def _marcador(cv: tk.Canvas, forma: str, x: float, y: float, color: str) -> None:
    r = 3.6
    if forma == "circulo":
        cv.create_oval(x - r, y - r, x + r, y + r, fill=color, outline=color)
    elif forma == "cuadrado":
        cv.create_rectangle(x - r, y - r, x + r, y + r, fill=color, outline=color)
    elif forma == "triangulo":
        cv.create_polygon(x, y - r - 1, x - r - 1, y + r, x + r + 1, y + r, fill=color,
                          outline=color)
    elif forma == "rombo":
        cv.create_polygon(x, y - r - 1, x + r + 1, y, x, y + r + 1, x - r - 1, y, fill=color,
                          outline=color)


def dibujar_grafica(cv: tk.Canvas, g: G.Grafica, f: theme.Fuentes) -> None:
    """Dibuja una ``Grafica`` (de ui/graficas.py) en su Canvas."""
    cv.delete("all")
    ex, ey = g.eje_x, g.eje_y

    def px(v: float) -> float:
        return IZQ + ex.pos(v) * (DER - IZQ)

    def py(v: float) -> float:
        return ABAJO - ey.pos(v) * (ABAJO - ARRIBA)

    cv.create_text(0, 10, text=g.titulo, anchor="w", fill=theme.TINTA, font=f.etiqueta_medio)
    cv.create_text(0, 30, text=ey.titulo, anchor="w", fill=theme.TINTA2, font=f.etiqueta)

    for valor, etiqueta in ey.marcas:
        y = py(valor)
        cv.create_line(IZQ, y, DER, y, fill=theme.REGLA_SUAVE)
        cv.create_text(IZQ - 6, y, text=etiqueta, anchor="e", fill=theme.TINTA2, font=f.dato)
    ocupado = -1e9
    for valor, etiqueta in ex.marcas:
        x = px(valor)
        cv.create_line(x, ARRIBA, x, ABAJO, fill=theme.REGLA_SUAVE)
        ancho = f.etiqueta.measure(etiqueta)
        x0 = min(max(x - ancho / 2, 0), ANCHO_G - ancho)
        if x0 > ocupado + 6:                    # sin encimar etiquetas vecinas
            cv.create_text(x0, ABAJO + 12, text=etiqueta, anchor="w", fill=theme.TINTA2,
                           font=f.etiqueta)
            ocupado = x0 + ancho
    cv.create_text((IZQ + DER) / 2, ALTO_G - 8, text=ex.titulo, fill=theme.TINTA2,
                   font=f.etiqueta)
    cv.create_line(IZQ, ARRIBA, IZQ, ABAJO, fill=theme.TINTA)
    cv.create_line(IZQ, ABAJO, DER, ABAJO, fill=theme.TINTA)

    for i, m in enumerate(g.marcas):
        x = px(m.valor)
        estilo = {"actual": dict(fill=theme.TINTA, width=1.5),
                  "tipica": dict(fill=theme.TINTA2, width=1.5, dash=(4, 3)),
                  "ruido": dict(fill=theme.TINTA, width=1.5, dash=(4, 3))}[m.estilo]
        cv.create_line(x, ARRIBA, x, ABAJO, **estilo)
        ancho = f.etiqueta.measure(m.etiqueta)
        y = ARRIBA + 9 + 13 * i
        if x + 4 + ancho <= DER:
            cv.create_text(x + 4, y, text=m.etiqueta, anchor="w", fill=theme.TINTA,
                           font=f.etiqueta)
        else:
            cv.create_text(x - 4, y, text=m.etiqueta, anchor="e", fill=theme.TINTA,
                           font=f.etiqueta)

    for serie in g.series:
        color = COLOR_SERIE.get(serie.clave, theme.DATOS)
        pts = [(px(x), py(y)) for x, y in serie.puntos]
        if len(pts) > 1:
            plano = [c for p in pts for c in p]
            cv.create_line(*plano, fill=color, width=2, dash=(5, 3) if serie.punteada else (),
                           joinstyle="round")
        forma = MARCADOR.get(serie.clave, "ninguno")
        for x, y in pts:
            _marcador(cv, forma, x, y, color)
        for k in serie.caidas:                  # un enlace cayó en alguna corrida de este punto
            x, y = pts[k]
            cv.create_line(x - 5, y - 5, x + 5, y + 5, fill=theme.ERROR, width=2)
            cv.create_line(x - 5, y + 5, x + 5, y - 5, fill=theme.ERROR, width=2)


class PestanaGraficas(PaginaDesplazable):
    def __init__(self, master: tk.Misc, fuentes: theme.Fuentes) -> None:
        super().__init__(master, ANCHO_PAGINA, ALTO_PAGINA)
        self.f = fuentes
        self.p: Parametros | None = None
        self.vista: G.Vista = "tiempo"
        self.resultados: dict[str, G.ResultadoRuido] = {}      # por parámetro de ruido
        self.graficas: dict[str, list[G.Grafica]] = {}         # lo último que se dibujó
        self.corridas = G.CORRIDAS
        self._clave: tuple | None = None                       # barrido que se calculó o calcula
        self._sucio = False                                    # hay parámetros sin atender
        self._cola: queue.Queue[tuple[int, str, object]] = queue.Queue()
        self._hilos: list[threading.Thread] = []
        self._gen = 0
        self._pendientes = 0
        self._debounce: str | None = None
        self._sondeo: str | None = None
        self._construir()
        self.bind("<Map>", self._al_mostrar)

    # ------------------------------------------------------------------ widgets
    def _construir(self) -> None:
        w = self.interior
        tk.Label(w, text="Gráficas", font=self.f.titulo, fg=theme.TINTA,
                 bg=theme.PAPEL).place(x=X0, y=13)
        self.v_estado = tk.StringVar()
        tk.Label(w, textvariable=self.v_estado, font=self.f.etiqueta, fg=theme.TINTA2,
                 bg=theme.PAPEL).place(x=118, y=17)
        tk.Label(w, text="Gráfica central de los barridos de ruido", font=self.f.etiqueta,
                 fg=theme.TINTA2, bg=theme.PAPEL).place(x=800, y=18)
        self.v_vista = tk.StringVar(value=next(iter(VISTAS)))
        cb = ttk.Combobox(w, textvariable=self.v_vista, values=list(VISTAS), state="readonly",
                          font=self.f.etiqueta, width=16)
        cb.place(x=1010, y=15, width=118, height=26)
        cb.bind("<<ComboboxSelected>>", self._al_cambiar_vista)

        self.cvs: dict[str, list[tk.Canvas]] = {}
        self.textos: dict[str, list[tk.StringVar]] = {}
        bloques = (("atenuacion", Y_ATENUACION, "Atenuación (tema 6)"),
                   ("prob_bit", Y_BLANCO, "Ruido blanco (tema 5)"),
                   ("prob_rafaga", Y_IMPULSO, "Ruido de impulso (tema 5)"))
        self.v_titulo_bloque: dict[str, tk.StringVar] = {}
        for clave, y, titulo in bloques:
            v = tk.StringVar(value=titulo)
            self.v_titulo_bloque[clave] = v
            tk.Label(w, textvariable=v, font=self.f.titulo, fg=theme.TINTA,
                     bg=theme.PAPEL).place(x=X0, y=y)
            if clave != "atenuacion":
                leyenda = tk.Canvas(w, width=560, height=22, bg=theme.PAPEL,
                                    highlightthickness=0)
                leyenda.place(x=330, y=y + 2)
                self._leyenda(leyenda)
            self.cvs[clave], self.textos[clave] = [], []
            for i in range(3):
                x = X0 + i * (ANCHO_G + SEPARACION)
                cv = tk.Canvas(w, width=ANCHO_G, height=ALTO_G, bg=theme.PAPEL,
                               highlightthickness=1, highlightbackground=theme.REGLA)
                cv.place(x=x, y=y + 34)
                var = tk.StringVar()
                tk.Label(w, textvariable=var, font=self.f.etiqueta, fg=theme.TINTA2,
                         bg=theme.PAPEL, justify="left", anchor="nw",
                         wraplength=ANCHO_G).place(x=x, y=y + 34 + ALTO_G + 6, width=ANCHO_G,
                                                   height=ALTO_TEXTO)
                self.cvs[clave].append(cv)
                self.textos[clave].append(var)
        self.v_nota = tk.StringVar()
        tk.Label(w, textvariable=self.v_nota, font=self.f.etiqueta, fg=theme.TINTA2,
                 bg=theme.PAPEL, justify="left", anchor="nw",
                 wraplength=1090).place(x=X0, y=Y_NOTA, width=1090, height=56)

    def _leyenda(self, cv: tk.Canvas) -> None:
        x = 0
        for clave in (*MODOS, G.COLOR_SIMPLEX):
            nombre = NOMBRES_ARQ.get(clave, "Simplex (solo Eficiencia y Entrega)")
            color = COLOR_SERIE[clave]
            if clave == G.COLOR_SIMPLEX:
                cv.create_line(x, 11, x + 18, 11, fill=color, width=2, dash=(5, 3))
            else:
                cv.create_line(x, 11, x + 18, 11, fill=color, width=2)
            _marcador(cv, MARCADOR[clave], x + 9, 11, color)
            cv.create_text(x + 24, 11, text=nombre, anchor="w", fill=theme.TINTA2,
                           font=self.f.etiqueta)
            x += 24 + self.f.etiqueta.measure(nombre) + 16

    # ------------------------------------------------------------------ parámetros y cálculo
    def actualizar(self, p: Parametros) -> None:
        """Parámetros nuevos de la columna. Se atiende ya si la pestaña se ve; si no, al abrirla."""
        self.p = p
        self._sucio = True
        if self.winfo_ismapped():
            self._programar()

    def _al_mostrar(self, e: tk.Event) -> None:
        if e.widget is self and self._sucio:
            self._programar()

    def _programar(self) -> None:
        if self._debounce is not None:
            self.after_cancel(self._debounce)
        self._debounce = self.after(ESPERA_PARAMETROS_MS, self._lanzar)

    def _valores(self, p: Parametros) -> dict[str, tuple[float, ...]]:
        return {par: G.valores_barrido(par, G.nivel_de_columna(p, par))
                for par in PARAMETROS_RUIDO}

    def _lanzar(self) -> None:
        self._debounce = None
        p = self.p
        if p is None:
            return
        self._sucio = False
        self._dibujar_atenuacion()
        valores = self._valores(p)
        entrada = G.EntradaRuido.desde(p, G.CORRIDAS)
        clave = (entrada, tuple(valores.items()))
        self.corridas = entrada.corridas
        self.v_nota.set(G.nota_corridas(entrada))
        if clave == self._clave:        # solo cambió algo que no mueve el barrido (el nivel...)
            self._dibujar_ruido()
            return
        self._clave = clave
        self._gen += 1
        gen = self._gen
        self.resultados = {}
        self._dibujar_ruido()
        self.v_estado.set("Calculando…")
        self._pendientes = len(PARAMETROS_RUIDO)

        def trabajo() -> None:
            try:
                for par in PARAMETROS_RUIDO:
                    res = G.correr_ruido(entrada, par, valores[par],
                                         cancelado=lambda: gen != self._gen)
                    self._cola.put((gen, "ruido", res))
            except InterruptedError:
                pass                                   # ya hay parámetros más nuevos
            except BaseException as error:             # se muestra en el hilo de Tk
                self._cola.put((gen, "error", error))

        hilo = threading.Thread(target=trabajo, daemon=True)
        self._hilos.append(hilo)
        hilo.start()
        if self._sondeo is None:
            self._sondeo = self.after(SONDEO_MS, self._sondear)

    def _sondear(self) -> None:
        self._sondeo = None
        self._recoger()
        if self._pendientes > 0:
            self._sondeo = self.after(SONDEO_MS, self._sondear)

    def _recoger(self) -> None:
        while True:
            try:
                gen, clase, valor = self._cola.get_nowait()
            except queue.Empty:
                return
            if gen != self._gen:
                continue                               # de parámetros que ya cambiaron
            if clase == "error":
                self._pendientes = 0
                self._clave = None                     # que el próximo cambio lo reintente
                self.v_estado.set(f"No se pudo calcular: {valor}")
                continue
            self._pendientes -= 1
            self.resultados[valor.parametro] = valor
            self._dibujar_ruido(valor.parametro)
            if self._pendientes <= 0:
                self.v_estado.set("")

    def esperar_calculo(self) -> None:
        """Termina ahora lo pendiente (para las pruebas)."""
        if self._debounce is not None:
            self.after_cancel(self._debounce)
            self._lanzar()
        elif self._sucio and self.p is not None:
            self._lanzar()
        for hilo in list(self._hilos):
            hilo.join()
        self._hilos.clear()
        self._recoger()
        if self._sondeo is not None:
            self.after_cancel(self._sondeo)
            self._sondeo = None

    # ------------------------------------------------------------------ dibujo
    def _al_cambiar_vista(self, _e: object = None) -> None:
        self.vista = VISTAS[self.v_vista.get()]
        self._dibujar_ruido()

    def _poner(self, clave: str, graficas: list[G.Grafica]) -> None:
        self.graficas[clave] = graficas
        for cv, var, g in zip(self.cvs[clave], self.textos[clave], graficas):
            dibujar_grafica(cv, g, self.f)
            var.set(g.texto)

    def _vacias(self, clave: str, mensaje: str) -> None:
        self.graficas.pop(clave, None)
        for cv, var in zip(self.cvs[clave], self.textos[clave]):
            cv.delete("all")
            cv.create_text(ANCHO_G / 2, ALTO_G / 2, text=mensaje, fill=theme.TINTA2,
                           font=self.f.cuerpo)
            var.set("")

    def _dibujar_atenuacion(self) -> None:
        p = self.p
        if p is None:
            return
        self._poner("atenuacion", G.graficas_atenuacion(p.medio, p.distancia_m))
        self.v_titulo_bloque["atenuacion"].set(
            f"Atenuación (tema 6) · {p.medio.replace('_', ' ')}")

    def _dibujar_ruido(self, solo: str | None = None) -> None:
        p = self.p
        if p is None:
            return
        for par in PARAMETROS_RUIDO:
            if solo is not None and par != solo:
                continue
            res = self.resultados.get(par)
            if res is None:
                self._vacias(par, "Calculando…" if self._pendientes else "")
                continue
            self._poner(par, G.graficas_ruido(res, G.nivel_de_columna(p, par), p.ruido,
                                              self.vista))
