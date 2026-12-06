"""Pestaña "Enlace": diagrama espacio-tiempo, reproducción, cifras, fragmentos y bitácora.

Solo dibuja y solo lee un ``Escenario`` (eventos.py). La geometría y los conteos están en
ui/enlace.py. El escenario sale de ``arq.simular`` con los parámetros de la columna
(ui/simulacion.py); se calcula en un hilo para no congelar la ventana.
"""

from __future__ import annotations

import math
import queue
import threading
import time
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk
from typing import Callable

from tele_ir_link.canal import Sentido
from tele_ir_link.ui import theme
from tele_ir_link.ui import enlace as E
from tele_ir_link.eventos import Escenario, Estado, Evento, TipoEvento
from tele_ir_link.ui.parametros import Parametros
from tele_ir_link.ui.simulacion import Resultado, simular_parametros
from tele_ir_link.ui.tabs.base import BotonIcono, PaginaDesplazable
from tele_ir_link.ui.tabs.osciloscopio import Reproductor

ANCHO_PAGINA = 1135
ALTO_PAGINA = 903
FILAS_BITACORA = 12
X_SEQ, X_DESC = 236, 262       # columnas "Seq" y "Qué pasó" de la bitácora
ESPERA_PARAMETROS_MS = 120     # al arrastrar la distancia no se simula en cada paso
SONDEO_MS = 30
AVISO_SIMULANDO_S = 0.15       # "Simulando…" solo si tarda más que esto
NOTA_SENTIDO = {
    Sentido.SIMPLEX: "Simplex: solo A → B, sin ACK ni NAK; lo dañado o perdido no se repone",
    Sentido.SEMIDUPLEX: "Semidúplex: A y B comparten el medio y no transmiten a la vez",
}


def _pct(x: float) -> str:
    return f"{x * 100:.0f} %"


class PestanaEnlace(PaginaDesplazable):
    def __init__(self, master: tk.Misc, fuentes: theme.Fuentes,
                 abrir_senal: Callable[[object], None],
                 al_estado: Callable[[str], None] = lambda _t: None,
                 al_resultado: Callable[[Resultado], None] = lambda _r: None) -> None:
        super().__init__(master, ANCHO_PAGINA, ALTO_PAGINA)
        self.f = fuentes
        self.abrir_senal = abrir_senal
        self.al_estado = al_estado
        self.al_resultado = al_resultado              # avisa a las demás pestañas (Señal)
        self.p: Parametros | None = None
        self.esc: Escenario = Escenario([], b"", 1, "crc", "retroceda_n", 1,
                                        "par_trenzado_utp", 100.0)   # vacío hasta simular
        self.res: Resultado | None = None
        self.escala = E.ESCALA_US
        self.t_total = E.duracion_total(self.esc)
        self.cursor = 0.0                             # s
        self._idx_cache = -1
        self._link: int | None = None                 # envío de DATOS que abre el enlace
        self._rotulos: dict[str, list[tuple[float, float]]] = {}
        self._simplex = False
        self._seg_por_marca = E.SEG_POR_MARCA_DEFECTO
        # simulación en un hilo: el hilo solo deja el resultado en la cola; Tk lo recoge
        self._cola: queue.Queue[tuple[int, Resultado | BaseException]] = queue.Queue()
        self._hilo: threading.Thread | None = None
        self._gen = 0                                 # la simulación más reciente que se pidió
        self._aplicada = 0                            # la última que ya se puso en pantalla
        self._debounce: str | None = None
        self._sondeo: str | None = None
        self._inicio_simulacion = 0.0
        self._construir()
        self.rep = Reproductor(self, self._al_progreso, self._iconos, self._duracion())
        self.bind("<Map>", self._al_mostrar)
        self.bind("<Unmap>", self._al_ocultar)
        self._dibujar_leyenda()
        self._dibujar_todo()

    # ------------------------------------------------------------------ widgets
    def _p(self, widget: tk.Widget, x: float, y: float) -> None:
        """Coloca un widget con coordenadas de la maqueta dentro del contenedor."""
        widget.place(in_=self.c, x=int(x - 281), y=int(y - 57))

    def _construir(self) -> None:
        # todo el diagrama va en un contenedor para poder ocultarlo en simplex
        self.c = w = tk.Frame(self.interior, bg=theme.PAPEL, width=ANCHO_PAGINA,
                              height=ALTO_PAGINA)
        w.place(x=0, y=0)
        self.titulo = tk.Label(w, text="Diagrama espacio-tiempo", font=self.f.titulo,
                               fg=theme.TINTA, bg=theme.PAPEL)
        self._p(self.titulo, 304, 70)
        self.v_aviso = tk.StringVar()
        self.aviso = tk.Label(w, textvariable=self.v_aviso, font=self.f.etiqueta,
                              fg=theme.TINTA2, bg=theme.PAPEL, padx=8, pady=2, justify="left",
                              wraplength=400)
        self._p(self.aviso, 498, 66)
        self.leyenda = tk.Canvas(w, width=520, height=22, bg=theme.PAPEL, highlightthickness=0)
        self._p(self.leyenda, 896, 72)

        self.cvd = tk.Canvas(w, width=1112, height=270, bg=theme.PAPEL, highlightthickness=0)
        self._p(self.cvd, 304, 100)

        self.b_ant = BotonIcono(w, "anterior", lambda: self._saltar(-1))
        self.b_play = BotonIcono(w, "pausa", self._alternar, activo=True)
        self.b_sig = BotonIcono(w, "siguiente", lambda: self._saltar(1))
        self._p(self.b_ant, 304, 378)
        self._p(self.b_play, 342, 378)
        self._p(self.b_sig, 380, 378)
        self.v_evento = tk.StringVar()
        self.v_evento_txt = tk.StringVar()
        tk.Label(w, textvariable=self.v_evento, font=self.f.cuerpo_medio, fg=theme.TINTA,
                 bg=theme.PAPEL).place(in_=w, x=430 - 281, y=378 - 57, height=34)
        tk.Label(w, textvariable=self.v_evento_txt, font=self.f.cuerpo, fg=theme.TINTA2,
                 bg=theme.PAPEL).place(in_=w, x=543 - 281, y=378 - 57, height=34)
        tk.Label(w, text="Cámara lenta", font=self.f.etiqueta, fg=theme.TINTA2,
                 bg=theme.PAPEL).place(in_=w, x=1206 - 281, y=378 - 57, height=34)
        self.v_factor = tk.StringVar()
        self.cb_factor = ttk.Combobox(w, textvariable=self.v_factor, state="readonly",
                                      font=self.f.etiqueta, width=14)
        self.cb_factor.place(in_=w, x=1296 - 281, y=382 - 57, width=120, height=26)
        self.cb_factor.bind("<<ComboboxSelected>>", self._al_cambiar_factor)
        self.rueda_a_la_pagina(self.cb_factor)
        self._poner_factores()

        self.cvf = tk.Canvas(w, width=1112, height=64, bg=theme.PAPEL, highlightthickness=0)
        self._p(self.cvf, 304, 440)
        self.cvm = tk.Canvas(w, width=1112, height=114, bg=theme.PAPEL, highlightthickness=0)
        self._p(self.cvm, 304, 515)
        self.cvb = tk.Canvas(w, width=1112, height=324, bg=theme.PAPEL, highlightthickness=0)
        self._p(self.cvb, 304, 628)
        self.cvb.bind("<Button-1>", self._clic_bitacora)

    # ------------------------------------------------------------------ datos
    def actualizar(self, p: Parametros) -> None:
        """Parámetros nuevos de la columna: se simula (en un hilo) tras una breve espera."""
        self.p = p
        if self._debounce is not None:
            self.after_cancel(self._debounce)
        self._debounce = self.after(ESPERA_PARAMETROS_MS, self._lanzar)

    def _lanzar(self) -> None:
        """Pide la simulación con los parámetros actuales; las anteriores quedan obsoletas."""
        self._debounce = None
        if self.p is None:
            return
        self._gen += 1
        gen, p = self._gen, self.p

        def trabajo() -> None:
            try:
                self._cola.put((gen, simular_parametros(p)))
            except BaseException as error:           # se muestra en el hilo de Tk
                self._cola.put((gen, error))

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
            self._poner_aviso("Simulando…")
        self._sondeo = self.after(SONDEO_MS, self._sondear)

    def _recoger(self) -> None:
        """Pone en pantalla el resultado de la simulación más reciente, si ya llegó."""
        while True:
            try:
                gen, salida = self._cola.get_nowait()
            except queue.Empty:
                return
            if gen != self._gen:
                continue                              # de parámetros que ya cambiaron
            self._aplicada = gen
            if isinstance(salida, BaseException):
                self._poner_aviso(f"No se pudo simular: {salida}", error=True)
            else:
                self.mostrar(salida)

    def esperar_simulacion(self) -> None:
        """Termina ahora lo pendiente (para las pruebas y para dejar la vista al día)."""
        if self._debounce is not None:
            self.after_cancel(self._debounce)
            self._lanzar()
        if self._hilo is not None:
            self._hilo.join()
        self._recoger()
        if self._sondeo is not None and self._aplicada == self._gen:
            self.after_cancel(self._sondeo)
            self._sondeo = None

    def mostrar(self, res: Resultado) -> None:
        """Pone un resultado de la simulación en pantalla y arranca la reproducción."""
        self.res = res
        self.esc = res.escenario
        self._simplex = res.simplex
        self.escala = E.escala_de(self.esc)
        self.t_total = E.duracion_total(self.esc)
        self.cursor = 0.0
        self._idx_cache = -1
        self._poner_factores()
        self._poner_avisos(res)
        self.rep.duracion = self._duracion()
        self.rep.arrancar()
        if res.caido:
            self.al_estado("Enlace caído")
        self.al_resultado(res)

    def _poner_avisos(self, res: Resultado) -> None:
        if res.caido:
            self._poner_aviso(f"Enlace caído: {res.caido}", error=True)
            return
        notas = list(res.notas)
        if res.sentido in NOTA_SENTIDO:
            notas.insert(0, NOTA_SENTIDO[res.sentido])
        if any(E.duracion_dibujo(self.esc, e, self.escala) > E.duracion_trama(self.esc, e)
               for e in self.esc.eventos if e.tipo is TipoEvento.DATOS):
            notas.append("las tramas se dibujan más anchas que su duración real")
        self._poner_aviso(" · ".join(notas))

    def _poner_aviso(self, texto: str, error: bool = False) -> None:
        self.v_aviso.set(texto)
        self.aviso.configure(bg=theme.ERROR if error else theme.PAPEL,
                             fg=theme.PAPEL if error else theme.TINTA2)

    # ------------------------------------------------------------------ cámara lenta
    def _poner_factores(self) -> None:
        """Los rótulos "× N" dependen de la marca: N = segundos reales por marca / duración."""
        self._factores = E.rotulos_factor(self.escala)
        self.cb_factor.configure(values=list(self._factores))
        rotulo = next((r for r, seg in self._factores.items() if seg == self._seg_por_marca),
                      list(self._factores)[1])
        self.v_factor.set(rotulo)

    def _duracion(self) -> float:
        """Segundos de reproducción: marcas del escenario por segundos por marca (con tope)."""
        return E.duracion_reproduccion(self.escala, self.t_total, self._seg_por_marca)

    def _al_cambiar_factor(self, _e: object = None) -> None:
        self._seg_por_marca = self._factores[self.v_factor.get()]
        self.rep.duracion = self._duracion()

    def reiniciar(self) -> None:
        """Botón "Reiniciar transmisión": vuelve al inicio y reproduce."""
        self.rep.duracion = self._duracion()
        self.rep.arrancar()

    # ------------------------------------------------------------------ reproducción
    def _al_progreso(self, progreso: float) -> None:
        self.cursor = progreso * self.t_total
        self._dibujar_todo()

    def _alternar(self) -> None:
        if self.rep.progreso >= 1.0:
            self.reiniciar()
        else:
            self.rep.alternar()

    def _saltar(self, delta: int) -> None:
        k = E.indice_evento(self.esc, self.cursor)
        nuevo = max(0, min(k + delta, len(self.esc.eventos)))
        t = 0.0 if nuevo == 0 else self.esc.eventos[nuevo - 1].t
        self.rep.saltar(t / self.t_total if self.t_total else 0.0)

    def _iconos(self) -> None:
        self.b_play.poner_icono("pausa" if self.rep.reproduciendo else "play")
        k = E.indice_evento(self.esc, self.cursor)
        self.b_ant.habilitar(k > 0)
        self.b_sig.habilitar(k < len(self.esc.eventos))
        final = "Completo"
        if self.res is not None and not self.esc.es_demo and self.esc.total:
            if self.res.caido:
                final = "Enlace caído"
            elif not E.veredicto_mensaje(self.esc.mensaje, self.res.recibido)[0]:
                final = "Completo, con errores"
        self.al_estado("Transmitiendo" if self.rep.reproduciendo else
                       (final if self.rep.progreso >= 1.0 else "En pausa"))

    def _al_mostrar(self, e: tk.Event) -> None:
        if e.widget is not self:
            return
        if not self.rep.iniciado:
            self.reiniciar()
        else:
            self.rep.reanudar()
            self._iconos()

    def _al_ocultar(self, e: tk.Event) -> None:
        if e.widget is self:
            self.rep.cancelar()

    # ------------------------------------------------------------------ dibujo
    def _dibujar_todo(self) -> None:
        self._dibujar_diagrama()
        k = E.indice_evento(self.esc, self.cursor)
        if k != self._idx_cache:             # lo demás solo cambia cuando ocurre un evento
            self._idx_cache = k
            self._dibujar_cifras(k)
            self._dibujar_fragmentos()
            self._dibujar_bitacora(k)
            self.v_evento.set(f"Evento {k} de {len(self.esc.eventos)}")
            self.v_evento_txt.set(E.texto_evento(self.esc, k))
            self._iconos()

    def _dibujar_leyenda(self) -> None:
        cv = self.leyenda
        cv.delete("all")
        x = 0
        elementos = [("Datos", "rect", theme.DATOS, theme.DATOS), ("ACK", "linea", theme.ACK, ""),
                     ("NAK", "linea", theme.ERROR, ""), ("Dañada", "rect", theme.ERROR, ""),
                     ("Descartada", "rect", theme.DATOS_SUAVE, theme.DATOS),
                     ("Perdida", "punt", theme.PERDIDA, ""),
                     ("Por ocurrir", "rect", theme.PAPEL, theme.PERDIDA)]
        for texto, forma, color, borde in elementos:
            if forma == "linea":
                cv.create_line(x, 11, x + 12, 11, fill=color, width=3)
            elif forma == "punt":
                cv.create_rectangle(x, 5, x + 12, 17, outline=color, dash=(2, 2))
            else:
                cv.create_rectangle(x, 5, x + 12, 17, fill=color, outline=borde or color)
            cv.create_text(x + 17, 11, text=texto, anchor="w", fill=theme.TINTA2,
                           font=self.f.etiqueta)
            x += 17 + self.f.etiqueta.measure(texto) + 12
        cv.configure(width=x - 12)                        # la leyenda se pega al borde derecho
        self._p(cv, 1416 - (x - 12), 72)

    def _dibujar_diagrama(self) -> None:
        cv, esc = self.cvd, self.esc
        cv.delete("all")
        tm = E.tiempos(esc)
        sc = self.escala
        self._rotulos = {}                            # fila -> tramos de x ya ocupados
        self._rotulos_ocultos = 0                     # rótulos omitidos por falta de sitio
        cur_us = sc.marcas(self.cursor)               # en marcas de la rejilla
        off = E.desplazamiento(cur_us)
        xc = E.x_de_t(cur_us, off)
        nombre = E.NOMBRES_CHECK[esc.deteccion]

        # rejilla y eje de tiempo
        for k in range(math.floor(off), math.floor(off) + E.US_VISIBLES + 1):
            x = E.x_de_t(k, off)
            if x < E.X_BASE - 1 or x > 1104:
                continue
            cv.create_line(x, E.Y_REJ[0], x, E.Y_REJ[1], fill=theme.REGLA_SUAVE)
            if k % 2 == 0:
                valor = k * sc.por_marca
                if x > 1060:                              # la última marca lleva la unidad
                    cv.create_text(1108, 233, text=f"{valor} {sc.sufijo}", anchor="e",
                                   fill=theme.TINTA2, font=self.f.dato)
                else:
                    cv.create_text(x, 233, text=str(valor), fill=theme.TINTA2,
                                   font=self.f.dato)
        for y in (E.Y_A, E.Y_B):
            cv.create_line(E.X_BASE, y, 1104, y, fill=theme.TINTA, width=2)

        # tramas de datos
        for ev in esc.eventos:
            if ev.tipo is TipoEvento.DATOS and ev.enviada is not None:
                self._trama(ev, tm, off, xc)
        # respuestas (borde blanco debajo para que se vean sobre las tramas)
        for ev in esc.eventos:
            if ev.tipo in (TipoEvento.ACK, TipoEvento.NAK):
                self._respuesta(ev, tm, off, xc)

        # anotaciones. Prioridad cuando dos se encriman: arriba el reenvío y luego los
        # retrocesos más recientes; abajo las tramas más recientes. Lo oculto sigue en la bitácora.
        for ev in esc.eventos:
            if ev.tipo is TipoEvento.TEMPORIZADOR:
                self._temporizador(ev, off, xc)
        grupo = E.grupo_reenvio(esc, self.cursor)
        if grupo:
            xa = E.x_de_t(sc.marcas(grupo[0].t_salida), off)
            xb = E.x_de_t(sc.marcas(grupo[-1].t_salida + E.duracion_dibujo(esc, grupo[-1], sc)),
                          off)
            cv.create_line(xa, 36, xa, 30, xb, 30, xb, 36, fill=theme.TINTA, width=1.5)
            self._rotulo((xa + xb) / 2, 18, E.frase_reenvio([g.seq for g in grupo]), "arriba",
                         self.f.cuerpo_medio, theme.TINTA)
        vistos: set[str] = set()                     # la misma frase, una sola vez
        for ev in sorted((e for e in esc.eventos if e.tipo is TipoEvento.NAK
                          and e.estado is Estado.OK      # un NAK perdido o dañado no mueve a A
                          and e.t <= self.cursor + E.EPS), key=lambda e: -e.t):
            x1 = E.x_de_t(sc.marcas(ev.t), off)          # llegada del NAK a A
            texto = E.texto_retroceso(esc, ev.seq)
            if texto not in vistos and E.X_BASE <= x1 <= 1104:
                vistos.add(texto)
                self._rotulo(x1, 18, texto, "arriba", self.f.cuerpo_medio, theme.ERROR)
        for ev in sorted((e for e in esc.eventos if e.tipo is TipoEvento.DATOS
                          and e.t <= self.cursor + E.EPS), key=lambda e: -e.t):
            texto = E.etiqueta_anotacion(esc, ev, nombre)
            if texto:
                tf = sc.marcas(E.duracion_dibujo(esc, ev, sc))
                s0, tp = sc.marcas(ev.t_salida), sc.marcas(tm.tp)
                cx = E.x_de_t(s0 + tp + (tf / 2 if ev.estado is not Estado.PERDIDA
                                         else tf / 2 - tp / 2), off)
                color = (theme.ACK if ev.estado is Estado.OK else
                         {Estado.DANADA: theme.ERROR, Estado.PERDIDA: theme.PERDIDA,
                          Estado.DESCARTADA: theme.DATOS}[ev.estado])
                if E.X_BASE <= cx <= 1104:
                    self._rotulo(cx, 199, texto, "abajo", self.f.etiqueta, color)

        # lo que se salió por la izquierda no debe pisar las etiquetas A y B
        cv.create_rectangle(0, 0, E.X_BASE - 4, 270, fill=theme.PAPEL, outline="")
        for letra, sub, y in (("A", "emisor", E.Y_A), ("B", "receptor", E.Y_B)):
            cv.create_text(0, y - 6, text=letra, anchor="w", fill=theme.TINTA, font=self.f.marca)
            cv.create_text(0, y + 13, text=sub, anchor="w", fill=theme.TINTA2,
                           font=self.f.etiqueta)

        # cursor
        cv.create_line(xc, 30, xc, 246, fill=theme.TINTA, width=1.5)
        etiqueta = sc.texto(self.cursor)
        ancho = self.f.dato.measure(etiqueta) + 16
        cv.create_rectangle(xc - ancho / 2, 246, xc + ancho / 2, 266, fill=theme.RESALTADOR,
                            outline="")
        cv.create_text(xc, 256, text=etiqueta, fill=theme.TINTA, font=self.f.dato)
        if self._rotulos_ocultos:                     # a la derecha, o a la izquierda si ahí está el cursor
            aviso = "Hay etiquetas ocultas por falta de espacio; están en la bitácora"
            largo = self.f.etiqueta.measure(aviso)
            if 1108 - largo > xc + ancho / 2 + 6:
                cv.create_text(1108, 256, anchor="e", fill=theme.TINTA2, font=self.f.etiqueta,
                               text=aviso)
            else:
                cv.create_text(E.X_BASE, 256, anchor="w", fill=theme.TINTA2, font=self.f.etiqueta,
                               text=aviso)

    def _trama(self, ev: Evento, tm: E.Tiempos, off: float, xc: float) -> None:
        cv = self.cvd
        sc = self.escala
        tf = E.duracion_dibujo(self.esc, ev, sc)
        perdida = ev.estado is Estado.PERDIDA
        poly = [(x - E.PX_POR_US * off, y)
                for x, y in E.poligono_datos(ev, tf, tm.tp, perdida, sc)]
        plano = [c for p in poly for c in p]
        # el número de la trama va sobre su borde izquierdo, a 16 px de la línea de A
        centro = E.x_de_t(sc.marcas(ev.t_salida + tf / 2)
                          + 16 / (E.Y_B - E.Y_A) * sc.marcas(tm.tp), off)
        minx, maxx = min(p[0] for p in poly), max(p[0] for p in poly)
        if maxx < E.X_BASE - 4 or minx > 1110:
            return
        relleno = {Estado.OK: theme.DATOS, Estado.DANADA: theme.ERROR,
                   Estado.DESCARTADA: theme.DATOS_SUAVE, Estado.PERDIDA: ""}.get(
            ev.estado, theme.DATOS)
        if perdida:
            cv.create_polygon(*plano, fill="", outline=theme.PERDIDA, dash=(3, 3), width=1.5)
        elif minx > xc:                                 # por ocurrir: solo contorno
            cv.create_polygon(*plano, fill="", outline=theme.PERDIDA, width=1)
        else:
            parte = E.recortar_poligono(poly, xc)
            if maxx > xc:
                cv.create_polygon(*plano, fill="", outline=theme.PERDIDA, width=1)
            if len(parte) >= 3:
                cv.create_polygon(*[c for p in parte for c in p], fill=relleno,
                                  outline=theme.DATOS if ev.estado is Estado.DESCARTADA else "")
        if ev.estado is Estado.DANADA and minx <= xc:   # zigzag donde el ruido pegó
            y = 150
            k = (y - E.Y_A) / (E.Y_B - E.Y_A)
            xl = poly[0][0] + k * (poly[3][0] - poly[0][0]) + 8
            xr = poly[1][0] + k * (poly[2][0] - poly[1][0]) - 8
            pts = [(xl + (xr - xl) * i / 8, y + (6 if i % 2 else -6)) for i in range(9)]
            pts = [p for p in pts if p[0] <= xc]
            if len(pts) >= 2:
                cv.create_line(*[c for p in pts for c in p], fill=theme.PAPEL, width=2)
        if perdida and xc >= poly[2][0]:                # la X donde se perdió
            mx, my = (poly[2][0] + poly[3][0]) / 2, poly[2][1] + 12
            cv.create_line(mx - 6, my - 6, mx + 6, my + 6, mx, my, mx - 6, my + 6, mx + 6,
                           my - 6, fill=theme.PERDIDA, width=2)
        pasado = centro <= xc
        color = (theme.PAPEL if ev.estado in (Estado.OK, Estado.DANADA) and pasado
                 else theme.DATOS if ev.estado is Estado.DESCARTADA and pasado
                 else theme.PERDIDA)
        cv.create_text(centro, 76, text=str(ev.seq), fill=color, font=self.f.dato)

    def _respuesta(self, ev: Evento, tm: E.Tiempos, off: float, xc: float) -> None:
        """Flecha de B a A. Un ACK/NAK perdido se apaga a media altura; uno dañado va en rojo."""
        cv = self.cvd
        a, b = E.flecha_respuesta(ev, tm.ta, tm.tp, self.escala)
        a, b = (a[0] - E.PX_POR_US * off, a[1]), (b[0] - E.PX_POR_US * off, b[1])
        if b[0] < E.X_BASE - 4 or a[0] > 1110:
            return
        perdida = ev.estado is Estado.PERDIDA
        danada = ev.estado is Estado.DANADA
        if perdida:                                      # llega solo a media altura
            b = (a[0] + (b[0] - a[0]) / 2, (E.Y_A + E.Y_B) / 2)
        bueno = theme.ERROR if ev.tipo is TipoEvento.NAK else theme.ACK
        color = theme.PERDIDA if perdida else theme.ERROR if danada else bueno
        parte = E.recortar_segmento(a, b, xc)
        if parte is not None:
            cv.create_line(*parte[0], *parte[1], fill=theme.PAPEL, width=6)
        if b[0] > xc:                                    # el tramo que falta, en gris
            cv.create_line(*a, *b, fill=theme.PERDIDA, width=1.5, dash=(3, 3) if perdida else (),
                           arrow="none" if perdida else "last", arrowshape=(8, 10, 4))
        if parte is not None:
            cv.create_line(*parte[0], *parte[1], fill=color, width=2.5,
                           dash=(3, 3) if perdida else (),
                           arrow="last" if b[0] <= xc and not perdida else "none",
                           arrowshape=(8, 10, 4))
        llego = b[0] <= xc
        if perdida and llego:                            # la X donde se perdió
            cv.create_line(b[0] - 6, b[1] - 6, b[0] + 6, b[1] + 6, b[0], b[1], b[0] - 6, b[1] + 6,
                           b[0] + 6, b[1] - 6, fill=theme.PERDIDA, width=2)
        marca = " perdido" if perdida else " dañado" if danada else ""
        texto = f"{ev.tipo.value} {ev.seq}{marca}"
        x_texto = a[0] + (b[0] - a[0]) / 2 if perdida else b[0]
        if self._hay_sitio(x_texto, texto, "center"):
            cv.create_text(x_texto, 48, text=texto, fill=color if llego else theme.PERDIDA,
                           font=self.f.etiqueta_medio)

    def _hay_sitio(self, x: float, texto: str, ancla: str, fila: str = "respuestas",
                   fuente: tkfont.Font | None = None) -> bool:
        """Reserva el sitio de un rótulo en una fila; False si se encimaría con otro.

        Los rótulos que no caben se omiten y se cuentan para el aviso "etiquetas ocultas" (el
        dato sigue en la bitácora). Se reservan en orden de prioridad. Si el ancla ya está
        fuera de la ventana, no se cuenta: no se vería de todos modos.
        """
        ancho = (fuente or self.f.etiqueta_medio).measure(texto)
        x0 = x - ancho if ancla == "e" else x - ancho / 2
        tramo = (x0 - 3, x0 + ancho + 3)
        if not E.X_BASE <= x <= 1104:
            return False
        ocupados = self._rotulos.setdefault(fila, [])
        if tramo[0] < E.X_BASE or tramo[1] > 1112 or any(
                tramo[0] < b and a < tramo[1] for a, b in ocupados):
            self._rotulos_ocultos += 1
            return False
        ocupados.append(tramo)
        return True

    def _rotulo(self, x: float, y: float, texto: str, fila: str, fuente: tkfont.Font,
                color: str) -> None:
        """Dibuja un rótulo centrado en ``x`` si hay sitio en su fila (ver ``_hay_sitio``)."""
        if self._hay_sitio(x, texto, "center", fila, fuente):
            self.cvd.create_text(x, y, text=texto, fill=color, font=fuente)

    def _temporizador(self, ev: Evento, off: float, xc: float) -> None:
        """Marca "temporizador N" sobre la línea de A, en el instante en que vence."""
        cv = self.cvd
        x = E.x_de_t(self.escala.marcas(ev.t), off)
        if x < E.X_BASE or x > 1104:
            return
        vencido = x <= xc + 0.5
        color = theme.TINTA if vencido else theme.PERDIDA
        cv.create_oval(x - 5, E.Y_A - 5, x + 5, E.Y_A + 5, fill=theme.RESALTADOR if vencido
                       else theme.PAPEL, outline=color, width=2)
        texto = f"temporizador {ev.seq}"
        if self._hay_sitio(x - 9, texto, "e"):
            cv.create_text(x - 9, 46, text=texto, anchor="e", fill=color,
                           font=self.f.etiqueta_medio)

    def _dibujar_cifras(self, k: int) -> None:
        cv = self.cvf
        cv.delete("all")
        c = E.cifras(self.esc, self.cursor, self._simplex)
        columnas = [
            (_pct(c.eficiencia), theme.TINTA,
             f"Eficiencia, {c.utiles} útiles de {c.enviadas} enviadas"),
            (f"{c.utiles} de {c.total}", theme.ACK,
             "Tramas entregadas a B" if self._simplex else "Tramas confirmadas"),
            (str(c.retrans), theme.TINTA, "Retransmisiones"),
            (str(c.danadas + c.perdidas), theme.ERROR if c.danadas + c.perdidas else theme.TINTA,
             E.texto_errores(c)),
        ]
        for i, (valor, color, texto) in enumerate(columnas):
            x = i * 278
            cv.create_line(x, 4, x, 60, fill=theme.REGLA)
            cv.create_text(x + 13, 16, text=valor, anchor="w", fill=color, font=self.f.cifra)
            cv.create_text(x + 13, 48, text=texto, anchor="w", fill=theme.TINTA2,
                           font=self.f.etiqueta)

    def _dibujar_fragmentos(self) -> None:
        cv, esc = self.cvm, self.esc
        cv.delete("all")
        cv.create_text(0, 12, text="Mensaje fragmentado", anchor="w", fill=theme.TINTA,
                       font=self.f.cuerpo_medio)
        # lo que B aceptó, también si llegó alterado sin que nadie lo detectara
        texto_b = E.texto_receptor(esc, self.cursor, self._simplex)
        hay_malas = bool(E.con_error(esc, self.cursor))
        cv.create_text(0, 105, anchor="w", fill=theme.ERROR if hay_malas else theme.TINTA2,
                       font=self.f.cuerpo, text=texto_b)
        veredicto = self._veredicto()
        ancho_ind = 0
        if veredicto is not None:           # al terminar: ¿llegó correcto el mensaje?
            correcto, texto_ind = veredicto
            ancho_ind = self.f.cuerpo_medio.measure(texto_ind) + 20
            color_ind = theme.ACK if correcto else theme.ERROR
            cv.create_rectangle(1112 - ancho_ind, 1, 1112, 25, fill=color_ind, outline="")
            cv.create_text(1112 - ancho_ind / 2, 13, text=texto_ind, fill=theme.PAPEL,
                           font=self.f.cuerpo_medio)
        estados = E.estados_fragmentos(esc, self.cursor, self._simplex)
        m = max(esc.total, 1)
        gap = 8
        cw = (1112 - (m - 1) * gap) / m
        w0, w1 = E.ventana_emisor(esc, self.cursor)
        if w0 < esc.total and not self._simplex:      # sin respuestas no hay ventana
            xa, xb = w0 * (cw + gap), w1 * (cw + gap) + cw
            cv.create_line(xa, 36, xa, 30, xb, 30, xb, 36, fill=theme.TINTA, width=1.5)
            ancho_v = self.f.cuerpo_medio.measure("Ventana del emisor")
            izq = self.f.cuerpo_medio.measure("Mensaje fragmentado") + 12     # no pisa el título
            centro = min(max((xa + xb) / 2, izq + ancho_v / 2),
                         1112 - ancho_v / 2 - (ancho_ind + 12 if ancho_ind else 0))
            cv.create_text(centro, 14, text="Ventana del emisor", fill=theme.TINTA,
                           font=self.f.cuerpo_medio)
        for k, estado in enumerate(estados):
            x = k * (cw + gap)
            texto = esc.fragmentos[k].decode("utf-8", "replace")
            if estado == "perdida":
                cv.create_rectangle(x, 42, x + cw, 94, fill=theme.PAPEL, outline=theme.ERROR,
                                    width=2)
                color = theme.ERROR
            elif estado == E.ENTREGADA_CON_ERROR:      # B la aceptó, pero llegó alterada
                cv.create_rectangle(x, 42, x + cw, 94, fill=theme.PAPEL, outline=theme.ERROR,
                                    width=2)
                color = theme.ERROR
            elif estado in ("confirmada", "entregada"):
                cv.create_rectangle(x, 42, x + cw, 94, fill=theme.ACK_SUAVE, outline="")
                cv.create_line(x, 93, x + cw, 93, fill=theme.ACK, width=2)
                color = theme.ACK
            elif estado == "en vuelo":
                cv.create_rectangle(x, 42, x + cw, 94, fill=theme.PAPEL, outline=theme.DATOS,
                                    width=2)
                color = theme.DATOS
            else:
                cv.create_rectangle(x, 42, x + cw, 94, fill=theme.PAPEL, outline=theme.PERDIDA,
                                    dash=(2, 3))
                color = theme.PERDIDA
            cv.create_text(x + 8, 56, text=str(k), anchor="w", fill=theme.TINTA,
                           font=self.f.etiqueta_medio)
            if cw >= 90:
                rotulo = estado
                if estado == E.ENTREGADA_CON_ERROR and                         self.f.etiqueta.measure(estado) > cw - 40:
                    rotulo = "con error"             # no cabe completo junto al número
                cv.create_text(x + cw - 8, 56, text=rotulo, anchor="e", fill=color,
                               font=self.f.etiqueta)
                cv.create_text(x + 8, 78, text=texto, anchor="w", fill=theme.TINTA,
                               font=self.f.dato)

    def _veredicto(self) -> tuple[bool, str] | None:
        """(¿correcto?, texto) del mensaje si la reproducción llegó al final; None si no."""
        res = self.res
        if res is None or self.esc.es_demo or self.esc.total == 0:
            return None
        if self.cursor < self.t_total - E.EPS:
            return None
        return E.veredicto_mensaje(self.esc.mensaje, res.recibido, res.caido)

    def _dibujar_bitacora(self, k: int) -> None:
        cv, esc = self.cvb, self.esc
        cv.delete("all")
        cv.create_text(0, 14, text="Bitácora", anchor="w", fill=theme.TINTA,
                       font=self.f.cuerpo_medio)
        self._link = E.evento_para_senal(esc, k)
        if self._link is not None:
            cv.create_text(1112, 14, anchor="e", fill=theme.DATOS, font=self.f.cuerpo_medio,
                           text=f"Ver la señal de la trama {esc.eventos[self._link].seq}",
                           tags=("link",))
            cv.tag_bind("link", "<Enter>", lambda _e: cv.configure(cursor="hand2"))
            cv.tag_bind("link", "<Leave>", lambda _e: cv.configure(cursor=""))
        for x, anchor, texto in ((64, "e", f"t ({self.escala.sufijo})"), (74, "w", "Sentido"),
                                 (138, "w", "Trama"),
                                 (X_SEQ, "w", "Seq"), (X_DESC, "w", "Qué pasó")):
            cv.create_text(x, 33, text=texto, anchor=anchor, fill=theme.TINTA2,
                           font=self.f.etiqueta)
        cv.create_line(0, 44, 1112, 44, fill=theme.TINTA)
        filas = esc.eventos[max(0, k - FILAS_BITACORA):k]
        for i, ev in enumerate(filas):
            y0 = 45 + 23 * i
            actual = i == len(filas) - 1
            if actual:
                cv.create_rectangle(0, y0, 1112, y0 + 23, fill=theme.RESALTADOR, outline="")
            else:
                cv.create_line(0, y0 + 23, 1112, y0 + 23, fill=theme.REGLA_SUAVE)
            malo = ev.estado is Estado.DANADA or ev.tipo is TipoEvento.NAK
            apagado = ev.estado is Estado.PERDIDA
            color_tipo = (theme.ERROR if malo else theme.PERDIDA if apagado or
                          ev.tipo is TipoEvento.TEMPORIZADOR else
                          theme.ACK if ev.tipo is TipoEvento.ACK else
                          theme.DATOS if ev.tipo is TipoEvento.DATOS else theme.TINTA)
            normal = theme.ERROR if malo else theme.TINTA2 if apagado else theme.TINTA
            y = y0 + 12
            cv.create_text(64, y, text=f"{self.escala.en_prefijo(ev.t):.2f}", anchor="e",
                           fill=theme.TINTA2, font=self.f.dato)
            cv.create_text(74, y, text=ev.direccion.value, anchor="w", fill=theme.TINTA2,
                           font=self.f.dato)
            cv.create_text(138, y, text=ev.tipo.value, anchor="w", fill=color_tipo,
                           font=self.f.cuerpo_medio)
            cv.create_text(X_SEQ, y, text=str(ev.seq), anchor="w", fill=theme.TINTA2,
                           font=self.f.dato)
            x_desc = X_DESC
            if ev.tipo is TipoEvento.DATOS and ev.estado is Estado.DANADA:
                x_desc = self._etiqueta_deteccion(cv, y, E.danada_sin_detectar(esc, ev))
            elif E.corregida_por_hamming(esc, ev):
                x_desc = self._pastilla_corregida(cv, y)
            cv.create_text(x_desc, y, text=ev.descripcion, anchor="w", fill=normal,
                           font=self.f.cuerpo_medio if actual else self.f.cuerpo)

    def _etiqueta_deteccion(self, cv: tk.Canvas, y: float, sin_detectar: bool) -> int:
        """Pastilla "detectada" / "NO detectada" antes de la descripción; devuelve dónde sigue."""
        texto = "no detectada" if sin_detectar else "detectada"
        ancho = self.f.etiqueta_medio.measure(texto) + 12
        if sin_detectar:                                  # la verificación dio bien: B la aceptó
            cv.create_rectangle(X_DESC, y - 9, X_DESC + ancho, y + 9, fill=theme.ERROR,
                                outline="")
        else:
            cv.create_rectangle(X_DESC, y - 9, X_DESC + ancho, y + 9, fill=theme.PAPEL,
                                outline=theme.ERROR)
        cv.create_text(X_DESC + ancho / 2, y, text=texto, font=self.f.etiqueta_medio,
                       fill=theme.PAPEL if sin_detectar else theme.ERROR)
        return int(X_DESC + ancho + 8)

    def _pastilla_corregida(self, cv: tk.Canvas, y: float) -> int:
        """Pastilla "corregida" (el método arregló los bits invertidos); devuelve dónde sigue."""
        texto = "corregida"
        ancho = self.f.etiqueta_medio.measure(texto) + 12
        cv.create_rectangle(X_DESC, y - 9, X_DESC + ancho, y + 9, fill=theme.PAPEL,
                            outline=theme.ACK)
        cv.create_text(X_DESC + ancho / 2, y, text=texto, font=self.f.etiqueta_medio,
                       fill=theme.ACK)
        return int(X_DESC + ancho + 8)

    def _clic_bitacora(self, e: tk.Event) -> None:
        if self._link is not None and e.y < 28 and e.x > 800:
            self.abrir_senal(E.escena_de_evento(self.esc, self._link))
