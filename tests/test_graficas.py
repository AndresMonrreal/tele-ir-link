"""Pestaña Gráficas: la lógica (ui/graficas.py) sin ventana y la pestaña con Tk.

Sin valores fijos del canal ni reloj real: los datos se comparan con lo que calculan
``experimentos.py`` y ``Medio`` en la misma prueba, y los casos de texto usan series armadas a
mano (la función de textos es pura).
"""

import dataclasses
import math

import pytest

from tele_ir_link import experimentos as X
from tele_ir_link.arq import MODOS, NIVELES_RUIDO
from tele_ir_link.canal import MEDIOS, Sentido
from tele_ir_link.ui import graficas as G
from tele_ir_link.ui import parametros as P

PEQUENO = 2          # corridas: las pruebas no necesitan promedios finos


def _params(medio="par_trenzado_utp", distancia=None, sentido=Sentido.DUPLEX, ruido="medio",
            metodo="crc", ventana=4):
    m = MEDIOS[medio]
    return P.Parametros(medio, m.distancia_tipica_m if distancia is None else distancia,
                        sentido, ruido, NIVELES_RUIDO[ruido], metodo, "retroceda_n", ventana,
                        12, "mensaje")


def _serie(modo, valores, *, efi=None, tiempo=None, entrega=None, fallos=None):
    n = len(valores)
    return X.SerieARQ(
        modo, "prob_bit", list(valores), efi or [1.0] * n, [0.0] * n, [0.0] * n, [0.0] * n,
        [0.0] * n, fallos or [0] * n, 10, tiempo or [1e-3] * n, [1e3] * n, entrega or [1.0] * n)


def _resultado(valores=(0.0, 0.001, 0.002), metodo="crc", sentido=Sentido.DUPLEX,
               simplex=True, **por_modo):
    ent = G.EntradaRuido("par_trenzado_utp", 100.0, sentido, metodo, 4, 10)
    series = {m: _serie(m, valores, **por_modo.get(m, {})) for m in MODOS}
    sx = (_serie("retroceda_n", valores, entrega=[1.0, 0.5, 0.0][:len(valores)])
          if simplex and sentido is not Sentido.SIMPLEX else None)
    return G.ResultadoRuido("prob_bit", tuple(valores), series, sx, ent)


# ------------------------------------------------------------------------------ ejes

def test_eje_lineal_marcas_y_posiciones():
    eje = G.eje_lineal(0.0, 0.8, "p", ajustar=False)
    valores = [v for v, _ in eje.marcas]
    assert valores == sorted(valores) and valores[0] == 0.0
    assert all(eje.minimo <= v <= eje.maximo for v in valores)
    assert eje.pos(0.0) == 0.0 and eje.pos(0.8) == 1.0 and eje.pos(0.4) == pytest.approx(0.5)
    assert eje.pos(-5) == 0.0 and eje.pos(99) == 1.0                  # lo de fuera se pega al borde


def test_eje_lineal_con_ajuste_redondea_los_extremos_a_las_marcas():
    eje = G.eje_lineal(-13.0, 31.0, "S/N")
    valores = [v for v, _ in eje.marcas]
    assert eje.minimo <= -13.0 and eje.maximo >= 31.0
    assert valores[0] == eje.minimo and valores[-1] == eje.maximo


def test_eje_lineal_con_rango_vacio_no_divide_entre_cero():
    eje = G.eje_lineal(3.0, 3.0, "x")
    assert eje.maximo > eje.minimo and 0.0 <= eje.pos(3.0) <= 1.0


def test_eje_log_una_marca_por_decada_y_piso():
    eje = G.eje_log(G.PISO_BER, 1.0, "BER", G.formato_potencia)
    assert eje.log and eje.minimo == G.PISO_BER and eje.maximo == 1.0
    assert eje.pos(1.0) == 1.0 and eje.pos(G.PISO_BER) == 0.0
    assert eje.pos(0.0) == 0.0 and eje.pos(1e-300) == 0.0              # bajo el piso: la base
    assert eje.pos(1e-6) == pytest.approx(0.5)
    etiquetas = [e for _, e in eje.marcas]
    assert etiquetas[0] == "10⁻¹²" and etiquetas[-1] == "1"
    exponentes = [round(math.log10(v)) for v, _ in eje.marcas]
    assert len(set(b - a for a, b in zip(exponentes, exponentes[1:]))) == 1   # paso parejo


def test_eje_log_rechaza_extremos_invalidos():
    with pytest.raises(ValueError):
        G.eje_log(0.0, 10.0, "x")
    with pytest.raises(ValueError):
        G.eje_log(10.0, 1.0, "x")


# ------------------------------------------------------------------------ atenuación

def _distancias_de_la_columna(clave):
    lo, hi = P.limites_distancia(MEDIOS[clave])
    return lo, MEDIOS[clave].distancia_tipica_m, hi


@pytest.mark.parametrize("clave", list(MEDIOS))
def test_rango_ampliado_siempre_incluye_la_distancia_actual(clave):
    base = X.rango_distancias(clave)
    for d in _distancias_de_la_columna(clave):
        r = G.rango_ampliado(clave, d)
        assert len(r) == len(base) == G.PUNTOS
        assert r == sorted(r) and r[0] <= d <= r[-1]
        assert r[0] <= MEDIOS[clave].distancia_tipica_m <= r[-1]
        if base[0] <= d <= base[-1]:
            assert r == base                                           # si ya cabe, no cambia


@pytest.mark.parametrize("clave", list(MEDIOS))
def test_graficas_de_atenuacion_salen_del_medio(clave):
    m = MEDIOS[clave]
    for d in _distancias_de_la_columna(clave):
        perdida, snr, ber = G.graficas_atenuacion(clave, d)
        assert [g.eje_x.log for g in (perdida, snr, ber)] == [not m.guiado] * 3
        xs = [x for x, _ in perdida.series[0].puntos]
        assert xs[0] <= d <= xs[-1]
        for (x, y) in perdida.series[0].puntos:
            assert y == pytest.approx(m.perdida_db(x))
        for (x, y) in snr.series[0].puntos:
            assert y == pytest.approx(m.snr_db(x))
        for (x, y) in ber.series[0].puntos:
            assert y == pytest.approx(max(m.prob_error_bit(x), G.PISO_BER))
            assert y >= G.PISO_BER                                     # nunca bajo el piso
        assert ber.eje_y.log and ber.eje_y.minimo == G.PISO_BER


@pytest.mark.parametrize("clave", list(MEDIOS))
def test_marcas_de_distancia_actual_y_tipica(clave):
    m = MEDIOS[clave]
    tipica = m.distancia_tipica_m
    juntas = G.graficas_atenuacion(clave, tipica)[0].marcas
    assert len(juntas) == 1 and juntas[0].valor == tipica
    assert "actual = típica" in juntas[0].etiqueta
    lo, _, hi = _distancias_de_la_columna(clave)
    lejos = lo if abs(math.log(lo / tipica)) > abs(math.log(hi / tipica)) else hi
    marcas = G.graficas_atenuacion(clave, lejos)[0].marcas
    assert [x.estilo for x in marcas] == ["actual", "tipica"]
    assert [x.valor for x in marcas] == [lejos, tipica]
    eje = G.graficas_atenuacion(clave, lejos)[0].eje_x
    assert all(0.0 <= eje.pos(x.valor) <= 1.0 and eje.minimo <= x.valor <= eje.maximo
               for x in marcas)


def test_el_texto_de_la_ber_dice_el_piso_y_el_de_la_perdida_la_forma_del_medio():
    guiado = G.graficas_atenuacion("par_trenzado_utp", 100.0)
    no_guiado = G.graficas_atenuacion("infrarrojo", 1.0)
    for g in (guiado[2], no_guiado[2]):
        assert f"{G.PISO_BER:.0e}" in g.texto and "base" in g.texto and "logarítmico" in g.texto
    assert "lineal" in guiado[0].texto
    assert "logaritmo" in no_guiado[0].texto and "referencia" in no_guiado[0].texto


def test_ber_bajo_el_piso_se_avisa_en_el_texto():
    # a distancia 0 la BER de un medio guiado es despreciable
    ber = G.graficas_atenuacion("fibra_multimodo", 1.0)[2]
    assert "bajo el piso" in ber.texto


# ---------------------------------------------------------------- barridos de ruido

def test_valores_del_barrido_incluyen_los_niveles_de_la_columna():
    for par in ("prob_bit", "prob_rafaga"):
        for nombre, cfg in NIVELES_RUIDO.items():
            v = G.valores_barrido(par, getattr(cfg, par))
            assert v == tuple(sorted(set(v))) and v[0] == 0.0
            assert getattr(cfg, par) in v
    assert 0.0042 in G.valores_barrido("prob_bit", 0.0042)            # un nivel fuera de la rejilla
    assert G.valores_barrido("prob_bit", 0.0) == G.PROB_BIT_BASE


def test_entrada_ruido_solo_depende_de_lo_que_mueve_el_barrido():
    a = _params(ruido="medio")
    b = dataclasses.replace(a, ruido="alto", config_ruido=NIVELES_RUIDO["alto"],
                            mensaje="otro mensaje", fragmento=33, arq="pare_espera")
    assert G.EntradaRuido.desde(a) == G.EntradaRuido.desde(b)
    assert G.EntradaRuido.desde(a) != G.EntradaRuido.desde(
        dataclasses.replace(a, deteccion="hamming"))
    assert G.EntradaRuido.desde(dataclasses.replace(a, ventana=500)).ventana == G.VENTANA_MAX


@pytest.mark.parametrize("parametro", ["prob_bit", "prob_rafaga"])
def test_correr_ruido_da_lo_mismo_que_un_barrido_completo(parametro):
    entrada = G.EntradaRuido.desde(_params(), corridas=PEQUENO)
    valores = G.valores_barrido(parametro, 0.0)[:4]
    res = G.correr_ruido(entrada, parametro, valores)
    completo = X.barrido_ruido(
        parametro, valores, metodo=entrada.metodo, corridas=PEQUENO, medio=entrada.medio,
        distancia_m=entrada.distancia_m, sentido=entrada.sentido, ventana=entrada.ventana,
        tam_fragmento=G.TAM_FRAGMENTO, mensaje=X.MENSAJE_EXPERIMENTO)
    assert set(res.series) == set(MODOS)
    for modo in MODOS:
        for campo in ("eficiencia", "tiempo_total_s", "throughput_Bps", "entrega", "fallos"):
            assert getattr(res.series[modo], campo) == getattr(completo.series[modo], campo)
    assert res.simplex is not None                                      # la columna es dúplex
    assert all(e == 1.0 for e in res.simplex.eficiencia)                # simplex: siempre 1.0
    assert res.valores == tuple(valores) and res.entrada == entrada


def test_correr_ruido_sin_simplex_extra_si_la_columna_ya_es_simplex():
    entrada = G.EntradaRuido.desde(_params(sentido=Sentido.SIMPLEX), corridas=PEQUENO)
    res = G.correr_ruido(entrada, "prob_bit", G.PROB_BIT_BASE[:3])
    assert res.simplex is None
    assert all(e == 1.0 for s in res.series.values() for e in s.eficiencia)


def test_correr_ruido_se_cancela_entre_llamadas():
    entrada = G.EntradaRuido.desde(_params(), corridas=PEQUENO)
    llamadas = []

    def espia(*a, **kw):
        llamadas.append(kw["modos"])
        return X.barrido_ruido(*a, **kw)

    with pytest.raises(InterruptedError):
        G.correr_ruido(entrada, "prob_bit", G.PROB_BIT_BASE[:2],
                       cancelado=lambda: len(llamadas) >= 1, barrido=espia)
    assert len(llamadas) == 1                         # no siguió con los demás modos
    with pytest.raises(InterruptedError):
        G.correr_ruido(entrada, "prob_bit", G.PROB_BIT_BASE[:2], cancelado=lambda: True,
                       barrido=espia)
    assert len(llamadas) == 1                         # ni siquiera empezó


# ------------------------------------------------------------------- series y textos

def test_simplex_solo_va_en_eficiencia_y_entrega():
    efi, medio, ent = G.graficas_ruido(_resultado(), 0.001, "medio")
    assert [s.clave for s in efi.series] == [*MODOS, G.COLOR_SIMPLEX]
    assert [s.clave for s in ent.series] == [*MODOS, G.COLOR_SIMPLEX]
    assert [s.clave for s in medio.series] == list(MODOS)
    assert [s.punteada for s in efi.series] == [False, False, False, True]
    sin = G.graficas_ruido(_resultado(simplex=False), 0.001, "medio")
    assert all(G.COLOR_SIMPLEX not in [s.clave for s in g.series] for g in sin)


def test_la_vista_cambia_la_grafica_central_sin_simplex():
    res = _resultado()
    tiempo = G.graficas_ruido(res, 0.001, "medio", "tiempo")[1]
    tasa = G.graficas_ruido(res, 0.001, "medio", "rendimiento")[1]
    assert "Tiempo total" in tiempo.titulo and "Rendimiento" in tasa.titulo
    assert tiempo.eje_y.titulo.startswith("Tiempo total") and "B/s" in tasa.eje_y.titulo
    assert all(s.clave != G.COLOR_SIMPLEX for s in tiempo.series + tasa.series)


def test_las_marcas_y_los_ejes_del_ruido():
    res = _resultado(valores=(0.0, 0.001, 0.002))
    efi = G.graficas_ruido(res, 0.001, "medio")[0]
    assert [m.estilo for m in efi.marcas] == ["ruido"] and efi.marcas[0].valor == 0.001
    assert "medio" in efi.marcas[0].etiqueta
    assert not efi.eje_x.log and efi.eje_x.minimo == 0.0 and efi.eje_x.maximo >= 0.002
    assert efi.eje_y.minimo == 0.0 and efi.eje_y.maximo == 1.0
    assert all(len(s.puntos) == 3 for s in efi.series)


def test_las_caidas_se_marcan_en_los_puntos_donde_hubo_fallos():
    res = _resultado(pare_espera=dict(fallos=[0, 0, 3]))
    for g in G.graficas_ruido(res, 0.0, "sin ruido"):
        pare = next(s for s in g.series if s.clave == "pare_espera")
        assert pare.caidas == (2,)
        assert all(s.caidas == () for s in g.series if s.clave != "pare_espera")
    assert "×" in G.graficas_ruido(res, 0.0, "sin ruido")[0].texto


def test_texto_de_simplex_dice_eficiencia_1_pero_no_entrega():
    efi, _, ent = G.graficas_ruido(_resultado(), 0.001, "medio")
    for g in (efi, ent):
        assert "Simplex" in g.texto and "eficiencia 1.0 pero no entrega" in g.texto
    assert "50%" in ent.texto or "0%" in ent.texto                       # su entrega mínima


def test_texto_de_eficiencia_en_simplex_avisa_que_engana():
    res = _resultado(sentido=Sentido.SIMPLEX)
    efi = G.graficas_ruido(res, 0.001, "medio")[0]
    assert "1.0 aunque el mensaje no llegue" in efi.texto and "entrega" in efi.texto


def test_texto_del_tiempo_nombra_al_mas_lento_y_explica_pare_y_espere():
    res = _resultado(
        pare_espera=dict(efi=[1.0, 0.95, 0.9], tiempo=[2e-3, 3e-3, 4e-3]),
        retroceda_n=dict(efi=[1.0, 0.95, 0.9], tiempo=[1e-3, 1.5e-3, 2e-3]),
        rechazo_selectivo=dict(efi=[1.0, 0.95, 0.9], tiempo=[1e-3, 1.4e-3, 2e-3]))
    texto = G.graficas_ruido(res, 0.001, "medio")[1].texto
    assert "Pare y espere es el más lento" in texto
    assert "2.1 veces lo de Rechazo selectivo" in texto                  # 3.0 / 1.4
    assert "no lo delata" in texto and "Simplex no aparece" in texto
    tasa = G.graficas_ruido(res, 0.001, "medio", "rendimiento")[1].texto
    assert "más lento" in tasa


def test_texto_del_tiempo_con_datos_reales_coincide_con_el_barrido():
    entrada = G.EntradaRuido.desde(_params(), corridas=PEQUENO)
    valores = G.valores_barrido("prob_bit", 0.001)
    res = G.correr_ruido(entrada, "prob_bit", valores)
    i = valores.index(0.001)
    tiempos = {m: s.tiempo_total_s[i] for m, s in res.series.items() if not s.fallos[i]}
    lento = max(tiempos, key=tiempos.get)
    texto = G.graficas_ruido(res, 0.001, "medio")[1].texto
    assert f"{P.NOMBRES_ARQ[lento]} es el más lento ({P.formato_tiempo(tiempos[lento])}" in texto


def test_el_tiempo_no_se_compara_si_cayo_un_enlace_en_el_nivel_de_la_columna():
    res = _resultado(pare_espera=dict(fallos=[0, 2, 0]), retroceda_n=dict(fallos=[0, 1, 0]))
    assert "no es comparable" in G.graficas_ruido(res, 0.001, "medio")[1].texto


def test_la_entrega_explica_las_tramas_mal_corregidas_con_hamming():
    # la entrega baja sin caídas: B aceptó tramas alteradas
    baja = dict(entrega=[1.0, 0.7, 0.4])
    res = _resultado(metodo="hamming", pare_espera=baja, retroceda_n=baja)
    texto = G.graficas_ruido(res, 0.001, "medio")[2].texto
    assert "sin que el enlace caiga" in texto and "Hamming corrige 1 bit por bloque" in texto
    assert "B acepta la trama con error" in texto


def test_la_entrega_explica_los_errores_sin_detectar_de_otros_metodos():
    baja = dict(entrega=[1.0, 0.7, 0.4])
    vrc = G.graficas_ruido(_resultado(metodo="vrc", pare_espera=baja), 0.001, "medio")[2].texto
    assert P.NOMBRES_DETECCION["vrc"] in vrc and "no detecta todos los errores" in vrc
    assert "Hamming" not in vrc
    sin = G.graficas_ruido(_resultado(metodo="ninguno", pare_espera=baja), 0.001, "medio")[2].texto
    assert "sin detección" in sin


def test_sin_entrega_baja_o_con_caidas_no_hay_explicacion_de_tramas_alteradas():
    limpio = G.graficas_ruido(_resultado(metodo="hamming"), 0.001, "medio")[2].texto
    assert "sin que el enlace caiga" not in limpio
    caida = dict(entrega=[1.0, 0.0, 0.0], fallos=[0, 5, 5])
    con_caida = G.graficas_ruido(_resultado(metodo="hamming", pare_espera=caida,
                                            retroceda_n=caida, rechazo_selectivo=caida),
                                 0.001, "medio")[2].texto
    assert "sin que el enlace caiga" not in con_caida and "×" in con_caida


def test_el_ruido_propio_del_medio_se_menciona_si_la_entrega_baja_con_ruido_cero():
    baja = dict(entrega=[0.8, 0.7, 0.4])
    texto = G.graficas_ruido(_resultado(metodo="hamming", pare_espera=baja), 0.0, "sin ruido")[2].texto
    assert "el medio aporta el suyo" in texto


def test_unidades_y_formatos():
    assert G.unidad_tiempo(2.5) == (1.0, "s") and G.unidad_tiempo(3e-3) == (1e-3, "ms")
    assert G.unidad_tiempo(3e-6) == (1e-6, "µs") and G.unidad_tiempo(3e-9) == (1e-9, "ns")
    assert G.unidad_tasa(5e6) == (1e6, "MB/s") and G.unidad_tasa(5.0) == (1.0, "B/s")
    assert G.formato_tasa(2.5e6) == "2.50 MB/s" and G.formato_tasa(12) == "12 B/s"


def test_la_nota_dice_las_corridas_y_el_mensaje_del_experimento():
    nota = G.nota_corridas(G.EntradaRuido.desde(_params(), corridas=7))
    n = len(X.MENSAJE_EXPERIMENTO)
    assert "promedio de 7 corridas" in nota
    assert f"{n} bytes en {-(-n // G.TAM_FRAGMENTO)} tramas de {G.TAM_FRAGMENTO}" in nota


# ------------------------------------------------------------------ la pestaña (Tk)

@pytest.fixture
def pestana(app, monkeypatch):
    monkeypatch.setattr(G, "CORRIDAS", PEQUENO)
    return app.graficas


def _con_items(cv):
    return len(cv.find_all()) > 0


def test_no_calcula_mientras_no_se_ve(app, pestana):
    gen = pestana._gen
    pestana.actualizar(_params())
    assert pestana._debounce is None and pestana._gen == gen and not pestana._hilos
    assert pestana._sucio


def test_al_abrirla_calcula_y_dibuja(app, pestana):
    app.seleccionar("Gráficas")
    app.update()
    pestana.esperar_calculo()
    assert set(pestana.resultados) == {"prob_bit", "prob_rafaga"}
    for clave in ("atenuacion", "prob_bit", "prob_rafaga"):
        assert len(pestana.graficas[clave]) == 3
        assert all(_con_items(cv) for cv in pestana.cvs[clave])
        assert all(v.get() for v in pestana.textos[clave])
    assert "promedio de 2 corridas" in pestana.v_nota.get()
    assert pestana.v_estado.get() == ""
    assert pestana.resultados["prob_bit"].entrada.corridas == 2


def test_cambiar_el_nivel_de_ruido_mueve_las_marcas_sin_recalcular(app, pestana):
    app.seleccionar("Gráficas")
    app.update()
    pestana.esperar_calculo()
    gen = pestana._gen
    p = pestana.p
    pestana.actualizar(dataclasses.replace(p, ruido="alto", config_ruido=NIVELES_RUIDO["alto"]))
    pestana.esperar_calculo()
    assert pestana._gen == gen and not pestana._hilos
    assert pestana.graficas["prob_bit"][0].marcas[0].valor == NIVELES_RUIDO["alto"].prob_bit
    assert pestana.graficas["prob_rafaga"][0].marcas[0].valor == NIVELES_RUIDO["alto"].prob_rafaga


def test_cambiar_el_medio_cancela_lo_anterior_y_recalcula(app, pestana):
    app.seleccionar("Gráficas")
    app.update()
    pestana.esperar_calculo()
    p1 = dataclasses.replace(pestana.p, deteccion="vrc")
    p2 = dataclasses.replace(pestana.p, medio="fibra_multimodo", distancia_m=550.0)
    gen = pestana._gen
    pestana.actualizar(p1)
    pestana._lanzar()                                  # el primero ya está corriendo...
    pestana.actualizar(p2)                             # ...y llegan parámetros nuevos
    pestana.esperar_calculo()
    assert pestana._gen == gen + 2
    assert {r.entrada.medio for r in pestana.resultados.values()} == {"fibra_multimodo"}
    assert {r.entrada.metodo for r in pestana.resultados.values()} != {"vrc"}
    assert "fibra multimodo" in pestana.v_titulo_bloque["atenuacion"].get()


def test_el_selector_cambia_la_grafica_central(app, pestana):
    app.seleccionar("Gráficas")
    app.update()
    pestana.esperar_calculo()
    assert "Tiempo total" in pestana.graficas["prob_bit"][1].titulo
    pestana.v_vista.set("Rendimiento (B/s)")
    pestana._al_cambiar_vista()
    for clave in ("prob_bit", "prob_rafaga"):
        assert "Rendimiento" in pestana.graficas[clave][1].titulo
        assert _con_items(pestana.cvs[clave][1])


def test_con_la_columna_en_simplex_no_hay_linea_extra(app, pestana):
    app.seleccionar("Gráficas")
    app.update()
    pestana.esperar_calculo()
    pestana.actualizar(dataclasses.replace(pestana.p, sentido=Sentido.SIMPLEX))
    pestana.esperar_calculo()
    assert all(r.simplex is None for r in pestana.resultados.values())
    assert "1.0 aunque el mensaje no llegue" in pestana.graficas["prob_bit"][0].texto


@pytest.mark.parametrize("metodo", ["hamming", "vrc"])
def test_los_textos_caben_en_su_espacio(app, pestana, metodo):
    app.seleccionar("Gráficas")
    app.update()
    pestana.actualizar(dataclasses.replace(pestana.p, deteccion=metodo))
    pestana.esperar_calculo()
    app.update()
    import tkinter as tk
    from tele_ir_link.ui.tabs import graficas as T
    etiquetas = [w for w in pestana.interior.winfo_children()
                 if isinstance(w, tk.Label) and str(w.cget("wraplength")) == str(T.ANCHO_G)]
    assert len(etiquetas) == 9
    assert all(w.winfo_reqheight() <= T.ALTO_TEXTO for w in etiquetas)


@pytest.mark.parametrize("clave", list(MEDIOS))
def test_la_atenuacion_se_dibuja_para_todos_los_medios(app, clave):
    pestana = app.graficas
    lo, tipica, hi = _distancias_de_la_columna(clave)
    for d in (lo, tipica, hi):
        pestana.p = _params(clave, d)
        pestana._dibujar_atenuacion()
        assert all(_con_items(cv) for cv in pestana.cvs["atenuacion"])
        assert len(pestana.graficas["atenuacion"]) == 3


# ------------------------------------------------- etiqueta de la pérdida según el medio

@pytest.mark.parametrize("clave", list(MEDIOS))
def test_etiqueta_de_la_perdida_segun_el_medio(clave):
    m = MEDIOS[clave]
    esperada = (P.ETIQUETA_PERDIDA if m.guiado else P.ETIQUETA_PERDIDA_RELATIVA)
    assert P.etiqueta_perdida(m) == esperada
    assert P.ETIQUETA_PERDIDA == "Pérdida (atenuación)"
    assert P.ETIQUETA_PERDIDA_RELATIVA == "Pérdida respecto a la distancia de referencia"


@pytest.mark.parametrize("clave", list(MEDIOS))
def test_la_grafica_de_perdida_usa_la_etiqueta_y_explica_la_referencia(clave):
    m = MEDIOS[clave]
    g = G.graficas_atenuacion(clave, m.distancia_tipica_m)[0]
    if m.guiado:
        assert g.titulo.startswith("Pérdida de potencia") and "respecto" not in g.texto
        assert "referencia" not in g.texto
    else:
        assert g.titulo == P.ETIQUETA_PERDIDA_RELATIVA
        assert g.texto.startswith("Medio no guiado: es la pérdida respecto a la distancia de "
                                  "referencia")
        assert P.formato_distancia(m.distancia_ref_m) in g.texto.split(".")[0]
        assert "0 dB" in g.texto and "no es la atenuación total" in g.texto


@pytest.mark.parametrize("clave", list(MEDIOS))
def test_la_columna_rotula_la_perdida_segun_el_medio(app, clave):
    app.columna.v_medio.set(MEDIOS[clave].nombre)
    app.columna._al_cambiar_medio()
    assert app.columna.v_etiqueta_perdida.get() == P.etiqueta_perdida(MEDIOS[clave])
    valor = app.columna.v_calc["perdida"].get()
    assert valor == P.formato_db(MEDIOS[clave].perdida_db(app.columna.parametros().distancia_m))
