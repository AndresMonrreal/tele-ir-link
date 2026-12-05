"""Pestaña "Detección": VRC, LRC y CRC sobre la trama elegida, y qué ve cada uno.

Solo dibuja. Paridades, BCC, divisiones y veredictos salen de ui/redundancia.py.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from tele_ir_link.ui import redundancia as R
from tele_ir_link.ui import seleccion as S
from tele_ir_link.ui import theme
from tele_ir_link.ui.tabs.comun_trama import PaginaTrama

ALTO_PAGINA = 1300            # se ajusta al contenido cada vez que se dibuja
ANCHO = 1093
ALTO_RENGLON = 20
MAX_RENGLONES = 16            # más bytes: las tablas tienen su propio desplazamiento
CELDA = 22
# columnas de las dos tablas (x)
VRC_BITS = 108                # empiezan los 8 bits
VRC_P = VRC_BITS + 8 * CELDA + 8
VRC_UNOS = VRC_P + CELDA + 24
VRC_ESTADO = VRC_UNOS + 22
LRC_X = 655
LRC_BITS = LRC_X + 108
LRC_HEX = LRC_BITS + 8 * CELDA + 14
# división
DIGITO = 13
PASO_Y = 17
X_RECEPTOR = 560


class PestanaDeteccion(PaginaTrama):
    def __init__(self, master: tk.Misc, fuentes: theme.Fuentes,
                 seleccion: S.SeleccionTrama) -> None:
        super().__init__(master, fuentes, seleccion, ALTO_PAGINA)
        self.byte_crc: int | None = None      # None: el primer byte dañado
        self.clase: int | None = None         # ejemplo de clase que se muestra
        self._opciones: list[int] = []
        w = self.cuerpo

        # --- VRC y LRC
        cab = tk.Frame(w, bg=theme.PAPEL)
        cab.pack(fill="x", pady=(6, 0))
        self._seccion(cab, "VRC y LRC").pack(side="left")
        tk.Label(cab, text="Paridad del VRC", font=self.f.etiqueta, fg=theme.TINTA2,
                 bg=theme.PAPEL).pack(side="left", padx=(24, 6))
        self.v_paridad = tk.StringVar(value="par")
        for paridad in R.PARIDADES:
            tk.Radiobutton(cab, text=paridad.capitalize(), value=paridad,
                           variable=self.v_paridad, command=self._redibujar, font=self.f.cuerpo,
                           fg=theme.TINTA, bg=theme.PAPEL, activebackground=theme.PAPEL,
                           selectcolor=theme.PAPEL, cursor="hand2").pack(side="left")
        self.v_nota_vrc = self._texto(w, theme.TINTA2, self.f.etiqueta)
        self.cab_tablas = self._lienzo(w, ANCHO, 44)
        marco = tk.Frame(w, bg=theme.PAPEL)
        marco.pack(anchor="w")
        self.tablas = tk.Canvas(marco, width=ANCHO, height=ALTO_RENGLON, bg=theme.PAPEL,
                                highlightthickness=0, yscrollincrement=ALTO_RENGLON)
        self.tablas.pack(side="left")
        self.vsb_tablas = tk.Scrollbar(marco, orient="vertical", command=self.tablas.yview)
        self.tablas.configure(yscrollcommand=self.vsb_tablas.set)
        self.tablas.bind("<MouseWheel>", self._rueda_tablas)
        self.pie_tablas = self._lienzo(w, ANCHO, 74)
        self.v_ciego = self._texto(w, theme.TINTA, self.f.cuerpo)

        # --- CRC paso a paso
        self._seccion(w, "CRC paso a paso").pack(fill="x", pady=(22, 6))
        fila = tk.Frame(w, bg=theme.PAPEL)
        fila.pack(fill="x")
        self._rotulo(fila, "Mensaje").pack(side="left", padx=(0, 8))
        self.v_byte = tk.StringVar()
        self.combo_byte = ttk.Combobox(fila, textvariable=self.v_byte, state="readonly",
                                       font=self.f.cuerpo, width=36)
        self.combo_byte.pack(side="left")
        self.combo_byte.bind("<<ComboboxSelected>>", self._al_elegir_byte)
        self._rotulo(fila, "Polinomio").pack(side="left", padx=(18, 8))
        self.v_poli = tk.StringVar()
        self.combo_poli = ttk.Combobox(
            fila, textvariable=self.v_poli, state="readonly", font=self.f.cuerpo, width=22,
            values=[self._rotulo_polinomio(p) for p in R.POLINOMIOS])
        self.combo_poli.current(0)
        self.combo_poli.pack(side="left")
        self.combo_poli.bind("<<ComboboxSelected>>", self._al_elegir_polinomio)
        self.b_clase = self._boton(fila, "Ejemplo de clase", lambda: self.ejemplo_de_clase(0))
        self.b_clase.pack(side="left", padx=(18, 0))
        self.b_clase2 = self._boton(fila, "Ejemplo de clase 2",
                                    lambda: self.ejemplo_de_clase(1))
        self.b_clase2.pack(side="left", padx=(8, 0))
        self.b_trama = self._boton(fila, "Volver a la trama", self.volver_a_la_trama)
        self.v_origen = self._texto(w, theme.TINTA, self.f.cuerpo_medio, pady=(8, 4))
        self.division = self._lienzo(w, ANCHO, 200)
        self.v_crc16 = self._texto(w, theme.TINTA2, self.f.cuerpo, pady=(8, 0))

        # --- resumen
        self._seccion(w, "Resumen: qué detectó cada método con esta trama").pack(
            fill="x", pady=(22, 6))
        self.tabla = self._lienzo(w, ANCHO, 170)

    # ------------------------------------------------------------------ piezas
    def _seccion(self, master: tk.Misc, texto: str) -> tk.Label:
        return tk.Label(master, text=texto, font=self.f.titulo, fg=theme.TINTA, bg=theme.PAPEL,
                        anchor="w")

    def _rotulo(self, master: tk.Misc, texto: str) -> tk.Label:
        return tk.Label(master, text=texto, font=self.f.etiqueta, fg=theme.TINTA2,
                        bg=theme.PAPEL)

    def _texto(self, master: tk.Misc, color: str, fuente, pady=(2, 0)) -> tk.StringVar:
        var = tk.StringVar()
        tk.Label(master, textvariable=var, font=fuente, fg=color, bg=theme.PAPEL,
                 justify="left", anchor="w", wraplength=ANCHO).pack(fill="x", pady=pady)
        return var

    def _boton(self, master: tk.Misc, texto: str, comando) -> tk.Button:
        return tk.Button(master, text=texto, command=comando, bg=theme.TINTA, fg=theme.PAPEL,
                         activebackground=theme.TINTA2, activeforeground=theme.PAPEL,
                         relief="flat", bd=0, font=self.f.cuerpo_medio, cursor="hand2", padx=10)

    def _lienzo(self, master: tk.Misc, ancho: int, alto: int) -> tk.Canvas:
        cv = tk.Canvas(master, width=ancho, height=alto, bg=theme.PAPEL, highlightthickness=0)
        cv.pack(anchor="w", pady=(4, 0))
        return cv

    @staticmethod
    def _rotulo_polinomio(p: str) -> str:
        return f"{p} = {R.texto_polinomio(p)}"

    def _rueda_tablas(self, e: tk.Event) -> str | None:
        if not self.vsb_tablas.winfo_manager():
            return None
        self.tablas.yview_scroll(-1 if e.delta > 0 else 1, "units")
        return "break"

    # ------------------------------------------------------------------ controles
    @property
    def polinomio(self) -> str:
        return R.POLINOMIOS[self.combo_poli.current()]

    def _al_elegir_byte(self, _e: object = None) -> None:
        self.combo_byte.selection_clear()
        self.byte_crc = self._opciones[self.combo_byte.current()]
        self.clase = None
        self._redibujar()

    def _al_elegir_polinomio(self, _e: object = None) -> None:
        self.combo_poli.selection_clear()
        self._redibujar()

    def ejemplo_de_clase(self, n: int = 0) -> None:
        self.clase = n
        self.combo_poli.current(R.POLINOMIOS.index(R.EJEMPLOS_CLASE[n][1]))
        self._redibujar()

    def volver_a_la_trama(self) -> None:
        self.clase = None
        self._redibujar()

    def _redibujar(self) -> None:
        if self.escena is not None:
            self.dibujar(S.CAMBIO_BITS)

    # ------------------------------------------------------------------ dibujo
    def vaciar(self) -> None:
        self.v_titulo.set("Detección")
        for var in (self.v_nota_vrc, self.v_ciego, self.v_origen, self.v_crc16, self.v_byte):
            var.set("")
        for cv in (self.cab_tablas, self.tablas, self.pie_tablas, self.division, self.tabla):
            cv.delete("all")
        self.tira.marcados = ()

    def dibujar(self, cambio: str) -> None:
        e = self.escena
        if cambio == S.CAMBIO_TRAMA:
            self.byte_crc, self.clase = None, None
        self.v_titulo.set(f"Detección en la trama {e.seq}")
        n = len(e.volteados)
        bits = "ningún bit dañado" if n == 0 else \
            f"{n} bit{'s' if n != 1 else ''} distinto{'s' if n != 1 else ''} de lo enviado"
        self.v_sub.set(bits[0].upper() + bits[1:])
        self._dibujar_tablas(cambio)
        self._dibujar_crc()
        self._dibujar_resumen()
        self.ajustar_alto()

    def _celda(self, cv: tk.Canvas, x: float, y: float, bit: str | int, malo: bool,
               tags: tuple = ()) -> None:
        cv.create_rectangle(x, y + 1, x + CELDA - 2, y + ALTO_RENGLON - 1,
                            fill=theme.ERROR if malo else theme.PANEL,
                            outline=theme.ERROR if malo else theme.REGLA, tags=tags)
        cv.create_text(x + CELDA / 2 - 1, y + ALTO_RENGLON / 2, text=str(bit),
                       fill=theme.PAPEL if malo else theme.TINTA, font=self.f.dato)

    def _etiqueta(self, cv: tk.Canvas, x: float, y: float, texto: str, **kw) -> int:
        kw.setdefault("anchor", "w")
        kw.setdefault("fill", theme.TINTA2)
        kw.setdefault("font", self.f.etiqueta)
        return cv.create_text(x, y, text=texto, **kw)

    def _dibujar_tablas(self, cambio: str) -> None:
        e, paridad = self.escena, self.v_paridad.get()
        filas = R.filas_vrc(e.enviada, e.recibida, e.metodo, paridad)
        lrc = R.tabla_lrc(e.enviada, e.recibida, e.metodo)
        if R.vrc_en_uso(e.metodo, paridad):
            nota = ("VRC par es el método de la simulación: los bits P son los que llegaron en "
                    "el CHECK.")
        else:
            nota = "A agrega los bits P (VRC) y el BCC (LRC) sobre lo que envía"
            nota += "; la redundancia del método en uso es la que llegó en el CHECK." \
                if e.metodo == "lrc" else "; aquí se supone que llegan intactos."
            if paridad == "impar":
                nota += " La simulación usa paridad par: la impar solo se calcula en esta pestaña."
        self.v_nota_vrc.set(nota + " En rojo, los bits que cambiaron en el camino.")

        c = self.cab_tablas
        c.delete("all")
        for x, texto in ((0, f"VRC {paridad}: un bit P por byte"),
                         (LRC_X, "LRC: paridad par por columna")):
            self._etiqueta(c, x, 9, texto, fill=theme.TINTA, font=self.f.cuerpo_medio)
        for x0 in (VRC_BITS, LRC_BITS):
            for k, nombre in enumerate(R.COLUMNAS):
                self._etiqueta(c, x0 + k * CELDA + CELDA / 2 - 1, 34, nombre, anchor="center")
        for x, texto in ((0, "Byte"), (VRC_UNOS - 22, "Unos"), (VRC_ESTADO, "¿Cuadra?"),
                         (LRC_X, "Byte"), (LRC_HEX, "Hex")):
            self._etiqueta(c, x, 34, texto)
        self._etiqueta(c, VRC_P + CELDA / 2 - 1, 34, "P", anchor="center", fill=theme.TINTA,
                       font=self.f.etiqueta_medio)

        t = self.tablas
        t.delete("all")
        malas_lrc = lrc.columnas_malas
        total = len(filas) * ALTO_RENGLON
        for k in malas_lrc:                       # la columna que no cuadra, de arriba abajo
            x = LRC_BITS + k * CELDA
            t.create_rectangle(x - 1, 0, x + CELDA - 1, total, fill=theme.ERROR_SUAVE,
                               outline="", tags=("columna_mala",))
        for i, (f, g) in enumerate(zip(filas, lrc.filas)):
            y = i * ALTO_RENGLON
            medio = y + ALTO_RENGLON / 2
            if f.no_se_nota:
                t.create_rectangle(0, y, VRC_ESTADO + 215, y + ALTO_RENGLON,
                                   fill=theme.RESALTADOR, outline="", tags=("ciega",))
            self._etiqueta(t, 0, medio, f"{f.numero} · {f.nombre}", fill=theme.TINTA)
            for k in range(8):
                self._celda(t, VRC_BITS + k * CELDA, y, f.bits[k], k in f.cambiados)
                self._celda(t, LRC_BITS + k * CELDA, y, g.bits[k], k in g.cambiados)
            self._celda(t, VRC_P, y, f.paridad_recibida,
                        f.paridad_recibida != f.paridad_enviada, ("paridad",))
            self._etiqueta(t, VRC_UNOS, medio, str(f.unos_recibidos), anchor="e",
                           fill=theme.TINTA, font=self.f.dato)
            if f.no_se_nota:
                estado, color = f"Sí: {f.n_cambiados} cambiados, no se nota", theme.ERROR
            elif not f.cuadra:
                estado, color = "No: error detectado", theme.ERROR
            else:
                estado, color = "Sí", theme.ACK
            self._etiqueta(t, VRC_ESTADO, medio, estado, fill=color,
                           font=self.f.etiqueta_medio if color == theme.ERROR
                           else self.f.etiqueta)
            self._etiqueta(t, LRC_X, medio, f"{g.numero} · {g.nombre}", fill=theme.TINTA)
            self._etiqueta(t, LRC_HEX, medio, f"{int(g.bits, 2):02X}", fill=theme.TINTA,
                           font=self.f.dato)
        for k in malas_lrc:
            self._marco_columna(t, k, 1, total - 1)
        visibles = min(len(filas), MAX_RENGLONES)
        t.configure(height=visibles * ALTO_RENGLON, scrollregion=(0, 0, ANCHO, total))
        if len(filas) > MAX_RENGLONES:
            self.vsb_tablas.pack(side="left", fill="y")
            if cambio == S.CAMBIO_TRAMA:
                primero = next((i for i, f in enumerate(filas) if f.n_cambiados), 0)
                t.yview_moveto(max(primero - 2, 0) / len(filas))
        else:
            self.vsb_tablas.pack_forget()
            t.yview_moveto(0)

        p = self.pie_tablas
        p.delete("all")
        p.create_line(0, 2, VRC_ESTADO + 215, 2, fill=theme.TINTA)
        p.create_line(LRC_X, 2, LRC_HEX + 40, 2, fill=theme.TINTA)
        malos = [str(f.numero) for f in filas if not f.cuadra]
        if not malos:
            conclusion = "todos los bytes cuadran."
        elif len(malos) == 1:
            conclusion = f"no cuadra el byte {malos[0]}."
        else:
            conclusion = f"no cuadran los bytes {R.lista(malos)}."
        self._etiqueta(p, 0, 18, "VRC: " + conclusion, fill=theme.ERROR if malos else theme.ACK,
                       font=self.f.cuerpo_medio, width=VRC_ESTADO + 215)
        renglones = (("BCC que llegó", lrc.bcc_llegado), ("BCC que calcula B", lrc.bcc_calculado))
        for i, (nombre, valor) in enumerate(renglones):
            y = 8 + i * ALTO_RENGLON
            self._etiqueta(p, LRC_X, y + ALTO_RENGLON / 2, nombre, fill=theme.TINTA,
                           font=self.f.etiqueta_medio)
            for k in range(8):
                malo = i == 0 and (lrc.bcc_llegado ^ lrc.bcc_enviado) >> (7 - k) & 1
                self._celda(p, LRC_BITS + k * CELDA, y, valor >> (7 - k) & 1, bool(malo),
                            ("bcc",))
            self._etiqueta(p, LRC_HEX, y + ALTO_RENGLON / 2, f"{valor:02X}", fill=theme.TINTA,
                           font=self.f.dato)
        y = 8 + 2 * ALTO_RENGLON + ALTO_RENGLON / 2
        self._etiqueta(p, LRC_X, y, "¿Columna cuadra?")
        for k in range(8):
            mala = k in malas_lrc
            self._etiqueta(p, LRC_BITS + k * CELDA + CELDA / 2 - 1, y, "✕" if mala else "✓",
                           anchor="center", fill=theme.ERROR if mala else theme.ACK,
                           font=self.f.cuerpo_medio, tags=("marca_mala" if mala else "marca",))

        for k in malas_lrc:
            self._marco_columna(p, k, 6, 8 + 3 * ALTO_RENGLON)
        self.v_ciego.set(self._explicar_ciego(filas, paridad))

    @staticmethod
    def _marco_columna(cv: tk.Canvas, k: int, y0: float, y1: float) -> None:
        x = LRC_BITS + k * CELDA
        cv.create_rectangle(x - 1, y0, x + CELDA - 1, y1, outline=theme.ERROR, width=2,
                            tags=("marco_columna",))

    @staticmethod
    def _explicar_ciego(filas: list[R.FilaVRC], paridad: str) -> str:
        ciega = next((f for f in filas if f.no_se_nota), None)
        if ciega is None:
            return ("Para ver el punto ciego del VRC: en una trama sin daño, haz clic en 2 bits "
                    "del mismo byte en la tira de arriba.")
        return (f"Por qué VRC no ve el byte {ciega.numero}: salió con {ciega.unos_enviados} unos "
                f"({paridad}, contando P) y llegó con {ciega.unos_recibidos}, también "
                f"{paridad}. Cada bit cambiado suma o resta un uno: con una cantidad par de "
                "cambios en el byte, la paridad queda igual. Solo ve cantidades impares.")

    # ------------------------------------------------------------------ CRC
    def _dibujar_crc(self) -> None:
        e = self.escena
        nombres = R.nombres_contenido(e.enviada)
        self._opciones = list(range(1, 1 + len(nombres)))
        elegido = self.byte_crc
        if elegido not in self._opciones:
            elegido = R.byte_por_defecto(e.enviada, e.recibida)
        self.combo_byte.configure(values=[
            f"Byte {i + 1} · {nombres[i - 1]} · {e.enviada[i]:08b}"
            + (" · llegó dañado" if e.enviada[i] != e.recibida[i] else "")
            for i in self._opciones])
        poli = self.polinomio
        g = R.grado(poli)
        if self.clase is not None:
            mensaje = R.EJEMPLOS_CLASE[self.clase][0]
            pasos = R.crc_pasos(mensaje, poli)
            titulo = "Ejemplo de clase" + (" 2" if self.clase else "")
            self.v_byte.set(f"{titulo}: {mensaje}")
            origen = f"{titulo}: mensaje {mensaje}"
            self.b_trama.pack(side="left", padx=(8, 0))
            self.tira.marcados = ()
        else:
            self.combo_byte.current(self._opciones.index(elegido))
            pasos = R.crc_pasos(f"{e.enviada[elegido]:08b}", poli, f"{e.recibida[elegido]:08b}")
            origen = (f"Byte {elegido + 1} ({nombres[elegido - 1]}) de la trama {e.seq}, "
                      "subrayado en la tira")
            self.b_trama.pack_forget()
            self.tira.marcados = (elegido,)
        self.tira.dibujar()
        self.pasos = pasos
        self.v_origen.set(f"{origen}. Polinomio {poli} = {R.texto_polinomio(poli)}, grado {g}: "
                          f"se agregan {g} ceros.")

        cv = self.division
        cv.delete("all")
        alto_a = self._dibujar_division(cv, 0, "Emisor (A): mensaje con ceros ÷ polinomio",
                                        pasos.emisor, ())
        alto_b = self._dibujar_division(cv, X_RECEPTOR, "Receptor (B): lo que llega ÷ polinomio",
                                        pasos.receptor, pasos.cambiados)
        y = max(alto_a, alto_b) + 10
        for x, renglones in (
                (0, ((f"Residuo: {pasos.residuo}", theme.TINTA),
                     (f"Trama enviada: {pasos.enviada}  (mensaje {pasos.mensaje} + residuo "
                      f"{pasos.residuo})", theme.DATOS))),
                (X_RECEPTOR, self._conclusion(pasos))):
            for i, (texto, color) in enumerate(renglones):
                cv.create_text(x, y + 20 * i, text=texto, anchor="nw", fill=color,
                               font=self.f.cuerpo_medio, tags=("conclusion",))
        cv.configure(height=y + 44)

        c = R.crc16(e.enviada, e.recibida, e.metodo)
        quien = "el CHECK trae" if c.en_uso else "A calcularía"
        self.v_crc16.set(
            "La simulación usa CRC-16, polinomio 0x11021 = x^16 + x^12 + x^5 + 1, con el mismo "
            "procedimiento: sobre SEQ, TIPO, LEN y datos, 16 ceros y las mismas restas XOR. "
            "B vuelve a calcular el residuo y lo compara, que equivale a dividir lo recibido. "
            f"En esta trama {quien} {c.llegado:04X} y B calcula {c.calculado:04X}.")

    @staticmethod
    def _conclusion(pasos: R.CRCPasos) -> tuple:
        residuo = pasos.receptor.residuo
        if pasos.detecta:
            return ((f"Residuo {residuo}, distinto de cero", theme.ERROR),
                    ("B detecta el error y descarta", theme.ERROR))
        if pasos.cambiados:
            return ((f"Residuo {residuo}: este polinomio no ve el error", theme.ERROR),
                    ("B acepta un mensaje equivocado", theme.ERROR))
        return ((f"Residuo {residuo}: llegó sin error", theme.ACK),
                ("B acepta y quita el residuo", theme.ACK))

    def _dibujar_division(self, cv: tk.Canvas, x: float, titulo: str, d: R.Division,
                          cambiados: tuple[int, ...]) -> int:
        """Dibuja la división como a mano, en columnas. Devuelve la y donde termina."""
        cv.create_text(x, 9, text=titulo, anchor="w", fill=theme.TINTA, font=self.f.cuerpo_medio)
        g = R.grado(d.polinomio)
        x0 = x + 40 + len(d.polinomio) * DIGITO

        def cifras(bits: str, columna: int, y: float, color: str = theme.TINTA,
                   rojos: tuple[int, ...] = ()) -> None:
            for k, bit in enumerate(bits):
                cv.create_text(x0 + (columna + k) * DIGITO + DIGITO / 2, y, text=bit,
                               font=self.f.dato,
                               fill=theme.ERROR if columna + k in rojos else color)

        y = 33
        cifras(d.cociente, g, y, theme.ACK)       # cada cifra, sobre el último bit que se resta
        cv.create_text(x0 + len(d.dividendo) * DIGITO + 10, y, text="cociente", anchor="w",
                       fill=theme.TINTA2, font=self.f.etiqueta)
        cv.create_line(x0 - 4, y + 10, x0 + len(d.dividendo) * DIGITO + 2, y + 10,
                       fill=theme.TINTA)
        y += 21
        cifras(d.dividendo, 0, y, rojos=cambiados)
        cv.create_text(x0 - 10, y, text=f"{d.polinomio} )", anchor="e", fill=theme.DATOS,
                       font=self.f.dato)
        for n, paso in enumerate(d.pasos):
            if n or paso.posicion:               # se bajan bits hasta tener un 1 a la izquierda
                y += PASO_Y
                cifras(paso.minuendo, paso.posicion, y)
            y += PASO_Y
            cifras(d.polinomio, paso.posicion, y, theme.DATOS)
            izquierda = x0 + paso.posicion * DIGITO
            cv.create_text(izquierda - 6, y, text="XOR", anchor="e", fill=theme.TINTA2,
                           font=self.f.etiqueta, tags=("resta",))
            cv.create_line(izquierda, y + 9, izquierda + (g + 1) * DIGITO, y + 9,
                           fill=theme.TINTA)
        y += PASO_Y + 3
        columna = len(d.dividendo) - g
        cv.create_rectangle(x0 + columna * DIGITO - 2, y - 9, x0 + len(d.dividendo) * DIGITO + 2,
                            y + 9, fill=theme.RESALTADOR, outline="")
        cifras(d.residuo, columna, y)
        cv.create_text(x0 + len(d.dividendo) * DIGITO + 10, y, text="residuo", anchor="w",
                       fill=theme.TINTA2, font=self.f.etiqueta)
        return int(y + 10)

    # ------------------------------------------------------------------ resumen
    def _dibujar_resumen(self) -> None:
        e = self.escena
        self.veredictos = R.resumen(e.enviada, e.recibida, e.metodo, self.v_paridad.get())
        t = self.tabla
        t.delete("all")
        for x, texto in ((8, "Método"), (150, "Por qué"), (ANCHO - 8, "¿Lo detecta?")):
            self._etiqueta(t, x, 11, texto, anchor="e" if x > 150 else "w")
        t.create_line(0, 22, ANCHO, 22, fill=theme.TINTA)
        for i, v in enumerate(self.veredictos):
            y0 = 23 + 48 * i
            if v.en_uso:
                t.create_rectangle(0, y0, ANCHO, y0 + 48, fill=theme.RESALTADOR, outline="")
            self._etiqueta(t, 8, y0 + 24, v.nombre + (" · en uso" if v.en_uso else ""),
                           fill=theme.TINTA, font=self.f.cuerpo_medio)
            self._etiqueta(t, 150, y0 + 24, v.porque, fill=theme.TINTA, font=self.f.cuerpo,
                           width=830)
            marca, color = {True: ("Sí", theme.ACK), False: ("No", theme.ERROR),
                            None: ("—", theme.TINTA2)}[v.detecta]
            self._etiqueta(t, ANCHO - 8, y0 + 24, marca, anchor="e", fill=color,
                           font=self.f.cifra)
            t.create_line(0, y0 + 48, ANCHO, y0 + 48, fill=theme.REGLA)
