"""Pestaña "Comparar ARQ": los tres modos sobre el mismo enlace, lado a lado.

Arriba, tres diagramas espacio-tiempo con la misma escala y el cursor del reloj común: se ve
cuál termina primero. Lo animado es **la transmisión** (misma semilla para los tres; el carril
del modo de la columna es el mismo resultado que muestra el Enlace, y va resaltado). Abajo, una
tarjeta por modo con los números **de esa misma corrida**, y una línea al pie con el
**promedio de varias corridas** (solo con ruido aleatorio: con un caso de daño elegido ese
promedio no incluiría el daño). La conclusión sale de la corrida animada, como «Más rápido». Ambos cálculos corren en un
hilo (ui/comparar.py) para no congelar la ventana. Cada tarjeta trae «Usar este método», que
cambia el ARQ de la columna.

Solo se calcula cuando la pestaña está a la vista o al abrirla, no cada vez que se arrastra la
columna con otra pestaña abierta. En simplex no hay nada que comparar: solo un aviso.
"""

from __future__ import annotations

import math
import queue
import threading
import tkinter as tk
from typing import Callable

from tele_ir_link.arq import MODOS
from tele_ir_link.experimentos import ResumenModo
from tele_ir_link.eventos import Estado, TipoEvento
from tele_ir_link.ui import casos, comparar as C
from tele_ir_link.ui import enlace as E
from tele_ir_link.ui import theme
from tele_ir_link.ui.parametros import NOMBRES_ARQ, Parametros, formato_tiempo, nombre_arq
from tele_ir_link.ui.simulacion import Resultado
from tele_ir_link.ui.tabs.base import PaginaDesplazable
from tele_ir_link.ui.transmision import Transmision

ANCHO_PAGINA = 1135
ALTO_PAGINA = 904
X0 = 23                          # margen izquierdo de la página
ANCHO = 1112
ALTO_DIAGRAMA = 152
Y_DIAGRAMAS = 52
Y_A, Y_B = 50, 104               # líneas de A y B en cada mini diagrama
Y_TARJETAS = Y_DIAGRAMAS + 3 * (ALTO_DIAGRAMA + 8) + 12
ALTO_TARJETA = 236
ANCHO_TARJETA = (ANCHO - 2 * 16) // 3
ESPERA_PARAMETROS_MS = 250
SONDEO_MS = 30


def _y(y: float) -> float:
    """Pasa una altura del diagrama grande (A en 60, B en 180) al mini diagrama."""
    return Y_A + (y - E.Y_A) * (Y_B - Y_A) / (E.Y_B - E.Y_A)


class PestanaComparar(PaginaDesplazable):
    def __init__(self, master: tk.Misc, fuentes: theme.Fuentes, transmision: Transmision,
                 al_corridas: Callable[[], None] = lambda: None,
                 usar_arq: Callable[[str], None] = lambda modo: None) -> None:
        super().__init__(master, ANCHO_PAGINA, ALTO_PAGINA)
        self.usar_arq = usar_arq                       # «Usar este método»: recibe la clave
        self.f = fuentes
        self.tr = transmision
        self.al_corridas = al_corridas                 # el reloj puede tener que alargarse
        self.p: Parametros | None = None
        self.corridas: dict[str, Resultado] = {}       # lo que se anima: una corrida por modo
        self.resumen: dict[str, ResumenModo] | None = None   # el promedio (línea al pie)
        self.cifras: dict[str, C.CifrasCorrida] = {}   # los números de la corrida animada
        self._venc: dict[str, dict[int, E.Vencimiento]] = {}
        self._carril: dict[str, dict[int, int]] = {}
        self.n_corridas = C.CORRIDAS_PROMEDIO
        self.escala = E.ESCALA_US
        self.t_total = 0.0                             # el modo que más tarda
        self.cursor = 0.0                              # s
        self._sucio = False                            # hay parámetros sin calcular
        self._cola: queue.Queue[tuple[int, str, object]] = queue.Queue()
        self._hilos: list[threading.Thread] = []
        self._gen = 0
        self._debounce: str | None = None
        self._sondeo: str | None = None
        self._pendientes = 0                           # fases del cálculo que faltan
        self._construir()
        self.bind("<Map>", self._al_mostrar)
        self._dibujar_todo()

    # ------------------------------------------------------------------ widgets
    def _construir(self) -> None:
        w = self.interior
        # cuando no hay nada que comparar (simplex, mensaje vacío): solo el aviso
        self.f_nada = tk.Frame(w, bg=theme.PAPEL)
        self.v_nada = tk.StringVar()
        tk.Label(self.f_nada, textvariable=self.v_nada, font=self.f.cuerpo, fg=theme.TINTA,
                 bg=theme.RESALTADOR, justify="left", wraplength=760, padx=12,
                 pady=10).pack(anchor="w")

        self.c = tk.Frame(w, bg=theme.PAPEL, width=ANCHO_PAGINA, height=ALTO_PAGINA)
        self.c.place(x=0, y=0)
        self.cvs: dict[str, tk.Canvas] = {}
        self.tarjetas: dict[str, tk.Canvas] = {}
        self.b_usar: dict[str, tk.Button] = {}
        for i, modo in enumerate(MODOS):
            cv = tk.Canvas(self.c, width=ANCHO, height=ALTO_DIAGRAMA, bg=theme.PAPEL,
                           highlightthickness=0)
            cv.place(x=X0, y=Y_DIAGRAMAS + i * (ALTO_DIAGRAMA + 8))
            self.cvs[modo] = cv
            ta = tk.Canvas(self.c, width=ANCHO_TARJETA, height=ALTO_TARJETA, bg=theme.PAPEL,
                           highlightthickness=1, highlightbackground=theme.REGLA)
            ta.place(x=X0 + i * (ANCHO_TARJETA + 16), y=Y_TARJETAS)
            self.tarjetas[modo] = ta
            self.b_usar[modo] = tk.Button(
                ta, text="Usar este método", font=self.f.cuerpo_medio, bg=theme.PANEL,
                fg=theme.TINTA, activebackground=theme.REGLA_SUAVE, relief="flat", bd=0,
                padx=10, pady=3, cursor="hand2", disabledforeground=theme.REGLA,
                command=lambda m=modo: self.usar_arq(m))
        self.v_conclusion = tk.StringVar()
        self.l_conclusion = tk.Label(
            self.c, textvariable=self.v_conclusion, font=self.f.cuerpo_medio, fg=theme.TINTA,
            bg=theme.PAPEL, justify="left", anchor="w", wraplength=ANCHO)
        # el título y el aviso van encima del contenedor, que ocupa toda la página
        tk.Label(w, text="Comparar ARQ", font=self.f.titulo, fg=theme.TINTA,
                 bg=theme.PAPEL).place(x=X0, y=13)
        self.v_tiempo = tk.StringVar()
        tk.Label(w, textvariable=self.v_tiempo, font=self.f.cuerpo_medio, fg=theme.TINTA,
                 bg=theme.PAPEL).place(x=X0 + ANCHO, y=13, anchor="ne")
        self.v_aviso = tk.StringVar()
        self.aviso = tk.Label(w, textvariable=self.v_aviso, font=self.f.etiqueta,
                              fg=theme.TINTA2, bg=theme.PAPEL, padx=8, pady=2, justify="left",
                              wraplength=760)
        self.aviso.place(x=175, y=15)
        self.v_nota = tk.StringVar()
        self.l_nota = tk.Label(self.c, textvariable=self.v_nota, font=self.f.etiqueta,
                               fg=theme.TINTA2, bg=theme.PAPEL, justify="left",
                               wraplength=ANCHO)
        self._acomodar_pie(True)

    def _acomodar_pie(self, con_tarjetas: bool) -> None:
        """La conclusión y la nota van bajo las tarjetas, o en su lugar si no las hay."""
        y = Y_TARJETAS + (ALTO_TARJETA + 16 if con_tarjetas else 0)
        self.l_conclusion.place(x=X0, y=y)
        self.l_nota.place(x=X0, y=y + 54)

    # ------------------------------------------------------------------ cálculo
    def actualizar(self, p: Parametros) -> None:
        """Hay una transmisión nueva. Se calcula ya si la pestaña se ve; si no, al abrirla."""
        self.p = p
        self._sucio = True
        self.corridas = {}                   # las de la transmisión anterior ya no valen
        self.t_total = self.cursor = 0.0
        self._dibujar_todo()
        if self.winfo_ismapped():
            self._programar()

    def _programar(self) -> None:
        if self._debounce is not None:
            self.after_cancel(self._debounce)
        self._debounce = self.after(ESPERA_PARAMETROS_MS, self._lanzar)

    def _lanzar(self) -> None:
        self._debounce = None
        if self.p is None:
            return
        self._sucio = False
        self._gen += 1
        gen, p = self._gen, self.p
        motivo = C.motivo_sin_comparacion(p)
        if motivo is not None:                         # simplex o mensaje vacío
            self.corridas, self.t_total = {}, 0.0
            self.c.place_forget()
            self.v_nada.set(motivo)
            self.f_nada.place(x=X0, y=Y_DIAGRAMAS - 20)
            self.v_aviso.set("")
            self._pendientes = 0
            return
        self.f_nada.place_forget()
        self.c.place(x=0, y=0)
        self.resumen = None
        self.cifras = {}
        self.n_corridas = C.corridas_para(p)
        self.v_conclusion.set("")
        self.v_aviso.set("Calculando…")
        promediar = p.caso == casos.ALEATORIO
        self._dibujar_tarjetas()
        self._pendientes = 2 if promediar else 1
        semilla = self.tr.semilla
        # el carril de la columna es el mismo resultado que muestra el Enlace
        principal = self.tr.resultado if p == self.tr.parametros else None

        def vigente() -> bool:
            return gen != self._gen

        def trabajo() -> None:
            try:
                self._cola.put((gen, "corridas", C.correr_modos(p, semilla, principal)))
                if promediar:
                    self._cola.put((gen, "promedios",
                                    C.promediar(p, self.n_corridas, vigente)))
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
                self.v_aviso.set(f"No se pudo comparar: {valor}")
            elif clase == "corridas":
                self._pendientes -= 1
                self._mostrar_corridas(valor)
            else:
                self._pendientes -= 1
                self.resumen = valor                   # solo alimenta la línea al pie
                self._dibujar_tarjetas()
            if self._pendientes <= 0 and clase != "error":
                self.v_aviso.set("")

    def esperar_simulacion(self) -> None:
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

    def _mostrar_corridas(self, corridas: dict[str, Resultado]) -> None:
        self.corridas = self.tr.corridas = corridas
        mensaje = self.p.mensaje.encode("utf-8")
        self.cifras = {m: C.cifras_corrida(r, mensaje) for m, r in corridas.items()}
        self._venc = {m: E.vencimientos(r.escenario, r.max_reintentos, bool(r.caido))
                      for m, r in corridas.items()}
        self._carril = {m: E.carriles_vencimientos(v) for m, v in self._venc.items()}
        primero = next(iter(corridas.values()))
        self.escala = E.escala_de(primero.escenario)   # mismo medio y fragmento: una escala
        self.t_total = max(C.tiempo_total(r) for r in corridas.values())
        self.cursor = self.tr.t
        notas = []
        for r in corridas.values():
            notas += [n for n in r.notas if n not in notas]
        nota = ("Los diagramas animan una sola corrida por modo (semilla "
                f"{self.tr.semilla} en los tres); la del modo de la columna es la del Enlace. ")
        nota += "Las tarjetas muestran los números de esa corrida. "
        if self.p.caso == casos.ALEATORIO:
            nota += (f"La línea al pie y la conclusión son el promedio de {self.n_corridas} "
                     "corridas con distintas semillas.")
        else:
            nota += ("Con un caso de daño elegido no hay promedio de varias corridas: no "
                     "incluiría ese daño. Para verlo, elige «Ruido aleatorio».")
        self.v_conclusion.set(C.conclusion_corrida(self.cifras, self.p.ventana,
                                                   self.tr.semilla))
        self.v_nota.set(nota + (" " + " · ".join(notas) + "." if notas else ""))
        self.al_corridas()
        self._dibujar_todo()
        self._dibujar_tarjetas()

    # ------------------------------------------------------------------ reloj
    def refrescar(self) -> None:
        """Se pone al día con el reloj común."""
        self.cursor = self.tr.t
        self._dibujar_todo()

    def _al_mostrar(self, e: tk.Event) -> None:
        if e.widget is self and self._sucio:
            self._programar()                          # la transmisión cambió mientras no se veía

    # ------------------------------------------------------------------ dibujo
    def _dibujar_todo(self) -> None:
        for modo in MODOS:
            self._dibujar_modo(modo)
        self.v_tiempo.set(f"Tiempo {self.escala.texto(self.cursor)}" if self.corridas else "")

    def _dibujar_modo(self, modo: str) -> None:
        cv = self.cvs[modo]
        cv.delete("all")
        res = self.corridas.get(modo)
        propio = self.p is not None and modo == self.p.arq
        if propio:                                     # el carril de la columna, resaltado
            cv.create_rectangle(1, 1, ANCHO - 1, ALTO_DIAGRAMA - 1, outline=theme.DATOS,
                                width=2)
        cv.create_text(6 if propio else 0, 14, anchor="w", fill=theme.TINTA,
                       font=self.f.cuerpo_medio,
                       text=nombre_arq(modo, self.p.ventana if self.p else 0) +
                       (" · el de la columna (igual que en Enlace)" if propio else ""))
        if res is None:
            return
        esc, sc = res.escenario, self.escala
        tm = E.tiempos(esc)
        cur = sc.marcas(self.cursor)
        off = E.desplazamiento(cur)
        xc = E.x_de_t(cur, off)

        for k in range(math.floor(off), math.floor(off) + E.US_VISIBLES + 1):     # rejilla
            x = E.x_de_t(k, off)
            if x < E.X_BASE - 1 or x > 1104:
                continue
            cv.create_line(x, 32, x, 120, fill=theme.REGLA_SUAVE)
            if k % 2 == 0:
                cv.create_text(x, 134, text=f"{k * sc.por_marca}", fill=theme.TINTA2,
                               font=self.f.dato)
        cv.create_text(1108, 146, text=sc.sufijo, anchor="e", fill=theme.TINTA2,
                       font=self.f.dato)
        for y in (Y_A, Y_B):
            cv.create_line(E.X_BASE, y, 1104, y, fill=theme.TINTA, width=2)

        for ev in esc.eventos:
            if ev.tipo is TipoEvento.DATOS and ev.enviada is not None:
                self._trama(cv, esc, ev, tm, off, xc)
        for ev in esc.eventos:
            if ev.tipo in (TipoEvento.ACK, TipoEvento.NAK):
                self._respuesta(cv, ev, tm, off, xc)
        for i, ev in enumerate(esc.eventos):
            if ev.tipo is TipoEvento.TEMPORIZADOR:
                self._temporizador(cv, modo, i, ev, off, xc)

        fin = C.tiempo_total(res)                      # cuándo termina este modo
        if self.cursor >= fin - E.EPS and esc.eventos:
            xf = E.x_de_t(sc.marcas(fin), off)
            color = theme.ERROR if res.caido else theme.ACK
            if E.X_BASE <= xf <= 1104:
                cv.create_line(xf, 32, xf, 120, fill=color, width=2, dash=(4, 3))
            cv.create_text(1108 if propio else 1112, 14, anchor="e", fill=color,
                           font=self.f.cuerpo_medio,
                           text=(f"Enlace caído a los {sc.texto(fin)} · "
                                 f"A se rinde en la trama {self.cifras[modo].se_rinde}"
                                 if res.caido and modo in self.cifras and
                                 self.cifras[modo].se_rinde is not None else
                                 f"Enlace caído a los {sc.texto(fin)}" if res.caido
                                 else f"Terminó en {sc.texto(fin)}"))

        # tapa lo que se sale por la izquierda, sin cortar los descendentes del título (la "y")
        y_tapa = 14 + self.f.cuerpo_medio.metrics("linespace") // 2 + 3
        cv.create_rectangle(0, y_tapa, E.X_BASE - 4, ALTO_DIAGRAMA, fill=theme.PAPEL, outline="")
        for letra, sub, y in (("A", "emisor", Y_A), ("B", "receptor", Y_B)):
            cv.create_text(0, y - 6, text=letra, anchor="w", fill=theme.TINTA, font=self.f.marca)
            cv.create_text(0, y + 12, text=sub, anchor="w", fill=theme.TINTA2,
                           font=self.f.etiqueta)
        cv.create_line(xc, 30, xc, 122, fill=theme.TINTA, width=1.5)
        if self.cursor > fin + E.EPS and not any(
                ev.tipo is not TipoEvento.TEMPORIZADOR and E.X_BASE <= E.x_de_t(
                    sc.marcas(ev.t), off) <= 1104 for ev in esc.eventos):
            cv.create_text((E.X_BASE + 1104) / 2, (Y_A + Y_B) / 2, fill=theme.TINTA2,
                           font=self.f.cuerpo, justify="center",
                           text=(f"El enlace cayó en {sc.texto(fin)}, antes de este tramo"
                                 if res.caido else f"Terminó en {sc.texto(fin)}, antes de este tramo"))

    def _temporizador(self, cv: tk.Canvas, modo: str, i: int, ev, off: float,
                      xc: float) -> None:
        """Igual que en el Enlace, en pequeño: tramo punteado hasta el vencimiento, la marca en
        A y, en el último de un enlace caído, la marca roja "A se rinde"."""
        sc = self.escala
        v = self._venc.get(modo, {}).get(i)
        x = E.x_de_t(sc.marcas(ev.t), off)
        x0 = E.x_de_t(sc.marcas(v.t_inicio), off) if v is not None else x
        if x < E.X_BASE or x0 > 1104:
            return
        rinde = v is not None and v.se_rinde
        vencido = x <= xc + 0.5
        if v is not None:
            y = Y_A - 4 - 3 * min(self._carril.get(modo, {}).get(i, 0), 3)
            a, b = max(x0, E.X_BASE), min(x, 1104)
            corrido = min(b, max(a, xc))
            if b > corrido:
                cv.create_line(corrido, y, b, y, fill=theme.PERDIDA, width=1, dash=(2, 3))
            if corrido > a:
                cv.create_line(a, y, corrido, y, fill=theme.ERROR if rinde else theme.TINTA2,
                               width=1, dash=(2, 3))
        if x <= 1104:
            r = 5 if rinde else 4
            cv.create_oval(x - r, Y_A - r, x + r, Y_A + r, width=2,
                           fill=(theme.ERROR if rinde else theme.RESALTADOR) if vencido
                           else theme.PAPEL,
                           outline=theme.ERROR if rinde else
                           theme.TINTA if vencido else theme.PERDIDA)

    def _trama(self, cv: tk.Canvas, esc, ev, tm: E.Tiempos, off: float, xc: float) -> None:
        sc = self.escala
        tf = E.duracion_dibujo(esc, ev, sc)
        perdida = ev.estado is Estado.PERDIDA
        poly = [(x - E.PX_POR_US * off, _y(y))
                for x, y in E.poligono_datos(ev, tf, tm.tp, perdida, sc)]
        minx, maxx = min(p[0] for p in poly), max(p[0] for p in poly)
        if maxx < E.X_BASE - 4 or minx > 1110:
            return
        plano = [c for p in poly for c in p]
        relleno = {Estado.OK: theme.DATOS, Estado.DANADA: theme.ERROR,
                   Estado.DESCARTADA: theme.DATOS_SUAVE, Estado.PERDIDA: ""}[ev.estado]
        if perdida:
            cv.create_polygon(*plano, fill="", outline=theme.PERDIDA, dash=(3, 3), width=1.5)
            if xc >= poly[2][0]:                       # la X donde se perdió
                mx, my = (poly[2][0] + poly[3][0]) / 2, poly[2][1] + 8
                cv.create_line(mx - 5, my - 5, mx + 5, my + 5, mx, my, mx - 5, my + 5,
                               mx + 5, my - 5, fill=theme.PERDIDA, width=2)
        elif minx > xc:
            cv.create_polygon(*plano, fill="", outline=theme.PERDIDA, width=1)
        else:
            parte = E.recortar_poligono(poly, xc)
            if maxx > xc:
                cv.create_polygon(*plano, fill="", outline=theme.PERDIDA, width=1)
            if len(parte) >= 3:
                cv.create_polygon(*[c for p in parte for c in p], fill=relleno,
                                  outline=theme.DATOS if ev.estado is Estado.DESCARTADA else "")
        if maxx - minx > 40 and not perdida:           # el número solo si cabe
            centro = (poly[0][0] + poly[1][0]) / 2
            pasado = centro <= xc
            cv.create_text(centro + 4, Y_A + 12, text=str(ev.seq), font=self.f.dato,
                           fill=theme.PAPEL if pasado and ev.estado is not Estado.DESCARTADA
                           else theme.DATOS if pasado else theme.PERDIDA)

    def _respuesta(self, cv: tk.Canvas, ev, tm: E.Tiempos, off: float, xc: float) -> None:
        a, b = E.flecha_respuesta(ev, tm.ta, tm.tp, self.escala)
        a = (a[0] - E.PX_POR_US * off, _y(a[1]))
        b = (b[0] - E.PX_POR_US * off, _y(b[1]))
        if b[0] < E.X_BASE - 4 or a[0] > 1110:
            return
        perdida = ev.estado is Estado.PERDIDA
        if perdida:
            b = (a[0] + (b[0] - a[0]) / 2, (Y_A + Y_B) / 2)
        bueno = theme.ERROR if ev.tipo is TipoEvento.NAK else theme.ACK
        color = (theme.PERDIDA if perdida else theme.ERROR if ev.estado is Estado.DANADA
                 else bueno)
        parte = E.recortar_segmento(a, b, xc)
        if parte is not None:
            cv.create_line(*parte[0], *parte[1], fill=theme.PAPEL, width=5)
        if b[0] > xc:
            cv.create_line(*a, *b, fill=theme.PERDIDA, width=1, dash=(3, 3) if perdida else ())
        if parte is not None:
            cv.create_line(*parte[0], *parte[1], fill=color, width=2,
                           dash=(3, 3) if perdida else (),
                           arrow="last" if b[0] <= xc and not perdida else "none",
                           arrowshape=(7, 9, 3))
        if perdida and b[0] <= xc:
            cv.create_line(b[0] - 5, b[1] - 5, b[0] + 5, b[1] + 5, b[0], b[1], b[0] - 5, b[1] + 5,
                           b[0] + 5, b[1] - 5, fill=theme.PERDIDA, width=2)

    def _dibujar_tarjetas(self) -> None:
        """Una tarjeta por modo con los números de la corrida animada; el promedio de varias
        corridas va en una línea al pie (solo con ruido aleatorio)."""
        mejor = C.mas_rapido_corrida(self.cifras) if self.cifras else None
        promedia = self.p is not None and self.p.caso == casos.ALEATORIO
        for modo in MODOS:
            cv = self.tarjetas[modo]
            cv.delete("all")
            titulo = nombre_arq(modo, self.p.ventana if self.p else 0)
            cv.create_text(14, 18, text=titulo, anchor="w", fill=theme.TINTA,
                           font=self.f.cuerpo_medio)
            c = self.cifras.get(modo)
            propio = self.p is not None and modo == self.p.arq
            boton = self.b_usar[modo]
            if c is None:
                boton.configure(state="disabled")
                cv.create_window(ANCHO_TARJETA - 14, ALTO_TARJETA - 22, window=boton, anchor="e")
                cv.create_text(14, 70, anchor="w", fill=theme.TINTA2, font=self.f.cuerpo,
                               text="Calculando la corrida…", width=ANCHO_TARJETA - 28)
                continue
            if modo == mejor:
                ancho = self.f.etiqueta_medio.measure("Más rápido") + 14
                cv.create_rectangle(ANCHO_TARJETA - 14 - ancho, 8, ANCHO_TARJETA - 14, 28,
                                    fill=theme.RESALTADOR, outline="")
                cv.create_text(ANCHO_TARJETA - 14 - ancho / 2, 18, text="Más rápido",
                               fill=theme.TINTA, font=self.f.etiqueta_medio)
            cv.create_text(14, 54, text=formato_tiempo(c.tiempo_s), anchor="w",
                           fill=theme.TINTA, font=self.f.cifra)
            cv.create_text(14, 80, anchor="w", fill=theme.TINTA2, font=self.f.etiqueta,
                           text="Tiempo total de la corrida animada")
            filas = [("Eficiencia", f"{c.eficiencia:.0%}"),
                     ("Retransmisiones", str(c.retransmisiones)),
                     ("Temporizadores vencidos", str(c.vencidos)),
                     ("Tramas enviadas", str(c.tramas_enviadas)),
                     ("Entrega correcta", "sí" if c.correcta else "no")]
            for i, (nombre, valor) in enumerate(filas):
                y = 104 + 15 * i
                cv.create_text(14, y, text=nombre, anchor="w", fill=theme.TINTA2,
                               font=self.f.etiqueta)
                cv.create_text(ANCHO_TARJETA - 14, y, text=valor, anchor="e", fill=theme.TINTA,
                               font=self.f.dato)
            r = self.resumen.get(modo) if self.resumen else None
            if promedia:
                if r is None:
                    pie = f"Calculando el promedio de {self.n_corridas} corridas…"
                else:
                    pie = (f"Promedio de {r.corridas} corridas: {formato_tiempo(r.tiempo_total_s)}"
                           f" · {r.eficiencia:.0%} de eficiencia"
                           + (f" · caído en {r.fallos}" if r.fallos else ""))
                cv.create_text(14, 184, anchor="w", fill=theme.TINTA2, font=self.f.etiqueta,
                               text=pie, width=ANCHO_TARJETA - 28)
            if c.se_rinde is not None:
                cv.create_text(14, ALTO_TARJETA - 22, anchor="w", fill=theme.ERROR,
                               font=self.f.etiqueta_medio, width=ANCHO_TARJETA - 190,
                               text=f"A se rinde en la trama {c.se_rinde}")
            boton.configure(state="disabled" if propio else "normal")
            cv.create_window(ANCHO_TARJETA - 14, ALTO_TARJETA - 22, window=boton, anchor="e")
