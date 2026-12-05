"""Hamming con la notación de clase: pasos, bloques de la trama y la pestaña."""

from itertools import combinations

import pytest

from tele_ir_link import hamming
from tele_ir_link.tramas import TipoTrama, armar_trama
from tele_ir_link.ui import hamming_pasos as H
from tele_ir_link.ui import parametros as P
from tele_ir_link.ui import seleccion as S
from tele_ir_link.ui.escena import EscenaTrama


def _trama(metodo="crc", datos=b"abcdefghijkl"):
    return armar_trama(0, TipoTrama.DATOS, datos, metodo)


def _danar(trama, *posiciones):
    for pos in posiciones:
        trama = S.voltear_bit(trama, pos)
    return trama


# ------------------------------------------------------------------ hamming.py

def test_la_palabra_se_acomoda_como_en_clase():
    assert H.ETIQUETAS == ("b4", "b3", "b2", "k3", "b1", "k2", "k1")
    assert [H.posicion(n) for n in H.ETIQUETAS] == [7, 6, 5, 4, 3, 2, 1]
    for nibble in range(16):
        palabra = H.bits_de(hamming.codificar(nibble))
        assert H.Pasos.dato(palabra) == f"{nibble:04b}"             # b4 es el más significativo
        for suma in H.sumas(palabra):
            assert palabra[H.columna(suma.constante)] == suma.resultado


@pytest.mark.parametrize("nibble", range(16))
def test_el_xor_de_las_k_es_el_sindrome_de_hamming_py(nibble):
    for n_errores in (0, 1, 2, 3):
        for posiciones in combinations(range(1, 8), n_errores):
            p = H.pasos_de(nibble, *posiciones)
            datos, sindrome = hamming.decodificar(H.a_numero(p.recibida))
            assert (int(p.dato(p.corregida), 2), p.posicion) == (datos, sindrome)
            assert p.invertidas == posiciones
            if n_errores == 0:
                assert p.estado == "sin error"
            elif n_errores == 1:
                assert p.estado == "corrige" and p.posicion == posiciones[0]
            elif n_errores == 2:
                assert p.estado == "corrige mal"
            else:
                assert p.estado in ("corrige mal", "no lo nota")


def test_ejemplo_de_clase():
    p = H.ejemplo_de_clase()
    assert p.enviada == (1, 0, 1, 0, 1, 0, 1)                      # 1011 -> 1010101
    assert [s.texto() for s in p.emisor] == [
        "k1 = b1 ⊕ b2 ⊕ b4 = 1 ⊕ 1 ⊕ 1 = 1",
        "k2 = b1 ⊕ b3 ⊕ b4 = 1 ⊕ 0 ⊕ 1 = 0",
        "k3 = b2 ⊕ b3 ⊕ b4 = 1 ⊕ 0 ⊕ 1 = 0"]
    assert p.recibida == (1, 0, 0, 0, 1, 0, 1)
    assert p.k == (0, 0, 1) and p.k_prima == (1, 0, 0) and p.xor == (1, 0, 1)
    assert p.posicion == 5 and p.corregida == p.enviada and p.estado == "corrige"


def test_los_tres_casos_de_error():
    for nibble in range(16):
        uno, dos, tres = H.casos_de_error(nibble)
        assert [c.distancia for c in (uno, dos, tres)] == [1, 2, 3]
        assert [c.estado for c in (uno, dos, tres)] == ["corrige", "corrige mal", "no lo nota"]
        assert H.combinaciones_de_tres(nibble) == (7, 35)


def test_distancia_minima_entre_las_16_palabras():
    palabras = [p for _, p in H.palabras()]
    distancias = [H.distancia(a, b) for a, b in combinations(palabras, 2)]
    assert min(distancias) == hamming.distancia_minima() == 3


# ------------------------------------------------------------------ bloques de la trama

def test_bloques_de_una_trama():
    enviada = _trama()
    bloques = H.bloques_de(enviada, enviada, "crc")
    assert len(bloques) == 2 * 15
    assert (bloques[6].byte, bloques[6].nombre, bloques[6].alto) == (4, "dato 1", True)
    assert bloques[6].pasos.dato(bloques[6].pasos.enviada) == f"{ord('a') >> 4:04b}"
    assert H.bloque_por_defecto(bloques) == 6                       # primer nibble de datos
    assert "Ninguno" in H.balance(bloques)


def test_bloque_danado_y_balance():
    enviada = _trama()
    # un bit en el nibble bajo del dato 2 y dos en el alto del dato 3
    recibida = _danar(enviada, 8 * 5 + 6, 8 * 6 + 0, 8 * 6 + 1)
    bloques = H.bloques_de(enviada, recibida, "crc")
    assert H.bloque_por_defecto(bloques) == 9
    assert bloques[9].pasos.estado == "corrige" and "dañado" in bloques[9].rotulo()
    assert bloques[10].pasos.estado == "corrige mal"
    assert H.balance(bloques).endswith("2 bloques dañados; 1 se corrige bien, 1 se corrige mal.")


def test_con_hamming_en_uso_las_k_llegan_en_el_check():
    enviada = _trama("hamming")
    check = 8 * (4 + 12)                    # primer bit del CHECK: k3 del primer bloque
    bloques = H.bloques_de(enviada, _danar(enviada, check), "hamming")
    assert bloques[0].pasos.invertidas == (4,) and bloques[0].pasos.posicion == 4
    assert bloques[0].pasos.estado == "corrige"


# ------------------------------------------------------------------ en la ventana

def _abrir(app, posiciones=(), metodo="crc"):
    enviada = _trama(metodo)
    app.seleccion.cargar([EscenaTrama(0, metodo, enviada, _danar(enviada, *posiciones),
                                      P.MEDIO_SIMULACION, 0.0, evento=(1, 1))])
    app.ruido.rep.cancelar()
    app.seleccionar("Hamming")
    app.update()
    return app.hamming


def _textos(cv, etiqueta=None):
    items = cv.find_all() if etiqueta is None else cv.find_withtag(etiqueta)
    return [cv.itemcget(i, "text") for i in items if cv.type(i) == "text"]


def test_la_pestana_muestra_el_bloque_danado_y_sigue_la_copia(app):
    pg = _abrir(app)
    assert pg.tira.marcados == (4,) and _textos(pg.calculo, "veredicto") == ["Llegó sin error."]
    app.seleccion.voltear(8 * 6 + 2)                      # un bit del dato 3 (b2 del nibble alto)
    app.ruido.rep.cancelar()
    assert pg.tira.marcados == (6,) and pg.pasos.posicion == 5
    assert "101 en binario = 5" in _textos(pg.calculo, "lectura")[0]
    assert "lo corrige" in _textos(pg.calculo, "veredicto")[0]
    assert pg.v_ham_titulo.get().endswith("1 bit.")
    app.seleccion.voltear(8 * 6 + 3)                      # segundo bit del mismo nibble
    app.ruido.rep.cancelar()
    assert pg.pasos.estado == "corrige mal" and "mal" in _textos(pg.calculo, "veredicto")[0]
    assert "se corrige mal" in pg.v_ham.get()


def test_elegir_bloque(app):
    pg = _abrir(app)
    pg.combo.current(11)
    pg._al_elegir()
    assert pg.tira.marcados == (6,) and "Bloque 12 de 30" in pg.v_origen.get()
    app.seleccion.voltear(0)                              # el bloque elegido se conserva
    app.ruido.rep.cancelar()
    assert "Bloque 12 de 30" in pg.v_origen.get()


def test_boton_ejemplo_de_clase(app):
    pg = _abrir(app)
    pg.b_clase.invoke()
    app.update()
    assert pg.pasos == H.ejemplo_de_clase() and pg.b_trama.winfo_manager()
    assert len(_textos(pg.calculo, "suma_a")) == len(_textos(pg.calculo, "suma_b")) == 3
    assert _textos(pg.calculo, "xor") == ["1", "0", "1"]
    assert pg.calculo.find_withtag("pos5")
    pg.voltear_en_ejemplo(5)                              # reparado
    assert pg.pasos.estado == "sin error"
    pg.voltear_en_ejemplo(7)
    pg.voltear_en_ejemplo(1)
    assert pg.pasos.estado == "corrige mal"
    assert app.seleccion.original is not None and not app.seleccion.modificada
    pg.b_trama.invoke()
    assert pg.clase is None and pg.tira.marcados == (4,)
    assert not pg.calculo.find_withtag("clicable")


def test_casos_y_texto_de_la_distancia_minima(app):
    pg = _abrir(app)
    assert _textos(pg.casos, "resultado") == ["Corrige bien", "Corrige mal", "No lo nota"]
    assert "7 a 3, 7 a 4, 1 a 7" in pg.v_minima.get()
    assert "no las dos cosas a la vez" in pg.v_conclusion.get()
    todo = " ".join([pg.v_conclusion.get(), pg.v_minima.get()] + _textos(pg.calculo))
    assert "corrige 1 bit por bloque y detecta 2" not in todo


def test_check_con_relleno_danado_no_rompe_la_pestana(app):
    enviada = _trama("hamming")
    pg = _abrir(app, posiciones=(8 * len(enviada) - 1,), metodo="hamming")
    assert pg.pasos is None and "no se puede analizar" in pg.v_origen.get()
    assert _textos(pg.casos, "resultado")                 # la explicación sigue
    pg.b_clase.invoke()
    assert pg.pasos is not None
    app.seleccion.cargar([])
    app.update()
    assert not pg.calculo.find_all() and not pg.casos.find_all()
