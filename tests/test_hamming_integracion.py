"""Hamming integrado a las tramas, al ARQ y a la interfaz.

Sin valores fijos del canal ni reloj real: los bits dañados se eligen en cada prueba y el canal
se reemplaza por uno perfecto que solo aplica ese daño.
"""

import pytest

from tele_ir_link import arq, hamming
from tele_ir_link.canal import MEDIOS, Sentido
from tele_ir_link.eventos import Estado, TipoEvento
from tele_ir_link.tramas import (
    METODOS,
    TAM_ENCABEZADO,
    TipoTrama,
    armar_trama,
    leer_trama,
    leer_trama_detalle,
)
from tele_ir_link.ui import comparacion as cmp
from tele_ir_link.ui import enlace as E
from tele_ir_link.ui import errores
from tele_ir_link.ui import parametros as P

import tele_ir_link.transmision as tx

MODOS = arq.MODOS
SENTIDOS = list(Sentido)
MENSAJE = b"Hamming corrige"          # 15 bytes
FRAGMENTO = 5                          # 3 fragmentos de datos
K_DANADA = 1                           # la trama que se daña en las pruebas del ARQ


def _voltear(datos: bytes, posicion: int) -> bytes:
    """Invierte el bit ``posicion`` (0 = bit más alto del primer byte)."""
    copia = bytearray(datos)
    copia[posicion // 8] ^= 0x80 >> (posicion % 8)
    return bytes(copia)


def _trama(datos: bytes = b"abcdef", seq: int = 3) -> bytes:
    return armar_trama(seq, TipoTrama.DATOS, datos, "hamming")


def _voltear_trama(trama: bytes, *posiciones: int) -> bytes:
    for p in posiciones:
        trama = _voltear(trama, p)
    return trama


# ------------------------------------------------------------------ tramas.py

def test_solo_hamming_corrige():
    assert METODOS["hamming"].corregir is not None
    assert all(m.corregir is None for clave, m in METODOS.items() if clave != "hamming")


@pytest.mark.parametrize("n", [0, 1, 5, 12, 255])
def test_tamano_del_check_de_hamming(n):
    trama = _trama(bytes(n))
    n_contenido = 3 + n
    assert len(trama) == TAM_ENCABEZADO + n + -(-6 * n_contenido // 8)
    assert METODOS["hamming"].tamano_check(n_contenido) == hamming.tamano_check_hamming(n_contenido)


def test_los_datos_viajan_igual_y_el_check_es_solo_paridad():
    datos = b"abcdef"
    trama = _trama(datos)
    assert trama[TAM_ENCABEZADO:TAM_ENCABEZADO + len(datos)] == datos
    contenido = trama[1:TAM_ENCABEZADO + len(datos)]
    assert trama[TAM_ENCABEZADO + len(datos):] == hamming.paridad_hamming(contenido)


def test_trama_sana_no_corrige_nada():
    lectura = leer_trama_detalle(_trama(), "hamming")
    assert lectura is not None and lectura.corregidos == 0
    assert lectura.trama == leer_trama(_trama(), "hamming")


def test_un_bit_se_corrige_en_seq_tipo_datos_y_check():
    trama = _trama()
    esperada = leer_trama(trama, "hamming")
    # solo los bits del LEN (byte 3) y la bandera (byte 0) quedan fuera; el relleno del CHECK
    # (los últimos bits) tampoco: ahí no hay nada que corregir y se descarta
    n_contenido = len(trama) - 1 - hamming.tamano_check_hamming(3 + len(b"abcdef"))
    bits_check = 6 * n_contenido
    for posicion in range(8, 8 * len(trama)):
        mala = _voltear(trama, posicion)
        byte = posicion // 8
        lectura = leer_trama_detalle(mala, "hamming")
        if byte == 3:                                   # LEN: el largo ya no cuadra
            assert lectura is None
        elif byte >= 1 + n_contenido and posicion - 8 * (1 + n_contenido) >= bits_check:
            assert lectura is None                      # relleno del CHECK
        else:
            assert lectura is not None and lectura.corregidos == 1
            assert lectura.trama == esperada
            assert leer_trama(mala, "hamming") == esperada


def test_un_bit_en_la_bandera_descarta():
    assert leer_trama(_voltear(_trama(), 3), "hamming") is None


def test_dos_bits_en_el_mismo_bloque_no_se_corrigen_bien():
    trama = _trama()
    esperada = leer_trama(trama, "hamming")
    # los bits d1 y d2 del nibble alto del primer byte de datos (byte 4 de la trama)
    mala = _voltear_trama(trama, 8 * 4 + 0, 8 * 4 + 1)
    lectura = leer_trama_detalle(mala, "hamming")
    assert lectura is not None and lectura.corregidos == 1      # "corrigió", pero mal
    assert lectura.trama != esperada


def test_tres_bits_en_un_bloque_pueden_dar_un_check_que_coincide():
    """Distancia mínima 3: volteando d1, p1 y p2 el bloque es otra palabra válida."""
    datos = b"abcdef"
    trama = _trama(datos)
    mala = bytearray(trama)
    mala[TAM_ENCABEZADO] ^= 0x80                      # d1 del nibble alto del primer dato
    inicio_check = TAM_ENCABEZADO + len(datos)
    # los bits de paridad del bloque del byte 3 del contenido (el primer dato): 6 bits por byte
    primero = 6 * 3
    mala = bytearray(_voltear_trama(bytes(mala), 8 * inicio_check + primero,
                                    8 * inicio_check + primero + 1))     # p1 y p2
    assert hamming.distancia_hamming(trama, bytes(mala)) == 3
    lectura = leer_trama_detalle(bytes(mala), "hamming")
    assert lectura is not None and lectura.corregidos == 0       # el CHECK coincide: ni se nota
    assert lectura.trama.datos != datos


def test_si_la_correccion_cambia_el_len_se_descarta():
    # El LEN llega intacto, pero se dañan p1 y p2 del bloque de su nibble alto: el síndrome
    # apunta a d1 y "corrige" el LEN a otro valor. Esa corrección no es de fiar: se descarta.
    datos = bytes(4)
    trama = _trama(datos)
    inicio_check = 8 * (TAM_ENCABEZADO + len(datos))
    mala = _voltear_trama(trama, inicio_check + 6 * 2, inicio_check + 6 * 2 + 1)
    assert mala[3] == trama[3]
    assert hamming.corregir_hamming(mala[1:TAM_ENCABEZADO + 4], mala[TAM_ENCABEZADO + 4:])         is not None                                   # Hamming sí "corrige"...
    assert leer_trama_detalle(mala, "hamming") is None     # ...pero leer_trama no la acepta


@pytest.mark.parametrize("metodo", [m for m in METODOS if m != "hamming"])
def test_los_demas_metodos_siguen_descartando(metodo):
    trama = armar_trama(3, TipoTrama.DATOS, b"abcdef", metodo)
    sin_cambio = leer_trama_detalle(trama, metodo)
    assert sin_cambio is not None and sin_cambio.corregidos == 0
    if metodo in ("ninguno",):
        return
    mala = bytearray(trama)
    mala[5] ^= 0x01
    assert leer_trama(bytes(mala), metodo) is None
    assert leer_trama_detalle(bytes(mala), metodo) is None


# ---------------------------------------------------------------------- arq.py

@pytest.fixture
def canal_con_dano(monkeypatch):
    """Canal perfecto que daña a mano la primera copia de la trama de DATOS ``K_DANADA``
    (``dano_datos``) y el primer ACK (``dano_ack``)."""
    plan = {"dano_datos": None, "dano_ack": None}
    hechos = set()

    def por_canal(origen, destino, trama):
        tipo = trama[2]
        clave = ("datos", trama[1]) if tipo == TipoTrama.DATOS else ("ack", tipo)
        if tipo == TipoTrama.DATOS and trama[1] == K_DANADA and plan["dano_datos"] \
                and clave not in hechos:
            hechos.add(clave)
            return plan["dano_datos"](trama)
        if tipo == TipoTrama.ACK and plan["dano_ack"] and clave not in hechos:
            hechos.add(clave)
            return plan["dano_ack"](trama)
        return trama

    monkeypatch.setattr(arq._Simulador, "_por_canal", staticmethod(por_canal))
    return plan


def _simular(modo, sentido, metodo="hamming"):
    return arq.simular(MENSAJE, modo, metodo, None, 1, sentido=sentido,
                       tam_fragmento=FRAGMENTO)


def _datos_k(esc):
    return [e for e in esc.eventos if e.tipo is TipoEvento.DATOS and e.seq == K_DANADA]


@pytest.mark.parametrize("sentido", SENTIDOS)
@pytest.mark.parametrize("modo", MODOS)
def test_un_bit_invertido_se_corrige_sin_reenvio(canal_con_dano, modo, sentido):
    canal_con_dano["dano_datos"] = lambda t: _voltear(t, 8 * 5 + 2)    # un bit de los datos
    recibido, stats, esc = _simular(modo, sentido)
    assert recibido == MENSAJE
    envios = _datos_k(esc)
    assert len(envios) == 1                               # nunca se reenvió
    ev = envios[0]
    assert ev.estado is Estado.OK and ev.recibida != ev.enviada
    assert "1 bit invertido" in ev.descripcion and "Hamming la corrigió" in ev.descripcion
    assert E.corregida_por_hamming(esc, ev)
    assert not E.danada_sin_detectar(esc, ev)
    assert stats.retransmisiones == 0 and stats.timeouts == 0
    assert stats.errores_detectados == 1 and stats.errores_corregidos == 1
    assert stats.respuestas_danadas == 0


@pytest.mark.parametrize("modo", MODOS)
def test_el_error_en_la_paridad_tambien_cuenta_como_corregido(canal_con_dano, modo):
    canal_con_dano["dano_datos"] = lambda t: _voltear(t, 8 * (1 + FRAGMENTO + 3) + 1)
    recibido, stats, esc = _simular(modo, Sentido.DUPLEX)
    assert recibido == MENSAJE
    ev = _datos_k(esc)[0]
    assert ev.estado is Estado.OK and ev.recibida != ev.enviada
    assert stats.errores_corregidos == 1 and stats.errores_detectados == 1


@pytest.mark.parametrize("sentido", SENTIDOS)
@pytest.mark.parametrize("modo", MODOS)
def test_dos_bits_en_un_bloque_se_entregan_mal_y_no_cuentan_como_corregidos(
        canal_con_dano, modo, sentido):
    canal_con_dano["dano_datos"] = lambda t: _voltear_trama(t, 8 * 5 + 0, 8 * 5 + 1)
    recibido, stats, esc = _simular(modo, sentido)
    ev = _datos_k(esc)[0]
    assert ev.estado is Estado.DANADA and "la corrigió mal" in ev.descripcion
    assert E.danada_sin_detectar(esc, ev) and not E.corregida_por_hamming(esc, ev)
    assert recibido != MENSAJE
    assert stats.errores_corregidos == 0
    assert stats.errores_detectados == 1           # el CHECK sí falló, pero se corrigió mal


@pytest.mark.parametrize("sentido", SENTIDOS)
@pytest.mark.parametrize("modo", MODOS)
def test_tres_bits_en_un_bloque_salen_como_no_detectada(canal_con_dano, modo, sentido):
    inicio_check = 4 + FRAGMENTO

    def danar(trama):
        trama = _voltear(trama, 8 * 4 + 0)                          # d1 del primer dato
        return _voltear_trama(trama, 8 * inicio_check + 18, 8 * inicio_check + 19)   # p1 y p2

    canal_con_dano["dano_datos"] = danar
    recibido, stats, esc = _simular(modo, sentido)
    ev = _datos_k(esc)[0]
    assert ev.estado is Estado.DANADA and "no la detectó" in ev.descripcion
    assert E.danada_sin_detectar(esc, ev)
    assert recibido != MENSAJE
    assert stats.errores_detectados == 0 and stats.errores_corregidos == 0
    assert stats.retransmisiones == 0


@pytest.mark.parametrize("modo", MODOS)
def test_un_ack_corregido_no_provoca_reenvios(canal_con_dano, modo):
    canal_con_dano["dano_ack"] = lambda t: _voltear(t, 8 * 1 + 3)    # un bit del SEQ del ACK
    recibido, stats, esc = _simular(modo, Sentido.DUPLEX)
    assert recibido == MENSAJE
    acks = [e for e in esc.eventos if e.tipo is TipoEvento.ACK and "corrigió" in e.descripcion]
    assert len(acks) == 1 and acks[0].estado is Estado.OK
    assert "1 bit invertido" in acks[0].descripcion
    assert stats.retransmisiones == 0 and stats.timeouts == 0
    assert stats.respuestas_danadas == 0


def test_dos_bits_en_un_ack_se_ven_como_mal_corregidos(canal_con_dano):
    canal_con_dano["dano_ack"] = lambda t: _voltear_trama(t, 8 * 1 + 4, 8 * 1 + 5)
    _, _, esc = _simular(arq.PARE_ESPERA, Sentido.DUPLEX)
    mal = [e for e in esc.eventos if e.tipo is TipoEvento.ACK and e.estado is Estado.DANADA]
    assert mal and any("corrigió mal" in e.descripcion or "incorrecto" in e.descripcion
                       for e in mal)


@pytest.mark.parametrize("modo", MODOS)
def test_con_crc_el_mismo_daño_sigue_pidiendo_reenvio(canal_con_dano, modo):
    canal_con_dano["dano_datos"] = lambda t: _voltear(t, 8 * 5 + 2)
    recibido, stats, esc = _simular(modo, Sentido.DUPLEX, "crc")
    assert recibido == MENSAJE
    primero = _datos_k(esc)[0]
    assert primero.estado is Estado.DANADA and "incorrecto" in primero.descripcion
    assert stats.retransmisiones >= 1
    assert stats.errores_detectados == 1 and stats.errores_corregidos == 1


@pytest.mark.parametrize("sentido", SENTIDOS)
@pytest.mark.parametrize("modo", MODOS)
def test_simular_hamming_corre_en_todos_los_modos_y_sentidos(modo, sentido):
    recibido, stats, esc = _simular(modo, sentido)
    assert recibido == MENSAJE and esc.deteccion == "hamming"
    assert stats.errores_detectados == 0 and stats.errores_corregidos == 0


def test_simular_con_ruido_cuenta_por_trama():
    config = arq.NIVELES_RUIDO["medio"]
    for semilla in range(5):
        for sentido in SENTIDOS:
            try:
                _, stats, esc = arq.simular(MENSAJE * 4, arq.RETROCEDA_N, "hamming", config,
                                            semilla, sentido=sentido, tam_fragmento=FRAGMENTO)
            except arq.EnlaceCaido as caida:
                stats, esc = caida.stats, caida.escenario
            assert stats.errores_corregidos <= esc.total
            corregidas = {e.seq for e in esc.eventos if E.corregida_por_hamming(esc, e)}
            assert stats.errores_detectados >= len(corregidas)


# ------------------------------------------------------------------------- UI

def test_cifras_texto_y_anotacion_de_corregidas(canal_con_dano):
    canal_con_dano["dano_datos"] = lambda t: _voltear(t, 8 * 5 + 2)
    _, _, esc = _simular(arq.RETROCEDA_N, Sentido.DUPLEX)
    ev = _datos_k(esc)[0]
    fin = esc.eventos[-1].t
    c = E.cifras(esc, fin)
    assert c.corregidas == 1 and c.danadas == 0
    assert "1 corregida" in E.texto_errores(c)
    assert E.etiqueta_anotacion(esc, ev, "Hamming") == "corregida"
    # "Señal y errores" abre esa trama, aunque ninguna salió como dañada
    i = E.indice_senal_inicial(esc)
    assert esc.eventos[i] is ev
    k = esc.eventos.index(ev) + 1
    assert E.evento_para_senal(esc, k) == esc.eventos.index(ev)


def test_sin_daño_nada_aparece_como_corregido():
    _, _, esc = _simular(arq.RETROCEDA_N, Sentido.DUPLEX)
    assert not any(E.corregida_por_hamming(esc, e) for e in esc.eventos)
    assert E.texto_errores(E.cifras(esc, esc.eventos[-1].t)) == "Errores: ninguno"


def test_panel_con_hamming_usa_el_check_que_llego():
    enviada = _trama(b"abcdef")
    recibida = _voltear(enviada, 8 * 5 + 2)              # un bit de los datos
    p = errores.panel_hamming(enviada, recibida, "hamming")
    assert p is not None and not p.hipotetico
    assert p.n_con_sindrome == 1 and len(p.invertidos) == 1 and p.corrige
    assert p.sindrome == p.invertidos[0] != 0
    assert p.distancia_minima == hamming.distancia_minima() == 3
    assert p.byte == 6 and p.alto and p.indice == 9      # el byte 5 del cable, nibble alto


def test_panel_con_hamming_muestra_la_correccion_mala():
    enviada = _trama(b"abcdef")
    recibida = _voltear_trama(enviada, 8 * 4 + 0, 8 * 4 + 1)
    p = errores.panel_hamming(enviada, recibida, "hamming")
    assert p.sindrome != 0 and len(p.invertidos) == 2 and not p.corrige


def test_panel_es_hipotetico_con_otro_metodo():
    enviada = armar_trama(3, TipoTrama.DATOS, b"abcdef", "crc")
    recibida = _voltear(enviada, 8 * 5 + 2)
    p = errores.panel_hamming(enviada, recibida, "crc")
    assert p is not None and p.hipotetico and p.corrige and p.sindrome != 0


def test_panel_de_una_trama_integra_no_tiene_sindrome():
    enviada = _trama()
    p = errores.panel_hamming(enviada, enviada, "hamming")
    assert p.sindrome == 0 and p.invertidos == () and p.n_con_sindrome == 0


def test_hamming_esta_en_las_listas_de_nombres():
    from tele_ir_link.ui import demo
    assert "hamming" in P.NOMBRES_DETECCION and "hamming" in E.NOMBRES_CHECK
    assert "hamming" in demo.ETIQUETA_CHECK and "hamming" in arq._NOMBRE_VERIFICACION
    assert set(P.NOMBRES_DETECCION) == set(METODOS)


# ------------------------------------------- el tamaño real del CHECK en la interfaz

@pytest.mark.parametrize("fragmento", [1, 12, 255])
def test_tamano_de_trama_usa_el_check_de_hamming(fragmento):
    trama = armar_trama(0, TipoTrama.DATOS, bytes(fragmento), "hamming")
    assert P.tamano_trama(fragmento, "hamming") == len(trama)
    assert P.tamano_trama(fragmento, "hamming") > P.tamano_trama(fragmento, "crc")


def test_a_y_transmision_cambian_con_el_check_de_hamming():
    medio = MEDIOS["par_trenzado_utp"]
    ham = P.calcular_canal(medio, 100, P.tamano_trama(12, "hamming"))
    crc = P.calcular_canal(medio, 100, P.tamano_trama(12, "crc"))
    assert ham.transmision_s == pytest.approx(
        medio.tiempo_transmision_s(len(armar_trama(0, TipoTrama.DATOS, bytes(12), "hamming"))))
    assert ham.transmision_s > crc.transmision_s and ham.a < crc.a


@pytest.mark.parametrize("n_datos", [0, 1, 12, 255])
def test_bytes_de_control_con_hamming(n_datos):
    c = cmp.bytes_control("hamming", n_datos)
    assert c.total == tx.bytes_control("hamming", n_datos)
    assert c.check == hamming.tamano_check_hamming(3 + n_datos)
    assert c.total == c.bandera + c.cabecera + c.check


def test_la_columna_y_asincrona_vs_sincrona_usan_el_check_de_hamming(app):
    app.columna.v_deteccion.set(P.NOMBRES_DETECCION["hamming"])
    app.columna._emitir()
    p = app.columna.parametros()
    assert p.deteccion == "hamming"
    esperado = p.fragmento + 4 + hamming.tamano_check_hamming(3 + p.fragmento)
    assert P.tamano_trama(p.fragmento, "hamming") == esperado
    medio = MEDIOS[p.medio]
    assert app.columna.v_calc["trans"].get() == P.formato_tiempo(
        medio.tiempo_transmision_s(esperado))

    pagina = app.asincrona
    pagina.actualizar(p)
    pagina.after_cancel(pagina._debounce)
    pagina._debounce = None
    pagina._aplicar()
    pagina.rep.cancelar()
    control = cmp.bytes_control("hamming", max(1, min(p.fragmento, 255)))
    textos = [pagina.cvc.itemcget(i, "text") for i in pagina.cvc.find_all()
              if pagina.cvc.type(i) == "text"]
    assert any(control.texto in t for t in textos)
