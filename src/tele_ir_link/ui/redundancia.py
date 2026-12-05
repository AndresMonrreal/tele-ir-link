"""VRC, LRC y CRC sobre la trama elegida, con todo lo que se dibuja paso a paso. Sin Tkinter.

Las paridades, el BCC y el CRC-16 salen de deteccion.py y de tramas.METODOS. Solo la división
paso a paso se hace aquí (deteccion.crc no devuelve las restas); las pruebas comparan ambas.

Supuesto, igual para los tres métodos: si el método es el que usa la simulación, su redundancia
es la que llegó en el CHECK (también puede venir dañada); si no, A la calculó y llegó intacta.
"""

from __future__ import annotations

from dataclasses import dataclass

from tele_ir_link import deteccion
from tele_ir_link.tramas import METODOS, TAM_ENCABEZADO
from tele_ir_link.ui import errores, senal, tira

PARIDADES = ("par", "impar")          # la simulación usa par
POLINOMIOS = ("1101", "1011", "10011")
EJEMPLOS_CLASE = (("1010", "1101"), ("1001", "1011"))      # (mensaje, polinomio)
COLUMNAS = tuple(f"b{7 - k}" for k in range(8))     # b7 es el bit de la izquierda


def lista(items: list[str]) -> str:
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " y " + items[-1]


def _bits(byte: int) -> str:
    return format(byte, "08b")


def _cambiados(a: int, b: int) -> tuple[int, ...]:
    """Columnas (0 = izquierda) en que difieren dos bytes."""
    return tuple(k for k in range(8) if (a ^ b) >> (7 - k) & 1)


def _partes(enviada: bytes, recibida: bytes, metodo: str) -> tuple[bytes, bytes, bytes]:
    """(contenido enviado, contenido recibido, CHECK que llegó)."""
    tam = errores.tam_check(enviada, metodo)
    return (errores.contenido(enviada, metodo, tam), errores.contenido(recibida, metodo, tam),
            recibida[len(recibida) - tam:])


def nombres_contenido(enviada: bytes) -> list[str]:
    """Nombre de cada byte que cubre el CHECK (SEQ, TIPO, LEN y datos)."""
    return tira.campos(enviada)[1:TAM_ENCABEZADO + enviada[3]]


# ------------------------------------------------------------------ VRC

@dataclass(frozen=True)
class FilaVRC:
    numero: int                   # byte de la trama (1 = bandera)
    nombre: str
    bits: str                     # los 8 bits tal como llegaron
    cambiados: tuple[int, ...]    # columnas que cambiaron
    unos_enviados: int            # unos del byte más su bit de paridad, al salir
    paridad_enviada: int
    paridad_recibida: int
    impar: bool

    @property
    def unos_recibidos(self) -> int:
        return self.bits.count("1") + self.paridad_recibida

    @property
    def cuadra(self) -> bool:
        return self.unos_recibidos % 2 == int(self.impar)

    @property
    def n_cambiados(self) -> int:
        """Bits distintos de lo enviado, contando el de paridad."""
        return len(self.cambiados) + (self.paridad_enviada != self.paridad_recibida)

    @property
    def no_se_nota(self) -> bool:
        return self.n_cambiados > 0 and self.cuadra


def vrc_en_uso(metodo: str, paridad: str) -> bool:
    return metodo == "vrc" and paridad == "par"


def filas_vrc(enviada: bytes, recibida: bytes, metodo: str, paridad: str = "par") -> list[FilaVRC]:
    env, rec, check = _partes(enviada, recibida, metodo)
    campo = int.from_bytes(check, "big")
    filas = []
    for i, (a, b, nombre) in enumerate(zip(env, rec, nombres_contenido(enviada))):
        enviada_p = deteccion.vrc(a, paridad)
        llega_p = campo >> (8 * len(check) - 1 - i) & 1 if vrc_en_uso(metodo, paridad) \
            else enviada_p
        filas.append(FilaVRC(i + 2, nombre, _bits(b), _cambiados(a, b),
                             a.bit_count() + enviada_p, enviada_p, llega_p, paridad == "impar"))
    return filas


# ------------------------------------------------------------------ LRC

@dataclass(frozen=True)
class FilaLRC:
    numero: int
    nombre: str
    bits: str
    cambiados: tuple[int, ...]


@dataclass(frozen=True)
class TablaLRC:
    filas: tuple[FilaLRC, ...]
    bcc_enviado: int
    bcc_llegado: int          # el que trae la trama
    bcc_calculado: int        # el que saca B de los bytes recibidos
    en_uso: bool

    @property
    def detecta(self) -> bool:
        return self.bcc_llegado != self.bcc_calculado

    @property
    def columnas_malas(self) -> tuple[int, ...]:
        return _cambiados(self.bcc_llegado, self.bcc_calculado)

    @property
    def columnas_ciegas(self) -> tuple[int, ...]:
        """Columnas con una cantidad par (no cero) de bits cambiados: el XOR no se entera."""
        cuenta = [0] * 8
        for fila in self.filas:
            for k in fila.cambiados:
                cuenta[k] += 1
        for k in _cambiados(self.bcc_enviado, self.bcc_llegado):
            cuenta[k] += 1
        return tuple(k for k, n in enumerate(cuenta) if n and n % 2 == 0)


def tabla_lrc(enviada: bytes, recibida: bytes, metodo: str) -> TablaLRC:
    env, rec, check = _partes(enviada, recibida, metodo)
    filas = tuple(FilaLRC(i + 2, nombre, _bits(b), _cambiados(a, b))
                  for i, (a, b, nombre) in enumerate(zip(env, rec, nombres_contenido(enviada))))
    enviado = deteccion.lrc(env)
    en_uso = metodo == "lrc"
    return TablaLRC(filas, enviado, check[0] if en_uso else enviado, deteccion.lrc(rec), en_uso)


# ------------------------------------------------------------------ CRC paso a paso

@dataclass(frozen=True)
class Paso:
    posicion: int      # columna del dividendo donde se alinea el polinomio
    minuendo: str      # lo que hay arriba antes de restar
    resultado: str     # minuendo XOR polinomio


@dataclass(frozen=True)
class Division:
    dividendo: str
    polinomio: str
    pasos: tuple[Paso, ...]
    residuo: str

    @property
    def cociente(self) -> str:
        """Un bit por cada bit del dividendo que sobra: 1 donde se restó el polinomio."""
        restas = {p.posicion for p in self.pasos}
        n = len(self.dividendo) - grado(self.polinomio)
        return "".join("1" if i in restas else "0" for i in range(n))


def grado(polinomio: str) -> int:
    return len(polinomio) - 1


def texto_polinomio(polinomio: str) -> str:
    """"1101" -> "x^3 + x^2 + 1"."""
    terminos = []
    for k, bit in enumerate(polinomio):
        e = grado(polinomio) - k
        if bit == "1":
            terminos.append("1" if e == 0 else "x" if e == 1 else f"x^{e}")
    return " + ".join(terminos)


def dividir(dividendo: str, polinomio: str) -> Division:
    """División módulo 2 como a mano: donde arriba hay un 1 se resta (XOR) el polinomio."""
    g = grado(polinomio)
    trabajo = list(dividendo)
    pasos = []
    for i in range(len(dividendo) - g):
        if trabajo[i] != "1":
            continue
        arriba = "".join(trabajo[i:i + g + 1])
        resta = format(int(arriba, 2) ^ int(polinomio, 2), f"0{g + 1}b")
        trabajo[i:i + g + 1] = resta
        pasos.append(Paso(i, arriba, resta))
    return Division(dividendo, polinomio, tuple(pasos), "".join(trabajo[-g:]))


@dataclass(frozen=True)
class CRCPasos:
    mensaje: str               # lo que quiere enviar A
    mensaje_recibido: str
    polinomio: str
    emisor: Division           # mensaje + ceros, entre el polinomio
    receptor: Division         # lo que llega, entre el polinomio

    @property
    def residuo(self) -> str:
        return self.emisor.residuo

    @property
    def enviada(self) -> str:
        return self.mensaje + self.residuo

    @property
    def recibida(self) -> str:
        return self.receptor.dividendo

    @property
    def cambiados(self) -> tuple[int, ...]:
        return tuple(i for i, (a, b) in enumerate(zip(self.enviada, self.recibida)) if a != b)

    @property
    def detecta(self) -> bool:
        return "1" in self.receptor.residuo


def crc_pasos(mensaje: str, polinomio: str, recibido: str | None = None) -> CRCPasos:
    """``recibido``: el mensaje como llegó (el residuo viaja intacto en este ejemplo)."""
    recibido = mensaje if recibido is None else recibido
    emisor = dividir(mensaje + "0" * grado(polinomio), polinomio)
    return CRCPasos(mensaje, recibido, polinomio, emisor,
                    dividir(recibido + emisor.residuo, polinomio))


def byte_por_defecto(enviada: bytes, recibida: bytes) -> int:
    """Byte (índice en la trama) para el CRC paso a paso: el primero dañado que cubre el CHECK,
    o el primer byte de datos."""
    fin = TAM_ENCABEZADO + enviada[3]
    for i in range(1, fin):
        if enviada[i] != recibida[i]:
            return i
    return TAM_ENCABEZADO if enviada[3] else 1


@dataclass(frozen=True)
class CRC16:
    llegado: int
    calculado: int
    en_uso: bool

    @property
    def detecta(self) -> bool:
        return self.llegado != self.calculado


def crc16(enviada: bytes, recibida: bytes, metodo: str) -> CRC16:
    env, rec, check = _partes(enviada, recibida, metodo)
    calcular = METODOS["crc"].calcular
    en_uso = metodo == "crc"
    return CRC16(int.from_bytes(check, "big") if en_uso else calcular(env), calcular(rec), en_uso)


# ------------------------------------------------------------------ resumen

@dataclass(frozen=True)
class Veredicto:
    clave: str
    nombre: str
    detecta: bool | None      # None: la trama llegó igual, no hay nada que detectar
    porque: str
    en_uso: bool


def _bytes(numeros: list[int]) -> str:
    return ("el byte " if len(numeros) == 1 else "los bytes ") + lista([str(n) for n in numeros])


def _columnas(indices: tuple[int, ...]) -> str:
    return ("la columna " if len(indices) == 1 else "las columnas ") + \
        lista([COLUMNAS[k] for k in indices])


def _fuera(enviada: bytes, recibida: bytes) -> str:
    """Dónde está el daño que no cae en los bytes cubiertos."""
    malos = {p // 8 for p in senal.indices_volteados(enviada, recibida)}
    zonas = []
    if 0 in malos:
        zonas.append("la bandera 7E")
    if any(i >= TAM_ENCABEZADO + enviada[3] for i in malos):
        zonas.append("el CHECK de la trama, que este método no usa aquí")
    return lista(zonas)


def _veredicto_vrc(enviada: bytes, recibida: bytes, metodo: str, paridad: str) -> tuple[bool, str]:
    filas = filas_vrc(enviada, recibida, metodo, paridad)
    malas = [f.numero for f in filas if not f.cuadra]
    ciegas = [f for f in filas if f.no_se_nota]
    nota = ""
    if ciegas:
        cuantos = lista(sorted({str(f.n_cambiados) for f in ciegas}))
        nota = (f"En {_bytes([f.numero for f in ciegas])} cambiaron {cuantos} bits: la cantidad "
                f"de unos sigue {paridad} y ahí no se nota.")
    if malas:
        return True, f"La paridad no cuadra en {_bytes(malas)}. {nota}".strip()
    if vrc_en_uso(metodo, paridad):
        env, _, check = _partes(enviada, recibida, metodo)
        esperado = METODOS["vrc"].calcular(env).to_bytes(len(check), "big")
        usados = sum(f.paridad_enviada != f.paridad_recibida for f in filas)
        if check != esperado and not usados:
            return True, ("Cambió un bit de relleno del CHECK: B compara el campo completo y "
                          "lo nota.")
    if ciegas:
        return False, nota
    return False, f"Ningún byte que cubre cambió: el daño está en {_fuera(enviada, recibida)}."


def _veredicto_lrc(enviada: bytes, recibida: bytes, metodo: str) -> tuple[bool, str]:
    t = tabla_lrc(enviada, recibida, metodo)
    if t.detecta:
        verbo = "No cuadra" if len(t.columnas_malas) == 1 else "No cuadran"
        texto = (f"{verbo} {_columnas(t.columnas_malas)}: el BCC es {t.bcc_llegado:02X} y B "
                 f"calcula {t.bcc_calculado:02X}.")
        if t.columnas_ciegas:
            texto += f" En {_columnas(t.columnas_ciegas)} los cambios se cancelan."
        return True, texto
    if t.columnas_ciegas:
        return False, (f"En {_columnas(t.columnas_ciegas)} cambió una cantidad par de bits: "
                       "el XOR da lo mismo.")
    return False, f"Ningún byte que cubre cambió: el daño está en {_fuera(enviada, recibida)}."


def _veredicto_crc(enviada: bytes, recibida: bytes, metodo: str) -> tuple[bool, str]:
    c = crc16(enviada, recibida, metodo)
    quien = "llegó" if c.en_uso else "A calcula"
    if c.detecta:
        return True, (f"El residuo no coincide: {quien} {c.llegado:04X} y B calcula "
                      f"{c.calculado:04X}.")
    env, rec, _ = _partes(enviada, recibida, metodo)
    if env == rec:
        return False, f"Ningún byte que cubre cambió: el daño está en {_fuera(enviada, recibida)}."
    return False, (f"Los residuos coinciden ({c.calculado:04X}): el patrón de error es múltiplo "
                   "del polinomio.")


def resumen(enviada: bytes, recibida: bytes, metodo: str,
            paridad: str = "par") -> list[Veredicto]:
    """Qué detecta cada método con esta trama y por qué."""
    claves = (("vrc", f"VRC {paridad}", vrc_en_uso(metodo, paridad)),
              ("lrc", "LRC", metodo == "lrc"), ("crc", "CRC-16", metodo == "crc"))
    filas = []
    for clave, nombre, en_uso in claves:
        if enviada == recibida:
            detecta, texto = None, "La trama llegó igual que salió: no hay nada que detectar."
        else:
            if clave == "vrc":
                detecta, texto = _veredicto_vrc(enviada, recibida, metodo, paridad)
            elif clave == "lrc":
                detecta, texto = _veredicto_lrc(enviada, recibida, metodo)
            else:
                detecta, texto = _veredicto_crc(enviada, recibida, metodo)
            if not detecta and enviada[0] != recibida[0]:
                texto += " B descarta la trama solo porque la bandera no es 7E."
        filas.append(Veredicto(clave, nombre, detecta, texto, en_uso))
    return filas
