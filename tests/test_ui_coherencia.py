"""Regla de coherencia: lo que dice Detección sobre el método en uso es lo que pasa después en el
Enlace, y las tres pestañas de análisis usan exactamente los bytes del evento en foco."""

from dataclasses import replace

import pytest

from tele_ir_link.eventos import Estado, TipoEvento
from tele_ir_link.ui import casos
from tele_ir_link.ui import hamming_pasos as H
from tele_ir_link.ui import parametros as P
from tele_ir_link.ui import redundancia as R
from tele_ir_link.ui import transmision as T
from tele_ir_link.ui.simulacion import simular_parametros

METODOS = ("ninguno", "vrc", "lrc", "crc", "hamming")
LENTO = pytest.mark.lento


def _combinaciones(*ejes):
    """Producto de los ejes. En la suite normal va una diagonal que usa cada valor de cada eje
    al menos una vez; el producto completo (marcado «lento») corre con -m "lento or not lento"."""
    import itertools
    todas = list(itertools.product(*ejes))
    ligeras = {c for i in range(max(map(len, ejes))) for c in [tuple(e[i % len(e)] for e in ejes)]}
    return [c if c in ligeras else pytest.param(*c, marks=LENTO) for c in todas]
BIEN, DETECTA, CON_ERROR, CORRIGE = "ok", "detecta", "con error", "corrige"

# la tabla acordada: caso -> qué pasa con cada método
TABLA = {
    #                  ninguno    vrc        lrc        crc      hamming
    casos.SIN_ERRORES: (BIEN,      BIEN,      BIEN,      BIEN,    BIEN),
    casos.UN_BIT:      (CON_ERROR, DETECTA,   DETECTA,   DETECTA, CORRIGE),
    casos.DOS_BITS:    (CON_ERROR, CON_ERROR, DETECTA,   DETECTA, CON_ERROR),
    casos.COLUMNA:     (CON_ERROR, DETECTA,   CON_ERROR, DETECTA, CORRIGE),
    casos.RAFAGA:      (CON_ERROR, DETECTA,   DETECTA,   DETECTA, CON_ERROR),
}
CLAVES = {BIEN: T.CORRECTA, DETECTA: T.CHECK, CON_ERROR: T.CON_ERROR, CORRIGE: T.CORREGIDA}


def _transmision(caso, metodo, arq):
    tr = T.Transmision()
    prm = P.Parametros(P.MEDIO_SIMULACION, 100.0, P.SENTIDO, "sin ruido",
                              P.config_de_ruido("blanco", "sin ruido"), metodo, arq, 4, 12,
                              P.MENSAJE_DEFECTO, caso=caso)
    tr.cargar(simular_parametros(prm, tr.semilla), prm)
    return tr


def _primer_envio(tr, seq=1):
    return next(i for i, e in enumerate(tr.eventos)
                if e.tipo is TipoEvento.DATOS and e.seq == seq)


def _segun_deteccion(escena):
    """Lo que dicen las pestañas de análisis sobre el método en uso (None: no hay veredicto)."""
    if escena.metodo == "hamming":
        bloques = H.bloques_de(escena.enviada, escena.recibida, escena.metodo)
        estados = [b.pasos for b in bloques]
        danados = [p for p in estados if p.invertidas]
        if not danados:
            return BIEN
        return CORRIGE if all(p.estado == "corrige" for p in danados) else CON_ERROR
    if escena.metodo == "ninguno":
        return BIEN if escena.recibida == escena.enviada else CON_ERROR
    fila = next(f for f in R.resumen(escena.enviada, escena.recibida, escena.metodo)
                if f.en_uso)
    return {None: BIEN, True: DETECTA, False: CON_ERROR}[fila.detecta]


@pytest.mark.parametrize("caso, metodo, arq", _combinaciones(tuple(TABLA), METODOS, tuple(P.NOMBRES_ARQ)))
def test_lo_que_dice_deteccion_es_lo_que_pasa_en_el_enlace(caso, metodo, arq):
    tr = _transmision(caso, metodo, arq)
    i = _primer_envio(tr)
    tr.ir_a(i + 1)
    foco = tr.foco()
    esperado = TABLA[caso][METODOS.index(metodo)]
    assert _segun_deteccion(foco.escena) == esperado
    assert foco.decision.clave == CLAVES[esperado]

    evento, despues = tr.eventos[i], tr.eventos[i + 1:]
    reenvios = [e for e in despues if e.tipo is TipoEvento.DATOS and e.seq == 1]
    recibido = tr.resultado.recibido
    mensaje = tr.resultado.escenario.mensaje
    if esperado == DETECTA:                    # NAK o descarte, y A la vuelve a mandar
        assert evento.estado is Estado.DANADA and not evento.aceptada_con_error
        assert reenvios and recibido == mensaje
        assert any(e.tipo in (TipoEvento.NAK, TipoEvento.TEMPORIZADOR) and e.seq == 1
                   for e in despues)
    elif esperado == CON_ERROR:                # B se la queda y el mensaje llega mal
        assert evento.aceptada_con_error and not reenvios and recibido != mensaje
    else:                                      # sin daño o corregida: no hay reenvío
        assert not reenvios and recibido == mensaje and not evento.aceptada_con_error


@pytest.mark.parametrize("metodo, arq", _combinaciones(METODOS, tuple(P.NOMBRES_ARQ)))
def test_trama_perdida_solo_la_salva_el_reenvio(metodo, arq):
    tr = _transmision(casos.PERDIDA, metodo, arq)
    i = _primer_envio(tr)
    tr.ir_a(i + 1)
    assert tr.foco().decision.clave == T.NO_LLEGO and tr.eventos[i].estado is Estado.PERDIDA
    despues = tr.eventos[i + 1:]
    assert any(e.tipo is TipoEvento.TEMPORIZADOR and e.seq == 1 for e in despues)
    assert any(e.tipo is TipoEvento.DATOS and e.seq == 1 for e in despues)
    assert tr.resultado.recibido == tr.resultado.escenario.mensaje


@pytest.mark.parametrize("metodo, arq", _combinaciones(METODOS, tuple(P.NOMBRES_ARQ)))
def test_enlace_cortado_siempre_cae(metodo, arq):
    tr = _transmision(casos.CORTADO, metodo, arq)
    tr.ir_a(len(tr.eventos))
    assert tr.resultado.caido
    tr.ir_a(_primer_envio(tr) + 1)
    assert tr.foco().decision.clave == T.NO_LLEGO


@pytest.mark.parametrize("tipo, metodo, arq",
                         _combinaciones(("blanco", "impulso"), METODOS, tuple(P.NOMBRES_ARQ)))
def test_con_ruido_aleatorio_la_decision_cuadra_con_cada_evento(tipo, metodo, arq):
    tr = T.Transmision()
    p = P.Parametros(P.MEDIO_SIMULACION, 100.0, P.SENTIDO, "alto",
                     P.config_de_ruido(tipo, "alto"), metodo, arq, 4, 12, P.MENSAJE_DEFECTO,
                     tipo_ruido=tipo)
    for semilla in range(4):
        tr.semilla = semilla
        try:
            tr.cargar(simular_parametros(p, tr.semilla), p)
        except Exception as error:                      # sin verificación puede no converger
            pytest.fail(f"semilla {semilla}: {error}")
        for k in range(1, len(tr.eventos) + 1):
            tr.ir_a(k)
            evento, foco = tr.eventos[k - 1], tr.foco()
            if evento.tipo is not TipoEvento.DATOS or foco.escena.recibida is None:
                continue
            clave = foco.decision.clave
            assert (clave == T.CON_ERROR) == evento.aceptada_con_error, (semilla, k, clave)
            if clave == T.CORRECTA:
                assert evento.estado is Estado.OK, (semilla, k)
            if clave == T.CHECK:
                assert evento.estado is Estado.DANADA, (semilla, k)
                # lo que Detección dice del método en uso: lo detecta (salvo que no lo calcule
                # porque el daño cambió el LEN o algo fuera del CHECK)
                if metodo not in ("hamming", "ninguno"):
                    assert _segun_deteccion(foco.escena) == DETECTA, (semilla, k)


# ------------------------------------------------------------------ en la ventana

def _bytes_de_las_pestanas(app):
    return [(p.escena.enviada, p.escena.recibida)
            for p in (app.ruido, app.deteccion, app.hamming)]


def test_ruido_deteccion_y_hamming_usan_los_bytes_del_evento_en_foco(app):
    p = replace(app.columna.parametros(), caso=casos.RAFAGA)
    app.transmision.cargar(_transmision(casos.RAFAGA, "crc", "retroceda_n").resultado, p)
    tr = app.transmision
    tr.alternar()
    for k in range(1, len(tr.eventos) + 1):
        tr.ir_a(k)
        for nombre in ("Ruido", "Detección", "Hamming"):
            app.seleccionar(nombre)
        foco = tr.foco()
        assert _bytes_de_las_pestanas(app) == \
            [(foco.escena.enviada, foco.escena.recibida)] * 3, k
        if tr.eventos[k - 1].enviada is not None:
            assert foco.escena.enviada == tr.eventos[k - 1].enviada
            assert foco.escena.recibida == tr.eventos[k - 1].recibida
