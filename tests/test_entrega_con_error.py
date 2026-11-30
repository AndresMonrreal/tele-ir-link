"""Una trama que B aceptó alterada (sin detectarse) no puede verse como entrega correcta.

VRC con 2 bits en un byte y Hamming con 3 bits en un bloque. Sin valores fijos del canal: se usa
un canal perfecto que solo aplica el daño elegido a la primera copia de la trama 1.
"""

import pytest

from tele_ir_link import arq
from tele_ir_link.canal import ConfigRuido, Sentido
from tele_ir_link.eventos import Estado, TipoEvento
from tele_ir_link.experimentos import comparar_modos
from tele_ir_link.tramas import TipoTrama
from tele_ir_link.ui import enlace as E
from tele_ir_link.ui import theme
from tele_ir_link.ui.simulacion import Resultado

MENSAJE = b"Hamming corrige"          # 15 bytes
FRAGMENTO = 5                          # 3 fragmentos: 0, 1 y 2
K = 1                                  # la trama que llega alterada


def _voltear(datos: bytes, posicion: int) -> bytes:
    copia = bytearray(datos)
    copia[posicion // 8] ^= 0x80 >> (posicion % 8)
    return bytes(copia)


def _vrc_dos_bits_en_un_byte(trama: bytes) -> bytes:
    # los dos bits más altos del primer dato: la paridad de ese byte no cambia
    return _voltear(_voltear(trama, 8 * 4 + 0), 8 * 4 + 1)


def _hamming_tres_bits_en_un_bloque(trama: bytes) -> bytes:
    # d1 del primer dato más p1 y p2 de su bloque: otra palabra válida, el CHECK coincide
    inicio_check = 4 + FRAGMENTO
    trama = _voltear(trama, 8 * 4 + 0)
    return _voltear(_voltear(trama, 8 * inicio_check + 18), 8 * inicio_check + 19)


CASOS = [("vrc", _vrc_dos_bits_en_un_byte), ("hamming", _hamming_tres_bits_en_un_bloque)]


@pytest.fixture
def canal_con_dano(monkeypatch):
    """Canal perfecto que daña con ``plan["dano"]`` la primera copia de la trama ``K`` de cada
    simulación (cada una tiene su propio canal)."""
    plan = {"dano": None}
    hechos: set[int] = set()
    vivos: list = []                    # que no se reutilicen los id() entre simulaciones

    def por_canal(origen, destino, trama):
        if plan["dano"] and trama[2] == TipoTrama.DATOS and trama[1] == K \
                and id(origen) not in hechos:
            hechos.add(id(origen))
            vivos.append(origen)
            return plan["dano"](trama)
        return trama

    monkeypatch.setattr(arq._Simulador, "_por_canal", staticmethod(por_canal))
    return plan


def _simular(modo, sentido, metodo):
    return arq.simular(MENSAJE, modo, metodo, None, 1, sentido=sentido, tam_fragmento=FRAGMENTO)


# ------------------------------------------------------------------ la lógica de la pantalla

@pytest.mark.parametrize("sentido", list(Sentido))
@pytest.mark.parametrize("modo", arq.MODOS)
@pytest.mark.parametrize("metodo, dano", CASOS)
def test_la_trama_aceptada_con_error_se_marca_y_se_dice(canal_con_dano, modo, sentido,
                                                       metodo, dano):
    canal_con_dano["dano"] = dano
    recibido, stats, esc = _simular(modo, sentido, metodo)
    simplex = sentido is Sentido.SIMPLEX
    assert recibido != MENSAJE and len(recibido) == len(MENSAJE)

    marcadas = [e for e in esc.eventos if e.aceptada_con_error]
    assert [(e.seq, e.estado) for e in marcadas] == [(K, Estado.DANADA)]
    assert E.danada_sin_detectar(esc, marcadas[0])

    fin = E.duracion_total(esc)
    assert E.con_error(esc, fin) == [K]
    estados = E.estados_fragmentos(esc, fin, simplex)
    assert estados[K] == E.ENTREGADA_CON_ERROR
    assert estados[0] != E.ENTREGADA_CON_ERROR and estados[2] != E.ENTREGADA_CON_ERROR

    texto = E.texto_receptor(esc, fin, simplex)
    if simplex:
        assert texto.startswith("B recibió 3 de 3 tramas (15 de 15 bytes)")
    else:
        assert texto.startswith("B recibió 15 de 15 bytes")
    assert "la trama 1 llegó alterada sin detectarse" in texto
    assert "espera" not in texto

    correcto, indicador = E.veredicto_mensaje(esc.mensaje, recibido)
    assert not correcto and indicador == "Mensaje con errores"


@pytest.mark.parametrize("modo", arq.MODOS)
@pytest.mark.parametrize("metodo, dano", CASOS)
def test_antes_de_que_llegue_la_trama_alterada_el_texto_no_la_menciona(
        canal_con_dano, modo, metodo, dano):
    canal_con_dano["dano"] = dano
    _, _, esc = _simular(modo, Sentido.DUPLEX, metodo)
    llegada = next(e for e in esc.eventos
                   if e.tipo is TipoEvento.DATOS and e.seq == K).t
    antes = E.texto_receptor(esc, llegada - 1e-9)
    assert "alterada" not in antes and "espera la trama" in antes
    despues = E.texto_receptor(esc, llegada)
    assert "la trama 1 llegó alterada sin detectarse" in despues


@pytest.mark.parametrize("modo", arq.MODOS)
@pytest.mark.parametrize("metodo", ["vrc", "hamming"])
def test_sin_dano_todo_es_correcto(canal_con_dano, modo, metodo):
    recibido, _, esc = _simular(modo, Sentido.DUPLEX, metodo)
    fin = E.duracion_total(esc)
    assert E.con_error(esc, fin) == []
    assert not any(e.aceptada_con_error for e in esc.eventos)
    assert E.texto_receptor(esc, fin) == f"B ya tiene los {len(MENSAJE)} bytes del mensaje."
    assert E.ENTREGADA_CON_ERROR not in E.estados_fragmentos(esc, fin)
    assert E.veredicto_mensaje(esc.mensaje, recibido) == (True, "Mensaje correcto")


def test_veredicto_distingue_incompleto_y_enlace_caido():
    assert E.veredicto_mensaje(b"abcd", b"abcd") == (True, "Mensaje correcto")
    assert E.veredicto_mensaje(b"abcd", b"abXd") == (False, "Mensaje con errores")
    assert E.veredicto_mensaje(b"abcd", b"ab") == (False, "Mensaje incompleto: 2 de 4 bytes")
    ok, texto = E.veredicto_mensaje(b"abcd", b"", "se cayó")
    assert not ok and "cayó" in texto


def test_frase_de_varias_tramas_alteradas():
    assert E.frase_alteradas([1]) == "la trama 1 llegó alterada sin detectarse"
    assert E.frase_alteradas([1, 3]) == "las tramas 1 y 3 llegaron alteradas sin detectarse"
    assert E.frase_alteradas([1, 2, 3]) == "las tramas 1, 2 y 3 llegaron alteradas sin detectarse"
    assert E.frase_alteradas([1, 2, 3, 4, 5]) == "5 tramas llegaron alteradas sin detectarse"


def test_una_trama_que_no_es_de_datos_no_puede_marcarse():
    from tele_ir_link.eventos import Direccion, Evento
    with pytest.raises(ValueError):
        Evento(1.0, 0.5, Direccion.B_A, TipoEvento.ACK, 0, Estado.OK, "ACK",
               aceptada_con_error=True)


# ------------------------------------------------------------------ Comparar ARQ

@pytest.mark.parametrize("metodo, dano", CASOS)
def test_comparar_arq_marca_la_entrega_incorrecta(canal_con_dano, metodo, dano):
    sano = comparar_modos(MENSAJE, ConfigRuido(), metodo=metodo, corridas=1,
                          tam_fragmento=FRAGMENTO)
    assert all(r.entrega == 1.0 for r in sano.values())
    canal_con_dano["dano"] = dano
    mal = comparar_modos(MENSAJE, ConfigRuido(), metodo=metodo, corridas=1,
                         tam_fragmento=FRAGMENTO)
    assert set(mal) == set(arq.MODOS)
    assert all(r.entrega == 0.0 for r in mal.values())        # "Entrega correcta: 0 %"
    assert all(r.fallos == 0 for r in mal.values())           # no cayó: llegó, pero mal


# ------------------------------------------------------------------ pestaña Enlace (Tk)

def _textos(cv):
    return [cv.itemcget(i, "text") for i in cv.find_all() if cv.type(i) == "text"]


def _al_final(app, res):
    pag = app.enlace
    pag.mostrar(res)
    pag.rep.cancelar()
    pag.cursor = pag.t_total
    pag._dibujar_fragmentos()
    return pag


@pytest.mark.parametrize("metodo, dano", CASOS)
def test_pestana_enlace_marca_el_error_al_terminar(app, canal_con_dano, metodo, dano):
    canal_con_dano["dano"] = dano
    recibido, stats, esc = _simular(arq.RETROCEDA_N, Sentido.DUPLEX, metodo)
    pag = _al_final(app, Resultado(esc, stats, recibido, Sentido.DUPLEX))
    textos = _textos(pag.cvm)
    assert any("B recibió 15 de 15 bytes, pero la trama 1 llegó alterada sin detectarse" in t
               for t in textos)
    assert "Mensaje con errores" in textos            # el indicador
    assert "entregada con error" in textos            # el rótulo de la caja
    assert textos.count("confirmada") == 2
    rojas = [i for i in pag.cvm.find_all() if pag.cvm.type(i) == "rectangle"
             and pag.cvm.itemcget(i, "outline") == theme.ERROR]
    assert len(rojas) == 1                            # solo la caja de la trama 1
    assert not any(pag.cvm.itemcget(i, "fill") == theme.ACK_SUAVE
                   and pag.cvm.coords(i)[0] == pag.cvm.coords(rojas[0])[0]
                   for i in pag.cvm.find_all() if pag.cvm.type(i) == "rectangle")


def test_pestana_enlace_indicador_correcto_y_solo_al_final(app, canal_con_dano):
    recibido, stats, esc = _simular(arq.RETROCEDA_N, Sentido.DUPLEX, "hamming")
    pag = _al_final(app, Resultado(esc, stats, recibido, Sentido.DUPLEX))
    assert "Mensaje correcto" in _textos(pag.cvm)
    assert not any("alterada" in t for t in _textos(pag.cvm))
    pag.cursor = pag.t_total / 2                      # a la mitad todavía no hay veredicto
    pag._dibujar_fragmentos()
    assert not any(t.startswith("Mensaje ") and t != "Mensaje fragmentado"
                   for t in _textos(pag.cvm))


def test_pestana_enlace_estado_final_dice_con_errores(app, canal_con_dano):
    canal_con_dano["dano"] = _vrc_dos_bits_en_un_byte
    estados = []
    app.enlace.al_estado = estados.append
    recibido, stats, esc = _simular(arq.PARE_ESPERA, Sentido.DUPLEX, "vrc")
    pag = app.enlace
    pag.mostrar(Resultado(esc, stats, recibido, Sentido.DUPLEX))
    pag.rep.cancelar()
    pag.rep.progreso = 1.0
    pag.rep.reproduciendo = False
    pag._iconos()
    assert estados[-1] == "Completo, con errores"
