"""Columna izquierda: parámetros de canal y protocolo, y el mensaje."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Callable

from tele_ir_link.canal import MEDIOS, Sentido
from tele_ir_link.tramas import METODOS
from tele_ir_link.ui import theme
from tele_ir_link.ui import parametros as P

MARGEN = 24


class Columna(tk.Frame):
    def __init__(self, master: tk.Misc, fuentes: theme.Fuentes,
                 al_cambiar: Callable[[P.Parametros], None],
                 al_reiniciar: Callable[[], None]) -> None:
        super().__init__(master, bg=theme.PANEL, width=theme.ANCHO_COLUMNA)
        self.pack_propagate(False)
        self.f = fuentes
        self.al_cambiar = al_cambiar
        self._construyendo = True

        self.v_etiqueta_perdida = tk.StringVar(value=P.ETIQUETA_PERDIDA)
        self.v_medio = tk.StringVar(value=next(iter(MEDIOS.values())).nombre)
        self.v_ruido = tk.StringVar(value=P.RUIDO_DEFECTO.capitalize())
        self.v_deteccion = tk.StringVar(value=P.NOMBRES_DETECCION[P.DETECCION_DEFECTO])
        self.v_arq = tk.StringVar(value=P.NOMBRES_ARQ[P.ARQ_DEFECTO])
        self.v_ventana = tk.StringVar(value=str(P.VENTANA_DEFECTO))
        self.v_fragmento = tk.StringVar(value=str(P.FRAGMENTO_DEFECTO))
        self.sentido = Sentido.DUPLEX
        self.v_distancia = tk.StringVar()
        self.v_calc: dict[str, tk.StringVar] = {
            k: tk.StringVar() for k in ("snr", "perdida", "ber", "prop", "trans", "a")}
        self.v_conteo = tk.StringVar()

        # Botón fijo abajo; el resto va en un lienzo con desplazamiento (pantallas chicas).
        pie = tk.Frame(self, bg=theme.PANEL)
        pie.pack(side="bottom", fill="x", padx=MARGEN, pady=24)
        tk.Button(pie, text="Reiniciar transmisión", command=al_reiniciar, bg=theme.TINTA,
                  fg=theme.PAPEL, activebackground=theme.TINTA2, activeforeground=theme.PAPEL,
                  relief="flat", bd=0, font=self.f.cuerpo_medio, cursor="hand2",
                  height=2).pack(fill="x")

        self.lienzo = tk.Canvas(self, bg=theme.PANEL, highlightthickness=0, bd=0)
        self.lienzo.pack(side="top", fill="both", expand=True)
        self.cuerpo = tk.Frame(self.lienzo, bg=theme.PANEL)
        self._ventana_cuerpo = self.lienzo.create_window(0, 0, window=self.cuerpo, anchor="nw")
        self.cuerpo.bind("<Configure>", self._ajustar_scroll)
        self.lienzo.bind("<Configure>", self._ajustar_scroll)
        self.bind_all("<MouseWheel>", self._rueda, add="+")

        self._construir()
        self._al_cambiar_medio()

    # ------------------------------------------------------------ construcción
    def _construir(self) -> None:
        c = self.cuerpo
        self._titulo(c, "Canal", pady=(24, 8))

        self._fila_combo(c, "Medio", self.v_medio, [m.nombre for m in MEDIOS.values()],
                         self._al_cambiar_medio)

        fila = tk.Frame(c, bg=theme.PANEL)
        fila.pack(fill="x", padx=MARGEN, pady=(8, 4))
        tk.Label(fila, text="Distancia", font=self.f.etiqueta, fg=theme.TINTA2,
                 bg=theme.PANEL).pack(side="left")
        tk.Label(fila, textvariable=self.v_distancia, font=self.f.cuerpo, fg=theme.TINTA,
                 bg=theme.PANEL).pack(side="right")
        self.slider = tk.Scale(
            c, from_=0, to=P.PASOS_SLIDER, orient="horizontal", showvalue=False,
            command=lambda _v: self._emitir(), bg=theme.TINTA, troughcolor=theme.REGLA,
            highlightthickness=0, bd=0, sliderrelief="flat", sliderlength=10, width=6,
            activebackground=theme.TINTA, cursor="hand2")
        self.slider.pack(fill="x", padx=MARGEN, pady=(0, 6))

        tk.Label(c, text="Sentido", font=self.f.etiqueta, fg=theme.TINTA2, bg=theme.PANEL,
                 anchor="w").pack(fill="x", padx=MARGEN, pady=(10, 4))
        seg = tk.Frame(c, bg=theme.REGLA)
        seg.pack(fill="x", padx=MARGEN)
        self._botones_sentido: dict[Sentido, tk.Label] = {}
        for i, (s, nombre) in enumerate(P.NOMBRES_SENTIDO.items()):
            b = tk.Label(seg, text=nombre, font=self.f.etiqueta, pady=7, cursor="hand2")
            b.grid(row=0, column=i, sticky="nsew", padx=1, pady=1)
            seg.columnconfigure(i, weight=1, uniform="s")
            b.bind("<Button-1>", lambda _e, s=s: self._elegir_sentido(s))
            self._botones_sentido[s] = b
        self._pintar_sentido()

        self._fila_combo(c, "Ruido extra", self.v_ruido,
                         [n.capitalize() for n in P.NIVELES_RUIDO], self._emitir,
                         pady=(14, 0))

        caja = tk.Frame(c, bg=theme.PAPEL, highlightthickness=1,
                        highlightbackground=theme.REGLA)
        caja.pack(fill="x", padx=MARGEN, pady=(16, 0))
        tk.Label(caja, text="Calculado para este canal", font=self.f.cuerpo_medio,
                 fg=theme.TINTA, bg=theme.PAPEL, anchor="w").pack(fill="x", padx=10, pady=(10, 4))
        for clave, texto in (("snr", "Relación S/N"), ("perdida", P.ETIQUETA_PERDIDA),
                             ("ber", "Tasa de error (BER)"), ("prop", "Propagación"),
                             ("trans", "Transmisión por trama"), ("a", "a = prop. / transm.")):
            f = tk.Frame(caja, bg=theme.PAPEL)
            f.pack(fill="x", padx=10, pady=1)
            if clave == "perdida":      # su texto cambia con el medio y puede ocupar dos líneas
                tk.Label(f, textvariable=self.v_etiqueta_perdida, font=self.f.etiqueta,
                         fg=theme.TINTA2, bg=theme.PAPEL, justify="left", anchor="w",
                         wraplength=150).pack(side="left")
            else:
                tk.Label(f, text=texto, font=self.f.etiqueta, fg=theme.TINTA2,
                         bg=theme.PAPEL).pack(side="left")
            tk.Label(f, textvariable=self.v_calc[clave], font=self.f.dato, fg=theme.TINTA,
                     bg=theme.PAPEL).pack(side="right")
        tk.Frame(caja, bg=theme.PAPEL, height=8).pack()

        self._titulo(c, "Protocolo", pady=(20, 8))
        self._fila_combo(c, "Detección", self.v_deteccion,
                         [P.NOMBRES_DETECCION[k] for k in METODOS], self._emitir)
        self._fila_combo(c, "ARQ", self.v_arq, list(P.NOMBRES_ARQ.values()), self._emitir)
        self._fila_spin(c, "Ventana", self.v_ventana, "")
        self._fila_spin(c, "Fragmento", self.v_fragmento, "bytes")

        cab = tk.Frame(c, bg=theme.PANEL)
        cab.pack(fill="x", padx=MARGEN, pady=(20, 8))
        tk.Label(cab, text="Mensaje", font=self.f.titulo, fg=theme.TINTA,
                 bg=theme.PANEL).pack(side="left")
        tk.Label(cab, textvariable=self.v_conteo, font=self.f.etiqueta, fg=theme.TINTA2,
                 bg=theme.PANEL).pack(side="right")
        self.texto = tk.Text(c, height=4, width=1, wrap="word", font=self.f.cuerpo,
                             fg=theme.TINTA, bg=theme.PAPEL, relief="flat",
                             highlightthickness=1, highlightbackground=theme.REGLA,
                             highlightcolor=theme.TINTA2, padx=10, pady=8,
                             insertbackground=theme.TINTA)
        self.texto.insert("1.0", P.MENSAJE_DEFECTO)
        self.texto.edit_modified(False)
        self.texto.pack(fill="x", padx=MARGEN, pady=(0, 16))
        self.texto.bind("<<Modified>>", self._al_editar_texto)
        # aviso del tope; solo se ve cuando el texto pasa de 2 KB
        self.v_tope = tk.StringVar()
        self.aviso_tope = tk.Label(c, textvariable=self.v_tope, font=self.f.etiqueta,
                                   fg=theme.PAPEL, bg=theme.ERROR, justify="left", padx=8,
                                   pady=4, wraplength=theme.ANCHO_COLUMNA - 2 * MARGEN - 16)

    def _titulo(self, c: tk.Misc, texto: str, pady: tuple[int, int]) -> None:
        tk.Label(c, text=texto, font=self.f.titulo, fg=theme.TINTA, bg=theme.PANEL,
                 anchor="w").pack(fill="x", padx=MARGEN, pady=pady)

    def _fila_combo(self, c: tk.Misc, etiqueta: str, var: tk.StringVar, valores: list[str],
                    cmd: Callable[[], None], pady: tuple[int, int] = (0, 0)) -> None:
        fila = tk.Frame(c, bg=theme.PANEL)
        fila.pack(fill="x", padx=MARGEN, pady=pady)
        tk.Label(fila, text=etiqueta, font=self.f.etiqueta, fg=theme.TINTA2,
                 bg=theme.PANEL).pack(side="left", pady=8)
        cb = ttk.Combobox(fila, textvariable=var, values=valores, state="readonly",
                          font=self.f.cuerpo, justify="right",
                          width=max(len(v) for v in valores) + 1)
        cb.pack(side="right")
        cb.bind("<<ComboboxSelected>>", lambda _e: (cb.selection_clear(), cmd()))
        tk.Frame(c, bg=theme.REGLA, height=1).pack(fill="x", padx=MARGEN)

    def _fila_spin(self, c: tk.Misc, etiqueta: str, var: tk.StringVar, unidad: str) -> None:
        fila = tk.Frame(c, bg=theme.PANEL)
        fila.pack(fill="x", padx=MARGEN)
        tk.Label(fila, text=etiqueta, font=self.f.etiqueta, fg=theme.TINTA2,
                 bg=theme.PANEL).pack(side="left", pady=8)
        if unidad:
            tk.Label(fila, text=unidad, font=self.f.cuerpo, fg=theme.TINTA,
                     bg=theme.PANEL).pack(side="right")
        sp = ttk.Spinbox(fila, textvariable=var, from_=1, to=255, width=5, justify="right",
                         font=self.f.cuerpo, command=self._emitir)
        sp.pack(side="right", padx=(0, 4))
        sp.bind("<Return>", lambda _e: self._emitir())
        sp.bind("<FocusOut>", lambda _e: self._emitir())
        tk.Frame(c, bg=theme.REGLA, height=1).pack(fill="x", padx=MARGEN)

    # ------------------------------------------------------------ desplazamiento
    def _ajustar_scroll(self, _e: object = None) -> None:
        self.lienzo.itemconfigure(self._ventana_cuerpo, width=self.lienzo.winfo_width())
        self.lienzo.configure(scrollregion=(0, 0, 1, self.cuerpo.winfo_reqheight()))

    def _rueda(self, e: tk.Event) -> None:
        if self.cuerpo.winfo_reqheight() <= self.lienzo.winfo_height():
            return
        if str(e.widget).startswith(str(self)):
            self.lienzo.yview_scroll(-1 if e.delta > 0 else 1, "units")

    # ------------------------------------------------------------ eventos
    def _clave_medio(self) -> str:
        return next(k for k, m in MEDIOS.items() if m.nombre == self.v_medio.get())

    def _al_cambiar_medio(self) -> None:
        """Al cambiar de medio la distancia vuelve a la típica de ese medio."""
        medio = MEDIOS[self._clave_medio()]
        self._construyendo = True
        self.slider.set(P.slider_desde_distancia(medio.distancia_tipica_m, medio))
        self._construyendo = False
        self._emitir()

    def _elegir_sentido(self, s: Sentido) -> None:
        self.sentido = s
        self._pintar_sentido()
        self._emitir()

    def _pintar_sentido(self) -> None:
        for s, b in self._botones_sentido.items():
            activo = s is self.sentido
            b.configure(bg=theme.TINTA if activo else theme.PAPEL,
                        fg=theme.PAPEL if activo else theme.TINTA2)

    def _al_editar_texto(self, _e: object) -> None:
        if self.texto.edit_modified():
            self.texto.edit_modified(False)
            self._emitir()

    @staticmethod
    def _entero(texto: str, defecto: int) -> int:
        try:
            return min(max(int(texto), 1), 255)
        except ValueError:
            return defecto

    def parametros(self) -> P.Parametros:
        clave = self._clave_medio()
        ruido = self.v_ruido.get().lower()
        mensaje, recortado = P.limitar_mensaje(self.texto.get("1.0", "end-1c"))
        return P.Parametros(
            medio=clave,
            distancia_m=P.distancia_desde_slider(self.slider.get(), MEDIOS[clave]),
            sentido=self.sentido, ruido=ruido, config_ruido=P.NIVELES_RUIDO[ruido],
            deteccion=next(k for k, n in P.NOMBRES_DETECCION.items()
                           if n == self.v_deteccion.get()),
            arq=next(k for k, n in P.NOMBRES_ARQ.items() if n == self.v_arq.get()),
            ventana=self._entero(self.v_ventana.get(), P.VENTANA_DEFECTO),
            fragmento=self._entero(self.v_fragmento.get(), P.FRAGMENTO_DEFECTO),
            mensaje=mensaje, mensaje_recortado=recortado,
        )

    def _emitir(self) -> None:
        if self._construyendo:
            return
        p = self.parametros()
        calc = P.calcular_canal(MEDIOS[p.medio], p.distancia_m,
                                P.tamano_trama(p.fragmento, p.deteccion))
        self.v_distancia.set(P.formato_distancia(p.distancia_m))
        self.v_calc["snr"].set(P.formato_db(calc.snr_db))
        self.v_etiqueta_perdida.set(P.etiqueta_perdida(MEDIOS[p.medio]))
        self.v_calc["perdida"].set(P.formato_db(calc.perdida_db))
        self.v_calc["ber"].set(P.formato_ber(calc.ber))
        self.v_calc["prop"].set(P.formato_tiempo(calc.propagacion_s))
        self.v_calc["trans"].set(P.formato_tiempo(calc.transmision_s))
        self.v_calc["a"].set(f"{calc.a:.2f}")
        n = len(p.mensaje.encode("utf-8"))
        self.v_conteo.set(f"{n} bytes en {P.numero_tramas(n, p.fragmento)} tramas")
        if p.mensaje_recortado:
            self.v_tope.set(f"El mensaje pasa de 2 KB. Se envían solo los primeros "
                            f"{P.MAX_MENSAJE_BYTES} bytes; el resto se ignora.")
            self.aviso_tope.pack(fill="x", padx=MARGEN, pady=(0, 16))
        else:
            self.aviso_tope.pack_forget()
        self.al_cambiar(p)
