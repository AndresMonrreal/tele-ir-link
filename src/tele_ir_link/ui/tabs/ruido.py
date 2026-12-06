"""Pestaña "Ruido": qué bits se dañaron en la trama en foco y cómo se ve en el osciloscopio.

Solo dibuja. La señal sale de ui/senal.py y la trama de la transmisión compartida. El barrido
va con el reloj común: empieza con el evento y termina cuando llega el siguiente.
"""

from __future__ import annotations

import tkinter as tk
import zlib

from tele_ir_link.canal import MEDIOS
from tele_ir_link.ui import casos, senal, theme, tira
from tele_ir_link.ui.escena import EscenaTrama
from tele_ir_link.ui.parametros import MEDIO_SIMULACION, Parametros
from tele_ir_link.ui.tabs.comun_trama import PaginaTrama, de_la_trama, la_trama
from tele_ir_link.ui.tabs.osciloscopio import GEOM_ERRORES, DatosOsc, Osciloscopio
from tele_ir_link.ui.transmision import Transmision

ALTO_PAGINA = 640

# Geometría del osciloscopio (coordenadas del Canvas de 1112x468)
X0 = 120
N_BITS = 16
X1 = 1096
FONDO_CELDA = "#16242F"

EXPLICACION = {
    "blanco": "El ruido blanco voltea cada bit por separado: aparecen bits sueltos.",
    "impulso": "El ruido de impulso daña bits seguidos: aparece un bloque continuo.",
    "sin ruido": "Sin ruido no se daña ningún bit.",
}


def titular(p: Parametros | None, escena: EscenaTrama) -> tuple[str, str]:
    """(titular, explicación) sobre lo que le pasó a la trama que se ve."""
    sujeto = la_trama(escena)
    sujeto = sujeto[0].upper() + sujeto[1:]
    if escena.recibida is None:
        return (f"{sujeto} no llegó a {escena.destino}",
                f"Se ve la señal que mandó {escena.origen}; a {escena.destino} no le llegó "
                "nada. Solo un temporizador (o una respuesta posterior) puede salvarla.")
    dano = tira.describir(escena.volteados)
    if p is None:
        return f"{sujeto}: {dano}", ""
    if p.caso != casos.ALEATORIO:
        return (f"Caso «{casos.NOMBRES_CASO[p.caso]}»: {dano} en {la_trama(escena)}",
                "El daño es el elegido en la columna, sin ruido aleatorio.")
    if p.ruido == "sin ruido":
        return f"Sin ruido: {dano}", EXPLICACION["sin ruido"]
    nombre = "Ruido blanco" if p.tipo_ruido == "blanco" else "Ruido de impulso"
    return f"{nombre} ({p.ruido}): {dano}", EXPLICACION[p.tipo_ruido]


class PestanaRuido(PaginaTrama):
    nombre_pestana = "Señal"
    necesita_llegada = False       # una trama perdida también se mira: A la mandó

    def __init__(self, master: tk.Misc, fuentes: theme.Fuentes,
                 transmision: Transmision) -> None:
        super().__init__(master, fuentes, transmision, ALTO_PAGINA)
        self.w0 = 0                       # primer byte de la ventana de 2 bytes
        self._t = (0.0, 0.0)
        self._k_dibujado = -1
        self.progreso = 0.0
        self._construir()
        self.osc = Osciloscopio(self.cv, fuentes)

    def _construir(self) -> None:
        self.v_titular = tk.StringVar()
        self.v_explica = tk.StringVar()
        tk.Label(self.sobre, textvariable=self.v_titular, font=self.f.titulo,
                 fg=theme.TINTA, bg=theme.PAPEL, anchor="w").pack(fill="x")
        tk.Label(self.sobre, textvariable=self.v_explica, font=self.f.cuerpo,
                 fg=theme.TINTA2, bg=theme.PAPEL, anchor="w").pack(fill="x")
        self.cv = tk.Canvas(self.cuerpo, width=1112, height=468, bg=theme.OSC_FONDO,
                            highlightthickness=0)
        self.cv.pack(anchor="w", pady=(10, 0))
        self.v_nota = tk.StringVar()
        tk.Label(self.cuerpo, textvariable=self.v_nota, font=self.f.etiqueta, fg=theme.TINTA2,
                 bg=theme.PAPEL, anchor="w").pack(fill="x", pady=(2, 0))

    # ------------------------------------------------------------------ datos
    def dibujar(self, nuevo: bool) -> None:
        e = self.escena
        if nuevo:
            malos = e.bytes_danados
            self.w0 = senal.ventana_bits(malos[0] if malos else 0, len(e.enviada))
        self._textos()
        self._dibujar_escena()
        self.ajustar_alto()
        self._pintar()

    def vaciar(self) -> None:
        """No hay ninguna trama que mostrar (mensaje vacío)."""
        self.cv.delete("all")
        for v in (self.v_titular, self.v_explica, self.v_nota):
            v.set("")

    def al_avanzar(self) -> None:
        if self.escena is not None:
            self._pintar()

    def _pintar(self) -> None:
        """Avanza el barrido; si el reloj volvió atrás o cambió de evento, empieza de nuevo."""
        progreso = self.tr.progreso_evento
        if self.tr.k != self._k_dibujado or progreso < self.progreso:
            self._dibujar_escena()
        self.progreso = progreso
        self.osc.pintar(progreso)

    # ------------------------------------------------------------------ cálculo de la ventana
    def _ventana(self) -> DatosOsc:
        e, p = self.escena, self.tr.parametros
        medio = MEDIOS[e.medio]
        perfil = senal.perfil_de_medio(e.medio)
        b0 = self.w0 * 8
        perdida = e.recibida is None
        recibida = e.enviada if perdida else e.recibida
        env = senal.bits_de_bytes(e.enviada)[b0:b0 + N_BITS]
        rec = senal.bits_de_bytes(recibida)[b0:b0 + N_BITS]
        vol = [v - b0 for v in e.volteados if 0 <= v - b0 < N_BITS]
        zg = senal.zona_impulso(e.volteados)
        zona = None
        if zg is not None:
            ini, fin = max(zg[0] - b0, 0), min(zg[1] - b0, N_BITS - 1)
            zona = (ini, fin) if ini <= fin else None
        semilla = e.seq * 100_003 + self.w0 * 101 + zlib.crc32(e.medio.encode())
        distancia = e.distancia_m
        tipo, nivel = ("blanco", "medio") if p is None else (p.tipo_ruido, p.ruido)
        if p is not None and p.caso == casos.RAFAGA:
            tipo, nivel = "impulso", "alto"
        if e.medio == MEDIO_SIMULACION:    # sin ruido propio: manda el elegido en la columna
            sigma, factor_zona = senal.ruido_de_columna(tipo, nivel)
        else:
            sigma, factor_zona = senal.ruido_sigma(medio.snr_db(distancia)), senal.FACTOR_ZONA
        muestras = None if perdida else senal.senal_recibida(
            rec, perfil, sigma=sigma, zona=zona, semilla=semilla, factor_zona=factor_zona)
        t_bit = senal.duracion_bit_s(medio.velocidad_bps)
        t_ini = e.t_salida_s + medio.retardo_propagacion_s(distancia) + b0 * t_bit
        self._t = (t_ini, t_ini + len(env) * t_bit)
        return DatosOsc(env, rec, perfil, t_bit, vol=vol, zona=zona, muestras=muestras,
                        origen=e.origen, destino=e.destino, perdida=perdida)

    # ------------------------------------------------------------------ dibujo del osciloscopio
    def _dibujar_escena(self) -> None:
        e = self.escena
        d = self._ventana()
        perfil = d.perfil
        cv = self.cv
        cv.delete("all")
        n = len(e.enviada)
        recibida = e.enviada if d.perdida else e.recibida

        cv.create_text(16, 23, text="Osciloscopio", anchor="w", fill=theme.OSC_TEXTO,
                       font=self.f.titulo)
        t_ini, t_fin = self._t
        fac, uni = senal.escala_tiempo(t_fin)
        a, b = (self.w0 + 1, self.w0 + 2)
        cuando = ("habrían llegado" if d.perdida else "tal como llegan") + f" a {e.destino}"
        cv.create_text(X0, 23, anchor="w", fill=theme.OSC_TENUE, font=self.f.cuerpo,
                       text=(f"Bytes {a} y {b}, {cuando} entre {t_ini * fac:.2f} y "
                             f"{t_fin * fac:.2f} {uni}. Haz clic en otro byte para verlo."))
        cv.create_text(X1, 23, anchor="e", fill=theme.OSC_TENUE, font=self.f.etiqueta,
                       text=perfil.regla)

        cv.create_text(16, 61, text=f"{'Trama' if e.tipo.name == 'DATOS' else e.tipo.value}, "
                       f"{n} bytes", anchor="w", fill=theme.OSC_TENUE, font=self.f.etiqueta)
        paso = (X1 - X0) / n
        malos = set(e.bytes_danados)
        for i, byte in enumerate(recibida):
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
                               fill=theme.OSC_ERROR if i in malos else
                               theme.OSC_TENUE if d.perdida else theme.OSC_TEXTO,
                               font=self.f.dato)
            cv.tag_bind(tag, "<Button-1>", lambda _e, i=i: self._elegir_byte(i))
        izq = X0 + paso * self.w0
        der = X0 + paso * (self.w0 + 1) + max(paso - 6, 1.5)
        cv.create_line(izq, 77, X0, 100, fill=theme.OSC_CANAL)
        cv.create_line(der, 77, X1, 100, fill=theme.OSC_CANAL)

        self.osc.dibujar(d, GEOM_ERRORES)
        self._datos = d
        self._k_dibujado, self.progreso = self.tr.k, 0.0
        extra = perfil.nota
        self.v_nota.set("Señal ilustrativa, dibujada a partir de los bits enviados y recibidos."
                        + (f" · {extra}" if extra else ""))
        self.marcados = (self.w0, self.w0 + 1)    # la tira subraya los bytes que se ven

    def _elegir_byte(self, i: int) -> None:
        if self.escena is None:
            return
        self.w0 = senal.ventana_bits(i, len(self.escena.enviada))
        self._dibujar_escena()
        self._pintar_actual()
        self.al_marcar()

    def _pintar_actual(self) -> None:
        self.progreso = self.tr.progreso_evento
        self.osc.pintar(self.progreso)

    # ------------------------------------------------------------------ textos
    def _textos(self) -> None:
        e = self.escena
        self.v_titulo.set(f"Señal {de_la_trama(e)}")
        if e.tipo.name == "DATOS":
            cual = "Primer envío" if e.primer_envio else "Reenvío"
        else:
            cual = "Respuesta de B a A"
        if e.recibida is None:
            como = "perdida en el canal"
        else:
            como = "con daño" if e.volteados else "sin daño"
        self.v_sub.set(f"{cual}, {como}")
        texto, explica = titular(self.tr.parametros, e)
        self.v_titular.set(texto)
        self.v_explica.set(explica)
