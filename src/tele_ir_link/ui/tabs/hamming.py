"""Pestaña "Hamming": corrección hacia adelante con Hamming (7,4), paso a paso.

Solo dibuja. Las sumas, los bloques y los casos de error salen de ui/hamming_pasos.py.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from tele_ir_link.ui import errores, theme
from tele_ir_link.ui import hamming_pasos as H
from tele_ir_link.ui import seleccion as S
from tele_ir_link.ui.tabs.comun_trama import PaginaTrama

ALTO_PAGINA = 1300            # se ajusta al contenido cada vez que se dibuja
ANCHO = 1093
CELDA = 46
ALTO_CELDA = 24
X_CELDAS = 120                # desde el borde de cada mitad
X_RECEPTOR = 560
ESTADOS = {"sin error": ("Sin error", theme.ACK), "corrige": ("Corrige bien", theme.ACK),
           "corrige mal": ("Corrige mal", theme.ERROR),
           "no lo nota": ("No lo nota", theme.ERROR)}


def _lista_bytes(indices: list[int]) -> str:
    nums = [str(i + 1) for i in indices]
    if len(nums) == 1:
        return f"byte {nums[0]}"
    return "bytes " + ", ".join(nums[:-1]) + " y " + nums[-1]


def _binario(bits: tuple[int, ...]) -> str:
    return "".join(map(str, bits))


class PestanaHamming(PaginaTrama):
    def __init__(self, master: tk.Misc, fuentes: theme.Fuentes,
                 seleccion: S.SeleccionTrama) -> None:
        super().__init__(master, fuentes, seleccion, ALTO_PAGINA)
        self.bloque: int | None = None           # None: el primero con error
        self.clase: H.Pasos | None = None        # ejemplo de clase que se muestra
        self.bloques: list[H.Bloque] = []
        self.pasos: H.Pasos | None = None
        w = self.cuerpo

        # --- cálculo
        self._seccion(w, "Cálculo con la notación de clase").pack(fill="x", pady=(6, 6))
        fila = tk.Frame(w, bg=theme.PAPEL)
        fila.pack(fill="x")
        tk.Label(fila, text="Bloque", font=self.f.etiqueta, fg=theme.TINTA2,
                 bg=theme.PAPEL).pack(side="left", padx=(0, 8))
        self.v_bloque = tk.StringVar()
        self.combo = ttk.Combobox(fila, textvariable=self.v_bloque, state="readonly",
                                  font=self.f.cuerpo, width=60)
        self.combo.pack(side="left")
        self.combo.bind("<<ComboboxSelected>>", self._al_elegir)
        self.rueda_a_la_pagina(self.combo)
        self.b_clase = self._boton(fila, "Ejemplo de clase", self.ejemplo_de_clase)
        self.b_clase.pack(side="left", padx=(18, 0))
        self.b_trama = self._boton(fila, "Volver a la trama", self.volver_a_la_trama)
        self.v_origen = self._texto(w, theme.TINTA, self.f.cuerpo_medio, pady=(8, 0))
        self.v_nota = self._texto(w, theme.TINTA2, self.f.etiqueta)
        self.calculo = self._lienzo(w, 400)
        self.calculo.tag_bind("clicable", "<Button-1>", self._clic_en_la_palabra)

        # --- distancia
        self._seccion(w, "Distancia de Hamming").pack(fill="x", pady=(20, 6))
        fila = tk.Frame(w, bg=theme.PAPEL)
        fila.pack(fill="x")
        self.v_ham_titulo = tk.StringVar()
        tk.Label(fila, textvariable=self.v_ham_titulo, font=self.f.cuerpo_medio,
                 fg=theme.TINTA, bg=theme.PAPEL).pack(side="left")
        self.insignia_ham = tk.Label(fila, text="Pendiente", font=self.f.etiqueta_medio,
                                     fg=theme.TINTA2, bg=theme.RESALTADOR, padx=6)
        self.v_ham = self._texto(w, theme.TINTA2, self.f.cuerpo)

        self.v_minima_titulo = self._texto(w, theme.TINTA, self.f.cuerpo_medio, pady=(14, 0))
        self.palabras = self._lienzo(w, 96)
        self.v_minima = self._texto(w, theme.TINTA, self.f.cuerpo)

        self._seccion(w, "Con 1, 2 y 3 bits dañados en la misma palabra").pack(
            fill="x", pady=(20, 6))
        self.casos = self._lienzo(w, 140)
        self.v_conclusion = self._texto(w, theme.TINTA, self.f.cuerpo, pady=(8, 0))

    # ------------------------------------------------------------------ piezas
    def _seccion(self, master: tk.Misc, texto: str) -> tk.Label:
        return tk.Label(master, text=texto, font=self.f.titulo, fg=theme.TINTA, bg=theme.PAPEL,
                        anchor="w")

    def _texto(self, master: tk.Misc, color: str, fuente, pady=(2, 0)) -> tk.StringVar:
        var = tk.StringVar()
        tk.Label(master, textvariable=var, font=fuente, fg=color, bg=theme.PAPEL,
                 justify="left", anchor="w", wraplength=ANCHO).pack(fill="x", pady=pady)
        return var

    def _boton(self, master: tk.Misc, texto: str, comando) -> tk.Button:
        return tk.Button(master, text=texto, command=comando, bg=theme.TINTA, fg=theme.PAPEL,
                         activebackground=theme.TINTA2, activeforeground=theme.PAPEL,
                         relief="flat", bd=0, font=self.f.cuerpo_medio, cursor="hand2", padx=10)

    def _lienzo(self, master: tk.Misc, alto: int) -> tk.Canvas:
        cv = tk.Canvas(master, width=ANCHO, height=alto, bg=theme.PAPEL, highlightthickness=0)
        cv.pack(anchor="w", pady=(6, 0))
        return cv

    def _escribir(self, cv: tk.Canvas, x: float, y: float, texto: str, **kw) -> int:
        kw.setdefault("anchor", "w")
        kw.setdefault("fill", theme.TINTA)
        kw.setdefault("font", self.f.cuerpo)
        return cv.create_text(x, y, text=texto, **kw)

    # ------------------------------------------------------------------ controles
    def _al_elegir(self, _e: object = None) -> None:
        self.combo.selection_clear()
        self.bloque = self.combo.current()
        self.clase = None
        self._redibujar()

    def ejemplo_de_clase(self) -> None:
        self.clase = H.ejemplo_de_clase()
        self._redibujar()

    def volver_a_la_trama(self) -> None:
        self.clase = None
        self._redibujar()

    def voltear_en_ejemplo(self, posicion: int) -> None:
        """Daña o repara un bit de la palabra que llega, solo en el ejemplo de clase."""
        if self.clase is not None:
            self.clase = H.Pasos(self.clase.enviada, H.voltear(self.clase.recibida, posicion))
            self._redibujar()

    def _clic_en_la_palabra(self, _e: object = None) -> None:
        for etiqueta in self.calculo.gettags("current"):
            if etiqueta.startswith("pos"):
                self.voltear_en_ejemplo(int(etiqueta[3:]))
                return

    def _redibujar(self) -> None:
        if self.escena is not None:
            self.dibujar(S.CAMBIO_BITS)

    # ------------------------------------------------------------------ dibujo
    def vaciar(self) -> None:
        self.v_titulo.set("Hamming")
        for var in (self.v_bloque, self.v_origen, self.v_nota, self.v_ham_titulo, self.v_ham,
                    self.v_minima_titulo, self.v_minima, self.v_conclusion):
            var.set("")
        self.insignia_ham.pack_forget()
        for cv in (self.calculo, self.palabras, self.casos):
            cv.delete("all")
        self.bloques, self.pasos = [], None
        self.tira.marcados = ()

    def dibujar(self, cambio: str) -> None:
        e = self.escena
        if cambio == S.CAMBIO_TRAMA:
            self.bloque, self.clase = None, None
        self.v_titulo.set(f"Hamming en la trama {e.seq}")
        self.v_sub.set("Corrección hacia adelante: B repara sin pedir reenvío")
        self._elegir_bloque()
        self._dibujar_calculo()
        self._dibujar_distancia()
        self._dibujar_casos()
        self.ajustar_alto()

    def _elegir_bloque(self) -> None:
        e = self.escena
        self.bloques = H.bloques_de(e.enviada, e.recibida, e.metodo)
        self.combo.configure(values=[b.rotulo() for b in self.bloques])
        actual = None
        if self.bloques:
            i = self.bloque
            if i is None or not 0 <= i < len(self.bloques):
                i = H.bloque_por_defecto(self.bloques)
            actual = self.bloques[i]
        if self.clase is not None:
            self.pasos = self.clase
            dato = self.clase.dato(self.clase.enviada)
            self.v_bloque.set(f"Ejemplo de clase: dato {dato}")
            self.v_origen.set(f"Ejemplo de clase: A quiere enviar {dato}")
            self.v_nota.set("Haz clic en los bits de la palabra que llega para dañarlos o "
                            "repararlos. No cambia la trama.")
            self.b_trama.pack(side="left", padx=(8, 0))
            self.tira.marcados = ()
        else:
            self.b_trama.pack_forget()
            self.tira.marcados = () if actual is None else (actual.byte,)
            if actual is None:
                self.pasos = None
                self.v_bloque.set("")
                self.v_origen.set("Esta trama no se puede analizar con Hamming (7,4): el "
                                  "relleno del CHECK no es válido.")
                self.v_nota.set("")
            else:
                self.pasos = actual.pasos
                self.combo.current(actual.indice)
                self.v_origen.set(
                    f"Bloque {actual.indice + 1} de {len(self.bloques)}: nibble "
                    f"{'alto' if actual.alto else 'bajo'} del byte {actual.byte + 1} "
                    f"({actual.nombre}) de la trama {e.seq}, subrayado en la tira")
                if e.metodo == "hamming":
                    self.v_nota.set("La simulación usa Hamming: las k viajan en el CHECK "
                                    "(k3 k2 k1 de cada nibble) y también se pueden dañar.")
                else:
                    self.v_nota.set(
                        "El método en uso no es Hamming: aquí se supone que A calculó las k y "
                        "llegaron intactas. Para dañar una k, elige Hamming en el campo Detección "
                        "de la columna o usa el ejemplo de clase.")
        self.tira.dibujar()

    def _celdas(self, cv: tk.Canvas, x: float, y: float, bits: tuple, rojas: tuple = (),
                verdes: tuple = (), clicables: bool = False) -> None:
        """Una fila de 7 celdas; ``rojas`` y ``verdes`` son posiciones (1 a 7)."""
        for i, (pos, bit) in enumerate(zip(H.POSICIONES, bits)):
            xa = x + i * CELDA
            etiquetas = ("clicable", f"pos{pos}") if clicables else ()
            fondo = theme.ERROR if pos in rojas else theme.ACK if pos in verdes else (
                theme.DATOS_SUAVE if H.ETIQUETAS[i].startswith("k") else theme.PANEL)
            cv.create_rectangle(xa, y, xa + CELDA - 3, y + ALTO_CELDA, fill=fondo,
                                outline=theme.REGLA, tags=etiquetas)
            self._escribir(cv, xa + CELDA / 2 - 1, y + ALTO_CELDA / 2,
                           "" if bit is None else str(bit), anchor="center", font=self.f.dato,
                           fill=theme.PAPEL if pos in rojas or pos in verdes else theme.TINTA,
                           tags=etiquetas)

    def _encabezado_palabra(self, cv: tk.Canvas, x: float, titulo: str) -> None:
        self._escribir(cv, x, 9, titulo, font=self.f.cuerpo_medio)
        filas = (("Posición", [str(p) for p in H.POSICIONES], theme.TINTA2, self.f.etiqueta),
                 ("En binario", [f"{p:03b}" for p in H.POSICIONES], theme.TINTA2,
                  self.f.etiqueta),
                 ("Bit", list(H.ETIQUETAS), theme.TINTA, self.f.cuerpo_medio))
        for n, (nombre, valores, color, fuente) in enumerate(filas):
            y = 32 + 18 * n
            self._escribir(cv, x, y, nombre, fill=theme.TINTA2, font=self.f.etiqueta)
            for i, valor in enumerate(valores):
                self._escribir(cv, x + X_CELDAS + i * CELDA + CELDA / 2 - 1, y, valor,
                               anchor="center", fill=color, font=fuente)

    def _dibujar_calculo(self) -> None:
        cv, p = self.calculo, self.pasos
        cv.delete("all")
        if p is None:
            cv.configure(height=10)
            return
        cv.configure(height=404)
        x_a, x_b = 0, X_RECEPTOR

        # --- emisor
        self._encabezado_palabra(cv, x_a, "Emisor (A)")
        solo_datos = tuple(b if n.startswith("b") else None
                           for n, b in zip(H.ETIQUETAS, p.enviada))
        self._escribir(cv, x_a, 96, "Datos", font=self.f.etiqueta, fill=theme.TINTA2)
        self._celdas(cv, x_a + X_CELDAS, 84, solo_datos)
        for n, suma in enumerate(p.emisor):
            self._escribir(cv, x_a, 128 + 21 * n, suma.texto(), tags=("suma_a",))
        self._escribir(cv, x_a, 206, "Palabra armada", font=self.f.etiqueta_medio)
        self._celdas(cv, x_a + X_CELDAS, 194, p.enviada)
        self._escribir(
            cv, x_a, 234, anchor="nw", width=450, fill=theme.TINTA2, font=self.f.etiqueta,
            texto="k1 revisa las posiciones cuyo número en binario tiene 1 a la derecha "
                  "(1, 3, 5, 7); k2, en medio (2, 3, 6, 7); k3, a la izquierda (4, 5, 6, 7). "
                  "Por eso, al comparar, el resultado en binario es directamente la posición "
                  "dañada.")

        # --- receptor
        self._encabezado_palabra(cv, x_b, "Receptor (B)")
        self._escribir(cv, x_b, 96, "Llega", font=self.f.etiqueta_medio)
        self._celdas(cv, x_b + X_CELDAS, 84, p.recibida, rojas=p.invertidas,
                     clicables=self.clase is not None)
        for n, suma in enumerate(p.receptor):
            self._escribir(cv, x_b, 128 + 21 * n, suma.texto(prima=True), tags=("suma_b",))

        columnas = [x_b + X_CELDAS + i * CELDA + CELDA / 2 for i in range(3)]
        for x, nombre in zip(columnas, H.CONSTANTES):
            self._escribir(cv, x, 192, nombre, anchor="center", font=self.f.cuerpo_medio)
        for y, nombre, valores in ((212, "k que llegaron", p.k), (232, "k' de B", p.k_prima),
                                   (258, "k ⊕ k'", p.xor)):
            self._escribir(cv, x_b, y, nombre, font=self.f.etiqueta, fill=theme.TINTA2)
            if y == 258:
                cv.create_line(x_b, 245, columnas[-1] + 20, 245, fill=theme.TINTA)
                cv.create_rectangle(columnas[0] - 18, y - 11, columnas[-1] + 18, y + 11,
                                    fill=theme.RESALTADOR, outline="")
            for x, valor in zip(columnas, valores):
                self._escribir(cv, x, y, str(valor), anchor="center", font=self.f.dato,
                               tags=("xor",) if y == 258 else ())
        pos = p.posicion
        if pos:
            lectura = (f"{_binario(p.xor)} en binario = {pos}: B toma como dañada la posición "
                       f"{pos} ({H.ETIQUETAS[H.POSICIONES.index(pos)]}) y la invierte.")
        else:
            lectura = "000: para B no hay error; no cambia nada."
        self._escribir(cv, x_b, 288, lectura, tags=("lectura",))
        self._escribir(cv, x_b, 320, "Corregida", font=self.f.etiqueta_medio)
        bien = p.corregida == p.enviada
        marca = (pos,) if pos else ()
        self._celdas(cv, x_b + X_CELDAS, 308, p.corregida,
                     verdes=marca if bien else (), rojas=() if bien else tuple(
                         H.POSICIONES[i] for i, (a, b)
                         in enumerate(zip(p.enviada, p.corregida)) if a != b))
        self._escribir(cv, x_b, 352, f"B entrega {p.dato(p.corregida)}; A mandó "
                                     f"{p.dato(p.enviada)}.", tags=("entrega",))
        texto, color = {
            "sin error": ("Llegó sin error.", theme.ACK),
            "corrige": ("1 bit dañado: Hamming lo corrige, sin reenvío.", theme.ACK),
            "corrige mal": (f"{p.distancia} bits dañados: el XOR señala otra posición y la "
                            "corrección sale mal, sin aviso.", theme.ERROR),
            "no lo nota": (f"{p.distancia} bits dañados forman otra palabra válida: B no "
                           "nota nada.", theme.ERROR)}[p.estado]
        self._escribir(cv, x_b, 380, texto, fill=color, font=self.f.cuerpo_medio,
                       tags=("veredicto",))

    def _dibujar_distancia(self) -> None:
        e, p = self.escena, self.pasos
        malos = e.bytes_danados
        donde = f" los {_lista_bytes(malos)}" if len(malos) > 1 else \
            (f" el {_lista_bytes(malos)}" if malos else " la trama")
        distancia = errores.distancia_hamming(e.enviada, e.recibida)
        titulo = "Entre la trama enviada y la recibida:"
        if distancia is None:            # hamming.py sin distancia_hamming
            self.v_ham_titulo.set(titulo)
            self.insignia_ham.pack(side="left", padx=(8, 0))
            self.v_ham.set("Falta distancia_hamming(a, b) en hamming.py. Sería el número de "
                           f"posiciones de bit en las que difieren{donde}.")
        else:
            self.v_ham_titulo.set(f"{titulo} {distancia} bit{'s' if distancia != 1 else ''}.")
            self.insignia_ham.pack_forget()
            texto = "Es el número de posiciones de bit en las que difieren."
            if malos:
                texto += f" Cambió{'n' if len(malos) > 1 else ''}{donde}."
            if self.bloques:
                texto += " " + H.balance(self.bloques)
            self.v_ham.set(texto)

        base = p.enviada if p is not None else H.ejemplo_de_clase().enviada
        minima = errores.distancia_minima()
        self.v_minima_titulo.set(
            "Por qué la distancia mínima del código es "
            f"{3 if minima is None else minima}: las 16 palabras válidas y cuántos bits las "
            f"separan de la enviada ({_binario(base)})")
        cv = self.palabras
        cv.delete("all")
        cuenta: dict[int, int] = {}
        for n, (dato, palabra) in enumerate(H.palabras()):
            d = H.distancia(base, palabra)
            cuenta[d] = cuenta.get(d, 0) + 1
            columna, fila = divmod(n, 4)
            x, y = columna * 270, fila * 22 + 12
            if d in (0, 3):
                cv.create_rectangle(x, y - 10, x + 230, y + 10, outline="",
                                    fill=theme.DATOS_SUAVE if d == 0 else theme.RESALTADOR)
            self._escribir(cv, x + 6, y, f"{dato} → {_binario(palabra)}", font=self.f.dato)
            self._escribir(cv, x + 224, y, "enviada" if d == 0 else f"a {d} bits",
                           anchor="e", font=self.f.etiqueta, tags=(f"d{d}",))
        reparto = ", ".join(f"{n} a {d}" for d, n in sorted(cuenta.items()) if d)
        self.v_minima.set(
            f"Desde la enviada hay: {reparto}. Ninguna está a 1 ni a 2 bits, y pasa igual "
            "desde cualquiera de las 16: para convertir una palabra válida en otra hay que "
            "dañar al menos 3 bits.")

    def _dibujar_casos(self) -> None:
        p = self.pasos if self.pasos is not None else H.ejemplo_de_clase()
        nibble = int(p.dato(p.enviada), 2)
        casos = H.casos_de_error(nibble)
        cv = self.casos
        cv.delete("all")
        x_llega, x_xor, x_entrega, x_fin = 190, 560, 700, 850
        for x, texto in ((0, f"Enviada {_binario(p.enviada)}"), (x_llega, "Llega"),
                         (x_xor, "k ⊕ k'"), (x_entrega, "B entrega"), (x_fin, "Resultado")):
            self._escribir(cv, x, 11, texto, fill=theme.TINTA2, font=self.f.etiqueta)
        cv.create_line(0, 22, ANCHO, 22, fill=theme.TINTA)
        for n, caso in enumerate(casos):
            y = 28 + 34 * n
            medio = y + ALTO_CELDA / 2
            danados = ", ".join(str(q) for q in sorted(caso.invertidas, reverse=True))
            self._escribir(cv, 0, medio, f"{n + 1} bit{'s' if n else ''} "
                                         f"(posici{'ones' if n else 'ón'} {danados})")
            self._celdas(cv, x_llega, y, caso.recibida, rojas=caso.invertidas)
            self._escribir(cv, x_xor, medio, _binario(caso.xor), font=self.f.dato)
            self._escribir(cv, x_entrega, medio, caso.dato(caso.corregida), font=self.f.dato)
            texto, color = ESTADOS[caso.estado]
            self._escribir(cv, x_fin, medio, texto, fill=color, font=self.f.cuerpo_medio,
                           tags=("resultado",))
            cv.create_line(0, y + 29, ANCHO, y + 29, fill=theme.REGLA)
        ciegas, total = H.combinaciones_de_tres(nibble)
        self.v_conclusion.set(
            "Con 1 error, lo que llega queda a 1 bit de la enviada y a 2 o más de las demás: "
            "se corrige. Con 2, queda a 1 bit de otra palabra válida y B corrige hacia esa. "
            f"Con 3 puede ser exactamente otra palabra: {ciegas} de las {total} combinaciones "
            f"de 3 bits dan 000 y las otras {total - ciegas} se corrigen mal. Con distancia "
            "mínima 3 el código sirve para corregir 1 bit o, si no corrigiera, para detectar "
            "hasta 2; no las dos cosas a la vez.")
