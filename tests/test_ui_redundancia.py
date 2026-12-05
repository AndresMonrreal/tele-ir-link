"""VRC, LRC y CRC paso a paso de la pestaña Detección."""

import random

import pytest

from tele_ir_link import deteccion
from tele_ir_link.tramas import POLINOMIO_CRC16, TipoTrama, armar_trama, leer_trama
from tele_ir_link.ui import parametros as P
from tele_ir_link.ui import redundancia as R
from tele_ir_link.ui import seleccion as S
from tele_ir_link.ui.escena import EscenaTrama


def _trama(metodo="crc", datos=b"abcdef"):
    return armar_trama(0, TipoTrama.DATOS, datos, metodo)


def _danar(trama, *posiciones):
    for pos in posiciones:
        trama = S.voltear_bit(trama, pos)
    return trama


def _bit(byte, k):
    """Posición en la trama del bit ``k`` (0 = izquierda) del byte ``byte`` (0 = bandera)."""
    return 8 * byte + k


def _veredictos(enviada, recibida, metodo="crc", paridad="par"):
    return {v.clave: v for v in R.resumen(enviada, recibida, metodo, paridad)}


# ------------------------------------------------------------------ CRC paso a paso

def _producto(cociente, polinomio):
    """Multiplicación módulo 2, para comprobar la división."""
    total = 0
    for k, bit in enumerate(reversed(cociente)):
        if bit == "1":
            total ^= int(polinomio, 2) << k
    return total


def test_el_ejemplo_de_clase_2():
    mensaje, polinomio = R.EJEMPLOS_CLASE[1]
    assert (mensaje, polinomio) == ("1001", "1011")
    assert R.texto_polinomio(polinomio) == "x^3 + x + 1"
    pasos = R.crc_pasos(mensaje, polinomio)
    assert pasos.residuo == "110" and pasos.enviada == "1001110"
    assert pasos.emisor.cociente == "1010" and pasos.receptor.residuo == "000"
    assert deteccion.crc(bytes([0b1001]), 0b1011) == 0b110


def test_el_ejemplo_de_clase():
    pasos = R.crc_pasos(*R.EJEMPLOS_CLASE[0])
    assert R.EJEMPLOS_CLASE[0] == ("1010", "1101")
    assert pasos.emisor.cociente == "1101"
    assert R.texto_polinomio("1101") == "x^3 + x^2 + 1"
    assert pasos.emisor.dividendo == "1010000"                     # tres ceros: grado 3
    assert [(p.posicion, p.minuendo, p.resultado) for p in pasos.emisor.pasos] == [
        (0, "1010", "0111"), (1, "1110", "0011"), (3, "1100", "0001")]
    assert pasos.residuo == "001" and pasos.enviada == "1010001"
    assert pasos.receptor.residuo == "000" and not pasos.detecta
    assert deteccion.crc(bytes([0b1010]), 0b1101) == 0b001


@pytest.mark.parametrize("polinomio", R.POLINOMIOS)
def test_el_residuo_paso_a_paso_es_el_de_deteccion_crc(polinomio):
    for byte in range(256):
        pasos = R.crc_pasos(f"{byte:08b}", polinomio)
        assert int(pasos.residuo, 2) == deteccion.crc(bytes([byte]), int(polinomio, 2))
        assert pasos.receptor.residuo == "0" * R.grado(polinomio)
        # dividendo = cociente * polinomio + residuo
        assert _producto(pasos.emisor.cociente, polinomio) ^ int(pasos.residuo, 2) == \
            int(pasos.emisor.dividendo, 2)


def test_con_crc_16_es_el_mismo_procedimiento():
    polinomio = format(POLINOMIO_CRC16, "b")
    azar = random.Random(7)
    for n in (1, 3, 15, 40):
        datos = azar.randbytes(n)
        bits = "".join(f"{b:08b}" for b in datos)
        assert int(R.crc_pasos(bits, polinomio).residuo, 2) == \
            deteccion.crc(datos, POLINOMIO_CRC16)


def test_el_receptor_ve_el_error_salvo_si_es_multiplo_del_polinomio():
    visto = R.crc_pasos("01100101", "1101", "11100101")
    assert visto.cambiados == (0,) and visto.detecta
    # el error 00001101 es el propio polinomio: la división no lo nota
    ciego = R.crc_pasos("01100101", "1101", f"{0b01100101 ^ 0b1101:08b}")
    assert ciego.cambiados and not ciego.detecta


def test_byte_por_defecto():
    enviada = _trama()
    assert R.byte_por_defecto(enviada, enviada) == 4                      # primer dato
    assert R.byte_por_defecto(enviada, _danar(enviada, _bit(6, 2))) == 6
    assert R.byte_por_defecto(enviada, _danar(enviada, _bit(0, 0))) == 4  # solo la bandera
    assert R.nombres_contenido(enviada) == ["SEQ", "TIPO", "LEN"] + \
        [f"dato {i}" for i in range(1, 7)]


# ------------------------------------------------------------------ VRC

@pytest.mark.parametrize("paridad", R.PARIDADES)
def test_vrc_bit_de_paridad_de_cada_byte(paridad):
    enviada = _trama()
    filas = R.filas_vrc(enviada, enviada, "crc", paridad)
    assert [f.numero for f in filas] == list(range(2, 11))
    for f, byte in zip(filas, enviada[1:10]):
        assert f.paridad_recibida == deteccion.vrc(byte, paridad)
        assert f.unos_recibidos % 2 == (paridad == "impar")
        assert f.cuadra and not f.no_se_nota


@pytest.mark.parametrize("paridad", R.PARIDADES)
def test_vrc_ve_un_bit_y_no_ve_dos_en_el_mismo_byte(paridad):
    enviada = _trama()
    uno = R.filas_vrc(enviada, _danar(enviada, _bit(4, 1)), "crc", paridad)[3]
    assert not uno.cuadra and uno.cambiados == (1,)
    dos = R.filas_vrc(enviada, _danar(enviada, _bit(4, 1), _bit(4, 6)), "crc", paridad)[3]
    assert dos.cuadra and dos.no_se_nota and dos.n_cambiados == 2
    v = _veredictos(enviada, _danar(enviada, _bit(4, 1), _bit(4, 6)), "crc", paridad)
    assert v["vrc"].detecta is False and "cambiaron 2 bits" in v["vrc"].porque
    assert v["crc"].detecta
    # uno en cada byte sí se ve
    assert _veredictos(enviada, _danar(enviada, _bit(4, 1), _bit(5, 1)), "crc",
                       paridad)["vrc"].detecta


def test_vrc_en_uso_toma_los_bits_p_del_check():
    enviada = _trama("vrc")
    n = 9                                              # bytes que cubre el CHECK
    # se daña el bit de paridad del cuarto byte cubierto (el CHECK empieza en el byte 10)
    recibida = _danar(enviada, 8 * 10 + 3)
    fila = R.filas_vrc(enviada, recibida, "vrc")[3]
    assert fila.paridad_enviada != fila.paridad_recibida and not fila.cuadra
    assert len(R.filas_vrc(enviada, recibida, "vrc")) == n
    # con paridad impar no se usa el CHECK de la simulación
    assert all(f.cuadra for f in R.filas_vrc(enviada, recibida, "vrc", "impar"))
    # un bit de relleno: no está en la tabla, pero B compara el campo completo
    relleno = _danar(enviada, 8 * len(enviada) - 1)
    assert leer_trama(relleno, "vrc") is None
    v = _veredictos(enviada, relleno, "vrc")["vrc"]
    assert v.detecta and "relleno" in v.porque


# ------------------------------------------------------------------ LRC

def test_lrc_marca_la_columna_que_no_cuadra():
    enviada = _trama()
    t = R.tabla_lrc(enviada, _danar(enviada, _bit(5, 2)), "crc")
    assert t.bcc_enviado == t.bcc_llegado == deteccion.lrc(enviada[1:10])
    assert t.columnas_malas == (2,) and t.detecta
    assert [f.numero for f in t.filas if f.cambiados] == [6]


def test_lrc_no_ve_dos_bits_en_la_misma_columna():
    enviada = _trama()
    recibida = _danar(enviada, _bit(4, 3), _bit(7, 3))
    t = R.tabla_lrc(enviada, recibida, "crc")
    assert not t.detecta and t.columnas_ciegas == (3,)
    v = _veredictos(enviada, recibida)
    assert v["lrc"].detecta is False and "b4" in v["lrc"].porque
    assert v["vrc"].detecta                     # cada byte tiene un solo bit cambiado


def test_lrc_en_uso_el_bcc_puede_llegar_danado():
    enviada = _trama("lrc")
    recibida = _danar(enviada, _bit(len(enviada) - 1, 0))
    t = R.tabla_lrc(enviada, recibida, "lrc")
    assert t.en_uso and t.bcc_llegado != t.bcc_enviado and t.columnas_malas == (0,)


# ------------------------------------------------------------------ resumen

def test_cuatro_bits_en_rectangulo_solo_los_ve_el_crc():
    enviada = _trama()
    recibida = _danar(enviada, _bit(4, 1), _bit(4, 5), _bit(7, 1), _bit(7, 5))
    v = _veredictos(enviada, recibida)
    assert (v["vrc"].detecta, v["lrc"].detecta, v["crc"].detecta) == (False, False, True)
    assert v["crc"].en_uso and not v["vrc"].en_uso


@pytest.mark.parametrize("metodo", ["ninguno", "vrc", "lrc", "crc"])
def test_trama_sin_dano(metodo):
    enviada = _trama(metodo)
    filas = R.resumen(enviada, enviada, metodo)
    assert [f.detecta for f in filas] == [None] * 3
    assert [f.clave for f in filas if f.en_uso] == ([] if metodo == "ninguno" else [metodo])


def test_dano_solo_en_la_bandera():
    enviada = _trama()
    v = _veredictos(enviada, _danar(enviada, 0))
    for fila in v.values():
        assert fila.detecta is False
        assert "bandera" in fila.porque and "descarta" in fila.porque


def test_en_uso_crc_compara_con_el_check_que_llego():
    enviada = _trama()
    recibida = _danar(enviada, 8 * len(enviada) - 1)
    c = R.crc16(enviada, recibida, "crc")
    assert c.en_uso and c.detecta and c.llegado != c.calculado
    v = _veredictos(enviada, recibida)
    assert v["crc"].detecta and f"{c.llegado:04X}" in v["crc"].porque
    assert v["vrc"].detecta is False and "CHECK" in v["vrc"].porque


# ------------------------------------------------------------------ en la ventana

def _escena(datos=b"abcdefghijkl", posiciones=(), metodo="crc", seq=0):
    enviada = armar_trama(seq, TipoTrama.DATOS, datos, metodo)
    return EscenaTrama(seq, metodo, enviada, _danar(enviada, *posiciones),
                       P.MEDIO_SIMULACION, 0.0, evento=(1, 1))


def _abrir(app, escena):
    app.seleccion.cargar([escena])
    app.ruido.rep.cancelar()
    app.seleccionar("Detección")
    app.update()
    return app.deteccion


def _textos(cv):
    return [cv.itemcget(i, "text") for i in cv.find_all() if cv.type(i) == "text"]


def test_dos_clics_en_un_byte_muestran_el_punto_ciego(app):
    pg = _abrir(app, _escena())
    assert not pg.tablas.find_withtag("ciega") and "haz clic en 2 bits" in pg.v_ciego.get()
    app.seleccion.voltear(_bit(5, 0))
    assert not pg.tablas.find_withtag("ciega")
    assert pg.tablas.find_withtag("columna_mala") and pg.pie_tablas.find_withtag("marca_mala")
    assert [v.detecta for v in pg.veredictos] == [True, True, True]
    app.seleccion.voltear(_bit(5, 1))
    app.ruido.rep.cancelar()
    assert pg.tablas.find_withtag("ciega")
    assert "no se nota" in " ".join(_textos(pg.tablas))
    assert "Por qué VRC no ve el byte 6" in pg.v_ciego.get()
    assert [v.detecta for v in pg.veredictos] == [False, True, True]
    app.seleccion.restaurar()
    app.ruido.rep.cancelar()
    assert [v.detecta for v in pg.veredictos] == [None] * 3


def test_la_paridad_impar_es_solo_de_esta_pestana(app):
    pg = _abrir(app, _escena())
    eventos = list(app.enlace.esc.eventos)
    par = [pg.tablas.itemcget(r, "fill") for r in pg.tablas.find_withtag("paridad")]
    antes = _textos(pg.tablas)
    pg.v_paridad.set("impar")
    pg._redibujar()
    assert _textos(pg.tablas) != antes and len(par) == len(
        pg.tablas.find_withtag("paridad"))
    assert pg.veredictos[0].nombre == "VRC impar"
    assert "solo se calcula en esta pestaña" in pg.v_nota_vrc.get()
    assert app.enlace.esc.eventos == eventos and app.seleccion.original.metodo == "crc"


def test_boton_ejemplo_de_clase(app):
    pg = _abrir(app, _escena(posiciones=(_bit(6, 2),)))
    assert pg.tira.marcados == (6,) and "Byte 7" in pg.v_origen.get()
    pg.b_clase.invoke()
    app.update()
    assert pg.pasos.residuo == "001" and pg.pasos.enviada == "1010001"
    textos = " ".join(_textos(pg.division))
    assert "Residuo: 001" in textos and "Trama enviada: 1010001" in textos
    assert "Residuo 000: llegó sin error" in textos
    assert len(pg.division.find_withtag("resta")) == 6          # 3 en A y 3 en B
    assert pg.tira.marcados == () and pg.b_trama.winfo_manager()
    pg.b_trama.invoke()
    assert pg.tira.marcados == (6,) and not pg.b_trama.winfo_manager()
    assert pg.pasos.mensaje == f"{app.seleccion.original.enviada[6]:08b}"
    pg.b_clase2.invoke()
    app.update()
    textos = " ".join(_textos(pg.division))
    assert "Trama enviada: 1001110" in textos and "Residuo: 110" in textos
    assert pg.polinomio == "1011" and "Ejemplo de clase 2" in pg.v_origen.get()
    assert "cociente" in _textos(pg.division)


def test_elegir_byte_y_polinomio(app):
    pg = _abrir(app, _escena())
    pg.combo_byte.current(5)
    pg._al_elegir_byte()
    assert pg.tira.marcados == (6,)
    pg.combo_poli.current(2)
    pg._al_elegir_polinomio()
    assert pg.pasos.polinomio == "10011" and len(pg.pasos.residuo) == 4
    app.seleccion.voltear(_bit(6, 0))                # el byte elegido se conserva
    app.ruido.rep.cancelar()
    assert pg.tira.marcados == (6,) and pg.pasos.detecta
    assert "0x11021" in pg.v_crc16.get()


def test_una_trama_larga_desplaza_las_tablas_y_crece_la_pagina(app):
    pg = _abrir(app, _escena())
    assert not pg.vsb_tablas.winfo_manager()
    assert pg._alto > 900 and pg.vsb.winfo_manager()
    pg = _abrir(app, _escena(bytes(100), posiciones=(_bit(80, 0),), seq=1))
    assert pg.vsb_tablas.winfo_manager() and pg.tablas.yview()[0] > 0


def test_sin_tramas(app):
    app.seleccion.cargar([])
    app.update()
    assert not app.deteccion.tabla.find_all() and not app.deteccion.division.find_all()
