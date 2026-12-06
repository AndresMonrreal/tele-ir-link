"""Los pasos de Hamming (7,4) con la notación de clase. Sin Tkinter.

Palabra: b4 b3 b2 k3 b1 k2 k1, posiciones 7 a 1 de izquierda a derecha. La palabra y la
corrección salen de hamming.py; aquí solo se desglosan las sumas para poder mostrarlas.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations

from tele_ir_link import hamming
from tele_ir_link.tramas import TAM_ENCABEZADO
from tele_ir_link.ui import errores, tira
from tele_ir_link.ui.errores import ETIQUETAS_HAMMING as ETIQUETAS

POSICIONES = (7, 6, 5, 4, 3, 2, 1)                      # columnas, de izquierda a derecha
DATOS = ("b4", "b3", "b2", "b1")
CONSTANTES = ("k3", "k2", "k1")                         # k3 a la izquierda, como se lee
SUMAS = {"k1": ("b1", "b2", "b4"), "k2": ("b1", "b3", "b4"), "k3": ("b2", "b3", "b4")}
EJEMPLO_NIBBLE = 0b1011
EJEMPLO_POSICION = 5


def columna(nombre: str) -> int:
    """Columna (0 = izquierda) de "b4", "k2", etc."""
    return ETIQUETAS.index(nombre)


def posicion(nombre: str) -> int:
    return POSICIONES[columna(nombre)]


def bits_de(palabra: int) -> tuple[int, ...]:
    """La palabra de 7 bits como columnas: la posición 7 a la izquierda."""
    return tuple(int(c) for c in format(palabra, "07b"))


def a_numero(bits: tuple[int, ...]) -> int:
    return int("".join(map(str, bits)), 2)


def voltear(bits: tuple[int, ...], *posiciones: int) -> tuple[int, ...]:
    """Invierte las posiciones dadas (1 a 7)."""
    return tuple(b ^ (POSICIONES[i] in posiciones) for i, b in enumerate(bits))


@dataclass(frozen=True)
class Suma:
    constante: str                    # "k1", "k2" o "k3"
    sumandos: tuple[str, ...]         # los bits de datos que suma
    valores: tuple[int, ...]

    @property
    def resultado(self) -> int:
        return sum(self.valores) % 2

    def texto(self, prima: bool = False) -> str:
        """"k1 = b1 ⊕ b2 ⊕ b4 = 1 ⊕ 1 ⊕ 1 = 1"."""
        nombre = self.constante + ("'" if prima else "")
        return (f"{nombre} = {' ⊕ '.join(self.sumandos)} = "
                f"{' ⊕ '.join(map(str, self.valores))} = {self.resultado}")


def sumas(bits: tuple[int, ...]) -> tuple[Suma, ...]:
    """k1, k2 y k3 calculadas con los bits de datos de una palabra."""
    return tuple(Suma(k, SUMAS[k], tuple(bits[columna(b)] for b in SUMAS[k]))
                 for k in ("k1", "k2", "k3"))


@dataclass(frozen=True)
class Pasos:
    enviada: tuple[int, ...]          # palabra que arma A
    recibida: tuple[int, ...]         # palabra que llega a B

    @property
    def emisor(self) -> tuple[Suma, ...]:
        return sumas(self.enviada)

    @property
    def receptor(self) -> tuple[Suma, ...]:
        """k1', k2' y k3', con los datos tal como llegaron."""
        return sumas(self.recibida)

    @property
    def k(self) -> tuple[int, ...]:
        """k3 k2 k1 que llegaron (las que mandó A, quizá dañadas)."""
        return tuple(self.recibida[columna(n)] for n in CONSTANTES)

    @property
    def k_prima(self) -> tuple[int, ...]:
        por_nombre = {s.constante: s.resultado for s in self.receptor}
        return tuple(por_nombre[n] for n in CONSTANTES)

    @property
    def xor(self) -> tuple[int, ...]:
        return tuple(a ^ b for a, b in zip(self.k, self.k_prima))

    @property
    def posicion(self) -> int:
        """El XOR leído en binario: la posición dañada (0 = ninguna)."""
        return a_numero(self.xor)

    @property
    def corregida(self) -> tuple[int, ...]:
        return voltear(self.recibida, self.posicion)

    @property
    def invertidas(self) -> tuple[int, ...]:
        """Posiciones que de verdad cambiaron en el camino, de menor a mayor."""
        return tuple(sorted(POSICIONES[i] for i, (a, b)
                            in enumerate(zip(self.enviada, self.recibida)) if a != b))

    @property
    def distancia(self) -> int:
        return len(self.invertidas)

    @property
    def estado(self) -> str:
        """"sin error", "corrige", "corrige mal" o "no lo nota"."""
        if not self.invertidas:
            return "sin error"
        if self.corregida == self.enviada:
            return "corrige"
        return "no lo nota" if self.posicion == 0 else "corrige mal"

    @staticmethod
    def dato(bits: tuple[int, ...]) -> str:
        """b4 b3 b2 b1 de una palabra."""
        return "".join(str(bits[columna(b)]) for b in DATOS)


def pasos_de(nibble: int, *posiciones: int) -> Pasos:
    """A codifica ``nibble``; en el camino se invierten las ``posiciones``."""
    enviada = bits_de(hamming.codificar(nibble))
    return Pasos(enviada, voltear(enviada, *posiciones))


def ejemplo_de_clase() -> Pasos:
    return pasos_de(EJEMPLO_NIBBLE, EJEMPLO_POSICION)


# ------------------------------------------------------------------ bloques de la trama

@dataclass(frozen=True)
class Bloque:
    indice: int            # desde 0: dos por byte, primero el nibble alto
    byte: int              # byte de la trama (0 = bandera)
    nombre: str            # SEQ, LEN, dato 3...
    pasos: Pasos

    @property
    def alto(self) -> bool:
        return self.indice % 2 == 0

    def rotulo(self) -> str:
        texto = (f"Bloque {self.indice + 1} · byte {self.byte + 1} ({self.nombre}), nibble "
                 f"{'alto' if self.alto else 'bajo'} · {self.pasos.dato(self.pasos.enviada)}")
        return texto + (" · llegó dañado" if self.pasos.invertidas else "")


def bloques_de(enviada: bytes, recibida: bytes, metodo: str) -> list[Bloque]:
    """Todos los bloques de 7 bits de la trama (vacía si el CHECK no se puede analizar).

    Con Hamming en uso las k son las que llegaron en el CHECK; con otro método se supone que
    A las calculó y llegaron intactas.
    """
    if len(enviada) != len(recibida):
        return []
    tam = errores.tam_check(enviada, metodo)
    cont_env = errores.contenido(enviada, metodo, tam)
    cont_rec = errores.contenido(recibida, metodo, tam)
    check_env = hamming.paridad_hamming(cont_env)
    check_rec = recibida[len(recibida) - tam:] if metodo == "hamming" else check_env
    originales = hamming.bloques_hamming(cont_env, check_env)
    llegados = hamming.bloques_hamming(cont_rec, check_rec)
    if not originales or not llegados:
        return []
    nombres = tira.campos(enviada)
    return [Bloque(o.indice, o.byte + 1, nombres[o.byte + 1], Pasos(o.recibido, r.recibido))
            for o, r in zip(originales, llegados)]


def bloque_por_defecto(bloques: list[Bloque]) -> int:
    """El primero con bits dañados (aunque su síndrome dé 000); si no hay, el primero de los
    datos."""
    danado = next((b.indice for b in bloques if b.pasos.invertidas), None)
    if danado is not None:
        return danado
    primero = 2 * (TAM_ENCABEZADO - 1)
    return primero if primero < len(bloques) else 0


def bloques_danados(bloques: list[Bloque]) -> list[int]:
    return [b.indice for b in bloques if b.pasos.invertidas]


def bits_k_en_check(enviada: bytes, metodo: str, indice: int) -> tuple[int, ...]:
    """Posiciones (de bit, en toda la trama) de k3 k2 k1 del bloque ``indice`` dentro del CHECK.

    Solo con Hamming: con otro método las k no viajan en la trama.
    """
    if metodo != "hamming":
        return ()
    inicio = 8 * (len(enviada) - errores.tam_check(enviada, metodo)) + 3 * indice
    return tuple(range(inicio, inicio + 3))


def balance(bloques: list[Bloque]) -> str:
    """Qué logra Hamming en toda la trama."""
    estados = [b.pasos.estado for b in bloques if b.pasos.invertidas]
    if not estados:
        return f"Ninguno de los {len(bloques)} bloques de la trama llegó dañado."
    partes = []
    for estado, uno, varios in (("corrige", "se corrige bien", "se corrigen bien"),
                                ("corrige mal", "se corrige mal", "se corrigen mal"),
                                ("no lo nota", "pasa sin notarse", "pasan sin notarse")):
        n = estados.count(estado)
        if n:
            partes.append(f"{n} {uno if n == 1 else varios}")
    plural = "bloque dañado" if len(estados) == 1 else "bloques dañados"
    return f"En toda la trama ({len(bloques)} bloques): {len(estados)} {plural}; " + \
        ", ".join(partes) + "."


# ------------------------------------------------------------------ distancia mínima

def palabras() -> list[tuple[str, tuple[int, ...]]]:
    """Las 16 palabras válidas: (dato, palabra)."""
    return [(format(n, "04b"), bits_de(hamming.codificar(n))) for n in range(16)]


def distancia(a: tuple[int, ...], b: tuple[int, ...]) -> int:
    return sum(x != y for x, y in zip(a, b))


def casos_de_error(nibble: int) -> list[Pasos]:
    """Sobre la palabra de ``nibble``: 1, 2 y 3 bits dañados (el de 3 cae en otra palabra)."""
    otra = hamming.codificar(nibble) ^ hamming.codificar(nibble ^ 0b0001)     # distancia 3
    tres = tuple(p for p in POSICIONES if otra >> (p - 1) & 1)
    return [pasos_de(nibble, 5), pasos_de(nibble, 5, 2), pasos_de(nibble, *tres)]


def combinaciones_de_tres(nibble: int) -> tuple[int, int]:
    """(cuántas de las combinaciones de 3 bits dañados dan 000, cuántas hay)."""
    casos = [pasos_de(nibble, *c) for c in combinations(range(1, 8), 3)]
    return sum(c.posicion == 0 for c in casos), len(casos)
