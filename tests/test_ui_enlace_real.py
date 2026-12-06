"""La lógica de ui/enlace.py con escenarios de ``arq.simular`` (no solo la demo).

Cubre los 3 modos de ARQ y los 3 sentidos, y los casos que la demo no tiene: ACK perdidos o
dañados, enlace caído, dañadas que pasan la verificación, otros medios y más de 256 tramas.
"""

import threading

import pytest

from tele_ir_link.arq import MODOS, EnlaceCaido, Estadisticas, simular
from tele_ir_link.canal import MEDIOS, ConfigRuido, Sentido
from tele_ir_link.eventos import Estado, TipoEvento
from tele_ir_link.tramas import leer_trama
from tele_ir_link.ui import enlace as E
from tele_ir_link.ui import parametros as P
from tele_ir_link.ui import simulacion
from tele_ir_link.ui.parametros import Parametros
from tele_ir_link.ui.simulacion import Resultado, simular_parametros

MENSAJE = P.MENSAJE_DEFECTO.encode("utf-8")
RUIDOSO = ConfigRuido(prob_bit=0.002, prob_rafaga=0.10, prob_perdida=0.05)
SENTIDOS = tuple(Sentido)
SEMILLAS = range(8)


def _p(**cambios):
    base = dict(medio="par_trenzado_utp", distancia_m=100.0, sentido=Sentido.DUPLEX,
                ruido="alto", config_ruido=RUIDOSO, deteccion="crc", arq="retroceda_n",
                ventana=4, fragmento=12, mensaje=P.MENSAJE_DEFECTO)
    base.update(cambios)
    return Parametros(**base)


def _correr(modo, sentido, semilla, **kw):
    """(escenario, stats) aunque el enlace caiga."""
    kw.setdefault("tam_fragmento", 12)
    try:
        _, stats, esc = simular(MENSAJE, modo, "crc", kw.pop("ruido", RUIDOSO), semilla,
                                sentido=sentido, **kw)
    except EnlaceCaido as caido:
        return caido.escenario, caido.stats
    return esc, stats


def _tiempos(esc):
    """Cada instante en que algo cambia, para mirar el estado antes y después."""
    return [0.0] + [e.t for e in esc.eventos]


# --------------------------------------------------------------------- 1. ACK perdidos y dañados

def _confirmadas_a_mano(esc, t):
    """Lo que A sabe confirmado: solo respuestas que llegaron bien."""
    ok = set()
    for e in esc.eventos:
        if e.estado is not Estado.OK or e.t > t + E.EPS:
            continue
        if e.tipo is TipoEvento.ACK:
            ok.update(range(e.seq + 1) if esc.modo == "retroceda_n" else [e.seq])
        elif e.tipo is TipoEvento.NAK and esc.modo != "rechazo_selectivo":
            base = next(k for k in range(esc.total + 1) if k not in ok)
            mayor = max((d.seq for d in esc.eventos
                         if d.tipo is TipoEvento.DATOS and d.t_salida <= e.t + E.EPS), default=-1)
            if base <= e.seq <= min(mayor, base + esc.ventana - 1):
                ok.update(range(e.seq))
    return {k for k in ok if k < esc.total}


@pytest.mark.parametrize("sentido", (Sentido.DUPLEX, Sentido.SEMIDUPLEX))
@pytest.mark.parametrize("modo", MODOS)
def test_un_ack_perdido_o_danado_no_confirma_nada(modo, sentido):
    vistos = set()
    for semilla in SEMILLAS:
        esc, _ = _correr(modo, sentido, semilla)
        for e in esc.eventos:
            if e.tipo is TipoEvento.ACK and e.estado in (Estado.PERDIDA, Estado.DANADA):
                vistos.add(e.estado)
        for t in _tiempos(esc):
            assert E.confirmadas(esc, t) == _confirmadas_a_mano(esc, t)
    assert vistos == {Estado.PERDIDA, Estado.DANADA}      # la prueba sí vio los dos casos


def test_confirmadas_en_pare_y_espera_ignora_el_ack_danado():
    for semilla in SEMILLAS:
        esc, _ = _correr("pare_espera", Sentido.DUPLEX, semilla)
        malo = next((e for e in esc.eventos if e.tipo is TipoEvento.ACK
                     and e.estado is not Estado.OK), None)
        if malo is None:
            continue
        assert malo.seq not in E.confirmadas(esc, malo.t)     # justo cuando "llega" no cuenta
        return
    pytest.fail("ninguna semilla produjo un ACK perdido o dañado")


@pytest.mark.parametrize("modo", ("pare_espera", "retroceda_n"))
def test_el_temporizador_vence_en_la_base_que_dibuja_la_interfaz(modo):
    """La ventana que muestra la interfaz parte de la misma trama que vigila el ARQ."""
    n = 0
    for semilla in SEMILLAS:
        esc, _ = _correr(modo, Sentido.DUPLEX, semilla)
        for e in esc.eventos:
            if e.tipo is TipoEvento.TEMPORIZADOR:
                assert E.ventana_emisor(esc, e.t - 1e-12)[0] == e.seq
                n += 1
    assert n > 0


# --------------------------------------------------------------------- recorrido completo

@pytest.mark.parametrize("sentido", SENTIDOS)
@pytest.mark.parametrize("modo", MODOS)
@pytest.mark.parametrize("semilla", (0, 3))
def test_la_logica_del_enlace_cuadra_con_las_estadisticas(modo, sentido, semilla):
    esc, stats = _correr(modo, sentido, semilla)
    simplex = sentido is Sentido.SIMPLEX
    fin = E.duracion_total(esc)
    c = E.cifras(esc, fin, simplex)
    assert c.enviadas == stats.tramas_enviadas
    assert c.retrans == stats.retransmisiones
    assert c.total == esc.total == len(esc.fragmentos)
    assert c.perdidas == sum(1 for e in esc.eventos if e.estado is Estado.PERDIDA)
    assert c.no_detectadas == 0                               # CRC-16: detecta lo que el ruido hace
    escala = E.escala_de(esc)
    tm = E.tiempos(esc)
    for k in range(len(esc.eventos) + 1):                     # recorrer todo no debe fallar
        t = esc.eventos[k - 1].t if k else 0.0
        assert E.indice_evento(esc, t) >= k
        assert E.texto_evento(esc, k)
        E.estados_fragmentos(esc, t, simplex)
        E.ventana_emisor(esc, t)
        E.bytes_en_b(esc, t)
        E.cifras(esc, t, simplex)
        E.evento_para_senal(esc, k)
    for i, e in enumerate(esc.eventos):
        if e.tipo is TipoEvento.DATOS:
            assert E.duracion_trama(esc, e) > 0
            assert len(E.poligono_datos(e, E.duracion_dibujo(esc, e, escala), tm.tp,
                                        e.estado is Estado.PERDIDA, escala)) == 4
            if e.recibida is not None:
                assert E.escena_de_evento(esc, i).enviada == e.enviada
        E.etiqueta_anotacion(esc, e, "CRC")
    if simplex:
        assert not any(e.tipo in (TipoEvento.ACK, TipoEvento.NAK, TipoEvento.TEMPORIZADOR)
                       for e in esc.eventos)
        assert c.utiles == len(E.entregadas(esc, fin))
    else:
        assert c.utiles <= esc.total
    if not simplex and set(E.estados_fragmentos(esc, fin)) == {"confirmada"}:
        assert E.bytes_en_b(esc, fin) == (len(MENSAJE), None)


@pytest.mark.parametrize("modo", MODOS)
def test_sin_ruido_todo_queda_confirmado_y_b_tiene_el_mensaje(modo):
    for sentido in (Sentido.DUPLEX, Sentido.SEMIDUPLEX):
        esc, _ = _correr(modo, sentido, 1, ruido=ConfigRuido(), medio="fibra_multimodo")
        fin = E.duracion_total(esc)
        assert E.confirmadas(esc, fin) == set(range(esc.total))
        assert E.bytes_en_b(esc, fin) == (len(MENSAJE), None)
        c = E.cifras(esc, fin)
        assert c.retrans == 0 and E.texto_errores(c) == "Errores: ninguno"
        assert E.ventana_emisor(esc, fin)[0] == esc.total


# --------------------------------------------------------------------- 2. enlace caído

@pytest.mark.parametrize("sentido", (Sentido.DUPLEX, Sentido.SEMIDUPLEX))
@pytest.mark.parametrize("modo", MODOS)
def test_enlace_caido_con_70_por_ciento_de_perdida(modo, sentido):
    p = _p(arq=modo, sentido=sentido, config_ruido=ConfigRuido(prob_perdida=0.7))
    res = next(r for s in range(40)
               if (r := simular_parametros(p, s, max_reintentos=5)).caido)
    assert "reintentos" in res.caido                      # el motivo viene de la excepción
    esc = res.escenario
    assert esc.eventos and res.stats.tramas_enviadas > 0
    fin = E.duracion_total(esc)
    # la interfaz puede dibujar el escenario parcial entero
    c = E.cifras(esc, fin)
    assert c.enviadas == res.stats.tramas_enviadas and c.perdidas > 0
    for k in range(len(esc.eventos) + 1):
        E.texto_evento(esc, k)
    # el último temporizador no tiene reenvío (eventos.py lo documenta)
    ultimo = [e for e in esc.eventos if e.tipo is TipoEvento.TEMPORIZADOR][-1]
    datos = [e for e in esc.eventos if e.tipo is TipoEvento.DATOS and e.seq == ultimo.seq]
    assert not any(d.t_salida >= ultimo.t for d in datos)
    # y no todo se confirmó: el enlace no terminó
    assert len(E.confirmadas(esc, fin)) < esc.total


def test_el_motivo_es_el_de_enlace_caido():
    p = _p(config_ruido=ConfigRuido(prob_perdida=0.7))
    res = next(r for s in range(40)
               if (r := simular_parametros(p, s, max_reintentos=5)).caido)
    with pytest.raises(EnlaceCaido) as info:
        simular(MENSAJE, "retroceda_n", "crc", ConfigRuido(prob_perdida=0.7),
                next(s for s in range(40) if simular_parametros(p, s, max_reintentos=5).caido),
                tam_fragmento=12, max_reintentos=5)
    assert res.caido == str(info.value)


def test_sin_caida_no_hay_motivo():
    res = simular_parametros(_p(config_ruido=ConfigRuido()))
    assert res.caido is None and res.recibido == MENSAJE


# --------------------------------------------------------------------- 3. detectada o no

def _escenario_con(metodo, no_detectada: bool):
    """Un escenario de simular con una trama dañada que pasó (o no) la verificación."""
    for semilla in range(200):
        _, _, esc = simular(MENSAJE, "retroceda_n", metodo, ConfigRuido(prob_bit=0.01), semilla,
                            sentido=Sentido.DUPLEX, tam_fragmento=12, medio=medio) \
            if False else (None, None, None)
        try:
            _, _, esc = simular(MENSAJE, "retroceda_n", metodo, ConfigRuido(prob_bit=0.01),
                                semilla, sentido=Sentido.DUPLEX, tam_fragmento=12)
        except EnlaceCaido as caido:
            esc = caido.escenario
        for e in esc.eventos:
            if e.tipo is TipoEvento.DATOS and e.estado is Estado.DANADA \
                    and E.danada_sin_detectar(esc, e) == no_detectada:
                return esc, e
    pytest.fail(f"no apareció una dañada {'sin ' if no_detectada else ''}detectar con {metodo}")


def test_danada_detectada_dice_que_el_check_no_coincide():
    esc, e = _escenario_con("crc", False)
    assert leer_trama(e.recibida, "crc") is None
    assert E.etiqueta_anotacion(esc, e, "CRC") == "CRC no coincide"
    assert "no detectó" not in E.etiqueta_anotacion(esc, e, "CRC")


@pytest.mark.parametrize("metodo", ("vrc", "ninguno"))
def test_danada_que_paso_la_verificacion_no_dice_que_no_coincide(metodo):
    esc, e = _escenario_con(metodo, True)
    nombre = E.NOMBRES_CHECK[metodo]
    assert leer_trama(e.recibida, metodo) is not None and e.recibida != e.enviada
    texto = E.etiqueta_anotacion(esc, e, nombre)
    assert "no coincide" not in texto and "no la detectó" in texto
    # y las cifras la cuentan aparte
    c = E.cifras(esc, E.duracion_total(esc))
    assert c.no_detectadas >= 1 and "sin detectar" in E.texto_errores(c)


def test_sin_deteccion_una_trama_rota_se_llama_formato_invalido():
    esc, e = _escenario_con("ninguno", False)
    assert E.etiqueta_anotacion(esc, e, "Sin detección") == "formato inválido"


def test_texto_errores_con_no_detectadas():
    c = E.Cifras(enviadas=5, utiles=2, total=5, retrans=0, danadas=3, perdidas=1,
                 no_detectadas=2)
    assert E.texto_errores(c) == "Errores: 3 dañadas (2 sin detectar) y 1 perdida"


def test_danada_sin_detectar_solo_aplica_a_tramas_de_datos():
    esc, _ = _correr("retroceda_n", Sentido.DUPLEX, 2)
    for e in esc.eventos:
        if e.tipo is not TipoEvento.DATOS:
            assert not E.danada_sin_detectar(esc, e)


# --------------------------------------------------------------------- simplex y semidúplex

def test_simplex_estados_de_los_fragmentos_y_cifras():
    esc, stats = _correr("retroceda_n", Sentido.SIMPLEX, 1)
    fin = E.duracion_total(esc)
    estados = E.estados_fragmentos(esc, fin, simplex=True)
    assert set(estados) <= {"entregada", "perdida"}
    assert "perdida" in estados                              # con este ruido algo no llega
    buenas = {e.seq for e in esc.eventos if e.estado is Estado.OK}
    assert {k for k, s in enumerate(estados) if s == "entregada"} == buenas
    tramas, n_bytes = E.recibido_simplex(esc, fin)
    assert tramas == len(buenas) and n_bytes == sum(len(esc.fragmentos[k]) for k in buenas)
    c = E.cifras(esc, fin, simplex=True)
    assert c.utiles == len(buenas) < esc.total
    assert E.cifras(esc, fin).utiles == 0                    # sin respuestas, nada "confirmado"


def test_simplex_antes_de_enviar_y_en_vuelo():
    esc, _ = _correr("pare_espera", Sentido.SIMPLEX, 1, ruido=ConfigRuido(),
                     medio="fibra_multimodo")
    assert set(E.estados_fragmentos(esc, -1.0, simplex=True)) == {"sin enviar"}
    t_medio = esc.eventos[1].t_salida
    estados = E.estados_fragmentos(esc, t_medio, simplex=True)
    assert "en vuelo" in estados or "entregada" in estados


def test_semiduplex_a_y_b_no_transmiten_a_la_vez_en_lo_que_dibuja_la_interfaz():
    medio = MEDIOS["par_trenzado_utp"]
    for modo in MODOS:
        esc, _ = _correr(modo, Sentido.SEMIDUPLEX, 1)
        tm = E.tiempos(esc)
        franjas = []
        for e in esc.eventos:
            if e.tipo is TipoEvento.DATOS:
                franjas.append((e.t_salida, e.t_salida + E.duracion_trama(esc, e)))
            elif e.tipo in (TipoEvento.ACK, TipoEvento.NAK):
                franjas.append((e.t_salida, e.t_salida + tm.ta))
        franjas.sort()
        for (a0, a1), (b0, _) in zip(franjas, franjas[1:]):
            assert b0 >= a1 - 1e-15
    assert medio.velocidad_bps > 0


# --------------------------------------------------------------------- escala del diagrama

def test_utp_a_100_m_conserva_la_escala_de_1_us():
    esc, _ = _correr("retroceda_n", Sentido.DUPLEX, 1)
    sc = E.escala_de(esc)
    assert sc == E.ESCALA_US and sc.por_marca == 1 and sc.sufijo == "µs"


@pytest.mark.parametrize("medio,sufijo", [("infrarrojo", "ms"), ("satelite_geo", "ms"),
                                          ("fibra_monomodo", "µs"), ("coaxial", "µs")])
def test_la_escala_se_adapta_al_medio(medio, sufijo):
    esc, _ = _correr("retroceda_n", Sentido.DUPLEX, 1, ruido=ConfigRuido(), medio=medio)
    sc = E.escala_de(esc)
    assert sc.sufijo == sufijo
    assert sc.por_marca in (1, 2, 5, 10, 20, 50, 100, 200, 500)
    assert sc.unidad_s == pytest.approx(sc.por_marca * sc.prefijo_s)
    # las 18 marcas visibles alcanzan para ~12 tramas o 1.5 idas y vueltas
    tf = max(E.duracion_trama(esc, e) for e in esc.eventos if e.tipo is TipoEvento.DATOS)
    tm = E.tiempos(esc)
    visible = max(E.TRAMAS_VISIBLES * tf, E.IDAS_VUELTAS_VISIBLES * (tf + 2 * tm.tp + tm.ta))
    assert E.US_VISIBLES * sc.unidad_s >= visible * (1 - 1e-6)
    assert E.US_VISIBLES * sc.unidad_s < visible * 5.1


def test_una_trama_corta_frente_a_la_propagacion_se_dibuja_con_ancho_minimo():
    esc, _ = _correr("pare_espera", Sentido.DUPLEX, 1, ruido=ConfigRuido(), medio="satelite_geo")
    sc = E.escala_de(esc)
    e = next(e for e in esc.eventos if e.tipo is TipoEvento.DATOS)
    assert E.duracion_trama(esc, e) * E.PX_POR_US / sc.unidad_s < E.ANCHO_MIN_PX
    pts = E.poligono_datos(e, E.duracion_dibujo(esc, e, sc), E.tiempos(esc).tp, False, sc)
    assert pts[1][0] - pts[0][0] == pytest.approx(E.ANCHO_MIN_PX)


def test_escala_sin_eventos_ni_fragmentos():
    esc, _ = _correr("retroceda_n", Sentido.DUPLEX, 1, ruido=ConfigRuido())
    esc.eventos.clear()
    assert E.escala_de(esc).unidad_s > 0
    assert E.texto_evento(esc, 0) == "Sin eventos."


def test_formato_de_tiempo_de_la_escala():
    assert E.ESCALA_US.texto(2.5e-6) == "2.50 µs"
    sc = E.escala_para(0.72)
    assert sc.sufijo == "ms" and sc.texto(0.239) == "239.00 ms"


# --------------------------------------------------------------------- textos del evento

def test_un_ack_perdido_dice_que_no_llega_a_a():
    for semilla in SEMILLAS:
        esc, _ = _correr("pare_espera", Sentido.DUPLEX, semilla)
        for k, e in enumerate(esc.eventos, start=1):
            if e.tipo is TipoEvento.ACK and e.estado is Estado.PERDIDA:
                assert E.texto_evento(esc, k).startswith(f"ACK {e.seq} no llega a A")
                return
    pytest.fail("sin ACK perdido")


# --------------------------------------------------------------------- 4. SEQ de más de 256 tramas

def test_seq_del_cable_distinto_del_numero_de_trama():
    mensaje = bytes(range(256)) * 2                          # 512 tramas de 1 byte
    _, _, esc = simular(mensaje, "retroceda_n", "crc", ConfigRuido(), 1, tam_fragmento=1,
                        ventana=8, medio="fibra_multimodo")
    assert esc.total == 512
    primero = next(i for i, e in enumerate(esc.eventos)
                   if e.tipo is TipoEvento.DATOS and e.seq == 3)
    tarde = next(i for i, e in enumerate(esc.eventos)
                 if e.tipo is TipoEvento.DATOS and e.seq == 300)
    assert E.escena_de_evento(esc, primero).nota_seq is None
    escena = E.escena_de_evento(esc, tarde)
    assert escena.seq == 300 and escena.seq_cable == 44
    assert "300" in escena.nota_seq and "44" in escena.nota_seq and "256" in escena.nota_seq
    ya_entra = E.escena_de_evento(esc, next(i for i, e in enumerate(esc.eventos)
                                            if e.tipo is TipoEvento.DATOS and e.seq == 255))
    assert ya_entra.nota_seq is None                         # 255 todavía cabe en 8 bits


def test_la_barra_avisa_cuando_el_seq_no_coincide(app):
    mensaje = bytes(range(256)) * 2
    _, stats, esc = simular(mensaje, "retroceda_n", "crc", ConfigRuido(), 1, tam_fragmento=1,
                            ventana=8, medio="fibra_multimodo")

    def indice(seq):
        return next(i for i, e in enumerate(esc.eventos)
                    if e.tipo is TipoEvento.DATOS and e.seq == seq)

    app.transmision.cargar(Resultado(esc, stats, mensaje, Sentido.DUPLEX),
                           app.columna.parametros())
    app.abrir_senal(indice(300))
    barra = app.barra
    assert "módulo 256" in barra.v_caso.get() and barra.aviso_caso.winfo_manager()
    app.abrir_senal(indice(3))
    assert barra.v_caso.get() == "" and not barra.aviso_caso.winfo_manager()


# --------------------------------------------------------------------- simulacion.py

def test_simular_parametros_usa_los_parametros_de_la_columna():
    p = _p(medio="infrarrojo", distancia_m=2.0, sentido=Sentido.SEMIDUPLEX, deteccion="lrc",
           arq="rechazo_selectivo", ventana=3, fragmento=20, mensaje="hola mundo, enlace real",
           config_ruido=ConfigRuido())
    res = simular_parametros(p)
    esc = res.escenario
    assert (esc.medio, esc.distancia_m, esc.deteccion, esc.modo, esc.ventana, esc.fragmento) == \
        ("infrarrojo", 2.0, "lrc", "rechazo_selectivo", 3, 20)
    assert esc.mensaje == b"hola mundo, enlace real" and not esc.es_demo
    assert res.sentido is Sentido.SEMIDUPLEX and not res.simplex and res.caido is None


def test_simular_parametros_es_repetible():
    a, b = simular_parametros(_p()), simular_parametros(_p())
    assert a.escenario.eventos == b.escenario.eventos


def test_ventana_de_rechazo_selectivo_se_limita_a_128():
    res = simular_parametros(_p(arq="rechazo_selectivo", ventana=200, config_ruido=ConfigRuido()))
    assert res.escenario.ventana == 128 and any("128" in n for n in res.notas)
    res = simular_parametros(_p(arq="retroceda_n", ventana=200, config_ruido=ConfigRuido()))
    assert res.escenario.ventana == 200 and not res.notas


def test_mensaje_vacio():
    res = simular_parametros(_p(mensaje=""))
    assert res.escenario.eventos == [] and res.caido is None
    assert E.duracion_total(res.escenario) == 0.0


# --------------------------------------------------------------------- la pestaña (Tk)

def _esperar(app):
    app.esperar_simulacion()
    app.update()
    if app.transmision.reproduciendo:
        app.transmision.alternar()


def _lanzar_ya(app):
    """Simula sin esperar los 120 ms."""
    if app._debounce is not None:
        app.after_cancel(app._debounce)
    app._lanzar()


def _cargar(app, resultado):
    app.transmision.cargar(resultado, app.columna.parametros())
    if app.transmision.reproduciendo:
        app.transmision.alternar()


def _textos(canvas):
    return [canvas.itemcget(i, "text") for i in canvas.find_all() if canvas.type(i) == "text"]


def test_la_pestana_simula_con_los_parametros_de_la_columna_y_sin_aviso_demo(app, cambiar):
    pg = app.enlace
    _esperar(app)
    assert pg.res is not None and not pg.esc.es_demo
    assert pg.esc.mensaje == app.columna.parametros().mensaje.encode("utf-8")
    assert "demo" not in pg.v_aviso.get().lower()
    assert pg.esc.eventos and pg.esc.modo == "retroceda_n"
    cambiar(medio="infrarrojo", distancia_m=1.0)
    _esperar(app)
    assert pg.esc.medio == "infrarrojo" and pg.escala.sufijo == "ms"
    assert "demo" not in pg.v_aviso.get().lower()
    for modo_nombre, modo in (("Pare y espere", "pare_espera"),
                              ("Rechazo selectivo", "rechazo_selectivo")):
        app.columna.v_arq.set(modo_nombre)
        app.columna._emitir()
        _esperar(app)
        assert pg.esc.modo == modo


@pytest.mark.parametrize("sentido", (Sentido.DUPLEX, Sentido.SEMIDUPLEX, Sentido.SIMPLEX))
def test_la_pestana_dibuja_los_tres_sentidos(app, cambiar, sentido):
    pg = app.enlace
    cambiar(sentido=sentido)
    _esperar(app)
    assert pg.cvd.winfo_ismapped() and pg._simplex == (sentido is Sentido.SIMPLEX)
    assert not hasattr(pg, "f_simplex")
    pg.cursor, pg._idx_cache = pg.t_total, -1
    pg._dibujar_todo()
    textos = _textos(pg.cvd)
    if sentido is Sentido.SIMPLEX:
        assert not any(t.startswith(("ACK", "NAK", "temporizador")) for t in textos)
        assert "Simplex" not in pg.v_aviso.get()
        assert "Tramas entregadas a B" in _textos(pg.cvf)
        assert not any("Ventana del emisor" in t for t in _textos(pg.cvm))
        assert any(t.startswith("B recibió") for t in _textos(pg.cvm))
    else:
        assert any(t.startswith("ACK") for t in textos)
        assert "Tramas confirmadas" in _textos(pg.cvf)
    if sentido is Sentido.SEMIDUPLEX:
        assert "Semidúplex" not in pg.v_aviso.get()
    assert "Simplex: solo A → B" not in "".join(_textos(pg.cvd))


def test_enlace_caido_muestra_el_aviso_con_el_motivo(app):
    pg = app.enlace
    p = _p(config_ruido=ConfigRuido(prob_perdida=0.7), arq="pare_espera")
    res = next(r for s in range(40) if (r := simular_parametros(p, s, max_reintentos=5)).caido)
    pg.mostrar(res)
    assert pg.v_aviso.get() == ("Pare y espere · Enlace caído\n" +
                                E.mensaje_aborto(E.trama_abandonada(res.escenario), 5))
    from tele_ir_link.ui import theme
    assert pg.aviso.cget("bg") == theme.ERROR
    pg.cursor, pg._idx_cache = pg.t_total, -1
    pg._dibujar_todo()                                      # dibuja el escenario parcial entero
    k = len(res.escenario.eventos)
    assert pg.v_evento_txt.get() == E.texto_evento(res.escenario, k, pg._venc.get(k - 1),
                                                   pg._aborto)


def test_el_estado_del_encabezado_dice_enlace_caido(app):
    p = _p(config_ruido=ConfigRuido(prob_perdida=0.7), arq="pare_espera")
    res = next(r for s in range(40) if (r := simular_parametros(p, s, max_reintentos=5)).caido)
    app.transmision.cargar(res, app.columna.parametros())
    assert app.v_estado.get() == "Enlace caído"


def test_un_resultado_normal_limpia_el_aviso_de_caida(app):
    pg = app.enlace
    _esperar(app)
    sin_ruido = simular_parametros(_p(config_ruido=ConfigRuido(), sentido=Sentido.DUPLEX))
    pg.mostrar(sin_ruido)
    from tele_ir_link.ui import theme
    assert pg.v_aviso.get() == "Retroceda N (N = 4)" and pg.aviso.cget("bg") == theme.PAPEL


def test_la_bitacora_marca_detectada_y_no_detectada(app):
    pg = app.enlace
    esc, e = _escenario_con("vrc", True)
    from tele_ir_link.arq import Estadisticas
    pg.mostrar(Resultado(esc, Estadisticas(), b"", Sentido.DUPLEX))
    k = esc.eventos.index(e) + 1
    pg.cursor, pg._idx_cache = e.t, -1
    pg._dibujar_todo()
    assert E.indice_evento(esc, e.t) >= k
    assert "no detectada" in _textos(pg.cvb)
    esc2, e2 = _escenario_con("crc", False)
    pg.mostrar(Resultado(esc2, Estadisticas(), b"", Sentido.DUPLEX))
    pg.cursor, pg._idx_cache = e2.t, -1
    pg._dibujar_todo()
    assert "detectada" in _textos(pg.cvb) and "no detectada" not in _textos(pg.cvb)
    assert "CRC no coincide" in _textos(pg.cvd)


def test_el_diagrama_marca_la_trama_danada_que_paso_la_verificacion(app):
    pg = app.enlace
    esc, e = _escenario_con("vrc", True)
    from tele_ir_link.arq import Estadisticas
    pg.mostrar(Resultado(esc, Estadisticas(), b"", Sentido.DUPLEX))
    pg.cursor, pg._idx_cache = e.t, -1       # justo cuando llega la dañada que no se detectó
    pg._dibujar_todo()
    textos = _textos(pg.cvd)
    llegadas = [x for x in esc.eventos if x.tipo is TipoEvento.DATOS and x.estado is Estado.DANADA
                and x.t <= e.t]
    sin = sum(1 for x in llegadas if E.danada_sin_detectar(esc, x))
    # la más reciente es la de mayor prioridad: siempre se ve; las que se encimarían se ocultan
    assert sin >= 1 and "dañada, VRC no la detectó" in textos
    assert textos.count("dañada, VRC no la detectó") <= sin
    assert textos.count("VRC no coincide") <= len(llegadas) - sin     # solo las que sí fallaron


def test_la_simulacion_corre_en_un_hilo_y_no_bloquea(app, monkeypatch):
    pg = app.enlace
    _esperar(app)
    soltar, empezo = threading.Event(), threading.Event()
    original = simulacion.simular_parametros

    def lenta(p, *a, **k):
        empezo.set()
        assert soltar.wait(5)
        return original(p, *a, **k)

    from tele_ir_link.ui import app as ventana
    monkeypatch.setattr(ventana, "simular_parametros", lenta)
    app.columna.v_arq.set("Pare y espere")
    app.columna._emitir()
    _lanzar_ya(app)
    assert empezo.wait(5)
    assert app._hilo.is_alive() and pg.esc.modo != "pare_espera"   # la ventana sigue viva
    app.update()
    soltar.set()
    app.esperar_simulacion()
    assert pg.esc.modo == "pare_espera"


def test_un_resultado_viejo_no_pisa_al_nuevo(app, monkeypatch):
    pg = app.enlace
    _esperar(app)
    soltar = threading.Event()
    original = simulacion.simular_parametros
    llamadas = []

    def lenta_la_primera(p, *a, **k):
        llamadas.append(p.arq)
        if p.arq == "pare_espera":
            assert soltar.wait(5)
        return original(p, *a, **k)

    from tele_ir_link.ui import app as ventana
    monkeypatch.setattr(ventana, "simular_parametros", lenta_la_primera)
    app.columna.v_arq.set("Pare y espere")
    app.columna._emitir()
    _lanzar_ya(app)                                         # primera, queda esperando
    primero = app._hilo
    app.columna.v_arq.set("Rechazo selectivo")
    app.columna._emitir()
    _lanzar_ya(app)                                         # segunda: la que vale
    app._hilo.join(5)
    soltar.set()
    primero.join(5)
    app._recoger()
    assert pg.esc.modo == "rechazo_selectivo"
    assert llamadas == ["pare_espera", "rechazo_selectivo"]


def test_un_error_al_simular_se_avisa_sin_romper_la_pestana(app, monkeypatch):
    pg = app.enlace
    _esperar(app)
    from tele_ir_link.ui import app as ventana

    def falla(p, *a, **k):
        raise ValueError("parámetro inválido")

    monkeypatch.setattr(ventana, "simular_parametros", falla)
    app._lanzar()
    app.esperar_simulacion()
    assert pg.v_aviso.get() == "No se pudo simular: parámetro inválido"
    assert app.v_estado.get() == "No se pudo simular"


def test_la_camara_lenta_depende_de_la_escala(app, cambiar):
    tr, barra = app.transmision, app.barra
    _esperar(app)
    assert tr.escala == E.ESCALA_US
    assert list(barra.cb_factor.cget("values")) == ["× 100 000", "× 500 000", "× 1 000 000",
                                                    "× 5 000 000"]
    assert barra.v_factor.get() == "× 500 000"
    cambiar(medio="infrarrojo", distancia_m=1.0)
    _esperar(app)
    assert tr.escala.sufijo == "ms" and barra.v_factor.get().startswith("×")
    assert 0.5 <= tr.duracion_real <= 120.0                 # nunca una espera de horas
    rapida = list(barra.cb_factor.cget("values"))[0]
    barra.v_factor.set(rapida)
    barra._al_cambiar_factor()
    assert tr.seg_por_marca == E.rotulos_factor(tr.escala)[rapida]


def test_reiniciar_pasa_a_la_semilla_siguiente_y_la_misma_repite(app):
    tr = app.transmision
    _esperar(app)
    semilla, eventos = tr.semilla, list(tr.eventos)
    assert app.barra.v_semilla.get() == f"Semilla {semilla}"
    app.columna._emitir()
    app._lanzar()                                           # mismos parámetros y semilla
    app.esperar_simulacion()
    assert tr.eventos == eventos
    app.reiniciar()
    app.esperar_simulacion()
    assert tr.semilla == semilla + 1 and tr.k == 0 and tr.reproduciendo
    assert app.barra.v_semilla.get() == f"Semilla {semilla + 1}"
    assert tr.eventos != eventos
