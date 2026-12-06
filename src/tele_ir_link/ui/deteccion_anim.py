"""Los 7 pasos de la animación de Detección: VRC, LRC y CRC-16 sobre la trama. Sin Tkinter.

Todo sale de ``ui/redundancia`` (paridades, BCC, veredictos) y de la división del CRC-16 real
(polinomio 0x11021, el de ``tramas.METODOS``), que aquí se hace XOR por XOR para poder animarla.
Aquí solo se decide qué se ve en cada paso, cuánto dura y qué dice cada sello.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

from tele_ir_link.tramas import POLINOMIO_CRC16
from tele_ir_link.ui import redundancia as R

PASOS = 7
SEG_PASO = 1.4                      # lo que dura cada paso que no es una división
NOMBRES = ("A calcula", "A divide", "Viaja", "VRC", "LRC", "CRC", "Veredicto")
CARRILES = ("ninguno", "vrc", "lrc", "crc")
NOMBRE_CARRIL = {"ninguno": "Ninguno", "vrc": "VRC", "lrc": "LRC", "crc": "CRC-16"}
# el único carril desplegado en cada paso (en el 1, el VRC trae también la fila del BCC);
# en el 3 y el 7 no hay ninguno: se ve el viaje y el veredicto
CARRIL_DEL_PASO = {1: "vrc", 2: "crc", 4: "vrc", 5: "lrc", 6: "crc"}
PASO_DEL_CARRIL = {"vrc": 4, "lrc": 5, "crc": 6}      # al tocar su encabezado

GRADO = 16
ANCHO_VENTANA = GRADO + 1           # el polinomio tiene 17 bits

# el tiempo de una división (s): los 3 primeros XOR van lentos, luego acelera, y al final
# el residuo cae al CHECK
SEG_LENTO = 0.4
N_LENTOS = 3
SEG_RAPIDOS = 2.2                   # tope de todos los XOR que siguen a los lentos
SEG_POR_XOR_RAPIDO = 0.05
SEG_CAIDA = 0.6

DETECTADO = "DETECTADO"
SIN_VERSE = "PASÓ SIN VERSE"
SIN_DANO = "SIN DAÑO"


# ------------------------------------------------------------------ la división del CRC

@dataclass(frozen=True)
class Xor:
    posicion: int          # columna de la cinta donde empieza la ventana de 17 bits
    antes: int             # los 17 bits de la ventana antes de restar
    despues: int           # y después (el primero siempre queda en 0)


@dataclass(frozen=True)
class Division:
    bits: str                          # la cinta: lo que se divide (con los 16 ceros o el CHECK)
    xors: tuple[Xor, ...]
    residuo: int

    @property
    def n(self) -> int:
        return len(self.xors)

    def cinta(self, hechos: int) -> str:
        """Los bits de la cinta tras ``hechos`` XOR: ceros a la izquierda de la ventana, la
        ventana como quedó y lo que no se ha tocado a la derecha."""
        if hechos <= 0:
            return self.bits
        ultimo = self.xors[min(hechos, self.n) - 1]
        ventana = format(ultimo.despues, f"0{ANCHO_VENTANA}b")
        resto = self.bits[ultimo.posicion + ANCHO_VENTANA:]
        return "0" * ultimo.posicion + ventana + resto

    def cociente(self, hechos: int) -> str:
        """Un bit por cada columna que la ventana ya pasó: 1 donde hubo XOR."""
        if hechos <= 0:
            return ""
        hasta = self.xors[min(hechos, self.n) - 1].posicion
        con_xor = {x.posicion for x in self.xors[:hechos]}
        return "".join("1" if i in con_xor else "0" for i in range(hasta + 1))

    def posicion_ventana(self, hechos: int) -> int:
        return 0 if hechos <= 0 else self.xors[min(hechos, self.n) - 1].posicion


def dividir(bits: str) -> Division:
    """División módulo 2 entre 0x11021 como la hace ``deteccion.crc``, anotando cada XOR."""
    n = len(bits)
    trabajo = int(bits, 2) if bits else 0
    xors = []
    for i in range(max(n - GRADO, 0)):
        corrimiento = n - ANCHO_VENTANA - i
        if trabajo >> (corrimiento + GRADO) & 1:
            antes = trabajo >> corrimiento & (1 << ANCHO_VENTANA) - 1
            trabajo ^= POLINOMIO_CRC16 << corrimiento
            xors.append(Xor(i, antes, trabajo >> corrimiento & (1 << ANCHO_VENTANA) - 1))
    return Division(bits, tuple(xors), trabajo & (1 << GRADO) - 1)


def duracion_division(n: int) -> float:
    lentos = min(n, N_LENTOS)
    rapidos = n - lentos
    return lentos * SEG_LENTO + min(SEG_RAPIDOS, rapidos * SEG_POR_XOR_RAPIDO) + SEG_CAIDA


def xors_hechos(n: int, seg: float) -> int:
    """Cuántos XOR van a los ``seg`` segundos de empezar el paso."""
    lentos = min(n, N_LENTOS)
    rapidos = n - lentos
    if seg < lentos * SEG_LENTO:
        return int(seg / SEG_LENTO + 1e-9)
    if not rapidos:
        return n
    tope = min(SEG_RAPIDOS, rapidos * SEG_POR_XOR_RAPIDO)
    u = min((seg - lentos * SEG_LENTO) / tope, 1.0)
    return lentos + min(int((1 - (1 - u) ** 2) * rapidos + 1e-9), rapidos)


def caida(n: int, seg: float) -> float:
    """0 a 1: el residuo cayendo al CHECK, una vez hechos todos los XOR."""
    return min(max((seg - (duracion_division(n) - SEG_CAIDA)) / SEG_CAIDA, 0.0), 1.0)


# ------------------------------------------------------------------ el análisis de una trama

@dataclass(frozen=True)
class Sello:
    texto: str                 # DETECTADO, PASÓ SIN VERSE o SIN DAÑO
    detecta: bool | None       # None: sin daño
    linea: str                 # la frase corta bajo el sello


@dataclass(frozen=True)
class Analisis:
    enviada: bytes
    recibida: bytes
    metodo: str
    paridad: str
    env: bytes                     # lo que cubre el CHECK, como salió de A
    rec: bytes                     # y como llegó a B
    filas: tuple[R.FilaVRC, ...]
    lrc: R.TablaLRC
    check_crc: int                 # los 16 bits del CHECK del CRC que llegan a B
    crc_a: Division                # A: mensaje y 16 ceros
    crc_b: Division                # B: lo que llegó y el CHECK
    sellos: dict[str, Sello]
    duraciones: tuple[float, ...]

    @property
    def danada(self) -> bool:
        return self.enviada != self.recibida

    def en_uso(self, carril: str) -> bool:
        """El CHECK de ese carril es el que viaja en la trama (los demás son los que A habría
        calculado)."""
        if carril == "vrc":
            return R.vrc_en_uso(self.metodo, self.paridad)
        return self.metodo == carril


def _bits(contenido: bytes) -> str:
    return "".join(format(b, "08b") for b in contenido)


def _bytes(numeros: list[int]) -> str:
    """"el byte 5", "los bytes 5 y 6", "5 bytes" (si son muchos)."""
    return R._bytes(numeros) if len(numeros) <= 3 else f"{len(numeros)} bytes"


def _columnas(indices: tuple[int, ...]) -> str:
    return R._columnas(indices) if len(indices) <= 3 else f"{len(indices)} columnas"


def _no_cuadra(cuantos: int) -> str:
    return "no cuadra" if cuantos == 1 else "no cuadran"


def _linea_vrc(filas: tuple[R.FilaVRC, ...], detecta: bool, paridad: str, enviada: bytes,
               recibida: bytes) -> str:
    malas = [f.numero for f in filas if not f.cuadra]
    if malas:
        return f"{_no_cuadra(len(malas)).capitalize()} {_bytes(malas)}."
    ciegas = [f for f in filas if f.no_se_nota]
    if ciegas:
        cuantos = R.lista(sorted({str(f.n_cambiados) for f in ciegas}))
        return (f"{cuantos} bits en el mismo byte: la paridad no cambia."
                if len(ciegas) == 1 else
                f"{cuantos} bits en cada uno de {_bytes([f.numero for f in ciegas])}: "
                "la paridad no cambia.")
    if detecta:
        return "Cambió un bit de relleno del CHECK: B compara el campo completo."
    return f"Ningún byte cubierto cambió: el daño está en {R._fuera(enviada, recibida)}."


def _linea_lrc(t: R.TablaLRC, enviada: bytes, recibida: bytes) -> str:
    if t.detecta:
        verbo = _no_cuadra(len(t.columnas_malas)).capitalize()
        return f"{verbo} {_columnas(t.columnas_malas)}."
    if t.columnas_ciegas:
        k = t.columnas_ciegas[0]
        n = sum(k in f.cambiados for f in t.filas)
        n += (t.bcc_enviado ^ t.bcc_llegado) >> (7 - k) & 1
        return f"La columna {R.COLUMNAS[k]} cambió en {n} bytes: el XOR no cambia."
    return f"Ningún byte cubierto cambió: el daño está en {R._fuera(enviada, recibida)}."


def _linea_crc(residuo: int, enviada: bytes, recibida: bytes, metodo: str) -> str:
    if residuo:
        return f"Residuo {residuo:04X}, distinto de 0."
    env, rec, _ = R._partes(enviada, recibida, metodo)
    if env == rec:
        return f"Ningún byte cubierto cambió: el daño está en {R._fuera(enviada, recibida)}."
    return "Residuo 0: el error es múltiplo del polinomio."


@lru_cache(maxsize=32)
def analizar(enviada: bytes, recibida: bytes, metodo: str, paridad: str = "par") -> Analisis:
    """Todo lo que la animación necesita saber de una trama que llegó (``recibida`` no es None)."""
    env, rec, check = R._partes(enviada, recibida, metodo)
    filas = tuple(R.filas_vrc(enviada, recibida, metodo, paridad))
    lrc = R.tabla_lrc(enviada, recibida, metodo)
    c = R.crc16(enviada, recibida, metodo)
    crc_a = dividir(_bits(env) + "0" * GRADO)
    crc_b = dividir(_bits(rec) + format(c.llegado, f"0{GRADO}b"))
    veredictos = {v.clave: v for v in R.resumen(enviada, recibida, metodo, paridad)}
    danada = enviada != recibida
    lineas = {
        "ninguno": "Sin CHECK: B acepta lo que llegue.",
        "vrc": _linea_vrc(filas, veredictos["vrc"].detecta is True, paridad, enviada, recibida),
        "lrc": _linea_lrc(lrc, enviada, recibida),
        "crc": _linea_crc(crc_b.residuo, enviada, recibida, metodo),
    }
    sellos = {}
    for clave in CARRILES:
        detecta = None if not danada else (False if clave == "ninguno"
                                           else veredictos[clave].detecta)
        texto = SIN_DANO if detecta is None else DETECTADO if detecta else SIN_VERSE
        sellos[clave] = Sello(texto, detecta, "Llegó igual que salió." if detecta is None
                              else lineas[clave])
    duraciones = tuple(duracion_division(crc_a.n) if p == 2 else
                       duracion_division(crc_b.n) if p == 6 else SEG_PASO
                       for p in range(1, PASOS + 1))
    return Analisis(enviada, recibida, metodo, paridad, env, rec, filas, lrc, c.llegado, crc_a,
                    crc_b, sellos, duraciones)


# ------------------------------------------------------------------ qué dice cada paso

def _quienes(analisis: Analisis) -> str:
    """"VRC no lo ve; LRC y CRC-16 sí." """
    si = [NOMBRE_CARRIL[c] for c in ("vrc", "lrc", "crc") if analisis.sellos[c].detecta]
    no = [NOMBRE_CARRIL[c] for c in ("vrc", "lrc", "crc") if analisis.sellos[c].detecta is False]
    if not analisis.danada:
        return "Llegó igual que salió: los tres métodos cuadran."
    if not no:
        return f"Lo detectan los tres: {R.lista(si)}."
    if not si:
        return f"Ninguno de los tres lo ve: {R.lista(no)}."
    return f"{R.lista(si)} {'lo detecta' if len(si) == 1 else 'lo detectan'}; " \
           f"{R.lista(no)} no {'lo ve' if len(no) == 1 else 'lo ven'}."


def texto_paso(analisis: Analisis, paso: int, n_danados: int) -> str:
    """La única línea de texto de cada paso, escrita para datos (A emisor, B receptor)."""
    a = b = analisis                 # A calcula con ``a``; B revisa con ``b``
    if paso == 1:
        return ("A calcula el bit P de cada byte (VRC, paridad "
                f"{a.paridad}) y el BCC de cada columna (LRC).")
    if paso == 2:
        return (f"A divide el mensaje y 16 ceros entre 0x11021 ({a.crc_a.n} XOR): el residuo "
                f"{a.crc_a.residuo:04X} será el CHECK del CRC-16.")
    if paso == 3:
        if not n_danados:
            return "La trama viaja de A a B y llega sin ningún bit dañado."
        return (f"La trama viaja de A a B y llega con {n_danados} bit"
                f"{'s' if n_danados != 1 else ''} dañado{'s' if n_danados != 1 else ''}.")
    if paso == 4:
        malas = [f.numero for f in b.filas if not f.cuadra]
        if not malas:
            return "B cuenta los unos de cada byte con su P: todos cuadran (verde)."
        return (f"B cuenta los unos de cada byte con su P: {_no_cuadra(len(malas))} "
                f"{_bytes(malas)} (rojo).")
    if paso == 5:
        malas = b.lrc.columnas_malas
        if not malas:
            return "B calcula el BCC de lo que llegó: todas las columnas cuadran (verde)."
        return (f"B calcula el BCC de lo que llegó: {_no_cuadra(len(malas))} "
                f"{_columnas(malas)} (rojo), junto al BCC.")
    if paso == 6:
        r = b.crc_b.residuo
        return (f"B divide lo que llegó entre 0x11021 ({b.crc_b.n} XOR): residuo {r:04X}, "
                + ("distinto de 0: hay error." if r else "es 0: cuadra."))
    return _quienes(a)
