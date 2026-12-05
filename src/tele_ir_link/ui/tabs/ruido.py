"""Pestaña "Ruido": qué bits dañó el canal y cómo se ve en el osciloscopio.

Solo dibuja. La señal sale de ui/senal.py y la trama de la selección compartida.
"""

from __future__ import annotations

import tkinter as tk
import zlib
from tkinter import ttk

from tele_ir_link.canal import MEDIOS
from tele_ir_link.ui import senal, theme, tira
from tele_ir_link.ui import seleccion as S
from tele_ir_link.ui.parametros import MEDIO_SIMULACION, TIPOS_RUIDO, Parametros
from tele_ir_link.ui.tabs.base import BotonIcono
from tele_ir_link.ui.tabs.comun_trama import PaginaTrama
from tele_ir_link.ui.tabs.osciloscopio import GEOM_ERRORES, DatosOsc, Osciloscopio, Reproductor

ALTO_PAGINA = 900

# Geometría del osciloscopio (coordenadas del Canvas de 1112x468)
X0 = 120
N_BITS = 16
X1 = 1096
FONDO_CELDA = "#16242F"

DURACIONES = {"2 s por tramo": 2.0, "5 s por tramo": 5.0, "10 s por tramo": 10.0,
              "20 s por tramo": 20.0}

EXPLICACION = {
    "blanco": "El ruido blanco voltea cada bit por separado: aparecen bits sueltos.",
    "impulso": "El ruido de impulso daña bits seguidos: aparece un bloque continuo.",
    "sin ruido": "Sin ruido no se daña ningún bit.",
}


def titular(p: Parametros, volteados: list[int], modificada: bool) -> tuple[str, str]:
    """(titular, explicación) sobre el daño de la trama que se ve."""
    dano = tira.describir(volteados)
    if modificada:
        return (f"Trama modificada a mano: {dano}",
                "Estos cambios no salen del canal. Con «Volver a la original» ves los suyos.")
    if p.ruido == "sin ruido":
        return f"Sin ruido: {dano}", EXPLICACION["sin ruido"]
    nombre = "Ruido blanco" if p.tipo_ruido == "blanco" else "Ruido de impulso"
    return f"{nombre} ({p.ruido}): {dano}", EXPLICACION[p.tipo_ruido]


class PestanaRuido(PaginaTrama):
    def __init__(self, master: tk.Misc, fuentes: theme.Fuentes,
                 seleccion: S.SeleccionTrama) -> None:
        super().__init__(master, fuentes, seleccion, ALTO_PAGINA)
        self.w0 = 0                       # primer byte de la ventana de 2 bytes
        self._t = (0.0, 0.0)
        self._construir()
        self.osc = Osciloscopio(self.cv, fuentes)
        self.rep = Reproductor(self, self._dibujar_progreso, self._iconos,
                               DURACIONES["5 s por tramo"])
        self.bind("<Map>", self._al_mostrar)
        self.bind("<Unmap>", self._al_ocultar)

    # ------------------------------------------------------------------ widgets
    def _construir(self) -> None:
        self.v_titular = tk.StringVar()
        self.v_explica = tk.StringVar()
        tk.Label(self.sobre_tira, textvariable=self.v_titular, font=self.f.titulo,
                 fg=theme.TINTA, bg=theme.PAPEL, anchor="w").pack(fill="x")
        tk.Label(self.sobre_tira, textvariable=self.v_explica, font=self.f.cuerpo,
                 fg=theme.TINTA2, bg=theme.PAPEL, anchor="w").pack(fill="x")

        w = self.cuerpo
        fila = tk.Frame(w, bg=theme.PAPEL)
        fila.pack(fill="x", pady=(0, 8))
        self.b_ant = BotonIcono(fila, "anterior", lambda: self._mover(-2))
        self.b_play = BotonIcono(fila, "pausa", self._alternar, activo=True)
        self.b_sig = BotonIcono(fila, "siguiente", lambda: self._mover(2))
        for b in (self.b_ant, self.b_play, self.b_sig):
            b.pack(side="left", padx=(0, 4))
        self.v_evento = tk.StringVar()
        self.v_evento_txt = tk.StringVar()
        tk.Label(fila, textvariable=self.v_evento, font=self.f.cuerpo_medio, fg=theme.TINTA,
                 bg=theme.PAPEL).pack(side="left", padx=(8, 0))
        tk.Label(fila, textvariable=self.v_evento_txt, font=self.f.cuerpo, fg=theme.TINTA2,
                 bg=theme.PAPEL).pack(side="left", padx=(10, 0))
        self.v_dur = tk.StringVar(value="5 s por tramo")
        cb = ttk.Combobox(fila, textvariable=self.v_dur, values=list(DURACIONES),
                          state="readonly", font=self.f.etiqueta, width=14)
        cb.pack(side="right")
        cb.bind("<<ComboboxSelected>>", self._al_cambiar_duracion)
        tk.Label(fila, text="Cámara lenta", font=self.f.etiqueta, fg=theme.TINTA2,
                 bg=theme.PAPEL).pack(side="right", padx=(0, 8))

        self.cv = tk.Canvas(w, width=1112, height=468, bg=theme.OSC_FONDO, highlightthickness=0)
        self.cv.pack(anchor="w")
        self.v_nota = tk.StringVar()
        tk.Label(w, textvariable=self.v_nota, font=self.f.etiqueta, fg=theme.TINTA2,
                 bg=theme.PAPEL, anchor="w").pack(fill="x", pady=(2, 0))

    # ------------------------------------------------------------------ datos
    def actualizar(self, p: Parametros) -> None:
        super().actualizar(p)
        if self.escena is not None:
            self._textos_ruido()

    def dibujar(self, cambio: str) -> None:
        e = self.escena
        if cambio == S.CAMBIO_TRAMA:
            malos = e.bytes_danados
            self.w0 = senal.ventana_bits(malos[0] if malos else 0, len(e.recibida))
        self._textos_ruido()
        self._reiniciar()
        if cambio == S.CAMBIO_BITS:        # al editar se ve el resultado, sin repetir la animación
            self.rep.saltar(1.0)

    def _aplicar(self) -> None:
        """Redibuja la trama elegida desde el principio."""
        if self.escena is not None:
            self.dibujar(S.CAMBIO_TRAMA)

    def vaciar(self) -> None:
        """No hay ninguna trama que mostrar (mensaje vacío o todo se perdió)."""
        self.rep.cancelar()
        self.rep.reproduciendo = False
        self.cv.delete("all")
        self.v_titulo.set("Ruido")
        for v in (self.v_titular, self.v_explica, self.v_evento, self.v_evento_txt, self.v_nota):
            v.set("")
        self._iconos()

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
        if e.medio == MEDIO_SIMULACION:    # sin ruido propio: manda el elegido en la columna
            sigma, factor_zona = senal.ruido_de_columna(p.tipo_ruido, p.ruido)
        else:
            sigma, factor_zona = senal.ruido_sigma(medio.snr_db(distancia)), senal.FACTOR_ZONA
        muestras = senal.senal_recibida(rec, perfil, sigma=sigma, zona=zona, semilla=semilla,
                                        factor_zona=factor_zona)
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
        self.tira.marcados = (self.w0, self.w0 + 1)    # la tira subraya los bytes que se ven
        self.tira.dibujar()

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
    def _textos_ruido(self) -> None:
        if self.p is None:
            return
        texto, explica = titular(self.p, self.escena.volteados, self.seleccion.modificada)
        self.v_titular.set(texto)
        tipo = "" if self.p.ruido == "sin ruido" else \
            f" Columna: {TIPOS_RUIDO[self.p.tipo_ruido].lower()}, nivel {self.p.ruido}."
        self.v_explica.set(explica + tipo)

    def _textos_ventana(self) -> None:
        e = self.escena
        n = len(e.volteados)
        self.v_titulo.set(f"Señal de la trama {e.seq}")
        envio = "Primer envío" if e.primer_envio else "Reenvío"
        if self.seleccion.modificada:
            self.v_sub.set(f"{envio}, modificada a mano")
        else:
            self.v_sub.set(f"{envio}, dañada en el canal" if n else f"{envio}, sin daño")
        self.v_evento.set(f"Evento {e.evento[0]} de {e.evento[1]}" if e.evento else "")
        sujeto = "La copia de la trama" if self.seleccion.modificada else "La trama"
        cuando = {0: "llega a B sin errores", 1: "llega a B con 1 bit invertido"}.get(
            n, f"llega a B con {n} bits invertidos")
        self.v_evento_txt.set(f"{sujeto} {e.seq} {cuando}.")
        nota = "Señal ilustrativa, dibujada a partir de los bits enviados y recibidos."
        extra = self._datos.perfil.nota
        self.v_nota.set(nota + (f" · {extra}" if extra else ""))
