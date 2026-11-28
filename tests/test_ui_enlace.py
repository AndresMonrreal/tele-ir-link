import pytest

from tele_ir_link import hamming
from tele_ir_link.canal import MEDIOS, Sentido
from tele_ir_link.tramas import METODOS, TipoTrama, armar_trama, leer_trama
from tele_ir_link.eventos import Direccion, Escenario, Estado, Evento, TipoEvento
from tele_ir_link.ui import demo, errores
from tele_ir_link.ui import enlace as E
from tele_ir_link.ui.parametros import Parametros


@pytest.fixture(scope="module")
def esc():
    return demo.escenario_demo()


def _evento(esc, n):                       # evento "n de 20" (base 1)
    return esc.eventos[n - 1]


def _params(**cambios):
    base = dict(medio="par_trenzado_utp", distancia_m=100.0, sentido=Sentido.DUPLEX,
                ruido="medio", config_ruido=demo.NIVELES_RUIDO["medio"], deteccion="crc",
                arq="retroceda_n", ventana=4, fragmento=12, mensaje=demo.MENSAJE_DEMO)
    base.update(cambios)
    return Parametros(**base)


# --------------------------------------------------------------------- geometría

def test_x_de_t_y_desplazamiento():
    assert E.x_de_t(0) == 64 and E.x_de_t(18) == 64 + 57 * 18 == 1090
    assert E.x_de_t(11.58) == pytest.approx(64 + 57 * 11.58)
    assert E.x_de_t(20, 3) == E.x_de_t(17)
    assert E.desplazamiento(10) == 0 and E.desplazamiento(17) == 0
    assert E.desplazamiento(25) == 8                 # la vista sigue al cursor


def test_poligono_de_datos_segun_la_maqueta(esc):
    ev = _evento(esc, 3)                              # Datos 1, sale en s = Tf
    tm = E.tiempos(esc)
    tf = E.duracion_trama(esc, ev)
    pts = E.poligono_datos(ev, tf, tm.tp)
    s, tfu, tpu = ev.t_salida * 1e6, tf * 1e6, tm.tp * 1e6
    assert pts == [(E.x_de_t(s), 60), (E.x_de_t(s + tfu), 60),
                   (E.x_de_t(s + tfu + tpu), 180), (E.x_de_t(s + tpu), 180)]
    perdida = E.poligono_datos(ev, tf, tm.tp, perdida=True)
    assert perdida[2][1] == perdida[3][1] == 120      # llega a media altura


def test_recortar_poligono_en_el_cursor():
    cuadro = [(0, 0), (10, 0), (10, 10), (0, 10)]
    assert E.recortar_poligono(cuadro, 5) == [(0, 0), (5, 0), (5, 10), (0, 10)]
    assert E.recortar_poligono(cuadro, 20) == cuadro
    assert E.recortar_poligono(cuadro, -1) == []
    par = [(0.0, 60.0), (10.0, 60.0), (20.0, 180.0), (10.0, 180.0)]
    corte = E.recortar_poligono(par, 15)
    assert max(x for x, _ in corte) == 15 and len(corte) == 5


def test_recortar_segmento():
    assert E.recortar_segmento((0, 0), (10, 10), 20) == ((0, 0), (10, 10))
    assert E.recortar_segmento((0, 0), (10, 10), 5) == ((0, 0), (5, 5))
    assert E.recortar_segmento((6, 0), (10, 10), 5) is None


def test_flecha_de_respuesta(esc):
    ack = _evento(esc, 2)
    tm = E.tiempos(esc)
    (xa, ya), (xb, yb) = E.flecha_respuesta(ack, tm.ta, tm.tp)
    s = ack.t_salida * 1e6
    assert (ya, yb) == (180, 60)
    assert xa == pytest.approx(E.x_de_t(s + tm.ta * 1e6))
    assert xb == pytest.approx(E.x_de_t(ack.t * 1e6))   # llega a A en el t del evento


# --------------------------------------------------------------------- escenario demo

def test_escenario_demo_tiene_la_forma_pedida(esc):
    assert len(esc.eventos) == 20
    assert [e.t for e in esc.eventos] == sorted(e.t for e in esc.eventos)
    assert esc.es_demo and esc.modo == "retroceda_n" and esc.ventana == 4 and esc.total == 8
    for e in esc.eventos:
        assert isinstance(e, Evento) and e.descripcion
        assert (e.enviada is not None) == (e.tipo is TipoEvento.DATOS)
    estados = [(e.seq, e.estado) for e in esc.eventos if e.tipo is TipoEvento.DATOS]
    assert (3, Estado.DANADA) in estados and (4, Estado.PERDIDA) in estados
    assert (5, Estado.DESCARTADA) in estados
    assert _evento(esc, 7).estado is Estado.DANADA and _evento(esc, 7).seq == 3
    assert _evento(esc, 12).tipo is TipoEvento.ACK and _evento(esc, 12).seq == 3
    nak = [e for e in esc.eventos if e.tipo is TipoEvento.NAK]
    assert len(nak) == 1 and nak[0].seq == 3 and nak[0].direccion is Direccion.B_A


def test_tiempos_de_utp_a_100_m_salen_del_repo(esc):
    medio = MEDIOS["par_trenzado_utp"]
    largo_datos = len(armar_trama(0, TipoTrama.DATOS, esc.fragmentos[0], "crc"))
    largo_ack = len(armar_trama(0, TipoTrama.ACK, b"", "crc"))
    tp = medio.retardo_propagacion_s(100)
    tf = medio.tiempo_transmision_s(largo_datos)
    ta = medio.tiempo_transmision_s(largo_ack)
    tm = E.tiempos(esc)
    assert tm.tp == pytest.approx(tp) and tm.ta == pytest.approx(ta)
    d0 = _evento(esc, 1)
    assert d0.t == pytest.approx(tf + tp) and d0.t_salida == 0
    assert _evento(esc, 2).t == pytest.approx(tf + tp + ta + tp)
    assert _evento(esc, 3).t_salida == pytest.approx(tf)       # ranuras seguidas


def test_tramas_demo_son_las_del_repo(esc):
    for e in esc.eventos:
        if e.tipo is TipoEvento.DATOS:
            assert e.enviada == armar_trama(e.seq, TipoTrama.DATOS, esc.fragmentos[e.seq], "crc")
            ok = e.estado in (Estado.OK, Estado.DESCARTADA)
            assert (leer_trama(e.recibida, "crc") is not None) == ok if e.recibida else True
    malo = _evento(esc, 7)
    assert malo.enviada != malo.recibida and leer_trama(malo.recibida, "crc") is None
    assert "8 bits invertidos" in malo.descripcion and "CRC no coincide" in malo.descripcion
    assert _evento(esc, 9).recibida is None                    # la perdida no llega


def test_la_trama_3_del_enlace_coincide_con_la_de_senal_y_errores(esc):
    escena = demo.escena_demo(_params())
    malo = _evento(esc, 7)
    assert (escena.enviada, escena.recibida) == (malo.enviada, malo.recibida)


# --------------------------------------------------------------------- estado en un instante

def test_estado_en_el_evento_12(esc):
    t = _evento(esc, 12).t
    assert E.indice_evento(esc, t) == 12
    c = E.cifras(esc, t)
    assert (c.enviadas, c.utiles, c.total, c.retrans) == (9, 4, 8, 3)
    assert (c.danadas, c.perdidas) == (1, 1)
    assert c.eficiencia == pytest.approx(4 / 9)
    assert E.texto_errores(c) == "Errores: 1 dañada y 1 perdida"
    assert E.estados_fragmentos(esc, t) == ["confirmada"] * 4 + ["en vuelo"] * 2 + \
        ["sin enviar"] * 2
    assert E.ventana_emisor(esc, t) == (4, 7)
    assert E.bytes_en_b(esc, t) == (48, 4)
    grupo = E.grupo_reenvio(esc, t)
    assert [g.seq for g in grupo] == [3, 4, 5]
    assert E.frase_reenvio([3, 4, 5]) == "Reenvío de 3, 4 y 5"
    assert "ACK 3" in E.texto_evento(esc, 12) and "4–7" in E.texto_evento(esc, 12)


def test_estado_al_inicio_y_al_final(esc):
    assert E.indice_evento(esc, 0) == 0
    c0 = E.cifras(esc, 0)
    assert c0.enviadas == 1 and c0.utiles == 0 and E.texto_errores(c0) == "Errores: ninguno"
    fin = esc.eventos[-1].t
    assert E.indice_evento(esc, fin) == 20
    assert set(E.estados_fragmentos(esc, fin)) == {"confirmada"}
    assert E.bytes_en_b(esc, fin) == (90, None)


def test_confirmacion_individual_fuera_de_retroceda_n(esc):
    esc2 = Escenario(esc.eventos, esc.mensaje, esc.fragmento, esc.deteccion,
                     "rechazo_selectivo", esc.ventana, esc.medio, esc.distancia_m)
    t = _evento(esc, 12).t
    assert E.confirmadas(esc, t) == {0, 1, 2, 3}
    assert E.confirmadas(esc2, t) == {0, 1, 2, 3}      # aquí los ACK 0..3 existen uno a uno
    solo3 = Escenario([e for e in esc.eventos if not (e.tipo is TipoEvento.ACK and e.seq < 3)],
                      esc.mensaje, esc.fragmento, esc.deteccion, "rechazo_selectivo",
                      esc.ventana, esc.medio, esc.distancia_m)
    assert E.confirmadas(solo3, t) == {3}


# --------------------------------------------------------------------- enlace a "Señal y errores"

def test_enlace_a_la_senal_abre_el_primer_envio_danado(esc):
    i = E.evento_para_senal(esc, 12)                   # ACK 3 -> trama 3
    assert i == 6                                       # el evento 7
    escena = E.escena_de_evento(esc, i)
    assert escena.seq == 3 and escena.primer_envio and escena.evento == (7, 20)
    assert escena.enviada != escena.recibida and escena.medio == "par_trenzado_utp"
    assert escena.t_salida_s == pytest.approx(_evento(esc, 7).t_salida)
    assert len(escena.volteados) == 8


def test_enlace_a_la_senal_sin_tramas_recibidas(esc):
    assert E.evento_para_senal(esc, 0) is None
    assert E.evento_para_senal(esc, 9) is None          # la 4 se perdió: no hay señal que ver
    i = E.evento_para_senal(esc, 11)                    # la 3 reenviada, pero el 1.º envío dañado manda
    assert i == 6
    i = E.evento_para_senal(esc, 13)                    # trama 4 reenviada y recibida
    assert esc.eventos[i].seq == 4 and not E.escena_de_evento(esc, i).primer_envio


# --------------------------------------------------------------------- aviso por parámetros

def test_diferencias_con_la_demo():
    assert demo.diferencias_con_demo(_params()) == []
    assert demo.diferencias_con_demo(_params(medio="fibra_monomodo")) == ["medio"]
    assert demo.diferencias_con_demo(_params(distancia_m=500.0)) == ["medio"]
    assert demo.diferencias_con_demo(_params(sentido=Sentido.SEMIDUPLEX)) == ["sentido"]
    assert set(demo.diferencias_con_demo(
        _params(arq="pare_espera", ventana=2, fragmento=20, deteccion="lrc", mensaje="x"))) \
        == {"ARQ", "ventana", "fragmento", "detección", "mensaje"}


# --------------------------------------------------------------------- distancia de Hamming

def test_distancia_de_hamming_pendiente_si_no_existe(monkeypatch):
    monkeypatch.delattr(hamming, "distancia_hamming", raising=False)
    assert errores.distancia_hamming(b"\x00", b"\xff") is None


def test_distancia_de_hamming_se_usa_si_existe(monkeypatch):
    def fake(a: bytes, b: bytes) -> int:
        return sum((x ^ y).bit_count() for x, y in zip(a, b))

    monkeypatch.setattr(hamming, "distancia_hamming", fake, raising=False)
    esc = demo.escena_demo(_params())
    assert errores.distancia_hamming(esc.enviada, esc.recibida) == 8
    assert errores.distancia_hamming(b"\x00", b"\xff") == 8


# --------------------------------------------------------------------- pestaña (Tk), sin reloj real

def test_pestana_enlace_reproduce_pausa_y_salta_entre_eventos(app, reloj, paso, usar_reloj):
    pg = app.enlace
    usar_reloj(pg)
    pg.reiniciar()
    pg.rep.cancelar()
    pg.rep.duracion = 10.0                              # 1 s falso = 10 % del recorrido

    paso(pg, 1.0)
    assert pg.rep.progreso == pytest.approx(0.1)
    assert pg.cursor == pytest.approx(0.1 * pg.t_total)
    paso(pg, 1.0)
    assert pg.rep.progreso == pytest.approx(0.2)

    pg._alternar()                                      # pausar congela
    assert not pg.rep.reproduciendo
    congelado = pg.cursor
    paso(pg, 50.0)                                      # pasa mucho tiempo y no avanza
    assert pg.cursor == congelado

    pg._alternar()                                      # reanudar: no salta el tiempo pausado
    assert pg.rep.reproduciendo
    pg.rep.cancelar()
    paso(pg, 2.0)
    assert pg.rep.progreso == pytest.approx(0.4)

    paso(pg, 100.0)                                     # llega al final y se detiene
    assert pg.rep.progreso == 1.0 and not pg.rep.reproduciendo
    assert E.indice_evento(pg.esc, pg.cursor) == 20

    pg._saltar(-1)                                      # evento anterior (19), en pausa
    assert E.indice_evento(pg.esc, pg.cursor) == 19 and not pg.rep.reproduciendo
    for _ in range(30):
        pg._saltar(-1)
    assert E.indice_evento(pg.esc, pg.cursor) == 0 and pg.cursor == 0
    pg._saltar(1)
    assert E.indice_evento(pg.esc, pg.cursor) == 1
    assert pg.cursor == pytest.approx(pg.esc.eventos[0].t)

    app.reiniciar()                                     # "Reiniciar transmisión"
    pg.rep.cancelar()
    assert pg.rep.reproduciendo and pg.rep.progreso == 0.0
