"""Pestaña "Asíncrona vs síncrona": el mismo mensaje enmarcado de dos maneras y su rendimiento.

Solo dibuja. Los bits y los bloques salen de transmision.py (vía ui/comparacion.py) y la
señal ilustrativa de ui/senal.py. Reutiliza el osciloscopio de "Señal y errores".
"""

from __future__ import annotations

import dataclasses
import math
import tkinter as tk
from tkinter import ttk

from tele_ir_link import transmision as tx
from tele_ir_link.canal import MEDIOS
from tele_ir_link.ui import comparacion as cmp
from tele_ir_link.ui import senal, theme
from tele_ir_link.ui.parametros import Parametros
from tele_ir_link.ui.tabs.base import BotonIcono, PaginaDesplazable
from tele_ir_link.ui.tabs.osciloscopio import (GEOM_ASINCRONA, DatosOsc, Osciloscopio,
                                               Reproductor, Rotulo)

ANCHO_PAGINA = 1135
ALTO_PAGINA = 903
X0, X1 = 120, 1096
FONDO_CELDA = "#16242F"
DURACIONES = {"2 s por tramo": 2.0, "5 s por tramo": 5.0, "10 s por tramo": 10.0,
              "20 s por tramo": 20.0}
PARIDADES = {"Ninguna": None, "Par": "par", "Impar": "impar"}
COLOR_CAMPO = {cmp.INICIO: theme.OSC_CANAL, cmp.DATO: theme.OSC_ENVIA,
               cmp.PARIDAD: theme.OSC_TEXTO, cmp.PARADA: theme.OSC_RECIBE,
               cmp.REPOSO: theme.OSC_TENUE}
COLOR_UTIL, COLOR_EXTRA, COLOR_RELLENO = theme.DATOS, theme.PERDIDA, theme.ERROR


def _pct(x: float) -> str:
    return f"{x * 100:.0f} %"


def _notacion(c: tx.ConfigAsincrona) -> str:
    return f"{c.bits_datos}{ {None: 'N', 'par': 'E', 'impar': 'O'}[c.paridad] }{c.bits_paro}"


class PestanaAsincrona(PaginaDesplazable):
    def __init__(self, master: tk.Misc, fuentes: theme.Fuentes) -> None:
        super().__init__(master, ANCHO_PAGINA, ALTO_PAGINA)
        self.f = fuentes
        self.p: Parametros | None = None
        self.mensaje = b""
        self.idx = 0                      # primer carácter de la ventana asíncrona
        self.blk = 0                      # bloque síncrono mostrado
        self.flips: set[int] = set()      # bits invertidos a mano (índices de la ventana)
        self._aviso = ""
        self._sig: tuple | None = None
        self._win: cmp.VentanaAsincrona | None = None
        self._debounce: str | None = None
        self._construir()
        self.osc = Osciloscopio(self.cva, fuentes)
        self.rep = Reproductor(self, self._pintar, self._iconos, DURACIONES["5 s por tramo"])
        self.bind("<Map>", self._al_mostrar)
        self.bind("<Unmap>", self._al_ocultar)

    # ------------------------------------------------------------------ widgets
    def _construir(self) -> None:
        w = self.interior
        cab = tk.Frame(w, bg=theme.PAPEL)
        self.poner(cab, 304, 68)
        tk.Label(cab, text="Asíncrona vs síncrona", font=self.f.titulo, fg=theme.TINTA,
                 bg=theme.PAPEL).pack(side="left", anchor="s")
        tk.Label(cab, text="Mismo mensaje, dos formas de marcar dónde empieza y termina cada dato",
                 font=self.f.cuerpo, fg=theme.TINTA2, bg=theme.PAPEL).pack(
            side="left", anchor="s", padx=(14, 0))

        self.b_ant = BotonIcono(w, "anterior", lambda: self._mover(-1))
        self.b_play = BotonIcono(w, "pausa", self._alternar, activo=True)
        self.b_sig = BotonIcono(w, "siguiente", lambda: self._mover(1))
        self.poner(self.b_ant, 304, 100)
        self.poner(self.b_play, 342, 100)
        self.poner(self.b_sig, 380, 100)

        # controles propios de la pestaña (la columna no se toca)
        ctrl = tk.Frame(w, bg=theme.PAPEL)
        self.poner(ctrl, 430, 104)
        self.v_datos = tk.StringVar(value="8")
        self.v_paridad = tk.StringVar(value="Ninguna")
        self.v_paro = tk.StringVar(value="1")
        self.v_reposo = tk.StringVar(value="1")
        self.v_ejemplo = tk.BooleanVar(value=False)
        for texto, var, valores, ancho in (
                ("Datos", self.v_datos, ["5", "6", "7", "8"], 3),
                ("Paridad", self.v_paridad, list(PARIDADES), 8),
                ("Parada", self.v_paro, ["1", "2"], 3),
                ("Reposo", self.v_reposo, ["1", "2", "3", "4"], 3)):
            tk.Label(ctrl, text=texto, font=self.f.etiqueta, fg=theme.TINTA2,
                     bg=theme.PAPEL).pack(side="left", padx=(0, 6))
            cb = ttk.Combobox(ctrl, textvariable=var, values=valores, state="readonly",
                              font=self.f.etiqueta, width=ancho)
            cb.pack(side="left", padx=(0, 16))
            cb.bind("<<ComboboxSelected>>", lambda _e: self._cambio_config())
        tk.Checkbutton(ctrl, text="Mensaje de ejemplo con ~ y }", variable=self.v_ejemplo,
                       command=self._cambio_config, font=self.f.etiqueta, fg=theme.TINTA,
                       bg=theme.PAPEL, activebackground=theme.PAPEL, selectcolor=theme.PAPEL,
                       bd=0, highlightthickness=0, cursor="hand2").pack(side="left")

        tk.Label(w, text="Cámara lenta", font=self.f.etiqueta, fg=theme.TINTA2,
                 bg=theme.PAPEL).place(in_=w, x=1206 - 281, y=100 - 57, height=34)
        self.v_dur = tk.StringVar(value="5 s por tramo")
        cb = ttk.Combobox(w, textvariable=self.v_dur, values=list(DURACIONES),
                          state="readonly", font=self.f.etiqueta, width=14)
        cb.place(in_=w, x=1296 - 281, y=104 - 57, width=120, height=26)
        cb.bind("<<ComboboxSelected>>", self._al_cambiar_duracion)

        self.cva = tk.Canvas(w, width=1112, height=322, bg=theme.OSC_FONDO,
                             highlightthickness=0)
        self.poner(self.cva, 304, 144)
        self.cva.bind("<Button-1>", self._clic)
        self.cvs = tk.Canvas(w, width=1112, height=148, bg=theme.PAPEL, highlightthickness=0)
        self.poner(self.cvs, 304, 476)
        self.cvc = tk.Canvas(w, width=1112, height=312, bg=theme.PAPEL, highlightthickness=0)
        self.poner(self.cvc, 304, 634)

    # ------------------------------------------------------------------ datos
    def _config(self) -> tx.ConfigAsincrona:
        return tx.ConfigAsincrona(int(self.v_datos.get()), PARIDADES[self.v_paridad.get()],
                                  int(self.v_paro.get()))

    def actualizar(self, p: Parametros) -> None:
        self.p = p
        if self._debounce is not None:
            self.after_cancel(self._debounce)
        self._debounce = self.after(60, self._aplicar)

    def _cambio_config(self) -> None:
        self.flips.clear()
        self._aplicar()

    def _aplicar(self) -> None:
        self._debounce = None
        if self.p is None:
            return
        p = self.p
        self.mensaje = (cmp.MENSAJE_EJEMPLO if self.v_ejemplo.get()
                        else p.mensaje.encode("utf-8"))
        self.idx = min(self.idx, max(len(self.mensaje) - 1, 0))
        partes = cmp.bloques(self.mensaje, p.fragmento)
        self.blk = min(self.blk, len(partes) - 1)
        self._dibujar_sincrona()
        self._dibujar_comparacion()
        sig = (self.mensaje, self.v_datos.get(), self.v_paridad.get(), self.v_paro.get(),
               self.v_reposo.get(), p.medio, self.idx)
        if sig != self._sig:                   # la señal solo se repite si algo la afecta
            self._sig = sig
            self.flips.clear()
            self._reiniciar()

    # ------------------------------------------------------------------ asíncrona
    def _dibujar_asincrona(self) -> None:
        cv = self.cva
        cv.delete("all")
        self._win = None
        self.osc.d = None
        cv.create_text(16, 23, text="Asíncrona", anchor="w", fill=theme.OSC_TEXTO,
                       font=self.f.titulo)
        if not self.mensaje:
            cv.create_text(X0, 23, anchor="w", fill=theme.OSC_TENUE, font=self.f.cuerpo,
                           text="Escribe un mensaje en la columna para ver sus caracteres.")
            return
        c = self._config()
        p = self.p
        medio = MEDIOS[p.medio]
        perfil = senal.perfil_de_medio(p.medio)
        win = cmp.ventana_asincrona(self.mensaje, self.idx, c, int(self.v_reposo.get()))
        self._win = win
        rec = cmp.invertir(win.bits, self.flips)
        res = cmp.decodificar(rec, c)
        n = len(win.bits)

        glifos = " y ".join(f"«{cmp.texto_caracter(b)}»" for b in win.caracteres)
        paridad = {None: "sin paridad", "par": "paridad par", "impar": "paridad impar"}[c.paridad]
        cv.create_text(130, 23, anchor="w", fill=theme.OSC_TENUE, font=self.f.cuerpo,
                       text=(f"Caracteres {self.idx + 1} y {self.idx + 2}: {glifos}. Cada uno "
                             f"lleva inicio, {c.bits_datos} datos, {paridad} y "
                             f"{c.bits_paro} de parada."
                             if len(win.caracteres) > 1 else
                             f"Carácter {self.idx + 1}: {glifos}. Lleva inicio, {c.bits_datos} "
                             f"datos, {paridad} y {c.bits_paro} de parada."))
        cv.create_text(X1, 23, anchor="e", fill=theme.OSC_CANAL, font=self.f.etiqueta_medio,
                       text=f"LSB primero, como UART · {perfil.regla}")

        # tira de caracteres del mensaje (clic para elegir)
        total = len(self.mensaje)
        visibles = min(18, total)
        ini = max(0, min(self.idx - 8, total - visibles))
        paso = (X1 - X0) / visibles
        cv.create_text(16, 61, text=f"{total} caracteres", anchor="w", fill=theme.OSC_TENUE,
                       font=self.f.etiqueta)
        for k in range(visibles):
            i = ini + k
            sel = i in (self.idx, self.idx + 1)
            x = X0 + paso * k
            tag = f"car{i}"
            cv.create_rectangle(x, 47, x + paso - 6, 76, fill=FONDO_CELDA, tags=(tag,),
                                outline=theme.OSC_CANAL if sel else theme.OSC_REJILLA,
                                width=2 if sel else 1)
            cv.create_text(x + (paso - 6) / 2, 62, text="·" if self.mensaje[i] == 32 else cmp.texto_caracter(self.mensaje[i]),
                           font=self.f.dato, fill=theme.OSC_TEXTO, tags=(tag,))
            cv.tag_bind(tag, "<Button-1>", lambda _e, i=i: self._elegir(i))

        rotulos = [Rotulo(et, COLOR_CAMPO[t], t == cmp.REPOSO) for t, et in win.campos]
        env = win.bits
        datos = DatosOsc(env, rec, perfil, 1.0 / medio.velocidad_bps,
                         vol=sorted(self.flips), rotulos=rotulos)
        self.osc.dibujar(datos, dataclasses.replace(GEOM_ASINCRONA, n_bits=n))

        # resultado del receptor, con lo que reporta desentramar_asincrono
        leidos = " ".join(f"«{cmp.texto_caracter(b)}»" for b in res.datos) or "nada"
        frases = cmp.describir_resultado(win.caracteres, res, c, len(self.flips))
        mal = bool(frases)
        color = theme.OSC_ERROR if mal else theme.OSC_RECIBE
        cv.create_text(16, 290, anchor="w", fill=color, font=self.f.cuerpo_medio,
                       text=(f"B lee {leidos} · errores de paridad: {res.errores_paridad} · "
                             f"errores de trama: {res.errores_trama}"))
        if self._aviso:
            extra, col = self._aviso, theme.OSC_CANAL
        elif frases:
            extra, col = " ".join(frases), theme.OSC_ERROR
        else:
            extra, col = ("Haz clic en un bit para invertirlo y ver qué reporta el receptor. "
                          "Los bits de reposo (rayados) son ilustrativos: transmision.py no "
                          "modela pausas."), theme.OSC_TENUE
        cv.create_text(16, 311, anchor="w", fill=col, font=self.f.etiqueta, text=extra)
        if any(b >= 1 << c.bits_datos for b in win.caracteres):
            cv.create_text(X1, 290, anchor="e", fill=theme.OSC_TENUE, font=self.f.etiqueta,
                           text=f"con {c.bits_datos} bits de datos se descartan los bits altos")

    def _pintar(self, progreso: float) -> None:
        self.osc.pintar(progreso)

    def _redibujar_final(self) -> None:
        """Tras invertir un bit se muestra el resultado completo, sin repetir la animación."""
        self._dibujar_asincrona()
        self.rep.cancelar()
        self.rep.progreso = 1.0
        self.rep.reproduciendo = False
        self.osc.pintar(1.0)
        self._iconos()

    def _clic(self, e: tk.Event) -> None:
        if self._win is None or self.osc.d is None:
            return
        b = self.osc.bit_en(e.x, e.y)
        if b is None:
            return
        if self._win.campos[b][0] == cmp.REPOSO:
            self._aviso = "Los bits de reposo son ilustrativos: no se pueden invertir."
        else:
            self._aviso = ""
            self.flips ^= {b}
        self._redibujar_final()

    def _elegir(self, i: int) -> None:
        self.idx = i
        self._aviso = ""
        self._aplicar()

    def _mover(self, delta: int) -> None:
        nuevo = max(0, min(self.idx + delta, max(len(self.mensaje) - 1, 0)))
        if nuevo != self.idx:
            self._elegir(nuevo)

    # ------------------------------------------------------------------ reproducción
    def _reiniciar(self) -> None:
        self._aviso = ""
        self._dibujar_asincrona()
        self.rep.arrancar()

    def _alternar(self) -> None:
        if self.rep.progreso >= 1.0:
            self._reiniciar()
        else:
            self.rep.alternar()

    def _iconos(self) -> None:
        self.b_play.poner_icono("pausa" if self.rep.reproduciendo else "play")
        self.b_ant.habilitar(self.idx > 0)
        self.b_sig.habilitar(self.idx < len(self.mensaje) - 1)

    def _al_cambiar_duracion(self, _e: object = None) -> None:
        self.rep.duracion = DURACIONES[self.v_dur.get()]

    def _al_mostrar(self, e: tk.Event) -> None:
        if e.widget is not self or self._sig is None:
            return
        if not self.rep.iniciado:
            self._reiniciar()
        else:
            self.rep.reanudar()

    def _al_ocultar(self, e: tk.Event) -> None:
        if e.widget is self:
            self.rep.cancelar()

    @property
    def reproduciendo(self) -> bool:
        return self.rep.reproduciendo

    @property
    def progreso(self) -> float:
        return self.rep.progreso

    # ------------------------------------------------------------------ síncrona
    def _dibujar_sincrona(self) -> None:
        cv = self.cvs
        cv.delete("all")
        cv.create_line(0, 0, 1112, 0, fill=theme.REGLA)
        cv.create_text(0, 24, text="Síncrona", anchor="w", fill=theme.TINTA, font=self.f.titulo)
        cv.create_text(1112, 24, anchor="e", fill=theme.TINTA2, font=self.f.etiqueta_medio,
                       text="MSB primero · sin bits de inicio y parada por carácter")
        if not self.mensaje:
            return
        partes = cmp.bloques(self.mensaje, self.p.fragmento)
        datos = partes[self.blk]
        b = cmp.bloque_sincrono(datos)

        hay_prev, hay_sig = self.blk > 0, self.blk < len(partes) - 1
        for txt, x, activo, tag in (("‹", 98, hay_prev, "bprev"), ("›", 118, hay_sig, "bsig")):
            cv.create_text(x, 23, text=txt, font=self.f.marca, tags=(tag,),
                           fill=theme.TINTA if activo else theme.REGLA)
            if activo:
                cv.tag_bind(tag, "<Button-1>", lambda _e, d=-1 if tag == "bprev" else 1:
                            self._mover_bloque(d))
        cv.create_text(140, 24, anchor="w", fill=theme.TINTA2, font=self.f.cuerpo,
                       text=(f"Bloque {self.blk + 1} de {len(partes)} ({len(datos)} bytes): "
                             "banderas 7E y relleno de bytes."))

        n = len(b.celdas)
        paso = min(60.0, 1112 / n)
        ancho = max(paso - 6, 2.0)
        for i, (byte, tipo) in enumerate(b.celdas):
            x = paso * i
            relleno = tipo in ("escape", "escapado")
            fondo = {"bandera": theme.RESALTADOR}.get(tipo, theme.ERROR_SUAVE if relleno
                                                      else theme.PAPEL)
            borde = theme.ERROR if relleno else theme.REGLA
            cv.create_rectangle(x, 46, x + ancho, 76, fill=fondo, outline=borde)
            if paso >= 26:
                cv.create_text(x + ancho / 2, 61, text=f"{byte:02X}", font=self.f.dato,
                               fill=theme.ERROR if relleno else theme.TINTA)
        for i7d, orig, enviado in b.pares:
            xa, xb = paso * i7d, paso * (i7d + 1) + ancho
            cv.create_line(xa, 82, xb, 82, fill=theme.ERROR, width=2)
            if paso >= 26:
                cv.create_text((xa + xb) / 2, 96, fill=theme.ERROR, font=self.f.dato,
                               text=f"{orig:02X} → 7D {enviado:02X}")
        cv.create_text(0, 113, anchor="w", fill=theme.TINTA, font=self.f.cuerpo,
                       text=(f"B separa el bloque y recupera {len(b.recuperado)} bytes: "
                             f"«{b.recuperado.decode('latin-1')}» "
                             + ("(coincide con lo enviado)." if b.recuperado == datos
                                else "(NO coincide con lo enviado).")))
        txt = f"+{b.relleno} bytes por relleno"
        cv.create_rectangle(0, 126, 8 + len(txt) * 7.4, 146, fill=theme.RESALTADOR, outline="")
        cv.create_text(5, 136, text=txt, anchor="w", fill=theme.TINTA,
                       font=self.f.etiqueta_medio)
        cv.create_text(16 + len(txt) * 7.4, 136, anchor="w", fill=theme.TINTA2,
                       font=self.f.etiqueta,
                       text="en este bloque; cada 7E o 7D de los datos se envía como 7D y el "
                            "byte con el bit 5 invertido")

    def _mover_bloque(self, d: int) -> None:
        self.blk += d
        self._dibujar_sincrona()

    # ------------------------------------------------------------------ rendimiento
    def _dibujar_comparacion(self) -> None:
        cv = self.cvc
        cv.delete("all")
        cv.create_line(0, 0, 1112, 0, fill=theme.REGLA)
        cv.create_text(0, 24, text="Bits útiles contra bits extra", anchor="w",
                       fill=theme.TINTA, font=self.f.titulo)
        cv.create_text(560, 24, text="Eficiencia según el tamaño", anchor="w",
                       fill=theme.TINTA, font=self.f.titulo)
        if not self.mensaje:
            return
        p, c = self.p, self._config()
        n = len(self.mensaje)
        tam = max(1, min(p.fragmento, 255))
        control = cmp.bytes_control(p.deteccion, tam)       # por bloque, según "Detección"
        ctrl_total = control.total
        asi = cmp.barras_asincrona(self.mensaje, c)
        sin = cmp.barras_sincrona(self.mensaje, tam, ctrl_total)
        rend = cmp.rendimientos(self.mensaje, c, tam, ctrl_total,
                                cmp.bytes_control(p.deteccion, n).total)
        k = len(cmp.bloques(self.mensaje, tam))

        cv.create_text(0, 48, anchor="w", fill=theme.TINTA2, font=self.f.etiqueta,
                       text=(f"Mensaje de {n} bytes · control por bloque: "
                             f"{control.texto}"))
        escala = 520 / max(asi.total, sin.total, 1)

        def barra(y: int, b: cmp.Barras) -> None:
            x = 0.0
            for valor, color in ((b.util, COLOR_UTIL), (b.extra + b.control, COLOR_EXTRA),
                                 (b.relleno, COLOR_RELLENO)):
                if valor:
                    cv.create_rectangle(x, y, x + valor * escala, y + 26, fill=color, outline="")
                    x += valor * escala

        # asíncrona
        cv.create_text(0, 78, anchor="w", fill=theme.TINTA, font=self.f.cuerpo_medio,
                       text=f"Asíncrona ({_notacion(c)}, {n} caracteres)")
        barra(90, asi)
        cv.create_text(0, 130, anchor="w", fill=theme.TINTA, font=self.f.etiqueta,
                       text=(f"{asi.util} útiles + {asi.extra} extra (inicio, paridad y parada) "
                             f"= {asi.total} bits"))
        cv.create_text(0, 150, anchor="w", fill=theme.TINTA, font=self.f.cuerpo_medio,
                       text=f"Eficiencia {_pct(rend.asincrona)}")

        # síncrona
        cv.create_text(0, 184, anchor="w", fill=theme.TINTA, font=self.f.cuerpo_medio,
                       text=f"Síncrona ({k} bloque{'s' if k != 1 else ''} de {tam} bytes)")
        barra(196, sin)
        cv.create_text(0, 236, anchor="w", fill=theme.TINTA, font=self.f.etiqueta,
                       text=(f"{sin.util} útiles + {sin.control} de control + "
                             f"{sin.relleno} de relleno = {sin.total} bits"))
        cv.create_text(0, 256, anchor="w", fill=theme.TINTA, font=self.f.cuerpo_medio,
                       text=(f"Eficiencia {_pct(rend.sincrona_bloque)} con bloques de {tam} B · "
                             f"{_pct(rend.sincrona_unico)} en un solo bloque de {n} B"))
        txt = f"+{sin.relleno // 8} bytes por relleno"
        cv.create_rectangle(0, 270, 8 + len(txt) * 7.4, 290, fill=theme.RESALTADOR, outline="")
        cv.create_text(5, 280, text=txt, anchor="w", fill=theme.TINTA, font=self.f.etiqueta_medio)
        cv.create_text(16 + len(txt) * 7.4, 280, anchor="w", fill=theme.TINTA2,
                       font=self.f.etiqueta, text="(rendimiento_sincrono no los cuenta)")
        for x, color, txt in ((0, COLOR_UTIL, "útiles"), (80, COLOR_EXTRA, "inicio, paridad,"
                              " parada y control"), (310, COLOR_RELLENO, "relleno")):
            cv.create_rectangle(x, 300, x + 10, 310, fill=color, outline="")
            cv.create_text(x + 16, 305, text=txt, anchor="w", fill=theme.TINTA2,
                           font=self.f.etiqueta)
        self._dibujar_curva(c, ctrl_total, tam, n, rend)

    def _dibujar_curva(self, c: tx.ConfigAsincrona, control: int, tam: int, n: int,
                       rend: cmp.Rendimientos) -> None:
        cv = self.cvc
        izq, der, arr, aba = 612, 1090, 62, 262
        maximo = 1000

        def px(tamano: float) -> float:
            return izq + (der - izq) * math.log(max(tamano, 1)) / math.log(maximo)

        def py(frac: float) -> float:
            return aba - (aba - arr) * frac

        for pct in (0, 0.2, 0.4, 0.6, 0.8, 1.0):
            cv.create_line(izq, py(pct), der, py(pct), fill=theme.REGLA_SUAVE)
            cv.create_text(izq - 8, py(pct), text=f"{pct * 100:.0f}", anchor="e",
                           fill=theme.TINTA2, font=self.f.etiqueta)
        cv.create_text(izq - 8, arr - 14, text="%", anchor="e", fill=theme.TINTA2,
                       font=self.f.etiqueta)
        for t in (1, 10, 100, 1000):
            cv.create_line(px(t), aba, px(t), aba + 4, fill=theme.TINTA2)
            cv.create_text(px(t), aba + 16, text=f"{t} B", fill=theme.TINTA2, font=self.f.etiqueta)
        cv.create_text((izq + der) / 2, aba + 38, fill=theme.TINTA2, font=self.f.etiqueta,
                       text="tamaño del bloque o del mensaje (bytes, escala logarítmica)")

        datos = cmp.curva(control, c)
        cv.create_line(px(datos[0][0]), py(datos[0][1]), px(datos[-1][0]), py(datos[-1][1]),
                       fill=theme.DATOS, width=2.5)
        cv.create_line(*[v for nn, _a, s in datos for v in (px(nn), py(s))], fill=theme.ACK,
                       width=2.5)
        cv.create_text(der + 4, py(datos[-1][1]) - 10, text="síncrona", anchor="e",
                       fill=theme.ACK, font=self.f.etiqueta_medio)
        cv.create_text(der + 4, py(datos[-1][1]) + 14, text=f"asíncrona {_pct(c.rendimiento)}",
                       anchor="e", fill=theme.DATOS, font=self.f.etiqueta_medio)

        cruce = cmp.cruce(control, c)
        if cruce:
            x, y = px(cruce), py(c.rendimiento)
            cv.create_oval(x - 4, y - 4, x + 4, y + 4, fill=theme.PAPEL, outline=theme.TINTA,
                           width=2)
            cv.create_text(x + 8, y + 16, text=f"cruce: {cruce} B", anchor="w",
                           fill=theme.TINTA, font=self.f.etiqueta_medio)

        # marcas del bloque actual y del mensaje completo
        marcas = [(tam, rend.sincrona_bloque, f"bloque {tam} B", theme.TINTA)]
        if n != tam:
            marcas.append((n, rend.sincrona_unico, f"mensaje {n} B", theme.TINTA2))
        else:
            marcas = [(tam, rend.sincrona_bloque, f"bloque = mensaje {tam} B", theme.TINTA)]
        xs_previas: list[float] = []
        for tamano, valor, texto, color in marcas:
            x = px(min(tamano, maximo))
            nivel = sum(1 for xp in xs_previas if abs(xp - x) < 120)   # evita textos encimados
            xs_previas.append(x)
            cv.create_line(x, arr - 6, x, aba, fill=color, dash=(3, 3))
            cv.create_oval(x - 4, py(valor) - 4, x + 4, py(valor) + 4, fill=theme.ACK,
                           outline=theme.PAPEL)
            if nivel:      # marca cercana a otra: su texto va abajo, junto al eje
                cv.create_text(x + 6, aba - 12, text=texto, fill=color, anchor="w",
                               font=self.f.etiqueta_medio)
            else:
                cv.create_text(x, arr - 16, text=texto, fill=color,
                               font=self.f.etiqueta_medio)
