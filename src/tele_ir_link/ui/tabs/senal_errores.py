"""Pestaña "Señal y errores": osciloscopio, tabla de métodos de detección y Hamming.

Solo dibuja. La señal sale de ui/senal.py, la tabla y el ejemplo de ui/errores.py y la
trama de ui/demo.py (hasta que el ARQ real entregue las tramas).
"""

from __future__ import annotations

import time
import tkinter as tk
import zlib
from bisect import bisect_right
from tkinter import ttk

from tele_ir_link.canal import MEDIOS
from tele_ir_link.ui import demo, errores, senal, theme
from tele_ir_link.ui.escena import EscenaTrama
from tele_ir_link.ui.parametros import Parametros
from tele_ir_link.ui.tabs.base import BotonIcono, PaginaDesplazable

ANCHO_PAGINA = 1135
ALTO_PAGINA = 903

# Geometría del osciloscopio (coordenadas del Canvas de 1112x468)
X0 = 120
ANCHO_BIT = 61
N_BITS = 16
X1 = X0 + ANCHO_BIT * N_BITS          # 1096
CY = (150, 262, 374)                  # A envía, llega a B, B interpreta
AMP = 24
REJ_Y = (102, 432)
FONDO_CELDA = "#16242F"

DURACIONES = {"2 s por tramo": 2.0, "5 s por tramo": 5.0, "10 s por tramo": 10.0,
              "20 s por tramo": 20.0}
FRAME_MS = 16


def _lista_bytes(indices: list[int]) -> str:
    nums = [str(i + 1) for i in indices]
    if len(nums) == 1:
        return f"byte {nums[0]}"
    return "bytes " + ", ".join(nums[:-1]) + " y " + nums[-1]


class PestanaSenal(PaginaDesplazable):
    def __init__(self, master: tk.Misc, fuentes: theme.Fuentes) -> None:
        super().__init__(master, ANCHO_PAGINA, ALTO_PAGINA)
        self.f = fuentes
        self.p: Parametros | None = None
        self.escena: EscenaTrama | None = None
        self.w0 = 0                       # primer byte de la ventana de 2 bytes
        self.reproduciendo = True
        self.progreso = 0.0
        self.duracion = DURACIONES["5 s por tramo"]
        self._t_ult = 0.0
        self._after: str | None = None
        self._debounce: str | None = None
        self._bits_hechos = 0
        self._primera_vez = True
        self._geom: dict = {}
        self._construir()
        self.bind("<Map>", self._al_mostrar)
        self.bind("<Unmap>", self._al_ocultar)

    # ------------------------------------------------------------------ widgets
    def _construir(self) -> None:
        w = self.interior
        # título
        cab = tk.Frame(w, bg=theme.PAPEL)
        self.poner(cab, 304, 68)
        self.v_titulo = tk.StringVar()
        self.v_sub = tk.StringVar()
        tk.Label(cab, textvariable=self.v_titulo, font=self.f.titulo, fg=theme.TINTA,
                 bg=theme.PAPEL).pack(side="left", anchor="s")
        tk.Label(cab, textvariable=self.v_sub, font=self.f.cuerpo, fg=theme.TINTA2,
                 bg=theme.PAPEL).pack(side="left", anchor="s", padx=(14, 0))

        # reproducción
        self.b_ant = BotonIcono(w, "anterior", lambda: self._mover(-2))
        self.b_play = BotonIcono(w, "pausa", self._alternar, activo=True)
        self.b_sig = BotonIcono(w, "siguiente", lambda: self._mover(2))
        self.poner(self.b_ant, 304, 100)
        self.poner(self.b_play, 342, 100)
        self.poner(self.b_sig, 380, 100)
        self.v_evento = tk.StringVar()
        self.v_evento_txt = tk.StringVar()
        tk.Label(w, textvariable=self.v_evento, font=self.f.cuerpo_medio, fg=theme.TINTA,
                 bg=theme.PAPEL).place(in_=w, x=430 - 281, y=100 - 57, height=34)
        tk.Label(w, textvariable=self.v_evento_txt, font=self.f.cuerpo, fg=theme.TINTA2,
                 bg=theme.PAPEL).place(in_=w, x=543 - 281, y=100 - 57, height=34)
        tk.Label(w, text="Cámara lenta", font=self.f.etiqueta, fg=theme.TINTA2,
                 bg=theme.PAPEL).place(in_=w, x=1206 - 281, y=100 - 57, height=34)
        self.v_dur = tk.StringVar(value="5 s por tramo")
        cb = ttk.Combobox(w, textvariable=self.v_dur, values=list(DURACIONES),
                          state="readonly", font=self.f.etiqueta, width=14)
        cb.place(in_=w, x=1296 - 281, y=104 - 57, width=120, height=26)
        cb.bind("<<ComboboxSelected>>", self._al_cambiar_duracion)

        # osciloscopio
        self.cv = tk.Canvas(w, width=1112, height=468, bg=theme.OSC_FONDO, highlightthickness=0)
        self.poner(self.cv, 304, 148)
        self.v_nota = tk.StringVar()
        tk.Label(w, textvariable=self.v_nota, font=self.f.etiqueta, fg=theme.TINTA2,
                 bg=theme.PAPEL).place(in_=w, x=304 - 281, y=617 - 57)

        # tabla de métodos
        tk.Label(w, text="¿Qué método detecta este error?", font=self.f.titulo,
                 fg=theme.TINTA, bg=theme.PAPEL).place(in_=w, x=304 - 281, y=636 - 57)
        self.tabla = tk.Canvas(w, width=712, height=216, bg=theme.PAPEL, highlightthickness=0)
        self.poner(self.tabla, 304, 662)
        fila = tk.Frame(w, bg=theme.PAPEL)
        self.poner(fila, 304, 884)
        tk.Label(fila, text="Distancia de Hamming entre lo enviado y lo recibido:",
                 font=self.f.cuerpo_medio, fg=theme.TINTA, bg=theme.PAPEL).pack(side="left")
        tk.Label(fila, text="Pendiente", font=self.f.etiqueta_medio, fg=theme.TINTA2,
                 bg=theme.RESALTADOR, padx=6).pack(side="left", padx=(8, 0))
        self.v_ham = tk.StringVar()
        tk.Label(w, textvariable=self.v_ham, font=self.f.cuerpo, fg=theme.TINTA2,
                 bg=theme.PAPEL, justify="left", wraplength=712,
                 anchor="w").place(in_=w, x=304 - 281, y=908 - 57)

        # Hamming
        tk.Frame(w, bg=theme.REGLA_SUAVE, width=1, height=304).place(
            in_=w, x=1040 - 281, y=640 - 57)
        self.ham = tk.Canvas(w, width=356, height=310, bg=theme.PAPEL, highlightthickness=0)
        self.poner(self.ham, 1060, 636)

    # ------------------------------------------------------------------ datos
    def actualizar(self, p: Parametros) -> None:
        """Recibe los parámetros nuevos (con una pequeña espera para no redibujar al arrastrar)."""
        self.p = p
        if self._debounce is not None:
            self.after_cancel(self._debounce)
        self._debounce = self.after(60, self._aplicar)

    def _aplicar(self) -> None:
        self._debounce = None
        if self.p is None:
            return
        nueva = demo.escena_demo(self.p)
        if self.escena is None or nueva.recibida != self.escena.recibida \
                or nueva.medio != self.escena.medio:
            malos = nueva.bytes_danados
            self.w0 = senal.ventana_bits(malos[0] if malos else 0, len(nueva.recibida))
        self.escena = nueva
        self.w0 = senal.ventana_bits(self.w0, len(nueva.recibida))
        self._dibujar_inferior()
        self._reiniciar()

    # ------------------------------------------------------------------ cálculo de la ventana
    def _ventana(self) -> dict:
        e, p = self.escena, self.p
        medio = MEDIOS[e.medio]
        perfil = senal.perfil_de_medio(e.medio)
        b0 = self.w0 * 8
        env = senal.bits_de_bytes(e.enviada)[b0:b0 + N_BITS]
        rec = senal.bits_de_bytes(e.recibida)[b0:b0 + N_BITS]
        vol = [v - b0 for v in e.volteados if 0 <= v - b0 < N_BITS]
        zg = senal.zona_impulso(e.volteados)
        zona = None
        if zg is not None:
            ini, fin = max(zg[0] - b0, 0), min(zg[1] - b0, N_BITS - 1)
            zona = (ini, fin) if ini <= fin else None
        semilla = e.seq * 100_003 + self.w0 * 101 + zlib.crc32(e.medio.encode())
        sigma = senal.ruido_sigma(medio.snr_db(p.distancia_m))
        muestras = senal.senal_recibida(rec, perfil, sigma=sigma, zona=zona, semilla=semilla)
        t_bit = senal.duracion_bit_s(medio.velocidad_bps)
        t_ini = e.t_salida_s + medio.retardo_propagacion_s(p.distancia_m) + b0 * t_bit
        return dict(perfil=perfil, env=env, rec=rec, vol=vol, zona=zona, muestras=muestras,
                    t_bit=t_bit, t_ini=t_ini, t_fin=t_ini + N_BITS * t_bit)

    # ------------------------------------------------------------------ dibujo del osciloscopio
    def _dibujar_escena(self) -> None:
        e = self.escena
        g = self._geom = self._ventana()
        perfil: senal.Perfil = g["perfil"]
        cv = self.cv
        cv.delete("all")
        n = len(e.recibida)

        # título y descripción
        cv.create_text(16, 23, text="Osciloscopio", anchor="w", fill=theme.OSC_TEXTO,
                       font=self.f.titulo)
        fac, uni = senal.escala_tiempo(g["t_fin"])
        a, b = (self.w0 + 1, self.w0 + 2)
        cv.create_text(X0, 23, anchor="w", fill=theme.OSC_TENUE, font=self.f.cuerpo,
                       text=(f"Bytes {a} y {b}, tal como llegan a B entre "
                             f"{g['t_ini'] * fac:.2f} y {g['t_fin'] * fac:.2f} {uni}. "
                             "Haz clic en otro byte para verlo."))
        cv.create_text(X1, 23, anchor="e", fill=theme.OSC_TENUE, font=self.f.etiqueta,
                       text=perfil.regla)

        # tira de bytes
        cv.create_text(16, 61, text=f"Trama, {n} bytes", anchor="w", fill=theme.OSC_TENUE,
                       font=self.f.etiqueta)
        paso = (X1 - X0) / n
        malos = set(e.bytes_danados)
        for i, byte in enumerate(e.recibida):
            x = X0 + paso * i
            izq, der = x, x + max(paso - 6, 1.5)
            sel = i in (self.w0, self.w0 + 1)
            tag = f"byte{i}"
            cv.create_rectangle(izq, 47, der, 76, tags=(tag,),
                                fill=theme.OSC_RAFAGA if i in malos else FONDO_CELDA,
                                outline=theme.OSC_CANAL if sel else theme.OSC_REJILLA,
                                width=2 if sel else 1)
            if paso >= 22:
                cv.create_text((izq + der) / 2, 62, text=f"{byte:02X}", tags=(tag,),
                               fill=theme.OSC_ERROR if i in malos else theme.OSC_TEXTO,
                               font=self.f.dato)
            cv.tag_bind(tag, "<Button-1>", lambda _e, i=i: self._elegir_byte(i))
        izq = X0 + paso * self.w0
        der = X0 + paso * (self.w0 + 1) + max(paso - 6, 1.5)
        cv.create_line(izq, 77, X0, 100, fill=theme.OSC_CANAL)
        cv.create_line(der, 77, X1, 100, fill=theme.OSC_CANAL)

        # rejilla y eje de tiempo
        for k in range(N_BITS + 1):
            cv.create_line(X0 + ANCHO_BIT * k, REJ_Y[0], X0 + ANCHO_BIT * k, REJ_Y[1],
                           fill=theme.OSC_REJILLA)
        marcas, unidad = senal.etiquetas_eje(N_BITS * g["t_bit"], N_BITS // 2)
        for k, txt in enumerate(marcas):
            x = X0 + ANCHO_BIT * 2 * k
            if k == len(marcas) - 1:
                cv.create_text(X1 + 3, 448, text=f"{txt} {unidad}", anchor="e",
                               fill=theme.OSC_TENUE, font=self.f.etiqueta)
            else:
                cv.create_text(x, 448, text=txt, fill=theme.OSC_TENUE, font=self.f.etiqueta)

        # etiquetas de las trazas
        sub_a = "señal limpia" if perfil.eje == "tensión" else "señal limpia\nintensidad de luz"
        cv.create_text(16, CY[0] - 8, text="A envía", anchor="w", fill=theme.OSC_ENVIA,
                       font=self.f.cuerpo_medio)
        cv.create_text(16, CY[0] + 8, text=sub_a, anchor="nw", fill=theme.OSC_TENUE,
                       font=self.f.etiqueta)
        cv.create_text(16, CY[1] - 8, text="Llega a B", anchor="w", fill=theme.OSC_CANAL,
                       font=self.f.cuerpo_medio)
        cv.create_text(16, CY[1] + 8, anchor="nw", fill=theme.OSC_TENUE, font=self.f.etiqueta,
                       text=f"con ruido\nseñal ilustrativa\n{perfil.umbral_txt}")
        cv.create_text(16, CY[2] - 8, text="B interpreta", anchor="w", fill=theme.OSC_RECIBE,
                       font=self.f.cuerpo_medio)
        cv.create_text(16, CY[2] + 8, text="bits leídos", anchor="nw", fill=theme.OSC_TENUE,
                       font=self.f.etiqueta)

        # zona de impulso
        if g["zona"]:
            ini, fin = g["zona"]
            xa, xb = X0 + ANCHO_BIT * ini, X0 + ANCHO_BIT * (fin + 1)
            cv.create_rectangle(xa, 206, xb, 320, fill=theme.OSC_RAFAGA, outline="")
            cv.create_text(xb - 8, 217, text="ruido impulsivo", anchor="e",
                           fill=theme.OSC_ERROR, font=self.f.etiqueta)

        # umbral
        yu = senal.y_de_nivel(senal.umbral(perfil), perfil, CY[1], AMP)
        cv.create_line(X0, yu, X1, yu, fill=theme.OSC_TENUE, dash=(3, 4))

        # puntos de las trazas (se revelan con la animación)
        y_env = [senal.y_de_nivel(senal.nivel_nominal(b, perfil), perfil, CY[0], AMP)
                 for b in g["env"]]
        y_rec = [senal.y_de_nivel(senal.nivel_nominal(b, perfil), perfil, CY[2], AMP)
                 for b in g["rec"]]
        g["pts_a"] = self._escalones(y_env)
        g["pts_c"] = self._escalones(y_rec)
        g["y_rec"] = y_rec
        mpb = senal.MUESTRAS_POR_BIT
        g["pts_b"] = [(X0 + ANCHO_BIT * i / mpb,
                       senal.y_de_nivel(v, perfil, CY[1], AMP))
                      for i, v in enumerate(g["muestras"])]
        for clave in ("pts_a", "pts_b", "pts_c"):
            g["xs_" + clave[-1]] = [x for x, _ in g[clave]]
        self._id_a = cv.create_line(X0, CY[0], X0, CY[0], fill=theme.OSC_ENVIA, width=2.5)
        self._id_b = cv.create_line(X0, CY[1], X0, CY[1], fill=theme.OSC_CANAL, width=1.5)
        self._id_c = cv.create_line(X0, CY[2], X0, CY[2], fill=theme.OSC_RECIBE, width=2.5)
        self._id_barrido = cv.create_line(X0, REJ_Y[0], X0, REJ_Y[1], fill=theme.OSC_TEXTO,
                                          dash=(2, 3), state="hidden")
        self._bits_hechos = 0

    @staticmethod
    def _escalones(ys: list[float]) -> list[tuple[float, float]]:
        pts: list[tuple[float, float]] = []
        for b, y in enumerate(ys):
            xb = X0 + ANCHO_BIT * b
            pts.append((xb, ys[b - 1] if b else y))
            pts.append((xb, y))
            pts.append((xb + ANCHO_BIT, y))
        return pts

    @staticmethod
    def _cortar(pts: list[tuple[float, float]], xs: list[float], x: float) -> list[float]:
        k = bisect_right(xs, x)
        plano = [c for p in pts[:k] for c in p]
        if 0 < k < len(pts):
            (xa, ya), (xb, yb) = pts[k - 1], pts[k]
            if xb > xa:
                plano += [x, ya + (yb - ya) * (x - xa) / (xb - xa)]
        if len(plano) < 4:
            plano = [X0, pts[0][1], X0, pts[0][1]]
        return plano

    def _dibujar_progreso(self) -> None:
        g = self._geom
        if not g:
            return
        cv = self.cv
        x = X0 + (X1 - X0) * self.progreso
        cv.coords(self._id_a, *self._cortar(g["pts_a"], g["xs_a"], x))
        cv.coords(self._id_b, *self._cortar(g["pts_b"], g["xs_b"], x))
        cv.coords(self._id_c, *self._cortar(g["pts_c"], g["xs_c"], x))
        fin = self.progreso >= 1.0
        cv.itemconfigure(self._id_barrido, state="hidden" if fin or self.progreso <= 0
                         else "normal")
        cv.coords(self._id_barrido, x, REJ_Y[0], x, REJ_Y[1])
        # cada bit aparece al muestrearse (centro del bit)
        while self._bits_hechos < N_BITS:
            b = self._bits_hechos
            xc = X0 + ANCHO_BIT * (b + 0.5)
            if xc > x and not fin:
                break
            self._mostrar_bit(b, xc)
            self._bits_hechos += 1

    def _mostrar_bit(self, b: int, xc: float) -> None:
        g, cv = self._geom, self.cv
        malo = b in g["vol"]
        cv.create_text(xc, 112, text=str(g["env"][b]), fill=theme.OSC_ENVIA,
                       font=self.f.dato)
        cv.create_text(xc, 419, text=str(g["rec"][b]), font=self.f.dato,
                       fill=theme.OSC_ERROR if malo else theme.OSC_RECIBE)
        v = g["muestras"][senal.indice_centro(b)]
        y = senal.y_de_nivel(v, g["perfil"], CY[1], AMP)
        cv.create_oval(xc - 3, y - 3, xc + 3, y + 3, outline="",
                       fill=theme.OSC_ERROR if malo else theme.OSC_TEXTO)
        if malo:
            yr = g["y_rec"][b]
            cv.create_line(X0 + ANCHO_BIT * b, yr, X0 + ANCHO_BIT * (b + 1), yr,
                           fill=theme.OSC_ERROR, width=4)

    # ------------------------------------------------------------------ animación
    def _reiniciar(self) -> None:
        self._cancelar_tick()
        self.progreso = 0.0
        self.reproduciendo = True
        self._dibujar_escena()
        self._dibujar_progreso()
        self._textos_ventana()
        self._iconos()
        self._t_ult = time.monotonic()
        if self.winfo_ismapped():
            self._primera_vez = False
            self._programar()

    def _programar(self) -> None:
        if self._after is None:
            self._after = self.after(FRAME_MS, self._tick)

    def _cancelar_tick(self) -> None:
        if self._after is not None:
            self.after_cancel(self._after)
            self._after = None

    def _tick(self) -> None:
        self._after = None
        ahora = time.monotonic()
        if self.reproduciendo:
            self.progreso = min(1.0, self.progreso + (ahora - self._t_ult) / self.duracion)
        self._t_ult = ahora
        self._dibujar_progreso()
        if self.progreso >= 1.0:
            self.reproduciendo = False
            self._iconos()
        elif self.reproduciendo:
            self._programar()

    def _alternar(self) -> None:
        if self.progreso >= 1.0:           # terminó: repetir desde el inicio
            self._reiniciar()
            return
        self.reproduciendo = not self.reproduciendo
        self._iconos()
        if self.reproduciendo:
            self._t_ult = time.monotonic()
            self._programar()
        else:
            self._cancelar_tick()          # pausar congela: no se programa nada más

    def _iconos(self) -> None:
        self.b_play.poner_icono("pausa" if self.reproduciendo else "play")
        n = len(self.escena.recibida) if self.escena else 0
        self.b_ant.habilitar(self.w0 > 0)
        self.b_sig.habilitar(self.w0 < n - 2)

    def _al_cambiar_duracion(self, _e: object = None) -> None:
        self.duracion = DURACIONES[self.v_dur.get()]

    def _al_mostrar(self, e: tk.Event) -> None:
        if e.widget is not self or self.escena is None:
            return
        if self._primera_vez:
            self._reiniciar()
        elif self.reproduciendo:
            self._t_ult = time.monotonic()
            self._programar()

    def _al_ocultar(self, e: tk.Event) -> None:
        if e.widget is self:
            self._cancelar_tick()          # fuera de pantalla no consume CPU

    # ------------------------------------------------------------------ navegación
    def _elegir_byte(self, i: int) -> None:
        self.w0 = senal.ventana_bits(i, len(self.escena.recibida))
        self._reiniciar()

    def _mover(self, delta: int) -> None:
        nuevo = senal.ventana_bits(self.w0 + delta, len(self.escena.recibida))
        if nuevo != self.w0:
            self.w0 = nuevo
            self._reiniciar()

    # ------------------------------------------------------------------ textos
    def _textos_ventana(self) -> None:
        e = self.escena
        n = len(e.volteados)
        self.v_titulo.set(f"Señal de la trama {e.seq}")
        self.v_sub.set("Primer envío, dañada en el canal" if n else "Primer envío, sin daño")
        self.v_evento.set(f"Evento {demo.EVENTO_DEMO[0]} de {demo.EVENTO_DEMO[1]}")
        cuando = {0: "llega a B sin errores", 1: "llega a B con 1 bit invertido"}.get(
            n, f"llega a B con {n} bits invertidos")
        self.v_evento_txt.set(f"La trama {e.seq} {cuando}.")
        nota = "Señal ilustrativa, dibujada a partir de los bits enviados y recibidos."
        extra = self._geom["perfil"].nota
        self.v_nota.set(nota + (f" · {extra}" if extra else ""))

    # ------------------------------------------------------------------ tabla y Hamming
    def _dibujar_inferior(self) -> None:
        e = self.escena
        filas = errores.evaluar_metodos(e.enviada, e.recibida, e.metodo)
        t = self.tabla
        t.delete("all")
        t.create_text(8, 11, text="Método", anchor="w", fill=theme.TINTA2, font=self.f.etiqueta)
        t.create_text(116, 11, text="Qué pasa en esta trama", anchor="w", fill=theme.TINTA2,
                      font=self.f.etiqueta)
        t.create_text(704, 11, text="¿Lo detecta?", anchor="e", fill=theme.TINTA2,
                      font=self.f.etiqueta)
        t.create_line(0, 22, 712, 22, fill=theme.TINTA)
        for i, fila in enumerate(filas):
            y0 = 23 + 48 * i
            if fila.en_uso:
                t.create_rectangle(0, y0, 712, y0 + 48, fill=theme.RESALTADOR, outline="")
            t.create_text(8, y0 + 24, text=fila.nombre, anchor="w", fill=theme.TINTA,
                          font=self.f.cuerpo_medio)
            t.create_text(116, y0 + 24, text=fila.texto, anchor="w", fill=theme.TINTA,
                          font=self.f.cuerpo, width=490)
            t.create_text(704, y0 + 24, text="Sí" if fila.detecta else "No", anchor="e",
                          fill=theme.ACK if fila.detecta else theme.ERROR,
                          font=self.f.cifra)
            t.create_line(0, y0 + 48, 712, y0 + 48, fill=theme.REGLA)

        malos = e.bytes_danados
        donde = f" los {_lista_bytes(malos)}" if len(malos) > 1 else \
            (f" el {_lista_bytes(malos)}" if malos else " la trama")
        self.v_ham.set("Falta una función de distancia en hamming.py. Sería el número de "
                       f"posiciones de bit en las que difieren{donde}.")
        self._dibujar_hamming(len(e.volteados))

    def _dibujar_hamming(self, n_invertidos: int) -> None:
        ej = errores.ejemplo_hamming()
        h = self.ham
        h.delete("all")
        h.create_text(0, 10, text="Corrección con Hamming (7,4)", anchor="w",
                      fill=theme.TINTA, font=self.f.cuerpo_medio)
        h.create_text(0, 32, text=f"Ejemplo aparte con los 4 bits de datos {ej.nibble:04b}",
                      anchor="w", fill=theme.TINTA2, font=self.f.etiqueta)
        h.create_text(0, 59, text="Se envía", anchor="w", fill=theme.TINTA, font=self.f.etiqueta)
        h.create_text(0, 125, text="Llega con un bit invertido", anchor="w", fill=theme.TINTA,
                      font=self.f.etiqueta)
        for i in range(7):
            x = i * 51
            h.create_rectangle(x, 72, x + 46, 106, fill=theme.PAPEL, outline=theme.REGLA)
            h.create_text(x + 23, 89, text=str(ej.enviado[i]), font=self.f.dato, fill=theme.TINTA)
            malo = i + 1 == ej.posicion_invertida
            h.create_rectangle(x, 138, x + 46, 172, outline=theme.ERROR if malo else theme.REGLA,
                               fill=theme.ERROR if malo else theme.PAPEL)
            h.create_text(x + 23, 155, text=str(ej.recibido[i]), font=self.f.dato,
                          fill=theme.PAPEL if malo else theme.TINTA)
            h.create_text(x + 23, 185, text=errores.ETIQUETAS_HAMMING[i], font=self.f.etiqueta,
                          fill=theme.TINTA2)
        estado = "y se corrige" if ej.corrige else "pero no se corrige"
        h.create_text(0, 217, anchor="w", fill=theme.ACK, font=self.f.cuerpo_medio,
                      text=f"Síndrome {ej.sindrome_bin}: falla la posición {ej.sindrome} {estado}.")
        if n_invertidos == 0:
            frase = "Corrige 1 bit por bloque. Esta trama llegó sin bits invertidos."
        elif n_invertidos == 1:
            frase = "Corrige 1 bit por bloque. Esta trama solo tiene 1 bit invertido."
        else:
            frase = (f"Corrige 1 bit por bloque. Una ráfaga como la de esta trama "
                     f"({n_invertidos} bits invertidos) lo rebasa.")
        h.create_text(0, 243, text=frase, anchor="nw", fill=theme.TINTA2, font=self.f.cuerpo,
                      width=350)
