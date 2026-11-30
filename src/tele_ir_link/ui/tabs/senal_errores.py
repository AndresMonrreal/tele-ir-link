"""Pestaña "Señal y errores": osciloscopio, tabla de métodos de detección y Hamming.

Solo dibuja. La señal sale de ui/senal.py y la tabla y el ejemplo de ui/errores.py. La trama
que muestra por defecto es la primera dañada del escenario del Enlace (o la primera trama si
ninguna se dañó); desde la bitácora del Enlace se puede abrir otra.
"""

from __future__ import annotations

import tkinter as tk
import zlib
from tkinter import ttk

from tele_ir_link.canal import MEDIOS
from tele_ir_link.ui import errores, senal, theme
from tele_ir_link.ui.escena import EscenaTrama
from tele_ir_link.ui.parametros import Parametros
from tele_ir_link.ui.tabs.base import BotonIcono, PaginaDesplazable
from tele_ir_link.ui.tabs.osciloscopio import GEOM_ERRORES, DatosOsc, Osciloscopio, Reproductor

ANCHO_PAGINA = 1135
ALTO_PAGINA = 903

# Geometría del osciloscopio (coordenadas del Canvas de 1112x468)
X0 = 120
N_BITS = 16
X1 = 1096
FONDO_CELDA = "#16242F"

DURACIONES = {"2 s por tramo": 2.0, "5 s por tramo": 5.0, "10 s por tramo": 10.0,
              "20 s por tramo": 20.0}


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
        self._t = (0.0, 0.0)
        self._debounce: str | None = None
        self._fija: EscenaTrama | None = None
        self._defecto: EscenaTrama | None = None   # la del Enlace: primera dañada o primera trama
        self._construir()
        self.osc = Osciloscopio(self.cv, fuentes)
        self.rep = Reproductor(self, self._dibujar_progreso, self._iconos,
                               DURACIONES["5 s por tramo"])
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
        # cuando el número de trama y el byte SEQ del cable no coinciden (más de 256 tramas)
        self.v_seq = tk.StringVar()
        self.aviso_seq = tk.Label(cab, textvariable=self.v_seq, font=self.f.etiqueta,
                                  fg=theme.TINTA, bg=theme.RESALTADOR, padx=6, pady=1)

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
        self.v_ham_titulo = tk.StringVar()
        tk.Label(fila, textvariable=self.v_ham_titulo, font=self.f.cuerpo_medio,
                 fg=theme.TINTA, bg=theme.PAPEL).pack(side="left")
        self.insignia_ham = tk.Label(fila, text="Pendiente", font=self.f.etiqueta_medio,
                                     fg=theme.TINTA2, bg=theme.RESALTADOR, padx=6)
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
        self._fija = None                  # un cambio en la columna vuelve a la escena normal
        if self._debounce is not None:
            self.after_cancel(self._debounce)
        self._debounce = self.after(60, self._aplicar)

    def _aplicar(self) -> None:
        self._debounce = None
        if self.p is None:
            return
        nueva = self._fija or self._defecto
        if nueva is None:
            self._vaciar()
            return
        if self.escena is None or nueva.recibida != self.escena.recibida \
                or nueva.medio != self.escena.medio or nueva.seq != self.escena.seq:
            malos = nueva.bytes_danados
            self.w0 = senal.ventana_bits(malos[0] if malos else 0, len(nueva.recibida))
        self.escena = nueva
        self.w0 = senal.ventana_bits(self.w0, len(nueva.recibida))
        self._dibujar_inferior()
        self._reiniciar()

    def fijar_defecto(self, escena: EscenaTrama | None) -> None:
        """La trama que se muestra mientras nadie abra otra: la primera dañada del Enlace."""
        self._defecto = escena
        if self._fija is None and self.p is not None:
            self._aplicar()

    def _vaciar(self) -> None:
        """No hay ninguna trama que mostrar (mensaje vacío o todo se perdió)."""
        self.escena = None
        self.rep.cancelar()
        self.rep.reproduciendo = False
        for lienzo in (self.cv, self.tabla, self.ham):
            lienzo.delete("all")
        self.v_titulo.set("Señal y errores")
        self.v_sub.set("Ninguna trama llegó a B: no hay señal que mostrar")
        self.v_evento.set("")
        self.v_evento_txt.set("")
        self.v_nota.set("")
        self.v_seq.set("")
        self.aviso_seq.pack_forget()
        self._iconos()

    def mostrar_escena(self, escena: EscenaTrama) -> None:
        """Muestra una trama concreta (por ejemplo la que se abre desde el Enlace)."""
        if self._debounce is not None:
            self.after_cancel(self._debounce)
            self._debounce = None
        self._fija = escena
        self._aplicar()

    # ------------------------------------------------------------------ cálculo de la ventana
    def _ventana(self) -> DatosOsc:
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
        distancia = e.distancia_m if e.distancia_m is not None else p.distancia_m
        sigma = senal.ruido_sigma(medio.snr_db(distancia))
        muestras = senal.senal_recibida(rec, perfil, sigma=sigma, zona=zona, semilla=semilla)
        t_bit = senal.duracion_bit_s(medio.velocidad_bps)
        t_ini = e.t_salida_s + medio.retardo_propagacion_s(distancia) + b0 * t_bit
        self._t = (t_ini, t_ini + N_BITS * t_bit)
        return DatosOsc(env, rec, perfil, t_bit, vol=vol, zona=zona, muestras=muestras)

    # ------------------------------------------------------------------ dibujo del osciloscopio
    def _dibujar_escena(self) -> None:
        e = self.escena
        d = self._ventana()
        perfil = d.perfil
        cv = self.cv
        cv.delete("all")
        n = len(e.recibida)

        cv.create_text(16, 23, text="Osciloscopio", anchor="w", fill=theme.OSC_TEXTO,
                       font=self.f.titulo)
        t_ini, t_fin = self._t
        fac, uni = senal.escala_tiempo(t_fin)
        a, b = (self.w0 + 1, self.w0 + 2)
        cv.create_text(X0, 23, anchor="w", fill=theme.OSC_TENUE, font=self.f.cuerpo,
                       text=(f"Bytes {a} y {b}, tal como llegan a B entre "
                             f"{t_ini * fac:.2f} y {t_fin * fac:.2f} {uni}. "
                             "Haz clic en otro byte para verlo."))
        cv.create_text(X1, 23, anchor="e", fill=theme.OSC_TENUE, font=self.f.etiqueta,
                       text=perfil.regla)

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

        self.osc.dibujar(d, GEOM_ERRORES)
        self._datos = d

    def _dibujar_progreso(self, progreso: float | None = None) -> None:
        if self.escena is None:
            return
        self.osc.pintar(self.rep.progreso if progreso is None else progreso)

    # ------------------------------------------------------------------ animación
    def _reiniciar(self) -> None:
        self._dibujar_escena()
        self._textos_ventana()
        self.rep.arrancar()

    def _alternar(self) -> None:
        if self.escena is None:
            return
        if self.rep.progreso >= 1.0:       # terminó: repetir desde el inicio
            self._reiniciar()
        else:
            self.rep.alternar()

    def _iconos(self) -> None:
        self.b_play.poner_icono("pausa" if self.rep.reproduciendo else "play")
        n = len(self.escena.recibida) if self.escena else 0
        self.b_ant.habilitar(self.w0 > 0)
        self.b_sig.habilitar(self.w0 < n - 2)

    def _al_cambiar_duracion(self, _e: object = None) -> None:
        self.rep.duracion = DURACIONES[self.v_dur.get()]

    def _al_mostrar(self, e: tk.Event) -> None:
        if e.widget is not self or self.escena is None:
            return
        if not self.rep.iniciado:
            self._reiniciar()
        else:
            self.rep.reanudar()

    def _al_ocultar(self, e: tk.Event) -> None:
        if e.widget is self:
            self.rep.cancelar()            # fuera de pantalla no consume CPU

    # El estado de la animación vive en el reproductor; estos accesos se mantienen por comodidad.
    @property
    def reproduciendo(self) -> bool:
        return self.rep.reproduciendo

    @property
    def progreso(self) -> float:
        return self.rep.progreso

    @property
    def duracion(self) -> float:
        return self.rep.duracion

    @duracion.setter
    def duracion(self, valor: float) -> None:
        self.rep.duracion = valor

    # ------------------------------------------------------------------ navegación
    def _elegir_byte(self, i: int) -> None:
        if self.escena is None:
            return
        self.w0 = senal.ventana_bits(i, len(self.escena.recibida))
        self._reiniciar()

    def _mover(self, delta: int) -> None:
        if self.escena is None:
            return
        nuevo = senal.ventana_bits(self.w0 + delta, len(self.escena.recibida))
        if nuevo != self.w0:
            self.w0 = nuevo
            self._reiniciar()

    # ------------------------------------------------------------------ textos
    def _textos_ventana(self) -> None:
        e = self.escena
        n = len(e.volteados)
        self.v_titulo.set(f"Señal de la trama {e.seq}")
        envio = "Primer envío" if e.primer_envio else "Reenvío"
        self.v_sub.set(f"{envio}, dañada en el canal" if n else f"{envio}, sin daño")
        self.v_evento.set(f"Evento {e.evento[0]} de {e.evento[1]}" if e.evento else "")
        cuando = {0: "llega a B sin errores", 1: "llega a B con 1 bit invertido"}.get(
            n, f"llega a B con {n} bits invertidos")
        self.v_evento_txt.set(f"La trama {e.seq} {cuando}.")
        nota = "Señal ilustrativa, dibujada a partir de los bits enviados y recibidos."
        extra = self._datos.perfil.nota
        self.v_nota.set(nota + (f" · {extra}" if extra else ""))
        self.v_seq.set(e.nota_seq or "")
        if e.nota_seq:
            self.aviso_seq.pack(side="left", anchor="s", padx=(14, 0))
        else:
            self.aviso_seq.pack_forget()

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
        distancia = errores.distancia_hamming(e.enviada, e.recibida)
        titulo = "Distancia de Hamming entre lo enviado y lo recibido:"
        if distancia is None:            # hamming.py todavía no tiene distancia_hamming
            self.v_ham_titulo.set(titulo)
            self.insignia_ham.pack(side="left", padx=(8, 0))
            self.v_ham.set("Falta distancia_hamming(a, b) en hamming.py. Sería el número de "
                           f"posiciones de bit en las que difieren{donde}.")
        else:
            self.v_ham_titulo.set(f"{titulo} {distancia} bit{'s' if distancia != 1 else ''}.")
            self.insignia_ham.pack_forget()
            self.v_ham.set("Es el número de posiciones de bit en las que difieren"
                           f"{donde}.")
        self._dibujar_hamming(len(e.volteados))

    def _dibujar_hamming(self, n_invertidos: int) -> None:
        e = self.escena
        h = self.ham
        h.delete("all")
        pan = errores.panel_hamming(e.enviada, e.recibida, e.metodo)
        titulo = "Corrección con Hamming (7,4)"
        if pan is not None and pan.hipotetico:
            titulo = "Si esta trama llevara Hamming (7,4)"
        h.create_text(0, 10, text=titulo, anchor="w", fill=theme.TINTA, font=self.f.cuerpo_medio)
        if pan is None:
            h.create_text(0, 40, anchor="nw", fill=theme.TINTA2, font=self.f.cuerpo, width=350,
                          text="Esta trama no se puede analizar con Hamming (7,4): el relleno "
                               "del CHECK no es válido.")
            return
        donde = (f"bloque {pan.indice} de {pan.n_bloques}: nibble {pan.nibble} del byte "
                 f"{pan.byte} de la trama")
        h.create_text(0, 32, text=donde[0].upper() + donde[1:], anchor="w", fill=theme.TINTA2,
                      font=self.f.etiqueta)
        h.create_text(0, 59, text="Se envía", anchor="w", fill=theme.TINTA, font=self.f.etiqueta)
        h.create_text(0, 125, text="Llega", anchor="w", fill=theme.TINTA, font=self.f.etiqueta)
        for i in range(7):
            x = i * 51
            h.create_rectangle(x, 72, x + 46, 106, fill=theme.PAPEL, outline=theme.REGLA)
            h.create_text(x + 23, 89, text=str(pan.enviado[i]), font=self.f.dato, fill=theme.TINTA)
            malo = i + 1 in pan.invertidos
            h.create_rectangle(x, 138, x + 46, 172, outline=theme.ERROR if malo else theme.REGLA,
                               fill=theme.ERROR if malo else theme.PAPEL)
            h.create_text(x + 23, 155, text=str(pan.recibido[i]), font=self.f.dato,
                          fill=theme.PAPEL if malo else theme.TINTA)
            h.create_text(x + 23, 185, text=errores.ETIQUETAS_HAMMING[i], font=self.f.etiqueta,
                          fill=theme.TINTA2)

        n = len(pan.invertidos)
        if pan.sindrome == 0 and n == 0:
            texto, color = f"Síndrome {pan.sindrome_bin}: sin error en este bloque.", theme.ACK
        elif pan.sindrome == 0:
            texto = (f"Síndrome {pan.sindrome_bin} con {n} bits invertidos: es otra palabra "
                     "válida, Hamming no lo nota.")
            color = theme.ERROR
        elif pan.corrige:
            texto = f"Síndrome {pan.sindrome_bin}: falla la posición {pan.sindrome} y se corrige."
            color = theme.ACK
        else:
            texto = (f"Síndrome {pan.sindrome_bin}: apunta a la posición {pan.sindrome}, pero "
                     f"hay {n} bits invertidos: la corrige mal.")
            color = theme.ERROR
        h.create_text(0, 205, text=texto, anchor="nw", fill=color, font=self.f.cuerpo_medio,
                      width=350)
        resumen = (f"{pan.n_con_sindrome} de {pan.n_bloques} bloques de la trama tienen "
                   "síndrome distinto de 0.")
        if pan.distancia_minima is not None:
            resumen += (f" Distancia mínima del código: {pan.distancia_minima} "
                        "(corrige 1 bit por bloque y detecta 2).")
        h.create_text(0, 252, text=resumen, anchor="nw", fill=theme.TINTA2, font=self.f.cuerpo,
                      width=350)
