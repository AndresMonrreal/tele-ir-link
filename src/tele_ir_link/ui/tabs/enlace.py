"""Pestaña "Enlace": diagrama espacio-tiempo, reproducción, cifras, fragmentos y bitácora.

Solo dibuja y solo lee un ``Escenario`` (eventos.py). La geometría y los conteos están en
ui/enlace.py. Hoy el escenario es la demo; en la fase 5 será el del ARQ real.
"""

from __future__ import annotations

import math
import tkinter as tk
from tkinter import ttk
from typing import Callable

from tele_ir_link.canal import Sentido
from tele_ir_link.ui import demo, theme
from tele_ir_link.ui import enlace as E
from tele_ir_link.eventos import Escenario, Estado, Evento, TipoEvento
from tele_ir_link.ui.parametros import Parametros
from tele_ir_link.ui.tabs.base import BotonIcono, PaginaDesplazable
from tele_ir_link.ui.tabs.osciloscopio import Reproductor

ANCHO_PAGINA = 1135
ALTO_PAGINA = 903
FACTORES = {"× 100 000": 1e5, "× 500 000": 5e5, "× 1 000 000": 1e6, "× 5 000 000": 5e6}
FACTOR_DEFECTO = "× 500 000"
FILAS_BITACORA = 12
AVISO_DEMO = "Datos demo para UTP a 100 m; la simulación real llega con el ARQ"


def _pct(x: float) -> str:
    return f"{x * 100:.0f} %"


class PestanaEnlace(PaginaDesplazable):
    def __init__(self, master: tk.Misc, fuentes: theme.Fuentes,
                 abrir_senal: Callable[[object], None],
                 al_estado: Callable[[str], None] = lambda _t: None) -> None:
        super().__init__(master, ANCHO_PAGINA, ALTO_PAGINA)
        self.f = fuentes
        self.abrir_senal = abrir_senal
        self.al_estado = al_estado
        self.p: Parametros | None = None
        self.esc: Escenario = demo.escenario_demo()   # fase 5: aquí entra el escenario del ARQ
        self.t_total = E.duracion_total(self.esc)
        self.cursor = 0.0                             # s
        self._idx_cache = -1
        self._link: int | None = None                 # envío de DATOS que abre el enlace
        self._simplex = False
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
                              fg=theme.TINTA, bg=theme.RESALTADOR, padx=8, pady=2)
        self._p(self.aviso, 498, 72)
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
        self.v_factor = tk.StringVar(value=FACTOR_DEFECTO)
        cb = ttk.Combobox(w, textvariable=self.v_factor, values=list(FACTORES),
                          state="readonly", font=self.f.etiqueta, width=14)
        cb.place(in_=w, x=1296 - 281, y=382 - 57, width=120, height=26)
        cb.bind("<<ComboboxSelected>>", self._al_cambiar_factor)

        self.cvf = tk.Canvas(w, width=1112, height=64, bg=theme.PAPEL, highlightthickness=0)
        self._p(self.cvf, 304, 440)
        self.cvm = tk.Canvas(w, width=1112, height=100, bg=theme.PAPEL, highlightthickness=0)
        self._p(self.cvm, 304, 515)
        self.cvb = tk.Canvas(w, width=1112, height=324, bg=theme.PAPEL, highlightthickness=0)
        self._p(self.cvb, 304, 628)
        self.cvb.bind("<Button-1>", self._clic_bitacora)

        # simplex: sin respuestas no hay diagrama que mostrar
        self.f_simplex = tk.Frame(self.interior, bg=theme.PAPEL)
        tk.Label(self.f_simplex, text="Simplex: solo A → B", font=self.f.titulo,
                 fg=theme.TINTA, bg=theme.PAPEL).pack(anchor="w", pady=(0, 8))
        tk.Label(self.f_simplex, font=self.f.cuerpo, fg=theme.TINTA2, bg=theme.PAPEL,
                 justify="left", wraplength=760, anchor="w",
                 text=("En un enlace simplex los datos viajan en un solo sentido, así que B no "
                       "puede devolver ACK ni NAK. Sin respuestas no hay ventana, retroceso ni "
                       "reenvío que dibujar, y un diagrama con flechas de regreso no "
                       "correspondería a este modo.\n\nElige Semidúplex o Dúplex en la columna "
                       "para ver el diagrama.")).pack(anchor="w")

    # ------------------------------------------------------------------ datos
    def actualizar(self, p: Parametros) -> None:
        self.p = p
        simplex = p.sentido is Sentido.SIMPLEX
        dif = demo.diferencias_con_demo(p)
        if simplex != self._simplex:
            self._simplex = simplex
            self._mostrar_modo()
        if dif:
            self.v_aviso.set(AVISO_DEMO)
            self.aviso.configure(bg=theme.RESALTADOR, fg=theme.TINTA)
        else:
            self.v_aviso.set("Datos demo: la simulación real llega con el ARQ")
            self.aviso.configure(bg=theme.PAPEL, fg=theme.TINTA2)

    def _mostrar_modo(self) -> None:
        if self._simplex:
            self.rep.cancelar()
            self.rep.reproduciendo = False
            self.c.place_forget()
            self.f_simplex.place(in_=self.interior, x=304 - 281, y=72 - 57, width=800,
                                 height=300)
            self.al_estado("Simplex")
        else:
            self.f_simplex.place_forget()
            self.c.place(x=0, y=0)
            self._iconos()

    def _duracion(self) -> float:
        return max(self.t_total * FACTORES[self.v_factor.get()], 0.5)

    def _al_cambiar_factor(self, _e: object = None) -> None:
        self.rep.duracion = self._duracion()

    def reiniciar(self) -> None:
        """Botón "Reiniciar transmisión": vuelve al inicio y reproduce."""
        if self._simplex:
            return
        self.rep.duracion = self._duracion()
        self.rep.arrancar()

    # ------------------------------------------------------------------ reproducción
    def _al_progreso(self, progreso: float) -> None:
        self.cursor = progreso * self.t_total
        self._dibujar_todo()

    def _alternar(self) -> None:
        if self._simplex:
            return
        if self.rep.progreso >= 1.0:
            self.reiniciar()
        else:
            self.rep.alternar()

    def _saltar(self, delta: int) -> None:
        if self._simplex:
            return
        k = E.indice_evento(self.esc, self.cursor)
        nuevo = max(0, min(k + delta, len(self.esc.eventos)))
        t = 0.0 if nuevo == 0 else self.esc.eventos[nuevo - 1].t
        self.rep.saltar(t / self.t_total if self.t_total else 0.0)

    def _iconos(self) -> None:
        self.b_play.poner_icono("pausa" if self.rep.reproduciendo else "play")
        k = E.indice_evento(self.esc, self.cursor)
        self.b_ant.habilitar(k > 0)
        self.b_sig.habilitar(k < len(self.esc.eventos))
        if not self._simplex:
            self.al_estado("Transmitiendo" if self.rep.reproduciendo else
                           ("Completo" if self.rep.progreso >= 1.0 else "En pausa"))

    def _al_mostrar(self, e: tk.Event) -> None:
        if e.widget is not self:
            return
        if self._simplex:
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
        cur_us = self.cursor * 1e6
        off = E.desplazamiento(cur_us)
        xc = E.x_de_t(cur_us, off)
        nombre = demo.ETIQUETA_CHECK[esc.deteccion]

        # rejilla y eje de tiempo
        for k in range(math.floor(off), math.floor(off) + E.US_VISIBLES + 1):
            x = E.x_de_t(k, off)
            if x < E.X_BASE - 1 or x > 1104:
                continue
            cv.create_line(x, E.Y_REJ[0], x, E.Y_REJ[1], fill=theme.REGLA_SUAVE)
            if k % 2 == 0:
                if x > 1060:                              # la última marca lleva la unidad
                    cv.create_text(1108, 233, text=f"{k} µs", anchor="e", fill=theme.TINTA2,
                                   font=self.f.dato)
                else:
                    cv.create_text(x, 233, text=str(k), fill=theme.TINTA2, font=self.f.dato)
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

        # anotaciones
        for ev in esc.eventos:
            if ev.tipo is TipoEvento.DATOS and ev.t <= self.cursor + E.EPS:
                texto = E.etiqueta_anotacion(esc, ev, nombre)
                if texto:
                    tf = E.duracion_trama(esc, ev) * 1e6
                    s, tp = ev.t_salida * 1e6, tm.tp * 1e6
                    cx = E.x_de_t(s + tp + (tf / 2 if ev.estado is not Estado.PERDIDA
                                            else tf / 2 - tp / 2), off)
                    color = {Estado.DANADA: theme.ERROR, Estado.PERDIDA: theme.PERDIDA,
                             Estado.DESCARTADA: theme.DATOS}[ev.estado]
                    cv.create_text(cx, 199, text=texto, fill=color, font=self.f.etiqueta)
            elif ev.tipo is TipoEvento.TEMPORIZADOR:
                self._temporizador(ev, off, xc)
            elif ev.tipo is TipoEvento.NAK and ev.t <= self.cursor + E.EPS:
                x1 = E.x_de_t(ev.t * 1e6, off)          # llegada del NAK a A
                cv.create_text(x1, 18, text=E.texto_retroceso(esc, ev.seq), fill=theme.ERROR,
                               font=self.f.cuerpo_medio)
        grupo = E.grupo_reenvio(esc, self.cursor)
        if grupo:
            xa = E.x_de_t(grupo[0].t_salida * 1e6, off)
            xb = E.x_de_t((grupo[-1].t_salida + E.duracion_trama(esc, grupo[-1])) * 1e6, off)
            cv.create_line(xa, 36, xa, 30, xb, 30, xb, 36, fill=theme.TINTA, width=1.5)
            cv.create_text((xa + xb) / 2, 18, fill=theme.TINTA, font=self.f.cuerpo_medio,
                           text=E.frase_reenvio([g.seq for g in grupo]))

        # lo que se salió por la izquierda no debe pisar las etiquetas A y B
        cv.create_rectangle(0, 0, E.X_BASE - 4, 270, fill=theme.PAPEL, outline="")
        for letra, sub, y in (("A", "emisor", E.Y_A), ("B", "receptor", E.Y_B)):
            cv.create_text(0, y - 6, text=letra, anchor="w", fill=theme.TINTA, font=self.f.marca)
            cv.create_text(0, y + 13, text=sub, anchor="w", fill=theme.TINTA2,
                           font=self.f.etiqueta)

        # cursor
        cv.create_line(xc, 30, xc, 246, fill=theme.TINTA, width=1.5)
        etiqueta = f"{cur_us:.2f} µs"
        ancho = self.f.dato.measure(etiqueta) + 16
        cv.create_rectangle(xc - ancho / 2, 246, xc + ancho / 2, 266, fill=theme.RESALTADOR,
                            outline="")
        cv.create_text(xc, 256, text=etiqueta, fill=theme.TINTA, font=self.f.dato)

    def _trama(self, ev: Evento, tm: E.Tiempos, off: float, xc: float) -> None:
        cv = self.cvd
        tf = E.duracion_trama(self.esc, ev)
        perdida = ev.estado is Estado.PERDIDA
        poly = [(x - E.PX_POR_US * off, y)
                for x, y in E.poligono_datos(ev, tf, tm.tp, perdida)]
        plano = [c for p in poly for c in p]
        centro = E.x_de_t(ev.t_salida * 1e6 + 0.79, off)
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
        cv = self.cvd
        a, b = E.flecha_respuesta(ev, tm.ta, tm.tp)
        a, b = (a[0] - E.PX_POR_US * off, a[1]), (b[0] - E.PX_POR_US * off, b[1])
        if b[0] < E.X_BASE - 4 or a[0] > 1110:
            return
        color = theme.ERROR if ev.tipo is TipoEvento.NAK else theme.ACK
        parte = E.recortar_segmento(a, b, xc)
        if parte is not None:
            cv.create_line(*parte[0], *parte[1], fill=theme.PAPEL, width=6)
        if b[0] > xc:                                    # el tramo que falta, en gris
            cv.create_line(*a, *b, fill=theme.PERDIDA, width=1.5, arrow="last",
                           arrowshape=(8, 10, 4))
        if parte is not None:
            cv.create_line(*parte[0], *parte[1], fill=color, width=2.5,
                           arrow="last" if b[0] <= xc else "none", arrowshape=(8, 10, 4))
        llego = b[0] <= xc
        cv.create_text(b[0], 48, text=f"{ev.tipo.value} {ev.seq}",
                       fill=color if llego else theme.PERDIDA, font=self.f.etiqueta_medio)

    def _temporizador(self, ev: Evento, off: float, xc: float) -> None:
        """Marca "temporizador N" sobre la línea de A, en el instante en que vence."""
        cv = self.cvd
        x = E.x_de_t(ev.t * 1e6, off)
        if x < E.X_BASE or x > 1104:
            return
        vencido = x <= xc + 0.5
        color = theme.TINTA if vencido else theme.PERDIDA
        cv.create_oval(x - 5, E.Y_A - 5, x + 5, E.Y_A + 5, fill=theme.RESALTADOR if vencido
                       else theme.PAPEL, outline=color, width=2)
        cv.create_text(x - 9, 46, text=f"temporizador {ev.seq}", anchor="e", fill=color,
                       font=self.f.etiqueta_medio)

    def _dibujar_cifras(self, k: int) -> None:
        cv = self.cvf
        cv.delete("all")
        c = E.cifras(self.esc, self.cursor)
        columnas = [
            (_pct(c.eficiencia), theme.TINTA,
             f"Eficiencia, {c.utiles} útiles de {c.enviadas} enviadas"),
            (f"{c.utiles} de {c.total}", theme.ACK, "Tramas confirmadas"),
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
        entregados, espera = E.bytes_en_b(esc, self.cursor)
        cv.create_text(0, 12, text="Mensaje fragmentado", anchor="w", fill=theme.TINTA,
                       font=self.f.cuerpo_medio)
        cv.create_text(172, 12, anchor="w", fill=theme.TINTA2, font=self.f.cuerpo,
                       text=(f"B ya tiene {entregados} de {len(esc.mensaje)} bytes y espera la "
                             f"trama {espera}." if espera is not None
                             else f"B ya tiene los {len(esc.mensaje)} bytes del mensaje."))
        estados = E.estados_fragmentos(esc, self.cursor)
        m = max(esc.total, 1)
        gap = 8
        cw = (1112 - (m - 1) * gap) / m
        w0, w1 = E.ventana_emisor(esc, self.cursor)
        if w0 < esc.total:
            xa, xb = w0 * (cw + gap), w1 * (cw + gap) + cw
            cv.create_line(xa, 36, xa, 30, xb, 30, xb, 36, fill=theme.TINTA, width=1.5)
            cv.create_text((xa + xb) / 2, 14, text="Ventana del emisor", fill=theme.TINTA,
                           font=self.f.cuerpo_medio)
        for k, estado in enumerate(estados):
            x = k * (cw + gap)
            texto = esc.fragmentos[k].decode("utf-8", "replace")
            if estado == "confirmada":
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
                cv.create_text(x + cw - 8, 56, text=estado, anchor="e", fill=color,
                               font=self.f.etiqueta)
                cv.create_text(x + 8, 78, text=texto, anchor="w", fill=theme.TINTA,
                               font=self.f.dato)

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
        for x, anchor, texto in ((64, "e", "t (µs)"), (74, "w", "Sentido"), (138, "w", "Trama"),
                                 (214, "w", "Seq"), (244, "w", "Qué pasó")):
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
            cv.create_text(64, y, text=f"{ev.t * 1e6:.2f}", anchor="e", fill=theme.TINTA2,
                           font=self.f.dato)
            cv.create_text(74, y, text=ev.direccion.value, anchor="w", fill=theme.TINTA2,
                           font=self.f.dato)
            cv.create_text(138, y, text=ev.tipo.value, anchor="w", fill=color_tipo,
                           font=self.f.cuerpo_medio)
            cv.create_text(214, y, text=str(ev.seq), anchor="w", fill=theme.TINTA2,
                           font=self.f.dato)
            cv.create_text(244, y, text=ev.descripcion, anchor="w", fill=normal,
                           font=self.f.cuerpo_medio if actual else self.f.cuerpo)

    def _clic_bitacora(self, e: tk.Event) -> None:
        if self._link is not None and e.y < 28 and e.x > 800:
            self.abrir_senal(E.escena_de_evento(self.esc, self._link))
