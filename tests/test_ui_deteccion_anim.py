"""Detección animada: la división del CRC-16 XOR por XOR, los sellos y los tiempos. Sin Tkinter."""

import random

import pytest

from tele_ir_link import deteccion
from tele_ir_link.tramas import POLINOMIO_CRC16, TipoTrama, armar_trama
from tele_ir_link.ui import casos
from tele_ir_link.ui import deteccion_anim as D
from tele_ir_link.ui import redundancia as R
from tele_ir_link.ui.tabs.deteccion import MAX_REN, renglones_visibles


def _trama(metodo="crc", datos=b"abcdefghijkl"):
    return armar_trama(1, TipoTrama.DATOS, datos, metodo)


def _con(caso, metodo="crc", datos=b"abcdefghijkl"):
    enviada = _trama(metodo, datos)
    return enviada, casos.invertir(enviada, casos.POSICIONES.get(caso, ()))


def _bits(datos):
    return "".join(f"{b:08b}" for b in datos)


# ------------------------------------------------------------------ la división

def test_la_division_xor_por_xor_da_el_residuo_de_deteccion_crc():
    azar = random.Random(3)
    for n in (0, 1, 3, 15, 40, 255):
        datos = azar.randbytes(n)
        d = D.dividir(_bits(datos) + "0" * D.GRADO)
        assert d.residuo == deteccion.crc(datos, POLINOMIO_CRC16), n
        assert d.cinta(d.n)[-D.GRADO:] == f"{d.residuo:016b}" and "1" not in d.cinta(d.n)[:-D.GRADO]
        assert d.cinta(0) == d.bits


def test_cada_xor_resta_el_polinomio_de_la_ventana():
    d = D.dividir(_bits(b"hola") + "0" * D.GRADO)
    for x in d.xors:
        assert x.antes >> D.GRADO == 1 and x.despues >> D.GRADO == 0
        assert x.antes ^ POLINOMIO_CRC16 == x.despues
    assert d.cociente(d.n).count("1") == d.n
    assert [x.posicion for x in d.xors] == sorted({x.posicion for x in d.xors})


def test_b_divide_lo_que_llego_con_su_check_y_da_0_solo_si_cuadra():
    enviada, _ = _con("sin_errores")
    a = D.analizar(enviada, enviada, "crc")
    assert a.crc_a.residuo == deteccion.crc(a.env, POLINOMIO_CRC16)
    assert a.crc_b.residuo == 0 and a.check_crc == a.crc_a.residuo
    for caso in (casos.UN_BIT, casos.DOS_BITS, casos.COLUMNA, casos.RAFAGA):
        enviada, recibida = _con(caso)
        b = D.analizar(enviada, recibida, "crc").crc_b
        assert b.residuo != 0
        assert b.residuo == deteccion.crc(R._partes(enviada, recibida, "crc")[1],
                                          POLINOMIO_CRC16) ^ int.from_bytes(enviada[-2:], "big")


def test_con_otro_metodo_el_check_del_crc_es_el_que_A_habria_calculado():
    enviada, recibida = _con(casos.DOS_BITS, "lrc")
    a = D.analizar(enviada, recibida, "lrc")
    assert a.check_crc == a.crc_a.residuo and not a.en_uso("crc") and a.en_uso("lrc")
    assert a.crc_b.residuo != 0


def test_con_crc_en_uso_un_check_danado_se_ve_en_la_division_de_b():
    enviada = _trama()
    recibida = casos.invertir(enviada, (8 * len(enviada) - 1,))
    a = D.analizar(enviada, recibida, "crc")
    assert a.check_crc != a.crc_a.residuo and a.crc_b.residuo == 1
    assert a.sellos["crc"].texto == D.DETECTADO


# ------------------------------------------------------------------ los tiempos

def test_los_tres_primeros_xor_van_lentos_luego_acelera_con_tope():
    n = 57
    assert [D.xors_hechos(n, s) for s in (0, 0.39, 0.41, 0.81, 1.21)] == [0, 0, 1, 2, 3]
    pasos = [D.xors_hechos(n, 1.2 + i * 0.2) for i in range(12)]
    assert pasos == sorted(pasos) and pasos[-1] <= n
    antes, despues = D.xors_hechos(n, 1.4) - D.xors_hechos(n, 1.2), \
        D.xors_hechos(n, 3.2) - D.xors_hechos(n, 3.0)
    assert antes > despues                                   # al principio salen más por segundo
    assert D.xors_hechos(n, D.duracion_division(n)) == n
    for muchos in (57, 300, 1000):
        assert D.duracion_division(muchos) == pytest.approx(4.0)
    assert D.duracion_division(0) == D.SEG_CAIDA < D.duracion_division(2) < 2


def test_la_caida_del_residuo_es_lo_ultimo():
    n = 57
    assert D.caida(n, 0) == 0 and D.caida(n, D.duracion_division(n) - D.SEG_CAIDA) == 0
    assert D.caida(n, D.duracion_division(n)) == 1
    assert D.xors_hechos(n, D.duracion_division(n) - D.SEG_CAIDA) == n


def test_una_trama_danada_dura_unos_15_segundos():
    enviada, recibida = _con(casos.DOS_BITS)
    a = D.analizar(enviada, recibida, "crc")
    assert len(a.duraciones) == D.PASOS == 7
    assert [d for p, d in enumerate(a.duraciones, 1) if p not in (2, 6)] == [D.SEG_PASO] * 5
    assert 14 <= sum(a.duraciones) <= 16


# ------------------------------------------------------------------ los sellos

def _sellos(caso, metodo="crc"):
    enviada, recibida = _con(caso, metodo)
    a = D.analizar(enviada, recibida, metodo)
    return {c: a.sellos[c] for c in D.CARRILES}


def test_sin_dano_ningun_carril_dice_otra_cosa():
    enviada, _ = _con("sin_errores")
    assert {s.texto for s in D.analizar(enviada, enviada, "crc").sellos.values()} == {D.SIN_DANO}


def test_dos_bits_en_un_byte_solo_los_deja_pasar_el_vrc():
    s = _sellos(casos.DOS_BITS)
    assert [s[c].texto for c in D.CARRILES] == [D.SIN_VERSE, D.SIN_VERSE, D.DETECTADO, D.DETECTADO]
    assert s["vrc"].linea == "2 bits en el mismo byte: la paridad no cambia."


def test_misma_columna_en_dos_bytes_solo_la_deja_pasar_el_lrc():
    s = _sellos(casos.COLUMNA)
    assert [s[c].texto for c in D.CARRILES] == [D.SIN_VERSE, D.DETECTADO, D.SIN_VERSE, D.DETECTADO]
    assert s["lrc"].linea == "La columna b6 cambió en 2 bytes: el XOR no cambia."
    assert s["vrc"].linea == "No cuadran los bytes 5 y 6."


def test_la_rafaga_de_8_bits_la_ven_los_tres():
    s = _sellos(casos.RAFAGA)
    assert [s[c].texto for c in D.CARRILES] == [D.SIN_VERSE, D.DETECTADO, D.DETECTADO,
                                                D.DETECTADO]
    assert s["lrc"].linea == "No cuadran 8 columnas."


def test_un_bit_suelto_lo_ven_los_tres_y_ninguno_no_ve_nada():
    s = _sellos(casos.UN_BIT)
    assert s["vrc"].linea == "No cuadra el byte 5." and s["ninguno"].detecta is False
    assert s["crc"].linea.startswith("Residuo ") and s["crc"].linea.endswith("distinto de 0.")


def test_los_sellos_coinciden_con_el_resumen_en_muchos_danos():
    azar = random.Random(11)
    for _ in range(300):
        metodo = azar.choice(("ninguno", "vrc", "lrc", "crc", "hamming"))
        paridad = azar.choice(R.PARIDADES)
        enviada = _trama(metodo, azar.randbytes(azar.randint(0, 20)))
        posiciones = azar.sample(range(8 * len(enviada)), azar.randint(0, 6))
        recibida = casos.invertir(enviada, tuple(posiciones))
        a = D.analizar(enviada, recibida, metodo, paridad)
        resumen = {v.clave: v for v in R.resumen(enviada, recibida, metodo, paridad)}
        for c in ("vrc", "lrc", "crc"):
            assert a.sellos[c].detecta == resumen[c].detecta, (metodo, paridad, posiciones, c)
        if enviada != recibida:
            assert (a.crc_b.residuo != 0) == a.sellos["crc"].detecta
            assert any(not f.cuadra for f in a.filas) or not a.sellos["vrc"].detecta or \
                R.vrc_en_uso(metodo, paridad)
            assert a.sellos["lrc"].detecta == bool(a.lrc.columnas_malas)
        assert all("\n" not in D.texto_paso(a, p, len(posiciones)) for p in range(1, 8))


def test_una_linea_por_paso_con_los_numeros_de_la_trama():
    enviada, recibida = _con(casos.DOS_BITS)
    a = D.analizar(enviada, recibida, "crc")
    assert "2 bits dañados" in D.texto_paso(a, 3, 2)
    assert "todos cuadran" in D.texto_paso(a, 4, 2)
    assert "no cuadran las columnas b6 y b5" in D.texto_paso(a, 5, 2)
    assert f"{a.crc_b.n} XOR" in D.texto_paso(a, 6, 2) and "distinto de 0" in D.texto_paso(a, 6, 2)
    assert D.texto_paso(a, 7, 2) == "LRC y CRC-16 lo detectan; VRC no lo ve."


# ------------------------------------------------------------------ los renglones

def test_renglones_con_pocos_bytes_van_todos():
    assert renglones_visibles(MAX_REN, {3}) == list(range(MAX_REN))


def test_renglones_con_muchos_bytes_van_los_primeros_los_danados_y_el_ultimo():
    r = renglones_visibles(103, {40, 41, 90})
    assert [i for i in r if i is not None] == [0, 1, 2, 3, 40, 41, 90, 102]
    assert r.count(None) == 3 and len(r) <= 16
    r = renglones_visibles(103, set(range(10, 100)))
    assert len([i for i in r if i is not None]) == 4 + 5 + 1 and len(r) <= 16


@pytest.mark.parametrize("seq, n_datos", [(0, 0), (1, 12), (7, 1), (128, 30), (200, 255),
                                          (255, 100)])
def test_el_residuo_de_a_es_exactamente_el_check_de_la_trama_armada(seq, n_datos):
    """Sin valor inicial ni XOR final: lo que cae al CHECK en la animación son los 2 bytes que
    ``armar_trama`` pone al final de la trama."""
    datos = random.Random(seq * 1000 + n_datos).randbytes(n_datos)
    enviada = armar_trama(seq, TipoTrama.DATOS, datos, "crc")
    check = int.from_bytes(enviada[-2:], "big")
    for recibida in (enviada, casos.invertir(enviada, (33, 34)) if n_datos else enviada):
        a = D.analizar(enviada, recibida, "crc")
        assert a.crc_a.residuo == check == a.check_crc
        assert a.crc_a.cinta(a.crc_a.n)[-D.GRADO:] == f"{check:016b}"
        assert (a.crc_b.residuo == 0) == (recibida == enviada)
