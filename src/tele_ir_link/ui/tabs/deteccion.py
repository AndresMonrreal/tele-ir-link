"""Pestaña "Detección": VRC, LRC y CRC-16 sobre la trama en foco, animados en 7 pasos.

Solo dibuja. Los pasos, los sellos y la división del CRC salen de ui/deteccion_anim.py; el reloj
compartido (que espera en el evento mientras corren los 7 pasos) es el de ui/transmision.py.
Son 4 carriles en acordeón: en cada paso se despliega uno solo.
"""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable

from tele_ir_link.ui import deteccion_anim as D
from tele_ir_link.ui import errores, theme, tira
from tele_ir_link.ui import parametros as P
from tele_ir_link.ui import redundancia as R
from tele_ir_link.ui.tabs.comun_trama import PaginaTrama, la_trama
from tele_ir_link.ui.transmision import Transmision

ANCHO = 1093
ALTO_CAB = 58                 # un carril cerrado
ALTO_CUERPO_MIN = 230         # lo que mide, como mínimo, el espacio de abajo
ALTO_CRC = 290
ALTO_CV = 4 * ALTO_CAB + 400
ALTO_PAGINA = 860
ALTO_REN = 20
MAX_REN = 15                  # bytes que se dibujan completos; con más, los dañados y el resto
CEL = 22                      # celda de las tablas
X_NOMBRE, X_BITS = 14, 150
X_P = X_BITS + 8 * CEL + 12
X_ESTADO = X_P + CEL + 16
# el CHECK en el encabezado de cada carril
CHK_ALTO, CHK_PASO = 20, 17
X_CHECK = 196
X_SELLO = 520
# la cinta del CRC
CW = 12
N_COL = 88
ALTO_CINTA = 22
LIMITE_DANADOS = 5            # renglones dañados que se dibujan cuando la trama es muy larga


def _frac_filas(paso: int, prog: float) -> float:
    """Cuánto de los renglones ya está calculado (paso 1: los primeros 70 % del paso, y el BCC
    en el resto) o revisado (paso 4)."""
    return min(prog / 0.7, 1.0) if paso == 1 else prog


def _columnas_bcc(prog: float) -> int:
    """Cuántas columnas del BCC ya calculó A en el paso 1."""
    return max(int((prog - 0.7) / 0.3 * 8 + 1e-9), 0)


def renglones_visibles(n: int, danados: set[int]) -> list[int | None]:
    """Qué bytes se dibujan: todos, o (si son muchos) los primeros, los dañados y el último.
    Un ``None`` es un hueco de bytes que no se dibujan."""
    if n <= MAX_REN:
        return list(range(n))
    quedan = sorted(set(range(4)) | set(sorted(danados)[:LIMITE_DANADOS]) | {n - 1})
    salida: list[int | None] = []
    for i in quedan:
        if salida and i > (ultimo := next(x for x in reversed(salida) if x is not None)) + 1:
            salida.append(None)
        salida.append(i)
    return salida


class PestanaDeteccion(PaginaTrama):
    nombre_pestana = "Detección"

    def __init__(self, master: tk.Misc, fuentes: theme.Fuentes, transmision: Transmision,
                 usar_metodo: Callable[[str], None]) -> None:
        super().__init__(master, fuentes, transmision, ALTO_PAGINA)
        self.analisis: D.Analisis | None = None
        self._pintado: object = None             # lo que está en el lienzo
        w = self.cuerpo

        # --- pasos y paridad
        fila = tk.Frame(w, bg=theme.PAPEL)
        fila.pack(fill="x", pady=(8, 0))
        self.b_paso_ant = self._boton(fila, "◀", lambda: self._ir_paso(self.tr.paso - 1))
        self.b_paso_ant.pack(side="left")
        self.v_paso = tk.StringVar()
        tk.Label(fila, textvariable=self.v_paso, font=self.f.cuerpo_medio, fg=theme.TINTA,
                 bg=theme.PAPEL, width=11).pack(side="left", padx=4)
        self.b_paso_sig = self._boton(fila, "▶", lambda: self._ir_paso(self.tr.paso + 1))
        self.b_paso_sig.pack(side="left", padx=(0, 14))
        self.chips: list[tk.Label] = []
        for n, nombre in enumerate(D.NOMBRES, 1):
            chip = tk.Label(fila, text=f"{n} {nombre}", font=self.f.etiqueta, padx=8, pady=3,
                            cursor="hand2")
            chip.bind("<Button-1>", lambda _e, n=n: self._ir_paso(n))
            chip.pack(side="left", padx=(0, 4))
            self.chips.append(chip)
        self.v_paridad = tk.StringVar(value="par")
        for paridad in reversed(R.PARIDADES):
            tk.Radiobutton(fila, text=paridad.capitalize(), value=paridad,
                           variable=self.v_paridad, command=self._cambio_paridad,
                           font=self.f.cuerpo, fg=theme.TINTA, bg=theme.PAPEL,
                           activebackground=theme.PAPEL, selectcolor=theme.PAPEL,
                           cursor="hand2").pack(side="right")
        tk.Label(fila, text="Paridad del VRC", font=self.f.etiqueta, fg=theme.TINTA2,
                 bg=theme.PAPEL).pack(side="right", padx=(0, 6))

        # --- una línea de texto por paso y otra fija
        self.v_linea = tk.StringVar()
        tk.Label(w, textvariable=self.v_linea, font=self.f.cuerpo, fg=theme.TINTA,
                 bg=theme.PAPEL, justify="left", anchor="w", wraplength=ANCHO).pack(
            fill="x", pady=(10, 0))
        self.v_fija = tk.StringVar()
        tk.Label(w, textvariable=self.v_fija, font=self.f.etiqueta, fg=theme.TINTA2,
                 bg=theme.PAPEL, justify="left", anchor="w", wraplength=ANCHO).pack(
            fill="x", pady=(2, 0))

        self.cv = tk.Canvas(w, width=ANCHO, height=ALTO_CV, bg=theme.PAPEL,
                            highlightthickness=0)
        self.cv.pack(anchor="w", pady=(8, 0))
        self.botones = {c: self._boton(self.cv, "Usar este método",
                                       lambda c=c: usar_metodo(c)) for c in D.CARRILES}
        for c in D.CARRILES:                           # tocar un encabezado va a su paso
            self.cv.tag_bind(f"cab_{c}", "<Button-1>",
                             lambda _e, c=c: self._ir_paso(D.PASO_DEL_CARRIL.get(c, 4)))

    # ------------------------------------------------------------------ piezas
    def _boton(self, master: tk.Misc, texto: str, comando: Callable[[], None]) -> tk.Button:
        return tk.Button(master, text=texto, command=comando, font=self.f.etiqueta_medio,
                         bg=theme.PANEL, fg=theme.TINTA, activebackground=theme.REGLA_SUAVE,
                         relief="flat", bd=0, padx=10, pady=3, cursor="hand2",
                         disabledforeground=theme.REGLA)

    def _escribir(self, x: float, y: float, texto: str, **kw) -> int:
        texto = self.escena.por_roles(texto)
        kw.setdefault("anchor", "w")
        kw.setdefault("fill", theme.TINTA)
        kw.setdefault("font", self.f.cuerpo)
        return self.cv.create_text(x, y, text=texto, **kw)

    def _celda(self, x: float, y: float, ancho: float, alto: float, texto: str = "",
               fondo: str = theme.PANEL, borde: str = theme.REGLA, color: str = theme.TINTA,
               punteada: bool = False, tags: tuple = ()) -> None:
        self.cv.create_rectangle(x, y, x + ancho - 2, y + alto - 2, fill=fondo, outline=borde,
                                 dash=(3, 3) if punteada else (), tags=tags)
        if texto:
            self.cv.create_text(x + ancho / 2 - 1, y + alto / 2 - 1, text=texto, fill=color,
                                font=self.f.dato)

    @staticmethod
    def _habilitar(boton: tk.Button, si: bool) -> None:
        boton.configure(state="normal" if si else "disabled", cursor="hand2" if si else "arrow")

    # ------------------------------------------------------------------ controles
    def _limite(self) -> int:
        """Antes del primer evento la trama todavía no llega a B: solo los 3 primeros pasos."""
        return 3 if self.tr.k == 0 else D.PASOS

    def _paso(self) -> int:
        return min(self.tr.paso, self._limite())

    def _ir_paso(self, n: int) -> None:
        self.tr.poner_paso(min(n, self._limite()))

    def _cambio_paridad(self) -> None:
        if self.escena is not None and self.escena.recibida is not None:
            self.dibujar(False)

    # ------------------------------------------------------------------ dibujo
    def vaciar(self) -> None:
        for var in (self.v_paso, self.v_linea, self.v_fija):
            var.set("")
        self.cv.delete("all")
        self.analisis, self._pintado = None, None

    def al_avanzar(self) -> None:
        """Cambió el paso (o el progreso dentro de él) en la misma trama: redibuja si hace falta."""
        if self.analisis is not None and self._pintado != self._clave_pintada():
            self._pintar()

    def _avance(self) -> tuple[float, int, float]:
        """(segundos dentro del paso, XOR hechos, caída del residuo): lo que cambia durante la
        animación de un paso."""
        paso = self._paso()
        prog = self.tr.progreso_paso if paso == self.tr.paso else 1.0
        if paso in (2, 6) and self.analisis is not None:
            div = self.analisis.crc_a if paso == 2 else self.analisis.crc_b
            seg = prog * D.duracion_division(div.n)
            return prog, D.xors_hechos(div.n, seg), D.caida(div.n, seg)
        return prog, 0, 0.0

    def _clave_pintada(self) -> object:
        prog, hechos, caida = self._avance()
        paso = self._paso()
        fino = (hechos, int(caida * 10)) if paso in (2, 6) else int(prog * 30)
        return (paso, fino, self.tr.generacion, self.v_paridad.get(),
                None if self.foco is None else self.foco.indice)

    def dibujar(self, nuevo: bool) -> None:
        e = self.escena
        self.v_titulo.set(f"Detección en {la_trama(e)}")
        n = len(e.volteados)
        bits = "ningún bit dañado" if n == 0 else \
            f"{n} bit{'s' if n != 1 else ''} dañado{'s' if n != 1 else ''}"
        quien = "" if e.destino == "B" else ". Es una respuesta de B: aquí quien revisa es A"
        self.v_sub.set(bits[0].upper() + bits[1:] + quien)
        tam = errores.tam_check(e.enviada, e.metodo)
        self.marcados = tuple(range(len(e.enviada) - tam, len(e.enviada)))   # el CHECK en uso
        self.marcados_bits = ()
        self.analisis = D.analizar(e.enviada, e.recibida, e.metodo, self.v_paridad.get())
        nombre = P.NOMBRES_DETECCION[e.metodo]
        extra = " La simulación usa paridad par: la impar solo se calcula en esta pestaña." \
            if self.v_paridad.get() == "impar" and e.metodo == "vrc" else ""
        self.v_fija.set(e.por_roles(
            f"El método en uso es {nombre}: su CHECK es el que viaja en la trama; los CHECK "
            f"punteados no viajan y aquí se supone que A los calculó y llegaron intactos.{extra}"))
        self._pintar()
        self.ajustar_alto()
        self.al_marcar()

    def _pintar(self) -> None:
        an = self.analisis
        paso = self._paso()
        self._pintado = self._clave_pintada()
        prog, hechos, caida = self._avance()
        n_danados = len(self.escena.volteados)
        self.v_paso.set(f"Paso {paso}/{D.PASOS}")
        self.v_linea.set(self.escena.por_roles(D.texto_paso(an, paso, n_danados)))
        for n, chip in enumerate(self.chips, 1):
            activo = n == paso
            chip.configure(bg=theme.TINTA if activo else theme.PANEL,
                           fg=theme.PAPEL if activo else (theme.TINTA2 if n <= self._limite()
                                                          else theme.REGLA))
        self._habilitar(self.b_paso_ant, paso > 1)
        self._habilitar(self.b_paso_sig, paso < self._limite())
        cv = self.cv
        cv.delete("all")
        abierto = D.CARRIL_DEL_PASO.get(paso)
        alto = 4 * ALTO_CAB + self._alto_cuerpo(abierto)
        if int(cv.cget("height")) != alto:
            cv.configure(height=alto)
            self.ajustar_alto()
        y = 0
        for clave in D.CARRILES:
            self._cabecera(clave, y, paso, prog, caida, clave == abierto)
            y += ALTO_CAB
            if clave == abierto:
                {"vrc": self._cuerpo_vrc, "lrc": self._cuerpo_lrc,
                 "crc": self._cuerpo_crc}[clave](y, paso, prog, hechos, caida)
                y += self._alto_cuerpo(clave)
        if abierto is None:
            if paso == 3:
                self._viaje(y, prog)
            else:
                self._veredicto(y)

    def _alto_cuerpo(self, clave: str | None) -> int:
        """Lo que mide el carril desplegado (o el espacio de abajo, si no hay ninguno)."""
        if clave is None:
            return ALTO_CUERPO_MIN
        if clave == "crc":
            return ALTO_CRC
        n = len(self._renglones(clave))
        return 36 + n * ALTO_REN + (30 if clave == "vrc" else 3 * ALTO_REN + 24)

    # ------------------------------------------------------------------ un carril cerrado
    def _bits_check(self, clave: str, paso: int, prog: float,
                    caida: float) -> list[tuple[int | None, bool]] | None:
        """El CHECK del carril: (bit o None si todavía no se calcula, llegó cambiado)."""
        an = self.analisis
        if clave == "ninguno":
            return None
        if clave == "vrc":
            valores = [(f.paridad_enviada if paso < 3 else f.paridad_recibida,
                        paso >= 3 and f.paridad_enviada != f.paridad_recibida) for f in an.filas]
            listos = len(valores) if paso > 1 else int(_frac_filas(1, prog) * len(valores))
        elif clave == "lrc":
            llegado = an.lrc.bcc_enviado if paso < 3 else an.lrc.bcc_llegado
            valores = [(llegado >> (7 - k) & 1,
                        paso >= 3 and (an.lrc.bcc_enviado ^ an.lrc.bcc_llegado) >> (7 - k) & 1
                        == 1) for k in range(8)]
            listos = 8 if paso > 1 else _columnas_bcc(prog)
        else:
            llegado = an.crc_a.residuo if paso < 3 else an.check_crc
            valores = [(llegado >> (15 - k) & 1,
                        paso >= 3 and (an.crc_a.residuo ^ an.check_crc) >> (15 - k) & 1 == 1)
                       for k in range(16)]
            listos = 16 if paso >= 3 or (paso == 2 and caida >= 1) else 0
        return [(v if i < listos else None, malo) for i, (v, malo) in enumerate(valores)]

    def _cabecera(self, clave: str, y: float, paso: int, prog: float, caida: float,
                  abierto: bool) -> None:
        an, cv = self.analisis, self.cv
        en_uso = an.en_uso(clave)
        tag = f"cab_{clave}"
        cv.create_rectangle(0, y, ANCHO, y + ALTO_CAB - 6, fill=theme.PAPEL if abierto
                            else theme.PANEL, outline=theme.TINTA if abierto else theme.REGLA,
                            width=2 if abierto else 1,
                            tags=(tag, f"carril_{clave}") + (("abierto",) if abierto else ()))
        nombre = D.NOMBRE_CARRIL[clave]
        if clave == "vrc" and self.v_paridad.get() == "impar":
            nombre = "VRC impar"
        self._escribir(X_NOMBRE, y + 17, ("▾ " if abierto else "▸ ") + nombre, font=self.f.titulo,
                       tags=(tag,))
        if en_uso:
            self._escribir(X_NOMBRE + 18, y + 38, "en uso", font=self.f.etiqueta_medio,
                           fill=theme.DATOS, tags=(tag, f"en_uso_{clave}"))
        if clave == "ninguno":
            self._escribir(X_CHECK, y + 17, "no agrega CHECK", fill=theme.TINTA2,
                           font=self.f.etiqueta, tags=(tag,))
        else:
            self._escribir(X_CHECK - 62, y + 17, "CHECK", fill=theme.TINTA2,
                           font=self.f.etiqueta, tags=(tag,))
            bits = self._bits_check(clave, paso, prog, caida)
            if clave == "vrc" and len(bits) > 16:
                self._escribir(X_CHECK, y + 17, f"{len(bits)} bits P", fill=theme.TINTA2,
                               font=self.f.etiqueta, tags=(tag,))
            else:
                for i, (valor, malo) in enumerate(bits):
                    self._celda(X_CHECK + i * CHK_PASO, y + 8, CHK_PASO, CHK_ALTO,
                                "" if valor is None else str(valor),
                                fondo=theme.ERROR if malo else theme.DATOS_SUAVE
                                if valor is not None and en_uso else theme.PAPEL,
                                borde=theme.ERROR if malo else theme.TINTA2,
                                color=theme.PAPEL if malo else theme.TINTA if en_uso
                                else theme.TINTA2,
                                punteada=not en_uso, tags=(tag, f"check_{clave}"))
            if not en_uso:
                self._escribir(X_CHECK, y + 38, "no viaja: A lo calcularía", fill=theme.TINTA2,
                               font=self.f.etiqueta, tags=(tag,))
        visible = paso > D.PASO_DEL_CARRIL.get(clave, 4) or (
            paso == D.PASO_DEL_CARRIL.get(clave, 4) and prog >= 1.0)
        if visible:
            sello = an.sellos[clave]
            fondo, color = {D.DETECTADO: (theme.ACK, theme.PAPEL), D.SIN_VERSE:
                            (theme.ERROR, theme.PAPEL), D.SIN_DANO: (theme.PAPEL, theme.TINTA2)
                            }[sello.texto]
            cv.create_rectangle(X_SELLO, y + 8, X_SELLO + 138, y + 30, fill=fondo,
                                outline=theme.TINTA2 if sello.detecta is None else fondo,
                                tags=(tag, f"sello_{clave}"))
            cv.create_text(X_SELLO + 69, y + 19, text=sello.texto, fill=color,
                           font=self.f.etiqueta_medio, tags=(tag,))
            self._escribir(X_SELLO, y + 42, sello.linea, font=self.f.etiqueta,
                           fill=theme.TINTA2, tags=(tag, f"linea_{clave}"))
        if not en_uso:
            cv.create_window(ANCHO - 10, y + (ALTO_CAB - 6) / 2, window=self.botones[clave],
                             anchor="e")

    # ------------------------------------------------------------------ VRC
    def _renglones(self, clave: str) -> list[int | None]:
        """Los bytes que se dibujan en la tabla del carril ``clave`` (VRC o LRC)."""
        an = self.analisis
        if clave == "vrc":
            malos = {i for i, f in enumerate(an.filas) if f.n_cambiados or not f.cuadra}
        else:
            malos = {i for i, f in enumerate(an.lrc.filas) if f.cambiados}
        return renglones_visibles(len(an.filas), malos)

    def _encabezado_tabla(self, y: float, con_p: bool) -> None:
        for k, nombre in enumerate(R.COLUMNAS):
            self._escribir(X_BITS + k * CEL + CEL / 2 - 1, y + 10, nombre, anchor="center",
                           fill=theme.TINTA2, font=self.f.etiqueta)
        self._escribir(X_NOMBRE, y + 10, "Byte", fill=theme.TINTA2, font=self.f.etiqueta)
        if con_p:
            self._escribir(X_P + CEL / 2 - 1, y + 10, "P", anchor="center", fill=theme.TINTA,
                           font=self.f.etiqueta_medio)

    def _hueco(self, y: float, cuantos: int) -> None:
        self._escribir(X_NOMBRE, y + ALTO_REN / 2, f"· · ·  {cuantos} byte"
                       f"{'s' if cuantos != 1 else ''} más", fill=theme.TINTA2,
                       font=self.f.etiqueta, tags=("hueco",))

    def _cuerpo_vrc(self, y0: float, paso: int, prog: float, _h: int, _c: float) -> None:
        an = self.analisis
        filas = an.filas
        renglones = self._renglones("vrc")
        self._encabezado_tabla(y0 + 4, True)
        y = y0 + 26
        # cuántos renglones (de los que se dibujan) ya están calculados o revisados
        reales = [i for i in renglones if i is not None]
        frac = _frac_filas(paso, prog)
        hechos = len(reales) if frac >= 1 else int(frac * len(reales) + (0 if paso == 1 else .999))
        vistos = 0
        for pos, i in enumerate(renglones):
            if i is None:
                sig = renglones[pos + 1]
                self._hueco(y, sig - renglones[pos - 1] - 1)
                y += ALTO_REN
                continue
            f = filas[i]
            listo = vistos < hechos
            vistos += 1
            env_bits = format(an.env[i], "08b")
            bits = env_bits if paso == 1 else f.bits
            cambiados = () if paso == 1 else f.cambiados
            if paso == 4 and listo:
                bien = f.cuadra
                cv_fondo = theme.ACK_SUAVE if bien else theme.ERROR_SUAVE
                self.cv.create_rectangle(0, y, X_ESTADO + 190, y + ALTO_REN, fill=cv_fondo,
                                         outline="", tags=("fila", "fila_ok" if bien
                                                           else "fila_mal"))
            self._escribir(X_NOMBRE, y + ALTO_REN / 2, f"{f.numero} · {f.nombre}",
                           font=self.f.etiqueta)
            for k in range(8):
                malo = k in cambiados
                self._celda(X_BITS + k * CEL, y, CEL, ALTO_REN, bits[k],
                            fondo=theme.ERROR if malo else theme.PANEL,
                            borde=theme.ERROR if malo else theme.REGLA,
                            color=theme.PAPEL if malo else theme.TINTA)
            if paso == 1:
                self._celda(X_P, y, CEL, ALTO_REN, str(f.paridad_enviada) if listo else "",
                            fondo=theme.DATOS_SUAVE if listo else theme.PAPEL,
                            borde=theme.TINTA2, punteada=not an.en_uso("vrc"), tags=("p",))
            else:
                malo = f.paridad_recibida != f.paridad_enviada
                self._celda(X_P, y, CEL, ALTO_REN, str(f.paridad_recibida),
                            fondo=theme.ERROR if malo else theme.DATOS_SUAVE,
                            borde=theme.ERROR if malo else theme.TINTA2,
                            color=theme.PAPEL if malo else theme.TINTA,
                            punteada=not an.en_uso("vrc"), tags=("p",))
            if paso == 4 and listo:
                par = "impar" if f.impar else "par"
                texto = (f"✓ {f.unos_recibidos} unos, {par}" if f.cuadra
                         else f"✗ {f.unos_recibidos} unos: no es {par}")
                self._escribir(X_ESTADO, y + ALTO_REN / 2, texto, font=self.f.etiqueta_medio,
                               fill=theme.ACK if f.cuadra else theme.ERROR)
            y += ALTO_REN
        if paso == 1:                       # el BCC de abajo lo calcula A en el último tramo
            self._fila_bcc(y + 6, "BCC", an.lrc.bcc_enviado, an.lrc.bcc_enviado,
                           _columnas_bcc(prog), not an.en_uso("lrc"))

    def _fila_bcc(self, y: float, nombre: str, valor: int, comparar: int, listos: int,
                  punteada: bool = False, tags: tuple = ()) -> None:
        self._escribir(X_NOMBRE, y + ALTO_REN / 2, nombre, font=self.f.etiqueta_medio)
        for k in range(8):
            malo = k < listos and (valor ^ comparar) >> (7 - k) & 1
            self._celda(X_BITS + k * CEL, y, CEL, ALTO_REN,
                        str(valor >> (7 - k) & 1) if k < listos else "",
                        fondo=theme.ERROR if malo else theme.DATOS_SUAVE if k < listos
                        else theme.PAPEL, borde=theme.ERROR if malo else theme.TINTA2,
                        color=theme.PAPEL if malo else theme.TINTA,
                        punteada=punteada, tags=tags)

    # ------------------------------------------------------------------ LRC
    def _cuerpo_lrc(self, y0: float, paso: int, prog: float, _h: int, _c: float) -> None:
        an, cv = self.analisis, self.cv
        t = an.lrc
        renglones = self._renglones("lrc")
        self._encabezado_tabla(y0 + 4, False)
        y = y0 + 26
        cols_hechas = 8 if prog >= 1 else min(int(prog * 8) + 1, 8)
        alto_tabla = len(renglones) * ALTO_REN
        y_bcc = y + alto_tabla + 6
        for k in range(cols_hechas):                 # las columnas que ya se revisaron
            x = X_BITS + k * CEL
            if k in t.columnas_malas:
                cv.create_rectangle(x - 1, y, x + CEL - 1, y_bcc + 3 * ALTO_REN,
                                    fill=theme.ERROR_SUAVE, outline=theme.ERROR, width=2,
                                    tags=("columna_mala",))
        for pos, i in enumerate(renglones):
            if i is None:
                self._hueco(y, renglones[pos + 1] - renglones[pos - 1] - 1)
            else:
                f = t.filas[i]
                bits = f.bits
                self._escribir(X_NOMBRE, y + ALTO_REN / 2, f"{f.numero} · {f.nombre}",
                               font=self.f.etiqueta)
                for k in range(8):
                    malo = k in f.cambiados
                    self._celda(X_BITS + k * CEL, y, CEL, ALTO_REN, bits[k],
                                fondo=theme.ERROR if malo else theme.PANEL,
                                borde=theme.ERROR if malo else theme.REGLA,
                                color=theme.PAPEL if malo else theme.TINTA)
            y += ALTO_REN
        y = y_bcc
        cv.create_line(X_NOMBRE, y - 3, X_BITS + 8 * CEL, y - 3, fill=theme.TINTA)
        self._fila_bcc(y, "BCC que llegó", t.bcc_llegado, t.bcc_enviado, 8,
                       not an.en_uso("lrc"), ("bcc",))
        self._fila_bcc(y + ALTO_REN, "BCC que calcula B", t.bcc_calculado, t.bcc_llegado,
                       cols_hechas, False, ("bcc_calculado",))
        self._escribir(X_NOMBRE, y + 2.5 * ALTO_REN, "¿Cuadra la columna?", font=self.f.etiqueta)
        for k in range(cols_hechas):
            mala = k in t.columnas_malas
            self._escribir(X_BITS + k * CEL + CEL / 2 - 1, y + 2.5 * ALTO_REN,
                           "✕" if mala else "✓", anchor="center",
                           fill=theme.ERROR if mala else theme.ACK, font=self.f.cuerpo_medio,
                           tags=("marca_mala" if mala else "marca",))
        if prog < 1:                                 # la barra que recorre las columnas
            x = X_BITS + (cols_hechas - 1) * CEL
            cv.create_rectangle(x - 2, y0 + 20, x + CEL, y_bcc + 3 * ALTO_REN, outline=theme.DATOS,
                                width=3, tags=("barra_lrc",))

    # ------------------------------------------------------------------ CRC
    def _cuerpo_crc(self, y0: float, paso: int, prog: float, hechos: int, caida: float) -> None:
        an, cv = self.analisis, self.cv
        a = paso == 2
        div = an.crc_a if a else an.crc_b
        n = div.n
        self._escribir(X_NOMBRE, y0 + 12, "A: mensaje y 16 ceros ÷ 0x11021" if a else
                       "B: lo que llegó y su CHECK ÷ 0x11021", font=self.f.cuerpo_medio)
        self._escribir(ANCHO - 10, y0 + 14, f"XOR {hechos} de {n}", anchor="e",
                       font=self.f.cifra, tags=("contador",))
        # --- la cinta, con la ventana de 17 bits
        pos = div.posicion_ventana(hechos)
        inicio = min(max(pos - 24, 0), max(len(div.bits) - N_COL, 0))
        cinta = div.cinta(hechos)
        # lo que salió de A: el mensaje y el residuo (B marca en rojo lo que difiere)
        salio = an.crc_a.bits[:-D.GRADO] + format(an.crc_a.residuo, f"0{D.GRADO}b")
        y = y0 + 52
        self._escribir(X_NOMBRE, y - 16, f"bits {inicio + 1} a {min(inicio + N_COL, len(cinta))} "
                       f"de {len(cinta)}", font=self.f.etiqueta, fill=theme.TINTA2)
        for col in range(inicio, min(inicio + N_COL, len(cinta))):
            x = X_NOMBRE + (col - inicio) * CW
            dentro = pos <= col < pos + D.ANCHO_VENTANA
            hecho = hechos > 0 and col < pos
            danado = not a and div.bits[col] != salio[col]
            cv.create_rectangle(x, y, x + CW, y + ALTO_CINTA,
                                fill=theme.ERROR if danado else theme.DATOS_SUAVE if dentro
                                else theme.PAPEL, outline=theme.REGLA_SUAVE, tags=("cinta",))
            cv.create_text(x + CW / 2, y + ALTO_CINTA / 2, text=cinta[col],
                           font=self.f.dato, fill=theme.PAPEL if danado else
                           theme.REGLA if hecho else theme.TINTA)
        x0 = X_NOMBRE + (pos - inicio) * CW
        cv.create_rectangle(x0 - 1, y - 3, x0 + D.ANCHO_VENTANA * CW + 1, y + ALTO_CINTA + 3,
                            outline=theme.DATOS, width=3, tags=("ventana",))
        # --- el polinomio bajo la ventana y la tira del cociente
        poli = format(0x11021, f"0{D.ANCHO_VENTANA}b")
        for k, bit in enumerate(poli):
            cv.create_text(x0 + k * CW + CW / 2, y + ALTO_CINTA + 14, text=bit, font=self.f.dato,
                           fill=theme.DATOS)
        yq = y + ALTO_CINTA + 34
        self._escribir(X_NOMBRE, yq - 9, "cociente", font=self.f.etiqueta, fill=theme.TINTA2)
        cociente = div.cociente(hechos)
        for i, bit in enumerate(cociente):
            col = i + D.GRADO
            if inicio <= col < inicio + N_COL:
                x = X_NOMBRE + (col - inicio) * CW
                cv.create_text(x + CW / 2, yq + 8, text=bit, font=self.f.dato,
                               fill=theme.ACK if bit == "1" else theme.REGLA, tags=("cociente",))
        # --- la lupa con los últimos XOR
        yl = yq + 34
        cv.create_rectangle(X_NOMBRE, yl, X_NOMBRE + 520, yl + 112, outline=theme.TINTA2,
                            fill=theme.PANEL, tags=("lupa",))
        self._escribir(X_NOMBRE + 10, yl + 12, "Lupa: los últimos XOR (ventana ⊕ polinomio)",
                       font=self.f.etiqueta, fill=theme.TINTA2)
        ultimos = div.xors[max(hechos - 3, 0):hechos]
        for j, xr in enumerate(ultimos):
            numero = hechos - len(ultimos) + j + 1
            nuevo = j == len(ultimos) - 1
            self._escribir(X_NOMBRE + 10, yl + 38 + j * 22,
                           f"{numero:>3}  {xr.antes:017b} ⊕ {0x11021:017b} = {xr.despues:017b}",
                           font=self.f.dato, fill=theme.TINTA if nuevo else theme.TINTA2,
                           tags=("xor_lupa",))
        if not ultimos:
            self._escribir(X_NOMBRE + 10, yl + 44, "Todavía no hay ningún XOR.",
                           font=self.f.etiqueta, fill=theme.TINTA2)
        # --- el residuo, el CHECK o el veredicto de B
        xr_, yr = X_NOMBRE + 580, yl + 6
        listo = hechos >= n and caida > 0
        self._escribir(xr_, yr + 8, "Residuo", font=self.f.etiqueta_medio)
        reveladas = int(caida * D.GRADO + 0.5) if listo else 0
        for k in range(D.GRADO):
            bit = div.residuo >> (15 - k) & 1
            visible = k < reveladas
            malo = visible and not a and div.residuo != 0
            bueno = visible and not a and div.residuo == 0
            self._celda(xr_ + 70 + k * CHK_PASO, yr, CHK_PASO, CHK_ALTO, str(bit) if visible else "",
                        fondo=theme.ERROR if malo else theme.ACK if bueno else
                        theme.DATOS_SUAVE if visible else theme.PAPEL, borde=theme.TINTA2,
                        color=theme.PAPEL if malo or bueno else theme.TINTA, tags=("residuo",))
        if a:
            en_uso = an.en_uso("crc")
            self._escribir(xr_, yr + 52, "CHECK", font=self.f.etiqueta_medio)
            for k in range(D.GRADO):
                bit = div.residuo >> (15 - k) & 1
                cae = caida >= 1
                self._celda(xr_ + 70 + k * CHK_PASO, yr + 44, CHK_PASO, CHK_ALTO,
                            str(bit) if cae else "", fondo=theme.DATOS_SUAVE if cae
                            else theme.PAPEL, borde=theme.TINTA2, punteada=not en_uso,
                            tags=("check_caido",) + (("check_lleno",) if cae else ()))
            if caida > 0:
                self._escribir(xr_ + 70 + D.GRADO * CHK_PASO / 2, yr + 36, "↓", anchor="center",
                               font=self.f.cuerpo_medio, fill=theme.DATOS)
            self._escribir(xr_, yr + 82, "El residuo cae al CHECK de la trama." if en_uso else
                           "El residuo cae a un CHECK que no viaja: así sería.",
                           font=self.f.etiqueta, fill=theme.TINTA2)
        elif listo and caida >= 1:
            ok = div.residuo == 0
            self._escribir(xr_, yr + 52, f"{div.residuo:04X} = " + ("0: cuadra ✓" if ok else
                                                                  "distinto de 0: error ✗"),
                           font=self.f.cuerpo_medio, fill=theme.ACK if ok else theme.ERROR,
                           tags=("veredicto_crc",))

    # ------------------------------------------------------------------ viaje y veredicto
    def _viaje(self, y0: float, prog: float) -> None:
        cv, e = self.cv, self.escena
        y = y0 + 90
        x_a, x_b = 90, ANCHO - 90
        for x, letra in ((x_a, e.origen), (x_b, e.destino)):
            cv.create_oval(x - 26, y - 26, x + 26, y + 26, fill=theme.DATOS_SUAVE,
                           outline=theme.DATOS, width=2)
            cv.create_text(x, y, text=letra, font=self.f.titulo, fill=theme.DATOS)
        cv.create_line(x_a + 34, y, x_b - 34, y, fill=theme.DATOS, width=3, arrow="last",
                       tags=("flecha",))
        n = len(e.volteados)
        xp = x_a + 80 + prog * (x_b - x_a - 160)
        cv.create_rectangle(xp - 36, y - 16, xp + 36, y + 16, fill=theme.ERROR if n else theme.PAPEL,
                            outline=theme.ERROR if n else theme.DATOS, width=2, tags=("paquete",))
        cv.create_text(xp, y, text="trama", fill=theme.PAPEL if n else theme.DATOS,
                       font=self.f.etiqueta_medio)
        cv.create_text(ANCHO / 2, y + 62, text=tira.describir(e.volteados).capitalize(),
                       font=self.f.cuerpo_medio, fill=theme.ERROR if n else theme.ACK)

    def _veredicto(self, y0: float) -> None:
        texto = self.foco.decision.texto
        self.cv.create_text(ANCHO / 2, y0 + 70, text=texto, font=self.f.titulo, fill=theme.TINTA,
                            width=ANCHO - 80, justify="center", tags=("decision",))
