"""La trama compartida por Ruido, Detección y Hamming, y la tira con todos sus bits."""

import pytest

from tele_ir_link.tramas import TipoTrama, armar_trama
from tele_ir_link.ui import parametros as P
from tele_ir_link.ui import seleccion as S
from tele_ir_link.ui import senal, tira
from tele_ir_link.ui.escena import EscenaTrama
from tele_ir_link.ui.tabs.ruido import titular


def _escena(seq=0, datos=b"abcdef", volteados=()):
    enviada = armar_trama(seq, TipoTrama.DATOS, datos, "crc")
    recibida = enviada
    for pos in volteados:
        recibida = S.voltear_bit(recibida, pos)
    return EscenaTrama(seq, "crc", enviada, recibida, P.MEDIO_SIMULACION, 0.0,
                       evento=(seq + 1, 9))


# ------------------------------------------------------------------ selección

def test_la_copia_se_invierte_y_vuelve_a_la_original():
    sel = S.SeleccionTrama()
    avisos = []
    sel.suscribir(avisos.append)
    original = _escena(volteados=(40,))
    sel.cargar([original])
    assert sel.escena == original and not sel.modificada
    sel.voltear(41)
    assert sel.modificada and sel.escena.volteados == [40, 41] and sel.bits_a_mano == [41]
    assert sel.original == original                       # la original no se toca
    sel.voltear(40)                                       # deshacer un daño del canal
    assert sel.escena.volteados == [41]
    sel.restaurar()
    assert not sel.modificada and sel.escena == original
    assert avisos == [S.CAMBIO_TRAMA] + [S.CAMBIO_BITS] * 3
    sel.voltear(10_000)                                   # fuera de la trama: nada
    assert not sel.modificada


def test_la_misma_simulacion_conserva_la_trama_y_los_cambios_a_mano():
    sel = S.SeleccionTrama()
    escenas = [_escena(0), _escena(1), _escena(2)]
    sel.cargar(escenas, 1)
    sel.mover(1)
    sel.voltear(5)
    sel.cargar(list(escenas), 1)
    assert sel.posicion == 2 and sel.modificada
    sel.cargar([_escena(0, b"otra"), _escena(1)], 1)      # otra simulación
    assert sel.posicion == 1 and not sel.modificada


def test_cambiar_de_trama_descarta_la_copia_y_no_sale_de_la_lista():
    sel = S.SeleccionTrama()
    sel.cargar([_escena(0), _escena(1)])
    sel.voltear(3)
    sel.mover(1)
    assert sel.posicion == 1 and not sel.modificada
    sel.mover(1)
    assert sel.posicion == 1
    sel.cargar([])
    assert sel.escena is None and sel.posicion is None and not sel.modificada
    sel.voltear(0)
    sel.restaurar()
    assert sel.escena is None


def test_rotulo_del_selector():
    assert S.rotulo(_escena(2)) == "Trama 2 · evento 3 de 9 · sin daño"
    assert S.rotulo(_escena(2, volteados=(33,))).endswith("1 bit dañado")


# ------------------------------------------------------------------ tira

def test_campos_cubren_toda_la_trama():
    enviada = armar_trama(0, TipoTrama.DATOS, b"abc", "crc")
    assert tira.campos(enviada) == ["7E", "SEQ", "TIPO", "LEN", "dato 1", "dato 2", "dato 3",
                                    "CHECK", "CHECK"]


def test_bloques_y_bits_sueltos():
    assert tira.rachas([9, 3, 4, 5, 20]) == [(3, 5), (9, 9), (20, 20)]
    assert tira.describir([]) == "ningún bit dañado"
    assert tira.describir([7]) == "1 bit suelto"
    assert tira.describir([7, 30, 31]) == "3 bits sueltos"
    assert tira.describir(list(range(40, 48))) == "1 bloque de 8 bits seguidos"
    assert tira.describir([1, 2, 3, 4, 40, 41, 42, 90]) == \
        "2 bloques de 4 y 3 bits seguidos y 1 bit suelto"


def test_cada_celda_se_encuentra_con_un_clic():
    n = 18
    for pos in (0, 7, 8, 63, 64, 8 * n - 1):
        x, y = tira.celda(pos)
        assert tira.bit_en(x + 1, y + 1, n) == pos
        assert tira.bit_en(x + tira.ANCHO_BIT - 1, y + tira.ALTO_BIT - 1, n) == pos
    assert tira.bit_en(*tira.celda(8 * n), n) is None          # pasado el último byte
    assert tira.bit_en(1, 1, n) is None                        # fuera de las celdas
    x, y = tira.celda(7)
    assert tira.bit_en(x + tira.ANCHO_BIT + 2, y + 1, n) is None      # hueco entre bytes
    assert tira.tramos_por_fila(60, 68) == [(60, 63), (64, 68)]


def test_ruido_ilustrativo_distingue_blanco_de_impulso():
    blanco, zona_b = senal.ruido_de_columna("blanco", "medio")
    base, zona_i = senal.ruido_de_columna("impulso", "medio")
    assert blanco > 3 * base                      # el blanco ensucia toda la traza
    assert base * zona_i > blanco * zona_b * 0.9  # la ráfaga sobresale
    assert senal.ruido_de_columna("blanco", "sin ruido")[0] == senal.SIGMA_QUIETO


def test_titular_de_ruido():
    p = P.Parametros(P.MEDIO_SIMULACION, 100.0, P.SENTIDO, "alto",
                     P.config_de_ruido("impulso", "alto"), "crc", "retroceda_n", 4, 12, "x",
                     tipo_ruido="impulso")
    texto, explica = titular(p, list(range(8, 16)), False)
    assert texto == "Ruido de impulso (alto): 1 bloque de 8 bits seguidos"
    assert "bloque continuo" in explica
    assert titular(p, [3], True)[0] == "Trama modificada a mano: 1 bit suelto"


# ------------------------------------------------------------------ en la ventana

def _clic(pg, pos):
    x, y = tira.celda(pos)
    pg.tira._clic(type("E", (), {"x": x + 2, "y": y + 2})())


def test_orden_de_las_pestanas(app):
    assert list(app.paginas) == ["Ruido", "Detección", "Enlace", "Hamming", "Comparar ARQ"]


def test_un_clic_cambia_las_tres_pestanas_y_no_el_enlace(app):
    app.seleccionar("Ruido")
    app.update()
    eventos = list(app.enlace.esc.eventos)
    original = app.seleccion.original
    pos = next(k for k in range(32, 8 * len(original.recibida)) if k not in original.volteados)
    _clic(app.ruido, pos)
    app.update()
    app.ruido.rep.cancelar()
    for pg in (app.ruido, app.deteccion, app.hamming):
        assert pg.escena.recibida == S.voltear_bit(original.recibida, pos)
        assert pg.barra.marca.winfo_manager() and pg.barra.b_original.winfo_manager()
        assert pg.tira.cv.find_withtag("a_mano")
    assert app.ruido.v_titular.get().startswith("Trama modificada a mano")
    assert app.ruido.progreso == 1.0                      # no repite la animación
    assert app.enlace.esc.eventos == eventos              # la simulación no cambia

    app.deteccion.barra.b_original.invoke()
    app.ruido.rep.cancelar()
    assert app.ruido.escena == original
    assert not app.ruido.barra.marca.winfo_manager()
    assert not app.ruido.tira.cv.find_withtag("a_mano")


def test_el_selector_cambia_la_trama_de_las_tres(app):
    sel = app.seleccion
    assert len(sel.escenas) > 1
    app.hamming.barra.combo.current(len(sel.escenas) - 1)
    app.hamming.barra._al_elegir()
    app.ruido.rep.cancelar()
    ultima = sel.escenas[-1]
    assert app.ruido.escena == app.deteccion.escena == ultima
    assert app.ruido.v_titulo.get() == f"Señal de la trama {ultima.seq}"
    assert app.deteccion.v_titulo.get() == f"Detección en la trama {ultima.seq}"
    assert app.ruido.barra.v_trama.get() == S.rotulo(ultima)


@pytest.mark.parametrize("tipo, bloque", [("blanco", False), ("impulso", True)])
def test_la_tira_muestra_bloque_o_puntos_segun_el_ruido(app, tipo, bloque):
    app.columna.v_tipo_ruido.set(P.TIPOS_RUIDO[tipo])
    app.columna._emitir()
    app.enlace.esperar_simulacion()
    app.enlace.rep.cancelar()
    app.ruido.rep.cancelar()
    cv = app.ruido.tira.cv
    assert bool(cv.find_withtag("bloque")) is bloque
    assert bool(cv.find_withtag("suelto")) is not bloque
    assert ("bloque" in app.ruido.v_titular.get()) is bloque


def test_un_bloque_que_cambia_de_renglon_lo_avisa(app):
    app.seleccion.cargar([_escena(0, bytes(12), volteados=range(60, 68))])
    app.ruido.rep.cancelar()
    cv = app.ruido.tira.cv
    textos = [cv.itemcget(i, "text") for i in cv.find_withtag("sigue")]
    assert len(textos) == 2 and textos[0].endswith("sigue ↓") and textos[1].endswith("↳ sigue")


def test_una_trama_larga_se_desplaza_dentro_de_la_tira(app):
    larga = _escena(0, bytes(200), volteados=(1500,))
    app.seleccion.cargar([larga])
    app.ruido.rep.cancelar()
    app.seleccionar("Ruido")
    app.update()
    t = app.ruido.tira
    assert t.vsb.winfo_manager() and t.cv.yview()[0] > 0       # a la vista del bit dañado
    t.cv.yview_moveto(0)
    app.seleccion.voltear(0)
    app.ruido.rep.cancelar()
    assert t.cv.yview()[0] == 0                                # al editar no salta
