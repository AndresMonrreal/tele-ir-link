"""Temporizador y aborto en la interfaz: tramo punteado, reintento n de N, "A se rinde",
la etiqueta del ARQ con su ventana y la tarjeta de Comparar con los números de la corrida
animada. Todo se lee de la lista de eventos: arq.py no cambia."""

from dataclasses import replace

import pytest

from tele_ir_link.arq import MODOS
from tele_ir_link.canal import Sentido
from tele_ir_link.eventos import TipoEvento
from tele_ir_link.ui import casos, theme
from tele_ir_link.ui import comparar as C
from tele_ir_link.ui import enlace as E
from tele_ir_link.ui import parametros as P
from tele_ir_link.ui import transmision as T
from tele_ir_link.ui.parametros import Parametros, nombre_arq
from tele_ir_link.ui.simulacion import simular_parametros

REINTENTOS = casos.REINTENTOS_CORTADO
TRAMA_QUE_ABANDONA = {"pare_espera": 1, "retroceda_n": 0, "rechazo_selectivo": 0}


def _p(**cambios):
    base = dict(medio=P.MEDIO_SIMULACION, distancia_m=100.0, sentido=Sentido.DUPLEX,
                ruido="sin ruido", config_ruido=P.config_de_ruido("blanco", "sin ruido"),
                deteccion="crc", arq="retroceda_n", ventana=4, fragmento=12,
                mensaje=P.MENSAJE_DEFECTO, caso=casos.CORTADO)
    base.update(cambios)
    return Parametros(**base)


def _textos(canvas):
    return [canvas.itemcget(i, "text") for i in canvas.find_all() if canvas.type(i) == "text"]


@pytest.fixture(scope="module", params=MODOS)
def cortado(request):
    res = simular_parametros(_p(arq=request.param))
    return request.param, res, E.vencimientos(res.escenario, res.max_reintentos, True)


# ------------------------------------------------------------------ etiqueta del ARQ

def test_nombre_del_arq_con_la_ventana_real():
    assert nombre_arq("retroceda_n", 4) == "Retroceda N (N = 4)"
    assert nombre_arq("retroceda_n", 2) == "Retroceda N (N = 2: el retroceda dos de clase)"
    assert nombre_arq("retroceda_n", 7) == "Retroceda N (N = 7)"
    assert nombre_arq("pare_espera", 4) == "Pare y espere"
    assert nombre_arq("rechazo_selectivo", 2) == "Rechazo selectivo"


def test_el_combobox_de_la_columna_deja_retroceda_n_sin_ventana():
    assert "Retroceda N" in P.NOMBRES_ARQ.values()
    assert not any("N =" in n for n in P.NOMBRES_ARQ.values())


def test_la_descripcion_del_enlace_muestra_la_ventana_real(app):
    pg = app.enlace
    pg.mostrar(simular_parametros(_p(caso=casos.ALEATORIO, ventana=4)))
    assert pg.v_aviso.get().startswith("Retroceda N (N = 4)")
    pg.mostrar(simular_parametros(_p(caso=casos.ALEATORIO, ventana=2)))
    assert "N = 2: el retroceda dos de clase" in pg.v_aviso.get()
    pg.mostrar(simular_parametros(_p(caso=casos.ALEATORIO, arq="pare_espera")))
    assert pg.v_aviso.get().startswith("Pare y espere") and "N =" not in pg.v_aviso.get()


# ------------------------------------------------------------------ nota del caso

def test_la_nota_de_enlace_cortado_dice_donde_se_corta_y_no_nombra_la_trama_que_abandona():
    nota = casos.planear(casos.CORTADO, P.MENSAJE_DEFECTO.encode(), 12).nota
    assert "el canal se corta en el primer envío de la trama 1" in nota
    assert "no pasa nada en ningún sentido" in nota and "Máximo de reintentos reducido a 3 para este caso (normal: 30)" in nota
    assert "todo se pierde" not in nota


# ------------------------------------------------------------------ vencimientos y aborto

def test_el_ultimo_temporizador_es_el_unico_que_se_rinde(cortado):
    modo, res, venc = cortado
    assert res.caido and res.max_reintentos == REINTENTOS
    ultimos = [v for v in venc.values() if v.se_rinde]
    assert len(ultimos) == 1 and ultimos[0].indice == max(venc)
    assert ultimos[0].seq == TRAMA_QUE_ABANDONA[modo]
    assert E.trama_abandonada(res.escenario) == TRAMA_QUE_ABANDONA[modo]
    assert all(v.n <= REINTENTOS and v.maximo == REINTENTOS for v in venc.values())


def test_cada_trama_cuenta_sus_reintentos_hasta_el_tope(cortado):
    modo, res, venc = cortado
    por_trama = {}
    for v in venc.values():
        por_trama.setdefault(v.seq, []).append(v)
    for seq, lista in por_trama.items():
        assert [v.n for v in lista][:REINTENTOS] == list(range(1, min(len(lista), REINTENTOS) + 1))
    rinde = TRAMA_QUE_ABANDONA[modo]
    assert len(por_trama[rinde]) == REINTENTOS + 1       # el vencimiento que ya no reenvía


def test_rechazo_selectivo_junta_trece_vencimientos_y_los_otros_cuatro():
    cuenta = {m: len(E.vencimientos((r := simular_parametros(_p(arq=m))).escenario,
                                    r.max_reintentos, True)) for m in MODOS}
    assert cuenta == {"pare_espera": 4, "retroceda_n": 4, "rechazo_selectivo": 13}


def test_el_aviso_de_aborto_es_igual_en_los_tres_arq_y_nombra_la_trama(cortado):
    modo, res, _ = cortado
    n = TRAMA_QUE_ABANDONA[modo]
    assert E.mensaje_aborto(n, 3) == f"A se rinde: la trama {n} no se confirmó tras 3 reintentos"
    assert E.mensaje_aborto(1, 1).endswith("tras 1 reintento")


def test_lo_que_se_reenvia_depende_del_arq():
    r = simular_parametros(_p(arq="retroceda_n"))
    assert {v.reenvio for v in E.vencimientos(r.escenario, 3, True).values()} == {"desde la 0"}
    r = simular_parametros(_p(arq="retroceda_n", ventana=1))
    assert {v.reenvio for v in E.vencimientos(r.escenario, 3, True).values()} == {"reenvía la 1"}
    r = simular_parametros(_p(arq="pare_espera"))
    assert {v.reenvio for v in E.vencimientos(r.escenario, 3, True).values()} == {"reenvía la 1"}
    r = simular_parametros(_p(arq="rechazo_selectivo"))
    assert all(v.reenvio == f"reenvía la {v.seq}" for v in E.vencimientos(
        r.escenario, 3, True).values())


def test_el_tramo_punteado_va_del_envio_al_vencimiento(cortado):
    _, res, venc = cortado
    esc = res.escenario
    for v in venc.values():
        envios = [e.t_salida for e in esc.eventos
                  if e.tipo is TipoEvento.DATOS and e.seq == v.seq and e.t_salida < v.t_vence]
        assert v.t_inicio in envios and v.t_inicio < v.t_vence


def test_con_un_ack_que_reinicia_el_temporizador_el_tramo_empieza_en_el_ack():
    res = simular_parametros(_p(caso=casos.PERDIDA, arq="retroceda_n"))
    esc = res.escenario
    v = next(iter(E.vencimientos(esc, 30).values()))
    ack = next(e for e in esc.eventos if e.tipo is TipoEvento.ACK and e.seq == 0)
    envio_1 = max(e.t_salida for e in esc.eventos
                  if e.tipo is TipoEvento.DATOS and e.seq == v.seq and e.t_salida < v.t_vence)
    assert v.seq == 1 and v.t_inicio == pytest.approx(max(envio_1, ack.t))


def test_un_temporizador_sin_caida_no_se_rinde():
    res = simular_parametros(_p(caso=casos.PERDIDA, arq="pare_espera"))
    venc = E.vencimientos(res.escenario, res.max_reintentos, bool(res.caido))
    assert venc and not res.caido and not any(v.se_rinde for v in venc.values())
    assert [v.reintento for v in venc.values()] == ["reintento 1 de 30"]


def test_los_carriles_no_encaraman_tramos_que_se_cruzan(cortado):
    _, _, venc = cortado
    carril = E.carriles_vencimientos(venc)
    for i, a in venc.items():
        for j, b in venc.items():
            if i < j and carril[i] == carril[j]:
                assert a.t_vence <= b.t_inicio + 1e-12 or b.t_vence <= a.t_inicio + 1e-12


def test_los_rotulos_van_de_mas_completo_a_mas_corto(cortado):
    _, _, venc = cortado
    normal = next(v for v in venc.values() if not v.se_rinde)
    r = E.rotulos_vencimiento(normal)
    assert r[0].startswith("vence · ") and normal.reenvio in r[0] and normal.reintento in r[0]
    assert [len(x) for x in r] == sorted((len(x) for x in r), reverse=True)
    fin = E.rotulos_vencimiento(next(v for v in venc.values() if v.se_rinde))
    assert fin[-1] == "A se rinde" and all(x.startswith("A se rinde") for x in fin)


def test_el_texto_del_evento_dice_el_reintento_y_el_aborto(cortado):
    _, res, venc = cortado
    esc = res.escenario
    primero = min(venc)
    assert E.texto_evento(esc, primero + 1, venc[primero]).endswith(
        f"({venc[primero].reintento_con_nota}). A {venc[primero].reenvio}."
        if venc[primero].reenvio.startswith("reenvía")
        else f"({venc[primero].reintento_con_nota}). A reenvía {venc[primero].reenvio}.")
    ultimo = max(venc)
    assert E.mensaje_aborto(venc[ultimo].seq, REINTENTOS) in E.texto_evento(
        esc, ultimo + 1, venc[ultimo])


# ------------------------------------------------------------------ Detección y Hamming

def _sin_llegar(tr):
    """Los temporizadores cuya trama en foco no llegó a B (los otros hablan de la última que sí)."""
    salida = []
    for i in tr.vencimientos():
        tr.ir_a(i + 1)
        if tr.foco().escena.recibida is None:
            salida.append(i)
    return salida


@pytest.mark.parametrize("modo", MODOS)
def test_la_decision_del_receptor_en_cada_temporizador(modo):
    tr = T.Transmision()
    tr.cargar(simular_parametros(_p(arq=modo)))
    venc = tr.vencimientos()
    sin = _sin_llegar(tr)
    assert sin and max(venc) in sin
    for i in sin:
        v = venc[i]
        tr.ir_a(i + 1)
        esperado = ("B no recibió nada que revisar: la trama %d quedó abandonada" % v.seq
                    if v.se_rinde else f"B no recibió nada que revisar ({v.reintento_con_nota})")
        assert tr.foco().decision.texto == esperado
    tr.ir_a(sin[0] + 1)
    assert tr.foco().decision.texto.endswith(f"({venc[sin[0]].reintento_con_nota})")


def test_las_pestanas_deteccion_y_hamming_dicen_el_reintento_y_el_abandono(app):
    c = app.columna
    c.v_caso.set(casos.NOMBRES_CASO[casos.CORTADO])
    c._emitir()
    app.esperar_simulacion()
    tr = app.transmision
    venc = tr.vencimientos()
    sin = _sin_llegar(tr)
    for nombre, pg in (("Detección", app.deteccion), ("Hamming", app.hamming)):
        app.seleccionar(nombre)
        for i in (sin[0], sin[-1]):
            tr.ir_a(i + 1)
            app.update()
            esperado = tr.foco().decision.texto
            assert pg.v_sin.get() == esperado
            assert ("abandonada" in esperado) == venc[i].se_rinde
            assert venc[i].se_rinde or f"({venc[i].reintento_con_nota})" in esperado


# ------------------------------------------------------------------ Enlace

@pytest.mark.parametrize("modo", MODOS)
def test_enlace_cortado_muestra_el_aborto_en_el_aviso_y_la_marca_roja(app, modo):
    pg = app.enlace
    res = simular_parametros(_p(arq=modo))
    pg.mostrar(res)
    n = TRAMA_QUE_ABANDONA[modo]
    assert pg.v_aviso.get().endswith(E.mensaje_aborto(n, REINTENTOS))
    assert pg.aviso.cget("bg") == theme.ERROR
    pg.cursor, pg._idx_cache = pg.t_total, -1
    pg._dibujar_todo()
    cv = pg.cvd
    rojos = [i for i in cv.find_all() if cv.type(i) == "oval" and cv.itemcget(i, "fill") ==
             theme.ERROR]
    assert len(rojos) == 1                                   # la marca "A se rinde"
    assert any(t.startswith("A se rinde") for t in _textos(cv))
    punteados = [i for i in cv.find_all() if cv.type(i) == "line" and cv.itemcget(i, "dash")
                 and cv.itemcget(i, "fill") in (theme.TINTA2, theme.ERROR)
                 and cv.coords(i)[1] < E.Y_A]
    assert punteados                                         # el tramo punteado sobre A
    k = len(res.escenario.eventos)
    pg.cursor = max(v.t_vence for v in pg._venc.values())
    pg._paso = None
    pg._idx_cache = -1
    pg._dibujar_todo()
    ultimo = max(pg._venc)
    assert E.mensaje_aborto(n, REINTENTOS) in E.texto_evento(res.escenario, ultimo + 1,
                                                             pg._venc[ultimo])


def test_los_rotulos_de_vencimiento_de_rechazo_selectivo_se_leen(app):
    """Los 13 vencimientos de Rechazo selectivo: ningún texto del diagrama se encima."""
    pg = app.enlace
    pg.mostrar(simular_parametros(_p(arq="rechazo_selectivo")))
    assert len(pg._venc) == 13
    mensajes = []
    for t in sorted({v.t_vence for v in pg._venc.values()}) + [pg.t_total]:
        pg.cursor, pg._idx_cache = t, -1
        pg._dibujar_todo()
        cv = pg.cvd
        cajas = [(cv.itemcget(i, "text"), cv.bbox(i)) for i in cv.find_all()
                 if cv.type(i) == "text" and cv.bbox(i)[0] >= E.X_BASE - 4
                 and cv.bbox(i)[2] <= int(cv.cget("width"))]
        for k, a in enumerate(cajas):
            for b in cajas[k + 1:]:
                assert not (a[1][0] < b[1][2] and b[1][0] < a[1][2]
                            and a[1][1] < b[1][3] and b[1][1] < a[1][3]), (t, a[0], b[0])
        mensajes += [x for x in _textos(cv) if x.startswith(("vence", "A se rinde"))]
    assert mensajes                                       # sí se ve algún vencimiento rotulado


# ------------------------------------------------------------------ Comparar

def _abrir(app, **cambios):
    c = app.columna
    c.v_caso.set(casos.NOMBRES_CASO[cambios.get("caso", casos.ALEATORIO)])
    c.v_arq.set(P.NOMBRES_ARQ[cambios.get("arq", "retroceda_n")])
    c._emitir()
    app.esperar_simulacion()
    app.seleccionar("Comparar ARQ")
    app.update()
    app.comparar.esperar_simulacion()
    app.update()
    return app.comparar


def test_las_tarjetas_traen_los_numeros_de_la_corrida_animada(app):
    pg = _abrir(app)
    for modo, res in pg.corridas.items():
        c = pg.cifras[modo]
        assert c.tiempo_s == C.tiempo_total(res) and c.retransmisiones == res.stats.retransmisiones
        assert c.tramas_enviadas == res.stats.tramas_enviadas
        textos = _textos(pg.tarjetas[modo])
        assert P.formato_tiempo(c.tiempo_s) in textos
        assert "Temporizadores vencidos" in textos and "Temporizadores" not in textos
    assert "Retroceda N (N = 4)" in _textos(pg.tarjetas["retroceda_n"])
    assert "Pare y espere" in _textos(pg.tarjetas["pare_espera"])


def test_la_tarjeta_pone_el_promedio_en_una_linea_al_pie(app):
    pg = _abrir(app)
    for modo, r in pg.resumen.items():
        pie = [t for t in _textos(pg.tarjetas[modo]) if t.startswith("Promedio de")]
        assert len(pie) == 1 and pie[0].startswith(f"Promedio de {r.corridas} corridas: ")


def test_el_carril_de_la_columna_va_resaltado_y_es_el_del_enlace(app):
    pg = _abrir(app)
    assert pg.corridas["retroceda_n"] is app.transmision.resultado

    def bordes(modo):
        cv = pg.cvs[modo]
        return [i for i in cv.find_all() if cv.type(i) == "rectangle"
                and cv.itemcget(i, "outline") == theme.DATOS]

    assert bordes("retroceda_n") and not bordes("pare_espera") \
        and not bordes("rechazo_selectivo")


@pytest.mark.parametrize("arq", MODOS)
def test_si_un_modo_se_cae_su_tarjeta_dice_en_que_trama_se_rindio_a(app, arq):
    pg = _abrir(app, caso=casos.CORTADO, arq=arq)
    assert pg.resumen is None and all(t.winfo_ismapped() for t in pg.tarjetas.values())
    for modo in MODOS:
        n = TRAMA_QUE_ABANDONA[modo]
        assert f"A se rinde en la trama {n}" in _textos(pg.tarjetas[modo])
        assert pg.cifras[modo].se_rinde == n and not pg.cifras[modo].correcta
        assert not any(t.startswith("Promedio de") for t in _textos(pg.tarjetas[modo]))
    assert "Más rápido" not in [t for m in MODOS for t in _textos(pg.tarjetas[m])]
    pg.cursor = pg.t_total
    pg._dibujar_todo()
    for modo in MODOS:
        assert any(t.startswith("Enlace caído a los") and
                   t.endswith(f"A se rinde en la trama {TRAMA_QUE_ABANDONA[modo]}")
                   for t in _textos(pg.cvs[modo]))


def test_los_temporizadores_vencidos_de_selectivo_no_se_presentan_como_comparables(app):
    pg = _abrir(app, caso=casos.CORTADO)
    assert [pg.cifras[m].vencidos for m in MODOS] == [4, 4, 13]
    assert all("Temporizadores vencidos" in _textos(pg.tarjetas[m]) for m in MODOS)


def test_usar_este_metodo_cambia_el_arq_de_la_columna(app):
    pg = _abrir(app)
    assert pg.b_usar["retroceda_n"].cget("state") == "disabled"      # ya es el de la columna
    assert pg.b_usar["pare_espera"].cget("state") == "normal"
    assert pg.b_usar["pare_espera"].cget("text") == "Usar este método"
    pg.b_usar["rechazo_selectivo"].invoke()
    app.esperar_simulacion()
    assert app.columna.parametros().arq == "rechazo_selectivo"
    assert app.transmision.resultado.escenario.modo == "rechazo_selectivo"
    pg.esperar_simulacion()
    app.update()
    assert pg.b_usar["rechazo_selectivo"].cget("state") == "disabled"
    assert pg.b_usar["retroceda_n"].cget("state") == "normal"


def test_mas_rapido_de_la_corrida_ignora_al_que_no_entrega():
    base = dict(eficiencia=1.0, retransmisiones=0, vencidos=0, tramas_enviadas=1, se_rinde=None)
    c = {"pare_espera": C.CifrasCorrida("pare_espera", 30e-6, correcta=True, **base),
         "retroceda_n": C.CifrasCorrida("retroceda_n", 10e-6, correcta=False, **base),
         "rechazo_selectivo": C.CifrasCorrida("rechazo_selectivo", 20e-6, correcta=True, **base)}
    assert C.mas_rapido_corrida(c) == "rechazo_selectivo"
    assert C.mas_rapido_corrida({m: replace(x, correcta=False) for m, x in c.items()}) is None


def _cifra(modo, t, correcta=True, efi=1.0, se_rinde=None):
    return C.CifrasCorrida(modo, t, efi, 0, 0, 1, correcta, se_rinde)


def test_la_conclusion_sale_de_la_corrida_animada_y_coincide_con_mas_rapido(app):
    pg = _abrir(app)
    mejor = C.mas_rapido_corrida(pg.cifras)
    assert pg.v_conclusion.get().startswith(f"{nombre_arq(mejor, 4)} termina primero")
    assert pg.v_conclusion.get().endswith(f"Corrida animada (semilla {app.transmision.semilla}).")
    assert "Promedio" not in pg.v_conclusion.get()
    assert [t for m in MODOS for t in _textos(pg.tarjetas[m]) if t == "Más rápido"] == ["Más rápido"]


def test_la_conclusion_no_cambia_cuando_llega_el_promedio(app):
    pg = _abrir(app)
    assert pg.resumen                                    # el promedio ya llegó
    assert pg.v_conclusion.get() == C.conclusion_corrida(pg.cifras, 4, app.transmision.semilla)


def test_conclusion_corrida_casos():
    s = 7
    c = {"pare_espera": _cifra("pare_espera", 30e-6), "retroceda_n": _cifra("retroceda_n", 20e-6),
         "rechazo_selectivo": _cifra("rechazo_selectivo", 20.3e-6)}
    assert "casi lo mismo" in C.conclusion_corrida({**c, "pare_espera": _cifra("pare_espera", 20.5e-6)}, 4, s)
    t = C.conclusion_corrida(c, 4, s)
    assert t.startswith("Retroceda N (N = 4) termina primero") and "33% menos que Pare y espere" in t
    uno = {**c, "retroceda_n": _cifra("retroceda_n", 5e-6, False, se_rinde=0),
           "rechazo_selectivo": _cifra("rechazo_selectivo", 6e-6, False, se_rinde=0)}
    t = C.conclusion_corrida(uno, 4, s)
    assert t.startswith("Pare y espere es el único") and "A se rindió con Retroceda N (N = 4) en la trama 0" in t
    nadie = {m: _cifra(m, 1e-6, False, se_rinde=1) for m in MODOS}
    assert "ningún modo" in C.conclusion_corrida(nadie, 4, s)
    frugal = {**c, "retroceda_n": _cifra("retroceda_n", 20e-6, efi=0.5),
              "pare_espera": _cifra("pare_espera", 30e-6, efi=1.0)}
    assert "Pare y espere repite menos tramas" in C.conclusion_corrida(frugal, 4, s)


# ------------------------------------------------------------------ el máximo reducido se dice una vez

def test_el_maximo_reducido_se_explica_en_el_enlace_el_diagrama_y_las_pestanas_de_trama(app):
    c = app.columna
    c.v_caso.set(casos.NOMBRES_CASO[casos.CORTADO])
    c.v_arq.set(P.NOMBRES_ARQ["pare_espera"])
    c._emitir()
    app.esperar_simulacion()
    tr = app.transmision
    nota = "máximo reducido para este caso; normal: 30"
    assert "Máximo de reintentos reducido a 3 para este caso (normal: 30)" in tr.resultado.nota_caso
    venc = tr.vencimientos()
    primero = min(venc)
    # el texto del evento (Enlace) y la decisión de Detección y Hamming
    tr.ir_a(primero + 1)
    app.update()
    assert f"(reintento 1 de 3; {nota})" in app.enlace.v_evento_txt.get()
    for pg in (app.deteccion, app.hamming):
        app.seleccionar("Detección" if pg is app.deteccion else "Hamming")
        app.update()
        assert pg.v_sin.get().endswith(f"(reintento 1 de 3; {nota})")
    # en el diagrama la nota va en un solo rótulo, el del primer vencimiento
    app.seleccionar("Enlace")
    pg = app.enlace
    pg.cursor, pg._idx_cache = pg.t_total, -1
    pg._dibujar_todo()
    assert sum(nota in t for t in _textos(pg.cvd)) <= 1
    assert E.rotulos_vencimiento(venc[primero], True)[0].endswith(f"reintento 1 de 3 ({nota})")
    assert all(nota not in r for v in venc.values() for r in E.rotulos_vencimiento(v))
    assert all(nota not in r for v in list(venc.values())[1:]
               for r in E.rotulos_vencimiento(v, False))


def test_con_el_maximo_normal_no_hay_nota():
    res = simular_parametros(_p(caso=casos.PERDIDA, arq="pare_espera"))
    v = next(iter(E.vencimientos(res.escenario, res.max_reintentos).values()))
    assert res.max_reintentos == 30 and not v.reducido
    assert v.reintento_con_nota == "reintento 1 de 30"
    assert "máximo reducido" not in E.texto_evento(res.escenario, v.indice + 1, v)


# ------------------------------------------------------------------ bitácora, lo que ya iba en el canal y prioridad

def _bitacora(pg):
    cv = pg.cvb
    return [cv.itemcget(i, "text") for i in cv.find_all() if cv.type(i) == "text"]


@pytest.mark.parametrize("modo", MODOS)
def test_la_bitacora_dice_lo_mismo_que_la_linea_del_evento_en_los_tres_arq(app, modo):
    res = simular_parametros(_p(arq=modo))
    pg = app.enlace
    pg.mostrar(res)
    esc = res.escenario
    for i, v in pg._venc.items():
        pg.cursor, pg._idx_cache = esc.eventos[i].t, -1
        pg._paso = (esc.eventos[i].t, i + 1)
        pg._dibujar_todo()
        texto = E.descripcion_bitacora(esc, i, v, pg._aborto)
        assert texto in _bitacora(pg)
        assert "retroceda N)" not in texto and "A reenvía desde la" not in texto.replace(
            f"A reenvía desde la {v.seq}.", "")
        sin_nota = replace(v, normal=v.maximo)
        assert texto == E.texto_evento(esc, i + 1, sin_nota)
    ultimo = max(pg._venc)
    assert E.mensaje_aborto(TRAMA_QUE_ABANDONA[modo], REINTENTOS) in         E.descripcion_bitacora(esc, ultimo, pg._venc[ultimo], pg._aborto)


@pytest.mark.parametrize("modo", MODOS)
def test_lo_que_ya_estaba_en_el_canal_se_dice_y_el_ultimo_evento_cierra_con_el_aborto(app, modo):
    res = simular_parametros(_p(arq=modo))
    esc = res.escenario
    ab = E.aborto(esc, res.max_reintentos, True)
    assert ab and ab.seq == TRAMA_QUE_ABANDONA[modo]
    en_canal = [i for i, e in enumerate(esc.eventos) if E.ya_estaba_en_el_canal(e, ab)]
    assert bool(en_canal) == (modo != "pare_espera")      # Pare y espere no tenía nada en vuelo
    for i in en_canal:
        e = esc.eventos[i]
        assert e.t_salida < ab.t < e.t
        assert E.YA_EN_EL_CANAL in E.texto_evento(esc, i + 1, None, ab)
    k = len(esc.eventos)
    ultimo = E.texto_evento(esc, k, E.vencimientos(esc, res.max_reintentos, True).get(k - 1), ab)
    assert ultimo.endswith(E.mensaje_aborto(ab.seq, ab.maximo) + ".")
    if modo != "pare_espera":                 # ahí el último evento es el propio temporizador
        assert k in [i + 1 for i in en_canal] and E.YA_EN_EL_CANAL in ultimo
    # nada que dependa de la caída si el enlace no cayó
    assert E.aborto(esc, res.max_reintentos, False) is None
    assert E.YA_EN_EL_CANAL not in E.texto_evento(esc, k)


@pytest.mark.parametrize("modo", MODOS)
def test_a_se_rinde_se_ve_siempre_y_no_se_encima(app, modo):
    pg = app.enlace
    res = simular_parametros(_p(arq=modo))
    pg.mostrar(res)
    ab = pg._aborto
    tiempos = [e.t for e in res.escenario.eventos if e.t >= ab.t - 1e-12] + [pg.t_total]
    for t in tiempos:
        pg.cursor, pg._idx_cache = t, -1
        pg._dibujar_todo()
        cv = pg.cvd
        cajas = [(cv.itemcget(i, "text"), cv.bbox(i)) for i in cv.find_all()
                 if cv.type(i) == "text" and cv.bbox(i)[0] >= E.X_BASE - 4
                 and cv.bbox(i)[2] <= int(cv.cget("width"))]
        rinde = [c for c in cajas if c[0].startswith("A se rinde")]
        assert len(rinde) == 1, (modo, t)
        for otra in cajas:
            if otra is rinde[0]:
                continue
            a, b = rinde[0][1], otra[1]
            assert not (a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]),                 (modo, t, otra[0])


def test_a_se_rinde_se_dibuja_aunque_ningun_rotulo_quepa(app, monkeypatch):
    pg = app.enlace
    pg.mostrar(simular_parametros(_p(arq="retroceda_n")))
    pg.cursor, pg._idx_cache = pg.t_total, -1
    monkeypatch.setattr(type(pg), "_hay_sitio", lambda self, *a, **k: False)
    pg._dibujar_todo()
    assert any(t == "A se rinde" for t in _textos(pg.cvd))
