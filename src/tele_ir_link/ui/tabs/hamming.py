"""Pestaña "Hamming": la corrección hacia adelante de un bloque de la trama en foco, animada.

Solo dibuja. Los pasos y su texto salen de ui/hamming_anim.py; el reloj compartido (que espera
en el evento mientras corren los 7 pasos) es el de ui/transmision.py.
"""

from __future__ import annotations

import math
import tkinter as tk
from collections.abc import Callable

from tele_ir_link.ui import hamming_anim as A
from tele_ir_link.ui import hamming_pasos as H
from tele_ir_link.ui import theme
from tele_ir_link.ui.tabs.comun_trama import PaginaTrama, de_la_trama, la_trama
from tele_ir_link.ui.transmision import Transmision

ALTO_PAGINA = 760
ANCHO = 1093
MAX_DANADOS = 8               # botones de bloques dañados; el resto se recorre con ◀ ▶

# --- diagrama de Venn (x, y dentro del lienzo)
R = 100
CENTROS = {"k3": (240, 130), "k1": (170, 245), "k2": (310, 245)}
ANCLAS = {"b4": (240, 207), "b3": (320, 165), "b2": (160, 165), "b1": (240, 282),
          "k1": (118, 282), "k2": (362, 282), "k3": (240, 62)}
NOMBRES_CIRCULO = {"k3": (240, 16), "k1": (110, 360), "k2": (370, 360)}
ANCHO_F, ALTO_F = 46, 46
X_PALABRA, Y_PALABRA, CELDA = 86, 404, 44

# --- diana (centro y separación de los anillos)
X_DIANA, Y_DIANA = 800, 224
ANCHO_FICHA, ALTO_FICHA = 38, 18
RADIO_MAX = 170
ALTO_ANIM = 474


class PestanaHamming(PaginaTrama):
    nombre_pestana = "Hamming"

    def __init__(self, master: tk.Misc, fuentes: theme.Fuentes, transmision: Transmision,
                 usar_hamming: Callable[[], None]) -> None:
        super().__init__(master, fuentes, transmision, ALTO_PAGINA)
        self.bloque: int | None = None           # None: el primero con bits dañados
        self.bloques: list[H.Bloque] = []
        self.pasos: H.Pasos | None = None
        self._pintado: object = None             # (paso, bloque, trama) que está en el lienzo
        w = self.cuerpo

        # --- bloque
        fila = tk.Frame(w, bg=theme.PAPEL)
        fila.pack(fill="x", pady=(8, 0))
        self.b_bloque_ant = self._boton(fila, "◀", lambda: self._otro_bloque(-1))
        self.b_bloque_ant.pack(side="left")
        self.v_origen = tk.StringVar()
        tk.Label(fila, textvariable=self.v_origen, font=self.f.cuerpo_medio, fg=theme.TINTA,
                 bg=theme.PAPEL).pack(side="left", padx=10)
        self.b_bloque_sig = self._boton(fila, "▶", lambda: self._otro_bloque(1))
        self.b_bloque_sig.pack(side="left")
        self.fila_danados = tk.Frame(fila, bg=theme.PAPEL)
        self.fila_danados.pack(side="left", padx=(26, 0))

        # --- pasos
        fila = tk.Frame(w, bg=theme.PAPEL)
        fila.pack(fill="x", pady=(10, 0))
        self.b_paso_ant = self._boton(fila, "◀", lambda: self._ir_paso(self.tr.paso - 1))
        self.b_paso_ant.pack(side="left")
        self.v_paso = tk.StringVar()
        tk.Label(fila, textvariable=self.v_paso, font=self.f.cuerpo_medio, fg=theme.TINTA,
                 bg=theme.PAPEL, width=11).pack(side="left", padx=4)
        self.b_paso_sig = self._boton(fila, "▶", lambda: self._ir_paso(self.tr.paso + 1))
        self.b_paso_sig.pack(side="left", padx=(0, 14))
        self.chips: list[tk.Label] = []
        for n, nombre in enumerate(A.NOMBRES, 1):
            chip = tk.Label(fila, text=f"{n} {nombre}", font=self.f.etiqueta, padx=8, pady=3,
                            cursor="hand2")
            chip.bind("<Button-1>", lambda _e, n=n: self._ir_paso(n))
            chip.pack(side="left", padx=(0, 4))
            self.chips.append(chip)

        # --- una línea de texto por paso
        self.v_linea = tk.StringVar()
        tk.Label(w, textvariable=self.v_linea, font=self.f.cuerpo, fg=theme.TINTA,
                 bg=theme.PAPEL, justify="left", anchor="w", wraplength=ANCHO).pack(
            fill="x", pady=(10, 0))
        # --- con otro método las k no viajan
        self.fila_fija = tk.Frame(w, bg=theme.PAPEL)
        self.v_fija = tk.StringVar()
        tk.Label(self.fila_fija, textvariable=self.v_fija, font=self.f.etiqueta, fg=theme.TINTA2,
                 bg=theme.PAPEL, justify="left", anchor="w", wraplength=ANCHO - 150).pack(
            side="left")
        self.b_usar = self._boton(self.fila_fija, "Usar Hamming", usar_hamming)
        self.b_usar.pack(side="left", padx=(12, 0))

        self.cv = tk.Canvas(w, width=ANCHO, height=ALTO_ANIM, bg=theme.PAPEL,
                            highlightthickness=0)
        self.cv.pack(anchor="w", pady=(8, 0))

    # ------------------------------------------------------------------ piezas
    def _boton(self, master: tk.Misc, texto: str, comando: Callable[[], None]) -> tk.Button:
        return tk.Button(master, text=texto, command=comando, font=self.f.cuerpo_medio,
                         bg=theme.PANEL, fg=theme.TINTA, activebackground=theme.REGLA_SUAVE,
                         relief="flat", bd=0, padx=10, pady=3, cursor="hand2",
                         disabledforeground=theme.REGLA)

    def _escribir(self, x: float, y: float, texto: str, **kw) -> int:
        texto = self.escena.por_roles(texto)
        kw.setdefault("anchor", "w")
        kw.setdefault("fill", theme.TINTA)
        kw.setdefault("font", self.f.cuerpo)
        return self.cv.create_text(x, y, text=texto, **kw)

    @staticmethod
    def _habilitar(boton: tk.Button, si: bool) -> None:
        boton.configure(state="normal" if si else "disabled", cursor="hand2" if si else "arrow")

    # ------------------------------------------------------------------ controles
    def _limite(self) -> int:
        """Antes del primer evento la palabra todavía no llega a B: solo los 3 primeros pasos."""
        return 3 if self.tr.k == 0 else A.PASOS

    def _paso(self) -> int:
        return min(self.tr.paso, self._limite())

    def _ir_paso(self, n: int) -> None:
        self.tr.poner_paso(min(n, self._limite()))

    def _otro_bloque(self, delta: int) -> None:
        if self.bloques and self.bloque is not None:
            self._elegir(self.bloque + delta)

    def _elegir(self, i: int) -> None:
        if self.bloques and 0 <= i < len(self.bloques):
            self.bloque = i
            self.dibujar(False)

    # ------------------------------------------------------------------ dibujo
    def vaciar(self) -> None:
        for var in (self.v_origen, self.v_paso, self.v_linea, self.v_fija):
            var.set("")
        self.cv.delete("all")
        self.fila_fija.pack_forget()
        for hijo in self.fila_danados.winfo_children():
            hijo.destroy()
        self.bloques, self.pasos, self._pintado = [], None, None

    def al_avanzar(self) -> None:
        """Cambió el paso (o el reloj) dentro de la misma trama: se redibuja solo si hace falta."""
        if self.pasos is not None and self._pintado != self._clave_pintada():
            self._pintar()

    def _clave_pintada(self) -> object:
        return (self._paso(), self.bloque, self.tr.generacion,
                None if self.foco is None else self.foco.indice)

    def dibujar(self, nuevo: bool) -> None:
        e = self.escena
        if nuevo:
            self.bloque = None
        self.v_titulo.set(f"Hamming en {la_trama(e)}")
        self.v_sub.set(f"Corrección hacia adelante: {e.destino} repara sin pedir reenvío")
        self.bloques = H.bloques_de(e.enviada, e.recibida, e.metodo)
        self._botones_danados()
        if not self.bloques:
            self.bloque, self.pasos, self._pintado = None, None, None
            self.marcados, self.marcados_bits = (), ()
            self.v_origen.set("")
            self.v_paso.set("")
            self.v_linea.set("Esta trama no se puede analizar con Hamming (7,4): el relleno "
                             "del CHECK no es válido.")
            self.fila_fija.pack_forget()
            self.cv.delete("all")
            for b in (self.b_bloque_ant, self.b_bloque_sig, self.b_paso_ant, self.b_paso_sig):
                self._habilitar(b, False)
            self.ajustar_alto()
            self.al_marcar()
            return
        if self.bloque is None or not 0 <= self.bloque < len(self.bloques):
            self.bloque = H.bloque_por_defecto(self.bloques)
        actual = self.bloques[self.bloque]
        self.pasos = actual.pasos
        self.marcados = (actual.byte,)
        self.marcados_bits = H.bits_k_en_check(e.enviada, e.metodo, actual.indice)
        self.v_origen.set(f"Bloque {actual.indice + 1} de {len(self.bloques)} · nibble "
                          f"{'alto' if actual.alto else 'bajo'} del byte {actual.byte + 1} "
                          f"({actual.nombre}) {de_la_trama(e)}")
        self._habilitar(self.b_bloque_ant, actual.indice > 0)
        self._habilitar(self.b_bloque_sig, actual.indice < len(self.bloques) - 1)
        self._botones_danados()
        if e.metodo == "hamming":
            self.fila_fija.pack_forget()
        else:
            self.v_fija.set(e.por_roles(
                "El método en uso no es Hamming: las k no viajan en la trama (se dibujan "
                "punteadas) y aquí se supone que A las calculó y llegaron intactas."))
            self.fila_fija.pack(fill="x", pady=(4, 0), before=self.cv)
        self._pintar()
        self.ajustar_alto()
        self.al_marcar()

    def _botones_danados(self) -> None:
        for hijo in self.fila_danados.winfo_children():
            hijo.destroy()
        malos = H.bloques_danados(self.bloques)
        if not malos:
            if self.bloques:
                tk.Label(self.fila_danados, text="Ningún bloque de esta trama llegó dañado.",
                         font=self.f.etiqueta, fg=theme.TINTA2, bg=theme.PAPEL).pack(side="left")
            return
        tk.Label(self.fila_danados, text="Bloques con bits dañados", font=self.f.etiqueta,
                 fg=theme.TINTA2, bg=theme.PAPEL).pack(side="left", padx=(0, 8))
        for i in malos[:MAX_DANADOS]:
            boton = self._boton(self.fila_danados, str(i + 1), lambda i=i: self._elegir(i))
            if i == self.bloque:
                boton.configure(bg=theme.TINTA, fg=theme.PAPEL, activebackground=theme.TINTA2,
                                activeforeground=theme.PAPEL)
            boton.pack(side="left", padx=(0, 4))
        if len(malos) > MAX_DANADOS:
            tk.Label(self.fila_danados, text=f"y {len(malos) - MAX_DANADOS} más (◀ ▶)",
                     font=self.f.etiqueta, fg=theme.TINTA2, bg=theme.PAPEL).pack(side="left")

    def _pintar(self) -> None:
        p = self.pasos
        if p is None:
            return
        paso = self._paso()
        self._pintado = self._clave_pintada()
        v = A.vista(p, paso)
        self.v_paso.set(f"Paso {paso}/{A.PASOS}")
        self.v_linea.set(self.escena.por_roles(v.texto))
        for n, chip in enumerate(self.chips, 1):
            activo = n == paso
            chip.configure(bg=theme.TINTA if activo else theme.PANEL,
                           fg=theme.PAPEL if activo else (theme.TINTA2 if n <= self._limite()
                                                          else theme.REGLA))
        self._habilitar(self.b_paso_ant, paso > 1)
        self._habilitar(self.b_paso_sig, paso < self._limite())
        cv = self.cv
        cv.delete("all")
        self._dibujar_venn(v)
        self._dibujar_palabra(v, p)
        self._dibujar_diana(v, p)

    # ------------------------------------------------------------------ el diagrama de Venn
    def _dibujar_venn(self, v: A.Vista) -> None:
        cv = self.cv
        for k, (cx, cy) in CENTROS.items():
            estado = v.circulos[k]
            color = (theme.ACK if estado == "ok" else theme.ERROR if estado == "mal"
                     else theme.DATOS if v.calculando else theme.TINTA2)
            cv.create_oval(cx - R, cy - R, cx + R, cy + R, outline=color,
                           width=4 if estado or v.calculando else 2, tags=(f"circulo_{k}",))
            x, y = NOMBRES_CIRCULO[k]
            self._escribir(x, y, k + ("  par ✓" if estado == "ok" else
                                      "  impar ✗" if estado == "mal" else ""),
                           anchor="center", font=self.f.titulo, fill=color,
                           tags=(f"veredicto_{k}",))
        punteada = self.escena.metodo != "hamming"
        for nombre, (x, y) in ANCLAS.items():
            valor = v.bits[nombre]
            es_k = nombre in A.CIRCULOS
            if nombre == v.senalado or (es_k and v.calculando):
                cv.create_rectangle(x - ANCHO_F / 2 - 5, y - ALTO_F / 2 - 5, x + ANCHO_F / 2 + 5,
                                    y + ALTO_F / 2 + 5, fill=theme.RESALTADOR, outline="",
                                    tags=("halo",))
            marcado = nombre in v.rojos or nombre in v.verdes
            fondo = (theme.ERROR if nombre in v.rojos else theme.ACK if nombre in v.verdes
                     else theme.DATOS_SUAVE if es_k else theme.PANEL)
            cv.create_rectangle(
                x - ANCHO_F / 2, y - ALTO_F / 2, x + ANCHO_F / 2, y + ALTO_F / 2, fill=fondo,
                outline=theme.TINTA if nombre == v.corregido else theme.TINTA2,
                width=3 if nombre == v.corregido else 1,
                dash=(3, 3) if es_k and (punteada or valor is None) else (),
                tags=(f"ficha_{nombre}",))
            self._escribir(x, y - 13, nombre, anchor="center", font=self.f.etiqueta,
                           fill=theme.PAPEL if marcado else theme.TINTA2)
            self._escribir(x, y + 7, "" if valor is None else str(valor), anchor="center",
                           font=self.f.titulo, fill=theme.PAPEL if marcado else theme.TINTA,
                           tags=(f"valor_{nombre}",))

    def _dibujar_palabra(self, v: A.Vista, p: H.Pasos) -> None:
        cv = self.cv
        self._escribir(0, Y_PALABRA + 14, "Palabra", font=self.f.etiqueta, fill=theme.TINTA2)
        punteada = self.escena.metodo != "hamming"
        for i, nombre in enumerate(H.ETIQUETAS):
            x = X_PALABRA + i * CELDA
            valor = v.bits[nombre]
            es_k = nombre in A.CIRCULOS
            fondo = (theme.ERROR if nombre in v.rojos else theme.ACK if nombre in v.verdes
                     else theme.DATOS_SUAVE if es_k else theme.PANEL)
            cv.create_rectangle(x, Y_PALABRA, x + CELDA - 4, Y_PALABRA + 28, fill=fondo,
                                outline=theme.DATOS if v.viaja else theme.REGLA,
                                width=2 if v.viaja else 1,
                                dash=(3, 3) if es_k and (punteada or valor is None) else (),
                                tags=("celda_palabra",))
            self._escribir(x + CELDA / 2 - 2, Y_PALABRA + 14, "" if valor is None else str(valor),
                           anchor="center", font=self.f.dato,
                           fill=theme.PAPEL if nombre in v.rojos or nombre in v.verdes
                           else theme.TINTA)
            self._escribir(x + CELDA / 2 - 2, Y_PALABRA - 9, nombre, anchor="center",
                           font=self.f.etiqueta, fill=theme.TINTA2)
        if v.viaja:
            x0, x1, y = X_PALABRA, X_PALABRA + 7 * CELDA - 4, Y_PALABRA + 46
            cv.create_line(x0 + 20, y, x1 - 20, y, fill=theme.DATOS, width=3, arrow="last",
                           tags=("flecha",))
            self._escribir(x0, y, self.escena.origen, anchor="center", font=self.f.titulo,
                           fill=theme.DATOS)
            self._escribir(x1, y, self.escena.destino, anchor="center", font=self.f.titulo,
                           fill=theme.DATOS)

    # ------------------------------------------------------------------ la diana
    def _dibujar_diana(self, v: A.Vista, p: H.Pasos) -> None:
        cv = self.cv
        cx, cy = X_DIANA, Y_DIANA
        if v.paso < 4:
            self._escribir(cx, cy, "La diana se arma cuando la palabra llega a B.",
                           anchor="center", fill=theme.TINTA2)
            return
        d = A.diana(p)
        distancias = [x for x in sorted(d.anillos) if x]
        if 0 in d.anillos:       # recibida válida: solo quedan 3 anillos; hueco para los rótulos
            radios = {x: 76 + (RADIO_MAX - 76) * i / max(len(distancias) - 1, 1)
                      for i, x in enumerate(distancias)}
        else:
            radios = {x: min(34, RADIO_MAX / max(distancias)) * x for x in distancias}
        for r in radios.values():
            cv.create_oval(cx - r, cy - r, cx + r, cy + r, outline=theme.REGLA, dash=(2, 3))
        sitios: dict[str, tuple[float, float]] = {}
        ocupados: list[tuple[float, float]] = []
        for dist in distancias:
            r = radios[dist]
            hueco = math.degrees(math.asin(min(1, 32 / r)))       # sitio del número del anillo
            puntos = sorted(d.anillos[dist], key=lambda q: q.dato)
            for i, pt in enumerate(puntos):
                grados = -90 + hueco + (360 - 2 * hueco) * (i + 0.5 + 0.5 * (dist % 2)) / len(puntos)
                for intento in range(60):                 # se corre por el anillo si pisa a otra
                    rad = math.radians(grados + 6 * intento)
                    x, y = cx + r * math.cos(rad), cy + r * math.sin(rad)
                    if all(abs(x - ox) > ANCHO_FICHA + 8 or abs(y - oy) > ALTO_FICHA + 8
                           for ox, oy in ocupados):
                        break
                sitios[pt.dato] = (x, y)
                ocupados.append((x, y))
        for pt in d.anillos.get(0, []):
            sitios[pt.dato] = (cx, cy)
        for dist, r in radios.items():                      # el número de cada anillo, arriba
            if dist:
                t = self._escribir(cx, cy - r, str(dist), anchor="center",
                                   font=self.f.etiqueta_medio, fill=theme.TINTA2, tags=("anillo",))
                caja = cv.bbox(t)
                fondo = cv.create_rectangle(caja[0] - 3, caja[1], caja[2] + 3, caja[3],
                                            fill=theme.PAPEL, outline="")
                cv.tag_lower(fondo, t)
        # las palabras que importan, con su rótulo y una guía hasta ellas
        mando = d.mando
        elige = d.elige if v.paso == A.PASOS else None
        junto = elige is not None and elige.dato == mando.dato
        arriba, abajo = 16, ALTO_ANIM - 52

        def donde(pt: A.PuntoDiana) -> tuple[float, int]:
            x, y = sitios[pt.dato]
            return min(max(x, cx - 250), cx + 250), arriba if y < cy else abajo

        marcas = []                       # (palabra, color, texto, x, y) de los rótulos con guía
        centro: list[tuple[str, str]] = []   # los del centro van debajo de la palabra, sin guía
        for pt, color, texto in ((mando, theme.DATOS, "la que mandó A"),
                                 (d.elige if elige is not None else None, theme.ACK,
                                  "la que elige B")):
            if pt is None:
                continue
            if pt.d == 0:
                centro.append((texto if not centro else "y " + texto, color))
            else:
                x, y = donde(pt)
                if any(m[4] == y and abs(m[3] - x) < 190 for m in marcas):   # que no se pisen
                    y = abajo if y == arriba else arriba
                marcas.append((pt, color, texto, x, y))
        if junto and mando.d:                       # la misma palabra: un solo rótulo
            marcas = [(mando, theme.DATOS, "la que mandó A y la que elige B") + donde(mando)]
        for pt, color, texto, tx, ty in marcas:
            px, py = sitios[pt.dato]
            cv.create_line(tx, ty + (9 if ty < cy else -9), px, py, fill=color, width=2,
                           tags=("guia",))
            self._escribir(tx, ty, texto, anchor="center", font=self.f.cuerpo_medio, fill=color,
                           tags=("rotulo_diana",))
        for n, (texto, color) in enumerate(centro):
            self._escribir(cx, cy + 37 + 14 * n, texto, anchor="center", font=self.f.etiqueta_medio,
                           fill=color, tags=("rotulo_diana",))
        for dist in sorted(d.anillos):
            for pt in d.anillos[dist]:
                x, y = sitios[pt.dato]
                if pt.mando:
                    cv.create_rectangle(x - ANCHO_FICHA / 2 - 5, y - ALTO_FICHA / 2 - 5,
                                        x + ANCHO_FICHA / 2 + 5, y + ALTO_FICHA / 2 + 5,
                                        outline=theme.DATOS, width=3, tags=("mando",))
                if pt.elige and v.paso == A.PASOS:
                    cv.create_rectangle(x - ANCHO_FICHA / 2 - 2, y - ALTO_FICHA / 2 - 2,
                                        x + ANCHO_FICHA / 2 + 2, y + ALTO_FICHA / 2 + 2,
                                        outline=theme.ACK, width=3, tags=("elige",))
                cv.create_rectangle(x - ANCHO_FICHA / 2, y - ALTO_FICHA / 2,
                                    x + ANCHO_FICHA / 2, y + ALTO_FICHA / 2,
                                    fill=theme.DATOS_SUAVE, outline=theme.REGLA, tags=("ficha",))
                self._escribir(x, y, pt.dato, anchor="center", font=self.f.dato)
        palabra = "".join(map(str, p.recibida))
        if 0 in d.anillos:                                  # lo que llegó es una palabra válida
            self._escribir(cx, cy + 22, "recibida", anchor="center", font=self.f.etiqueta,
                           fill=theme.ERROR if p.invertidas else theme.TINTA2,
                           tags=("recibida",))
        else:
            cv.create_oval(cx - 6, cy - 6, cx + 6, cy + 6, fill=theme.ERROR, outline=theme.PAPEL,
                           width=2, tags=("centro",))
            lx, ly = cx + 270, 44
            cv.create_line(lx - 6, ly + 6, cx, cy, fill=theme.ERROR, dash=(3, 3), tags=("guia",))
            self._escribir(lx, ly, f"recibida: {palabra}", anchor="e", font=self.f.dato,
                           fill=theme.ERROR, tags=("recibida",))
        self._escribir(cx, ALTO_ANIM - 10, anchor="center",
                       texto="Centro: la palabra recibida. Anillos: las 16 palabras válidas "
                             "(sus 4 bits de datos) según su distancia en bits.",
                       font=self.f.etiqueta, fill=theme.TINTA2)
