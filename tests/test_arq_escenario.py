"""``arq.simular``: el Escenario que entrega cumple el formato de eventos.py.

La simulación es en tiempo virtual y con semilla, así que las pruebas son exactas y rápidas.
"""

import subprocess
import sys

import pytest

import importlib

from tele_ir_link import arq
from tele_ir_link.arq import (MODOS, NIVELES_RUIDO, EnlaceCaido, Estadisticas, simular)
from tele_ir_link.canal import MEDIOS, ConfigRuido, Sentido
from tele_ir_link.eventos import Direccion, Escenario, Estado, Evento, TipoEvento
from tele_ir_link.tramas import TipoTrama, armar_trama, leer_trama

MENSAJE = b"Hola desde el simulador de enlace de datos de TELE U2, este es un mensaje de prueba."
EPS = 1e-15
RUIDOSO = ConfigRuido(prob_bit=0.002, prob_rafaga=0.10, prob_perdida=0.05)
SENTIDOS_CON_RETORNO = (Sentido.DUPLEX, Sentido.SEMIDUPLEX)


def _simular(modo="retroceda_n", ruido=None, semilla=1, **kw):
    kw.setdefault("tam_fragmento", 12)
    return simular(MENSAJE, modo, "crc", ruido, semilla, **kw)


# --------------------------------------------------------------- formato del escenario

@pytest.mark.parametrize("sentido", SENTIDOS_CON_RETORNO)
@pytest.mark.parametrize("modo", MODOS)
@pytest.mark.parametrize("semilla", range(6))
def test_el_escenario_cumple_el_formato(modo, sentido, semilla):
    recibido, stats, esc = _simular(modo, RUIDOSO, semilla, sentido=sentido)
    assert isinstance(esc, Escenario) and isinstance(stats, Estadisticas)
    assert recibido == MENSAJE   # CRC-16 detecta todo lo que el ruido hace aquí

    # contexto
    assert esc.mensaje == MENSAJE and esc.fragmento == 12 and esc.deteccion == "crc"
    assert esc.modo == modo and esc.medio in MEDIOS and not esc.es_demo
    assert esc.ventana == (1 if modo == "pare_espera" else arq.VENTANA)
    assert esc.total == 7 and b"".join(esc.fragmentos) == MENSAJE

    # una sola lista ordenada por t
    ts = [e.t for e in esc.eventos]
    assert ts == sorted(ts)
    assert all(isinstance(e, Evento) for e in esc.eventos)

    ack_len = len(armar_trama(0, TipoTrama.ACK, b"", "crc"))
    for e in esc.eventos:
        assert 0 <= e.seq < esc.total
        assert e.t_salida <= e.t + EPS
        assert e.descripcion
        if e.tipo is TipoEvento.DATOS:
            assert e.direccion is Direccion.A_B
            trama = armar_trama(e.seq, TipoTrama.DATOS, esc.fragmentos[e.seq], "crc")
            assert e.enviada == trama                       # bytes tal como salieron de A
            if e.estado is Estado.PERDIDA:
                assert e.recibida is None                   # no llegó
            elif e.estado is Estado.DANADA:
                assert e.recibida is not None and e.recibida != e.enviada
                assert leer_trama(e.recibida, "crc") is None    # el CRC lo detecta
            else:
                assert e.estado in (Estado.OK, Estado.DESCARTADA)
                assert e.recibida == e.enviada
        elif e.tipo is TipoEvento.TEMPORIZADOR:
            assert e.direccion is Direccion.A_B and e.t == e.t_salida
            assert e.estado is Estado.OK
            assert e.enviada is None and e.recibida is None
        else:
            assert e.tipo in (TipoEvento.ACK, TipoEvento.NAK)
            assert e.direccion is Direccion.B_A
            assert e.estado in (Estado.OK, Estado.DANADA, Estado.PERDIDA)
            tipo = TipoTrama.ACK if e.tipo is TipoEvento.ACK else TipoTrama.NACK
            assert e.enviada == armar_trama(e.seq, tipo, b"", "crc")   # como salió de B
            assert len(e.enviada) == ack_len
            if e.estado is Estado.PERDIDA:
                assert e.recibida is None
            elif e.estado is Estado.DANADA:
                assert e.recibida != e.enviada and leer_trama(e.recibida, "crc") is None
            else:
                assert e.recibida == e.enviada
            assert e.t_salida >= 0


@pytest.mark.parametrize("modo", MODOS)
def test_los_reenvios_salen_despues_del_temporizador(modo):
    for semilla in range(30):
        _, _, esc = _simular(modo, ConfigRuido(prob_perdida=0.3), semilla=semilla)
        temporizadores = [e for e in esc.eventos if e.tipo is TipoEvento.TEMPORIZADOR]
        if temporizadores:
            break
    assert temporizadores
    datos = [e for e in esc.eventos if e.tipo is TipoEvento.DATOS]
    for tmr in temporizadores:
        reenvios = [d for d in datos if d.seq == tmr.seq and d.t_salida >= tmr.t - EPS]
        assert reenvios, f"el temporizador de la trama {tmr.seq} no produjo reenvío"


@pytest.mark.parametrize("modo", MODOS)
def test_perdida_no_genera_ack_ni_nak(modo):
    _, _, esc = _simular(modo, ConfigRuido(prob_perdida=0.3), semilla=3)
    perdidas = [e for e in esc.eventos if e.tipo is TipoEvento.DATOS and e.estado is Estado.PERDIDA]
    assert perdidas
    for p in perdidas:
        # ninguna respuesta sale de B justo cuando esa trama habría llegado
        assert not [e for e in esc.eventos if e.direccion is Direccion.B_A
                    and abs(e.t_salida - p.t) < EPS]


# ------------------------------------------------------------- sin ruido y tiempos

@pytest.mark.parametrize("sentido", SENTIDOS_CON_RETORNO)
@pytest.mark.parametrize("modo", MODOS)
@pytest.mark.parametrize("medio", list(MEDIOS))
def test_sin_ruido_no_hay_temporizadores_ni_reenvios(modo, sentido, medio):
    # incluso en el satélite (0.24 s de ida) y en semidúplex el temporizador no vence antes
    # de tiempo. El medio trae ruido propio (ráfagas), así que se toma una semilla sin fallas.
    recibido, stats, esc = None, None, None
    for semilla in range(50):
        try:
            recibido, stats, esc = _simular(modo, None, semilla, sentido=sentido, medio=medio)
        except ConnectionError:
            continue
        if stats.retransmisiones == 0:
            break
    assert recibido == MENSAJE
    assert stats.timeouts == 0 and stats.retransmisiones == 0 and stats.eficiencia == 1.0
    assert not [e for e in esc.eventos if e.tipo is TipoEvento.TEMPORIZADOR]
    assert {e.estado for e in esc.eventos} == {Estado.OK}


def test_los_tiempos_salen_de_medio():
    medio = MEDIOS["par_trenzado_utp"]
    ruido = ConfigRuido()
    for semilla in range(50):                       # una corrida sin las ráfagas del UTP
        _, stats, esc = _simular("pare_espera", ruido, semilla, distancia_m=100.0)
        if stats.retransmisiones == 0:
            break
    tr = armar_trama(0, TipoTrama.DATOS, esc.fragmentos[0], "crc")
    ack = armar_trama(0, TipoTrama.ACK, b"", "crc")
    tp = medio.retardo_propagacion_s(100.0)
    datos, resp = esc.eventos[0], esc.eventos[1]
    assert datos.t_salida == 0.0
    assert datos.t == pytest.approx(medio.tiempo_transmision_s(len(tr)) + tp)
    assert resp.tipo is TipoEvento.ACK and resp.t_salida == pytest.approx(datos.t)
    assert resp.t == pytest.approx(datos.t + medio.tiempo_transmision_s(len(ack)) + tp)
    # pare y espera: la trama siguiente sale cuando llega el ACK
    assert esc.eventos[2].t_salida == pytest.approx(resp.t)


def test_el_temporizador_es_ida_y_vuelta_mas_margen():
    medio = MEDIOS["par_trenzado_utp"]
    esc = None
    for semilla in range(50):
        _, _, esc = _simular("pare_espera", ConfigRuido(prob_perdida=0.5), semilla,
                             distancia_m=100.0, margen_s=1e-6)
        if any(e.tipo is TipoEvento.TEMPORIZADOR for e in esc.eventos):
            break
    tmr = next(e for e in esc.eventos if e.tipo is TipoEvento.TEMPORIZADOR)
    envio = next(e for e in esc.eventos if e.tipo is TipoEvento.DATOS and e.seq == tmr.seq)
    tf = medio.tiempo_transmision_s(len(envio.enviada))
    ack = medio.tiempo_transmision_s(len(armar_trama(0, TipoTrama.ACK, b"", "crc")))
    esperado = envio.t_salida + tf + 2 * medio.retardo_propagacion_s(100.0) + ack + 1e-6
    assert tmr.t == pytest.approx(esperado)


def test_distancia_cambia_los_tiempos():
    cerca = _simular("pare_espera", ConfigRuido(), 0, medio="fibra_monomodo", distancia_m=100.0)
    lejos = _simular("pare_espera", ConfigRuido(), 0, medio="fibra_monomodo", distancia_m=20_000.0)
    assert lejos[2].eventos[0].t > cerca[2].eventos[0].t
    assert lejos[2].distancia_m == 20_000.0 and cerca[2].medio == "fibra_monomodo"


# ----------------------------------------------------- ACK acumulativo vs. individual

def _perder_primer_ack(monkeypatch):
    perdido = []

    def por_canal(origen, destino, trama):
        origen.enviar(trama)
        recibida = destino.recibir(0.0)
        if origen._lado == "b" and not perdido:
            perdido.append(trama)
            return None
        return recibida

    monkeypatch.setattr(arq._Simulador, "_por_canal", staticmethod(por_canal))


def test_retroceda_n_el_ack_es_acumulativo(monkeypatch):
    _perder_primer_ack(monkeypatch)
    _, stats, esc = _simular("retroceda_n", ConfigRuido(), 0, medio="fibra_multimodo")
    perdido = [e for e in esc.eventos if e.tipo is TipoEvento.ACK and e.estado is Estado.PERDIDA]
    assert [e.seq for e in perdido] == [0]
    # el ACK de la 1 confirma también la 0: no hace falta reenviar ni vence ningún temporizador
    assert stats.retransmisiones == 0 and stats.timeouts == 0


@pytest.mark.parametrize("modo", ("rechazo_selectivo", "pare_espera"))
def test_los_demas_modos_confirman_de_forma_individual(monkeypatch, modo):
    _perder_primer_ack(monkeypatch)
    recibido, stats, esc = _simular(modo, ConfigRuido(), 0, medio="fibra_multimodo")
    assert recibido == MENSAJE
    assert stats.timeouts == 1 and stats.retransmisiones == 1       # solo la 0 se reenvía
    assert [e.seq for e in esc.eventos if e.tipo is TipoEvento.TEMPORIZADOR] == [0]
    assert [e.seq for e in esc.eventos
            if e.tipo is TipoEvento.DATOS and e.estado is Estado.DESCARTADA] == [0]


# ------------------------------------------------------------------ simplex / semidúplex

@pytest.mark.parametrize("modo", MODOS)
def test_simplex_no_hay_respuestas_ni_reenvios(modo):
    recibido, stats, esc = _simular(modo, RUIDOSO, 4, sentido=Sentido.SIMPLEX)
    assert esc.eventos and all(e.tipo is TipoEvento.DATOS for e in esc.eventos)
    assert all(e.direccion is Direccion.A_B for e in esc.eventos)
    assert stats.retransmisiones == 0 and stats.timeouts == 0
    assert stats.tramas_enviadas == esc.total == len(esc.eventos) == 7
    malas = [e for e in esc.eventos if e.estado is not Estado.OK]
    assert malas and len(recibido) < len(MENSAJE)        # lo perdido o dañado no se recupera


def test_simplex_sin_ruido_llega_completo():
    for semilla in range(50):
        recibido, stats, esc = _simular("retroceda_n", ConfigRuido(), semilla,
                                        sentido=Sentido.SIMPLEX, medio="fibra_multimodo")
        assert recibido == MENSAJE and {e.estado for e in esc.eventos} == {Estado.OK}
        break
    # las tramas salen una tras otra, sin esperar nada
    salidas = [e.t_salida for e in esc.eventos]
    tf = MEDIOS["fibra_multimodo"].tiempo_transmision_s(len(esc.eventos[0].enviada))
    assert salidas[1] == pytest.approx(tf)


def _intervalos(esc):
    """(inicio, fin, dirección) de cada transmisión del escenario."""
    medio = MEDIOS[esc.medio]
    res = []
    for e in esc.eventos:
        if e.tipo is TipoEvento.TEMPORIZADOR:
            continue
        n = (len(e.enviada) if e.tipo is TipoEvento.DATOS
             else len(armar_trama(0, TipoTrama.ACK, b"", esc.deteccion)))
        res.append((e.t_salida, e.t_salida + medio.tiempo_transmision_s(n), e.direccion))
    return res


def _se_traslapan(esc):
    ivs = _intervalos(esc)
    return any(a[2] is not b[2] and a[0] < b[1] - EPS and b[0] < a[1] - EPS
               for i, a in enumerate(ivs) for b in ivs[i + 1:])


# distancia corta y ventana grande: B responde mientras A todavía está transmitiendo
CORTO = dict(medio="fibra_multimodo", distancia_m=10.0, ventana=16, tam_fragmento=32)


@pytest.mark.parametrize("modo", ("retroceda_n", "rechazo_selectivo"))
def test_semiduplex_a_y_b_no_transmiten_al_mismo_tiempo(modo):
    _, _, semi = simular(MENSAJE * 4, modo, "crc", RUIDOSO, 5, sentido=Sentido.SEMIDUPLEX, **CORTO)
    assert not _se_traslapan(semi)
    for semilla in range(6):
        _, _, semi = _simular(modo, RUIDOSO, semilla, sentido=Sentido.SEMIDUPLEX)
        assert not _se_traslapan(semi)


def test_duplex_si_transmiten_a_la_vez_y_semiduplex_tarda_mas():
    res = {}
    for sentido in SENTIDOS_CON_RETORNO:
        for semilla in range(100):
            _, stats, esc = simular(MENSAJE * 4, "rechazo_selectivo", "crc", ConfigRuido(), semilla,
                                    sentido=sentido, **CORTO)
            if stats.retransmisiones == 0:
                break
        res[sentido] = esc
    assert _se_traslapan(res[Sentido.DUPLEX])
    assert not _se_traslapan(res[Sentido.SEMIDUPLEX])
    assert res[Sentido.SEMIDUPLEX].eventos[-1].t > res[Sentido.DUPLEX].eventos[-1].t


# ------------------------------------------------------------------------ otros casos

@pytest.mark.parametrize("modo", MODOS)
def test_misma_semilla_mismos_eventos(modo):
    a = _simular(modo, RUIDOSO, 9)
    b = _simular(modo, RUIDOSO, 9)
    assert a[2].eventos == b[2].eventos and a[0] == b[0] and a[1] == b[1]
    c = _simular(modo, RUIDOSO, 10)
    assert c[2].eventos != a[2].eventos


@pytest.mark.parametrize("modo", MODOS)
def test_las_estadisticas_cuadran_con_los_eventos(modo):
    _, stats, esc = _simular(modo, RUIDOSO, 7)
    datos = [e for e in esc.eventos if e.tipo is TipoEvento.DATOS]
    assert stats.tramas_enviadas == len(datos)
    assert stats.timeouts == sum(1 for e in esc.eventos if e.tipo is TipoEvento.TEMPORIZADOR)
    assert stats.tramas_utiles == esc.total
    assert stats.retransmisiones == len(datos) - len({e.seq for e in datos})
    # con CRC se detecta todo: errores_detectados son solo tramas de DATOS, sin ACK/NAK
    assert stats.errores_detectados == sum(1 for e in datos if e.estado is Estado.DANADA)
    respuestas = [e for e in esc.eventos if e.tipo in (TipoEvento.ACK, TipoEvento.NAK)]
    assert stats.respuestas_danadas == sum(1 for e in respuestas if e.estado is Estado.DANADA)
    # una trama corregida es una trama dañada o perdida: nunca hay más que tramas afectadas
    afectadas = {e.seq for e in datos if e.estado in (Estado.DANADA, Estado.PERDIDA)}
    assert stats.errores_corregidos <= len(afectadas)
    assert stats.errores_corregidos <= stats.retransmisiones


@pytest.mark.parametrize("modo", MODOS)
def test_mas_de_256_tramas_reusa_los_numeros_de_secuencia(modo):
    mensaje = bytes(range(256)) * 40            # 320 tramas de 32 bytes
    recibido, _, esc = simular(mensaje, modo, "crc", ConfigRuido(prob_perdida=0.02), 1,
                               medio="fibra_multimodo")
    assert recibido == mensaje and esc.total == 320
    assert max(e.seq for e in esc.eventos) == 319


@pytest.mark.parametrize("modo", MODOS)
def test_mensaje_vacio(modo):
    recibido, stats, esc = simular(b"", modo, "crc")
    assert recibido == b"" and esc.eventos == [] and stats.tramas_enviadas == 0


@pytest.mark.parametrize("metodo", ["ninguno", "vrc", "lrc", "crc"])
@pytest.mark.parametrize("modo", MODOS)
def test_funciona_con_cada_metodo_de_deteccion(modo, metodo):
    recibido, _, esc = simular(MENSAJE, modo, metodo, NIVELES_RUIDO["bajo"], 1, tam_fragmento=12)
    assert esc.deteccion == metodo and esc.eventos
    if metodo == "crc":
        assert recibido == MENSAJE


def test_enlace_caido_conserva_lo_ocurrido():
    with pytest.raises(EnlaceCaido) as info:
        simular(MENSAJE, "retroceda_n", "crc", ConfigRuido(prob_perdida=1.0), 1,
                max_reintentos=3)
    assert isinstance(info.value, ConnectionError)
    assert info.value.stats.timeouts > 0 and info.value.escenario.eventos


def test_parametros_invalidos():
    with pytest.raises(ValueError):
        simular(MENSAJE, "no_existe", "crc")
    with pytest.raises(ValueError):
        simular(MENSAJE, "rechazo_selectivo", "crc", ventana=129)
    with pytest.raises(ValueError):
        simular(MENSAJE, "pare_espera", "crc", medio="telepatia")
    with pytest.raises(ValueError):
        simular(MENSAJE, "pare_espera", "crc", tam_fragmento=0)


# ------------------------------------------------------------ módulo (importaciones)

def test_niveles_de_ruido_viven_en_arq():
    assert list(NIVELES_RUIDO) == ["sin ruido", "bajo", "medio", "alto"]
    assert importlib.import_module("tele_ir_link.main").NIVELES_RUIDO is NIVELES_RUIDO


def test_arq_no_importa_nada_de_ui():
    codigo = ("import sys, tele_ir_link.arq, tele_ir_link.experimentos; "
              "malos = [m for m in sys.modules if m.startswith('tele_ir_link.ui')]; "
              "sys.exit(1 if malos else 0)")
    assert subprocess.run([sys.executable, "-I", "-c", codigo]).returncode == 0


# --------------------------------------- qué reenvía cada variante (fallas dirigidas)

def _fallar_primera_de_datos(monkeypatch, como):
    """Hace que la primera trama de DATOS que sale de A se pierda ("perder") o se dañe ("danar")."""
    hecho = []

    def por_canal(origen, destino, trama):
        origen.enviar(trama)
        recibida = destino.recibir(0.0)
        if origen._lado == "a" and not hecho:
            hecho.append(trama)
            if como == "perder":
                return None
            sucia = bytearray(recibida)
            sucia[5] ^= 0x01                       # un bit de los datos
            return bytes(sucia)
        return recibida

    monkeypatch.setattr(arq._Simulador, "_por_canal", staticmethod(por_canal))


def _salidas(esc, desde_t):
    return [e.seq for e in esc.eventos if e.tipo is TipoEvento.DATOS and e.t_salida >= desde_t - EPS]


def test_retroceda_n_reenvia_desde_la_base(monkeypatch):
    _fallar_primera_de_datos(monkeypatch, "perder")
    recibido, stats, esc = _simular("retroceda_n", ConfigRuido(), 0, medio="fibra_multimodo")
    assert recibido == MENSAJE
    tmr = [e for e in esc.eventos if e.tipo is TipoEvento.TEMPORIZADOR]
    assert [e.seq for e in tmr] == [0]                          # basta el temporizador de la base
    assert _salidas(esc, tmr[0].t)[:4] == [0, 1, 2, 3]          # reenvía toda la ventana
    assert stats.retransmisiones == 4 and stats.timeouts == 1
    # 1, 2 y 3 llegaron antes de tiempo (B espera la 0): se descartan y no hay ACK
    previas = [e for e in esc.eventos if e.tipo is TipoEvento.DATOS and e.seq in (1, 2, 3)
               and e.t < tmr[0].t]
    assert [e.estado for e in previas] == [Estado.DESCARTADA] * 3


def test_rechazo_selectivo_reenvia_solo_la_perdida(monkeypatch):
    _fallar_primera_de_datos(monkeypatch, "perder")
    recibido, stats, esc = _simular("rechazo_selectivo", ConfigRuido(), 0, medio="fibra_multimodo")
    assert recibido == MENSAJE
    assert stats.retransmisiones == 1 and stats.timeouts == 1
    assert [e.seq for e in esc.eventos if e.tipo is TipoEvento.TEMPORIZADOR] == [0]
    reenvios = [e.seq for e in esc.eventos if e.tipo is TipoEvento.DATOS
                and e.seq == 0 and e.estado is not Estado.PERDIDA]
    assert reenvios == [0]
    # 1, 2 y 3 sí se aceptan (B las guarda) y se confirman una por una
    guardadas = [e for e in esc.eventos if e.tipo is TipoEvento.DATOS and e.seq in (1, 2, 3)
                 and e.t_salida < 4 * MEDIOS["fibra_multimodo"].tiempo_transmision_s(18)]
    assert guardadas and all(e.estado is Estado.OK for e in guardadas)


@pytest.mark.parametrize("modo", MODOS)
def test_trama_danada_se_pide_con_nak_sin_esperar_el_temporizador(monkeypatch, modo):
    _fallar_primera_de_datos(monkeypatch, "danar")
    recibido, stats, esc = _simular(modo, ConfigRuido(), 0, medio="fibra_multimodo")
    assert recibido == MENSAJE
    danada = next(e for e in esc.eventos if e.estado is Estado.DANADA)
    assert danada.seq == 0 and leer_trama(danada.recibida, "crc") is None
    nak = next(e for e in esc.eventos if e.tipo is TipoEvento.NAK)
    assert nak.seq == 0 and nak.estado is Estado.OK and nak.t_salida == pytest.approx(danada.t)
    assert stats.timeouts == 0 and stats.errores_detectados == 1
    assert stats.respuestas_danadas == 0 and stats.errores_corregidos == 1
    # el reenvío sale cuando llega el NAK
    reenvio = next(e for e in esc.eventos if e.tipo is TipoEvento.DATOS and e.seq == 0
                   and e.estado is Estado.OK)
    assert reenvio.t_salida >= nak.t - EPS


def test_semiduplex_sin_ruido_no_hay_temporizadores_con_ventana_grande():
    # el margen crece con la ventana: la respuesta espera detrás de las tramas de la ventana
    for modo in ("retroceda_n", "rechazo_selectivo"):
        _, stats, _ = simular(MENSAJE * 4, modo, "crc", ConfigRuido(), 0,
                              sentido=Sentido.SEMIDUPLEX, **{**CORTO, "ventana": 64})
        assert stats.timeouts == 0 and stats.retransmisiones == 0


# ------------------------------- qué cuentan errores_corregidos y errores_detectados

def _fallar_respuesta(monkeypatch, n, como, tambien_datos=None):
    """Pierde ("perder") o daña ("danar") la n-ésima respuesta de B; ``tambien_datos`` = (m, como)
    hace lo mismo con la m-ésima trama de DATOS de A."""
    visto = {"a": 0, "b": 0}

    def por_canal(origen, destino, trama):
        origen.enviar(trama)
        recibida = destino.recibir(0.0)
        visto[origen._lado] += 1
        objetivo = (n, como) if origen._lado == "b" else tambien_datos
        if objetivo and visto[origen._lado] == objetivo[0]:
            if objetivo[1] == "perder":
                return None
            sucia = bytearray(recibida)
            sucia[5 if origen._lado == "a" else 0] ^= 0x01
            return bytes(sucia)
        return recibida

    monkeypatch.setattr(arq._Simulador, "_por_canal", staticmethod(por_canal))


@pytest.mark.parametrize("modo", MODOS)
def test_un_ack_perdido_no_cuenta_como_error_corregido(monkeypatch, modo):
    _fallar_respuesta(monkeypatch, 1, "perder")
    recibido, stats, esc = _simular(modo, ConfigRuido(), 0, medio="fibra_multimodo")
    assert recibido == MENSAJE
    # ninguna trama de DATOS se dañó ni se perdió, aunque pare y espera y rechazo selectivo
    # reenvían por el temporizador y retroceda N reenvía tramas sanas
    assert stats.errores_corregidos == 0
    assert stats.errores_detectados == 0 and stats.respuestas_danadas == 0


@pytest.mark.parametrize("modo", MODOS)
def test_un_ack_danado_es_respuesta_danada_no_error_detectado(monkeypatch, modo):
    _fallar_respuesta(monkeypatch, 1, "danar")
    recibido, stats, _ = _simular(modo, ConfigRuido(), 0, medio="fibra_multimodo")
    assert recibido == MENSAJE
    assert stats.respuestas_danadas == 1
    assert stats.errores_detectados == 0 and stats.errores_corregidos == 0


@pytest.mark.parametrize("modo", MODOS)
def test_perdida_o_dano_de_una_trama_cuenta_una_sola_correccion(monkeypatch, modo):
    # retroceda N reenvía 4 tramas (3 sanas) pero solo la 0 estaba mala
    for como in ("perder", "danar"):
        _fallar_primera_de_datos(monkeypatch, como)
        recibido, stats, _ = _simular(modo, ConfigRuido(), 0, medio="fibra_multimodo")
        assert recibido == MENSAJE
        assert stats.errores_corregidos == 1
        assert stats.errores_detectados == (1 if como == "danar" else 0)
        if modo == "retroceda_n":
            assert stats.retransmisiones == 4


def test_un_reenvio_danado_de_una_trama_ya_entregada_no_cuenta(monkeypatch):
    # pare y espera: se pierde el ACK de la 0, B ya la tiene; su reenvío llega dañado
    _fallar_respuesta(monkeypatch, 1, "perder", tambien_datos=(2, "danar"))
    recibido, stats, _ = _simular("pare_espera", ConfigRuido(), 0, medio="fibra_multimodo")
    assert recibido == MENSAJE
    assert stats.errores_detectados == 1 and stats.errores_corregidos == 0


def test_en_simplex_no_se_corrige_nada():
    for semilla in range(5):
        recibido, stats, _ = _simular("pare_espera", RUIDOSO, semilla, sentido=Sentido.SIMPLEX)
        assert stats.errores_corregidos == 0 and stats.retransmisiones == 0
        assert stats.respuestas_danadas == 0


def test_una_danada_sin_detectar_no_cuenta_como_corregida():
    # sin verificación nada se detecta: lo dañado se entrega mal y no está "corregido"
    for semilla in range(10):
        recibido, stats, _ = simular(MENSAJE, "retroceda_n", "ninguno", RUIDOSO, semilla,
                                     tam_fragmento=12)
        assert stats.errores_detectados == 0
        if recibido != MENSAJE:
            return
    pytest.fail("con ese ruido alguna corrida debía entregar el mensaje alterado")


# ---------------------------------------------------------------------- tiempo total

@pytest.mark.parametrize("modo", MODOS)
def test_tiempo_total_es_cuando_llega_el_ultimo_ack(modo):
    _, stats, esc = _simular(modo, ConfigRuido(), 0, medio="fibra_multimodo")
    acks = [e.t for e in esc.eventos if e.tipo is TipoEvento.ACK]
    assert stats.tiempo_total_s == pytest.approx(max(acks))
    _, stats, esc = _simular(modo, RUIDOSO, 3)
    assert 0 < stats.tiempo_total_s <= esc.eventos[-1].t


def test_pare_y_espera_es_el_mas_lento_aunque_su_eficiencia_sea_igual():
    t = {m: _simular(m, ConfigRuido(), 0, medio="fibra_monomodo")[1] for m in MODOS}
    assert all(s.eficiencia == 1.0 for s in t.values())
    assert t["pare_espera"].tiempo_total_s > 2 * t["retroceda_n"].tiempo_total_s
    assert t["pare_espera"].tiempo_total_s > 2 * t["rechazo_selectivo"].tiempo_total_s


def test_tiempo_total_en_simplex_es_la_llegada_de_la_ultima_trama():
    _, stats, esc = _simular("pare_espera", ConfigRuido(), 0, sentido=Sentido.SIMPLEX)
    assert stats.tiempo_total_s == pytest.approx(esc.eventos[-1].t)


# ------------------------------------------- lo que documenta arq.py (comportamientos)

def test_en_retroceda_n_un_nak_mueve_la_base(monkeypatch):
    # se pierde el ACK de la 0 y llega dañada la 1: el NAK de la 1 implica que la 0 llegó
    _fallar_respuesta(monkeypatch, 1, "perder", tambien_datos=(2, "danar"))
    recibido, stats, esc = _simular("retroceda_n", ConfigRuido(), 0, medio="fibra_multimodo")
    assert recibido == MENSAJE
    salidas_de_0 = [e for e in esc.eventos if e.tipo is TipoEvento.DATOS and e.seq == 0]
    assert len(salidas_de_0) == 1                      # la base pasó a 1: la 0 no se reenvía
    assert stats.timeouts == 0


def test_con_enlace_caido_el_ultimo_temporizador_no_reenvia():
    ruido = ConfigRuido(prob_perdida=1.0)
    with pytest.raises(EnlaceCaido) as caida:
        _simular("pare_espera", ruido, 0, max_reintentos=2)
    esc = caida.value.escenario
    ultimo = [e for e in esc.eventos if e.tipo is TipoEvento.TEMPORIZADOR][-1]
    assert "reenvía" in ultimo.descripcion
    assert not [e for e in esc.eventos if e.tipo is TipoEvento.DATOS
                and e.t_salida >= ultimo.t - EPS]       # pero ya no sale nada
    assert caida.value.stats.tiempo_total_s == pytest.approx(ultimo.t)


# --------------------------------------------------------------- alterar (daño elegido)

@pytest.mark.parametrize("modo", MODOS)
def test_alterar_ve_cada_trama_y_manda_sobre_lo_que_llega(modo):
    vistas = []

    def mirar(enviada, recibida):
        vistas.append((enviada, recibida))
        return recibida

    _, _, base = _simular(modo, RUIDOSO, 2)
    _, _, con = _simular(modo, RUIDOSO, 2, alterar=mirar)
    assert con.eventos == base.eventos                      # devolver lo mismo no cambia nada
    con_bytes = [e for e in con.eventos if e.enviada is not None]
    assert sorted(v[0] for v in vistas) == sorted(e.enviada for e in con_bytes)

    def perder_la_primera(enviada, recibida, hecho=[]):
        if not hecho and enviada[2] == TipoTrama.DATOS and enviada[1] == 1:
            hecho.append(True)
            return None
        return recibida

    recibido, stats, esc = _simular(modo, None, 1, alterar=perder_la_primera)
    primera = next(e for e in esc.eventos if e.tipo is TipoEvento.DATOS and e.seq == 1)
    assert primera.estado is Estado.PERDIDA and primera.recibida is None
    assert recibido == MENSAJE and stats.retransmisiones >= 1

