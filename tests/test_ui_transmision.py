"""La transmisión única: reloj, trama en foco, qué hace el receptor y los casos. Sin Tkinter."""

from dataclasses import replace

import pytest

from tele_ir_link.eventos import Direccion, Estado, Evento, TipoEvento
from tele_ir_link.tramas import TipoTrama, armar_trama
from tele_ir_link.ui import casos, senal, tira
from tele_ir_link.ui import parametros as P
from tele_ir_link.ui import transmision as T
from tele_ir_link.ui.escena import EscenaTrama
from tele_ir_link.ui.simulacion import SEMILLA, simular_parametros
from tele_ir_link.ui.tabs.comun_trama import de_la_trama
from tele_ir_link.ui.tabs.ruido import titular

MENSAJE = P.MENSAJE_DEFECTO.encode("utf-8")


def _p(**cambios):
    base = P.Parametros(P.MEDIO_SIMULACION, 100.0, P.SENTIDO, "medio",
                        P.config_de_ruido("blanco", "medio"), "crc", "retroceda_n", 4, 12,
                        P.MENSAJE_DEFECTO)
    return replace(base, **cambios)


def _cargada(**cambios):
    tr = T.Transmision()
    p = _p(**cambios)
    tr.cargar(simular_parametros(p, tr.semilla), p)
    return tr


def _k(tr, condicion):
    """Número del primer evento (base 1) que cumple la condición."""
    return next(i for i, e in enumerate(tr.eventos) if condicion(e)) + 1


# ------------------------------------------------------------------ una sola transmisión

def test_mismos_parametros_y_semilla_dan_lo_mismo_y_reiniciar_cambia_de_semilla():
    a, b = _cargada(), _cargada()
    assert a.semilla == SEMILLA and a.eventos == b.eventos
    assert a.nueva_semilla() == SEMILLA + 1
    a.cargar(simular_parametros(a.parametros, a.semilla), a.parametros)
    assert a.eventos != b.eventos and a.k == 0 and a.t == 0 and a.reproduciendo


def test_anterior_y_siguiente_van_de_evento_en_evento_aunque_coincidan_en_el_tiempo():
    tr = _cargada()
    ev = tr.eventos[3]
    juntos = [Evento(ev.t, ev.t, Direccion.A_B, TipoEvento.TEMPORIZADOR, 0, Estado.OK, "x")]
    tr.resultado.escenario.eventos[4:4] = juntos
    tr.ir_a(4)
    tr.siguiente()
    assert tr.k == 5 and tr.t == ev.t and not tr.reproduciendo
    tr.anterior()
    assert tr.k == 4 and tr.encabezado().startswith(f"Evento 4/{len(tr.eventos)}")


def test_el_reloj_avisa_de_cada_cambio():
    tr = T.Transmision()
    avisos = []
    tr.suscribir(avisos.append)
    tr.cargar(simular_parametros(_p(), tr.semilla), _p())
    assert avisos == [T.TRANSMISION]
    tr.avanzar(1e-9)
    assert avisos[-1] == T.TIEMPO
    tr.avanzar(tr.duracion_real)
    assert avisos[-2:] == [T.EVENTO, T.REPRODUCCION]
    assert tr.terminada and tr.k == len(tr.eventos) and not tr.reproduciendo
    avisos.clear()
    tr.avanzar(1.0)                                    # en pausa no pasa nada
    assert avisos == []
    tr.alternar()                                      # al final, repite desde el inicio
    assert tr.k == 0 and tr.reproduciendo


def test_el_barrido_va_de_un_evento_al_siguiente():
    tr = _cargada()
    hasta = tr.eventos[0].t
    tr.avanzar(tr.duracion_real * 0.25 * hasta / tr.total)
    assert tr.k == 0 and tr.progreso_evento == pytest.approx(0.25)
    tr.ir_a(1)                                         # saltando se ve completo
    assert tr.progreso_evento == 1.0


# ------------------------------------------------------------------ la trama en foco

def test_la_trama_en_foco_es_la_del_evento_si_lleva_bytes():
    tr = _cargada(caso=casos.RAFAGA)
    for k in range(1, len(tr.eventos) + 1):
        tr.ir_a(k)
        evento, foco = tr.eventos[k - 1], tr.foco()
        if evento.enviada is not None:                 # DATOS, ACK o NAK
            assert foco.indice == k - 1 and not foco.prestado
            assert foco.escena.enviada == evento.enviada
            assert foco.escena.recibida == evento.recibida
        else:
            assert foco.prestado and tr.eventos[foco.indice].tipo is TipoEvento.DATOS
    tr.ir_a(0)
    assert tr.foco().indice == _k(tr, lambda e: e.enviada is not None) - 1


@pytest.mark.parametrize("arq", P.NOMBRES_ARQ)
def test_en_la_trama_perdida_y_su_temporizador_el_foco_es_la_perdida(arq):
    tr = _cargada(caso=casos.PERDIDA, arq=arq)
    perdida = _k(tr, lambda e: e.tipo is TipoEvento.DATOS and e.recibida is None)
    vence = _k(tr, lambda e: e.tipo is TipoEvento.TEMPORIZADOR and e.seq == 1)
    for k in (perdida, vence):
        tr.ir_a(k)
        foco = tr.foco()
        assert foco.indice == perdida - 1 and foco.escena.recibida is None
        assert foco.decision.clave == T.NO_LLEGO
        assert foco.decision.texto == ("B no recibió nada que revisar" if k == perdida else
                                       "B no recibió nada que revisar (reintento 1 de 30)")
    assert "Vence el temporizador de la trama 1 · en foco: Trama 1" in tr.encabezado()
    assert tr.encabezado().endswith("A→B · no llegó")


def test_si_la_que_vence_si_habia_llegado_el_foco_es_la_ultima_que_llego():
    datos = armar_trama(0, TipoTrama.DATOS, b"abc", "crc")
    otra = armar_trama(1, TipoTrama.DATOS, b"def", "crc")

    def ev(t, seq, trama, recibida):
        return Evento(t, t - 1, Direccion.A_B, TipoEvento.DATOS, seq, Estado.OK, "x", trama,
                      recibida)

    vence = Evento(9, 9, Direccion.A_B, TipoEvento.TEMPORIZADOR, 0, Estado.OK, "x")
    eventos = [ev(1, 0, datos, datos), ev(2, 1, otra, otra), vence]
    assert T.indice_en_foco(eventos, 3) == 1           # la 0 llegó: se perdió su ACK
    eventos[0] = ev(1, 0, datos, None)
    assert T.indice_en_foco(eventos, 3) == 0           # la 0 se perdió: es la que se mira
    assert T.indice_en_foco([], 0) is None


def test_el_encabezado_dice_evento_trama_sentido_y_estado():
    tr = _cargada(caso=casos.DOS_BITS)
    assert tr.encabezado().endswith("· Trama 0 · A→B · todavía en camino")
    tr.ir_a(_k(tr, lambda e: e.tipo is TipoEvento.DATOS and e.seq == 1))
    assert tr.encabezado() == f"Evento {tr.k}/{len(tr.eventos)} · Trama 1 · A→B · 2 bits dañados"
    tr.ir_a(_k(tr, lambda e: e.tipo is TipoEvento.ACK))
    assert "ACK 0 · B→A · sin bits dañados" in tr.encabezado()
    assert de_la_trama(tr.foco().escena) == "del ACK 0"


# ------------------------------------------------------------------ qué hace el receptor

def _decidir(metodo="crc", posiciones=(), estado=Estado.DANADA, con_error=False,
             tipo=TipoTrama.DATOS):
    enviada = armar_trama(0, tipo, b"abcdef", metodo)
    recibida = casos.invertir(enviada, posiciones)
    escena = EscenaTrama(0, metodo, enviada, recibida, P.MEDIO_SIMULACION, 0.0)
    evento = Evento(1, 0, Direccion.A_B, TipoEvento.DATOS, 0,
                    estado if posiciones or estado is not Estado.DANADA else Estado.OK, "x",
                    enviada, recibida, aceptada_con_error=con_error)
    return T.que_hace(escena, evento)


@pytest.mark.parametrize("posiciones, motivo", [
    ((0,), "la bandera no es 7E"),                     # 7E
    ((31,), "el LEN no cuadra"),                       # LEN
])
def test_descartada_por_formato(posiciones, motivo):
    d = _decidir(posiciones=posiciones)
    assert d.clave == T.FORMATO and motivo in d.texto


def test_descartada_por_formato_cuando_el_tipo_deja_de_ser_de_datos():
    d = _decidir("ninguno", posiciones=(22,))          # TIPO 0 -> 2 (NAK), sin verificación
    assert d.clave == T.FORMATO and "TIPO" in d.texto
    d = _decidir("ninguno", posiciones=(16,))          # TIPO que no existe
    assert d.clave == T.FORMATO and "TIPO no existe" in d.texto


def test_las_demas_decisiones():
    d = _decidir(posiciones=(33,))
    assert d.clave == T.CHECK and "CRC-16" in d.texto
    d = _decidir("hamming", posiciones=(33,))
    assert d.clave == T.CORREGIDA and d.texto == "Hamming corrige 1 bit y B la acepta"
    d = _decidir("vrc", posiciones=(33, 34), con_error=True)
    assert d.clave == T.CON_ERROR and "VRC no lo detecta" in d.texto
    d = _decidir("ninguno", posiciones=(33,), con_error=True)
    assert d.clave == T.CON_ERROR and "no hay verificación" in d.texto
    d = _decidir("vrc", posiciones=(33, 34), con_error=False)      # pasó, pero no era la suya
    assert d.clave == T.FUERA_DE_ORDEN and "con error" in d.texto
    d = _decidir(estado=Estado.DESCARTADA)
    assert d.clave == T.FUERA_DE_ORDEN and "sin daño" in d.texto
    assert _decidir(estado=Estado.OK).clave == T.CORRECTA


# ------------------------------------------------------------------ los casos de daño

def test_cada_caso_dana_el_primer_envio_de_la_trama_1_sin_ruido_aleatorio():
    for caso, posiciones in casos.POSICIONES.items():
        res = simular_parametros(_p(caso=caso, config_ruido=P.config_de_ruido("blanco", "alto")))
        eventos = res.escenario.eventos
        i = next(i for i, e in enumerate(eventos)
                 if e.tipo is TipoEvento.DATOS and e.seq == 1)
        assert senal.indices_volteados(eventos[i].enviada, eventos[i].recibida) == list(posiciones)
        assert all(e.recibida == e.enviada for j, e in enumerate(eventos)
                   if j != i and e.enviada is not None), caso
        assert res.nota_caso.startswith(f"Caso «{casos.NOMBRES_CASO[caso]}»")
    res = simular_parametros(_p(caso=casos.SIN_ERRORES))
    assert all(e.recibida == e.enviada for e in res.escenario.eventos if e.enviada is not None)
    assert res.stats is not None and res.caido is None


@pytest.mark.parametrize("arq", P.NOMBRES_ARQ)
def test_enlace_cortado_cae_con_tres_reintentos_y_lo_dice(arq):
    res = simular_parametros(_p(caso=casos.CORTADO, arq=arq))
    assert res.caido and "3 reintentos" in res.caido
    assert "Máximo de reintentos reducido a 3 para este caso (normal: 30)" in res.nota_caso
    eventos = res.escenario.eventos
    corte = next(i for i, e in enumerate(eventos)
                 if e.tipo is TipoEvento.DATOS and e.seq == 1)
    assert all(e.recibida is None for e in eventos[corte:] if e.enviada is not None)
    assert len(eventos) < 40


def test_si_la_trama_1_no_alcanza_se_usa_la_0_y_si_no_se_avisa():
    plan = casos.planear(casos.COLUMNA, b"abcdefg", 6)           # la 1 tiene 1 byte
    assert plan.objetivo == 0 and "se usa la 0" in plan.nota
    plan = casos.planear(casos.PERDIDA, b"abc", 8)               # no hay trama 1
    assert plan.objetivo == 0
    plan = casos.planear(casos.RAFAGA, MENSAJE, 1)               # 1 byte por trama
    assert not plan.disponible and plan.objetivo is None and "no disponible" in plan.nota
    assert casos.alterador(plan) is None
    res = simular_parametros(_p(caso=casos.RAFAGA, fragmento=1))
    assert "no disponible" in res.nota_caso and res.caido is None
    assert casos.planear(casos.ALEATORIO, MENSAJE, 12).nota == ""
    with pytest.raises(ValueError):
        casos.planear("otro", MENSAJE, 12)


# ------------------------------------------------------------------ la tira y los textos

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


@pytest.mark.parametrize("posiciones", [[33], [37, 44], [300], [1, 470], [8 * 60 - 1]])
def test_la_tira_se_desplaza_hasta_el_primer_bit_danado_sin_partir_bytes(posiciones):
    n, visible = 60, 1000
    total = tira.ancho_total(n)
    izquierda = tira.desplazamiento(posiciones, visible, n) * total
    x = tira.celda(min(posiciones))[0]
    assert izquierda <= x and x + tira.ANCHO_BIT <= izquierda + visible
    paso = tira.ANCHO_BYTE + tira.HUECO
    assert izquierda == pytest.approx(total - visible) or \
        izquierda % paso == pytest.approx(0, abs=1e-6) or \
        izquierda % paso == pytest.approx(paso, abs=1e-6)


def test_la_tira_sin_dano_o_si_cabe_toda_no_se_mueve():
    assert tira.desplazamiento([], 1000, 60) == 0.0
    assert tira.desplazamiento([33], 2000, 10) == 0.0


def test_ruido_ilustrativo_distingue_blanco_de_impulso():
    blanco, zona_b = senal.ruido_de_columna("blanco", "medio")
    base, zona_i = senal.ruido_de_columna("impulso", "medio")
    assert blanco > 3 * base                      # el blanco ensucia toda la traza
    assert base * zona_i > blanco * zona_b * 0.9  # la ráfaga sobresale
    assert senal.ruido_de_columna("blanco", "sin ruido")[0] == senal.SIGMA_QUIETO


def test_titular_de_ruido():
    p = _p(ruido="alto", config_ruido=P.config_de_ruido("impulso", "alto"),
           tipo_ruido="impulso")
    enviada = armar_trama(1, TipoTrama.DATOS, b"abcdef", "crc")
    escena = EscenaTrama(1, "crc", enviada, casos.invertir(enviada, tuple(range(40, 48))),
                         P.MEDIO_SIMULACION, 0.0)
    texto, explica = titular(p, escena)
    assert texto == "Ruido de impulso (alto): 1 bloque de 8 bits seguidos"
    assert explica == ""
    texto, explica = titular(replace(p, caso=casos.RAFAGA), escena)
    assert texto == "Caso «Ráfaga»: 1 bloque de 8 bits seguidos en la trama 1"
    texto, explica = titular(p, replace(escena, recibida=None))
    assert texto == "La trama 1 no llegó a B"
    assert explica == "A B no le llegó nada: trama perdida."


def test_antes_del_primer_evento_el_encabezado_dice_el_dano_que_marca_la_tira():
    tr = T.Transmision()
    p = P.Parametros(P.MEDIO_SIMULACION, 100.0, P.SENTIDO, "alto",
                     P.config_de_ruido("blanco", "alto"), "hamming", "retroceda_n", 4, 12,
                     P.MENSAJE_DEFECTO)
    for semilla in range(30):                   # una semilla cuya primera trama llega dañada
        tr.semilla = semilla
        tr.cargar(simular_parametros(p, tr.semilla), p)
        tr.ir_a(0)
        if tr.foco().escena.volteados:
            break
    n = len(tr.foco().escena.volteados)
    assert n and tr.encabezado().endswith(f"todavía en camino · {T.estado(tr.foco().escena)}")
    tr.ir_a(1)
    assert "todavía en camino" not in tr.encabezado()


# ------------------------------------------------------------------ el reloj y los pasos de Hamming

def _con_pasos(caso=casos.UN_BIT, metodo="hamming", activos=True):
    tr = T.Transmision()
    prm = P.Parametros(P.MEDIO_SIMULACION, 100.0, P.SENTIDO, "sin ruido",
                              P.config_de_ruido("blanco", "sin ruido"), metodo, "retroceda_n", 4,
                              12, P.MENSAJE_DEFECTO, caso=caso)
    tr.cargar(simular_parametros(prm, tr.semilla), prm)
    tr.activar_pasos(activos)
    return tr


def _correr(tr, dt=0.05, limite=20000):
    """Avanza hasta el fin dando cuenta de cada parada: [(k, t, [pasos vistos])]."""
    paradas, visto = [], None
    for _ in range(limite):
        if not tr.reproduciendo:
            break
        tr.avanzar(dt)
        if tr.retenido:
            if visto is None or visto[0] != tr.k:
                visto = (tr.k, tr.t, [])
                paradas.append(visto)
            if not visto[2] or visto[2][-1] != tr.paso:
                visto[2].append(tr.paso)
    return paradas


def test_el_reloj_espera_en_cada_evento_con_bytes_mientras_corren_los_7_pasos():
    tr = _con_pasos()
    tr.repetir()
    paradas = _correr(tr)
    danadas = [k for k, e in enumerate(tr.eventos, 1)
               if e.tipo is TipoEvento.DATOS and e.recibida not in (None, e.enviada)]
    assert danadas and [k for k, _, _ in paradas] == danadas
    assert all(pasos == [1, 2, 3, 4, 5, 6, 7] for _, _, pasos in paradas)
    assert all(t == tr.eventos[k - 1].t for k, t, _ in paradas)      # el reloj se quedó ahí
    assert not tr.reproduciendo and tr.terminada and not tr.retenido


def test_solo_las_tramas_de_datos_danadas_detienen_el_reloj():
    # sin daño no hay ninguna parada, aunque haya datos, ACK y NAK que sí llegaron
    tr = _con_pasos(casos.SIN_ERRORES)
    tr.repetir()
    assert _correr(tr) == [] and tr.terminada
    assert any(e.tipo is TipoEvento.ACK for e in tr.eventos)
    # con una trama dañada: se detiene en ella y no en los ACK, NAK ni reenvíos que llegan bien
    tr = _con_pasos(casos.UN_BIT, metodo="crc")
    tr.repetir()
    paradas = _correr(tr)
    tipos = {tr.eventos[k - 1].tipo for k, _, _ in paradas}
    assert tipos == {TipoEvento.DATOS} and all(
        tr.eventos[k - 1].recibida != tr.eventos[k - 1].enviada for k, _, _ in paradas)
    assert any(e.tipo in (TipoEvento.ACK, TipoEvento.NAK) for e in tr.eventos)


def test_sin_la_pestana_hamming_el_reloj_no_espera():
    tr = _con_pasos(activos=False)
    tr.repetir()
    assert _correr(tr) == [] and tr.terminada


def test_los_pasos_corren_a_su_ritmo_y_la_pausa_los_congela():
    tr = _con_pasos()
    tr.repetir()
    while not tr.retenido:
        tr.avanzar(0.05)
    k, t = tr.k, tr.t
    assert tr.paso == 1
    tr.avanzar(0.7)
    assert tr.paso == 1
    tr.avanzar(0.71)
    assert tr.paso == 2
    tr.alternar()                                   # pausa: los pasos se congelan
    tr.avanzar(10)
    assert tr.paso == 2 and tr.k == k and tr.t == t and tr.retenido
    tr.alternar()                                   # reanuda en el mismo paso, sin repetir
    assert tr.paso == 2 and tr.retenido


def test_saltar_de_evento_muestra_el_resultado_y_play_vuelve_a_ver_los_pasos():
    tr = _con_pasos()
    k = next(i for i, e in enumerate(tr.eventos, 1)
             if e.tipo is TipoEvento.DATOS and e.recibida not in (None, e.enviada))
    tr.repetir()
    tr.ir_a(k)
    assert tr.paso == 7 and not tr.retenido and not tr.reproduciendo
    tr.alternar()                                   # play: el evento otra vez, desde el paso 1
    assert tr.reproduciendo and tr.retenido and tr.paso == 1 and tr.k == k
    tr.poner_paso(5)
    assert tr.paso == 5 and tr.retenido
    tr.poner_paso(99)
    assert tr.paso == 7
    tr.siguiente()
    assert not tr.retenido and tr.paso == 7


def test_irse_de_la_pestana_suelta_el_reloj():
    tr = _con_pasos()
    tr.repetir()
    while not tr.retenido:
        tr.avanzar(0.05)
    tr.activar_pasos(False)
    assert not tr.retenido and tr.paso == 7 and tr.reproduciendo
    k = tr.k
    for _ in range(2000):
        tr.avanzar(0.05)
    assert tr.k > k


def test_la_trama_perdida_no_detiene_el_reloj():
    tr = _con_pasos(casos.PERDIDA)
    tr.repetir()
    paradas = _correr(tr)
    perdidas = [k for k, e in enumerate(tr.eventos, 1) if e.enviada is not None
                and e.recibida is None]
    assert perdidas and not set(perdidas) & {k for k, _, _ in paradas}
