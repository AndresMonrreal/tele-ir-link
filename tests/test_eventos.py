"""El contrato de eventos (src/tele_ir_link/eventos.py): lo producen arq.py y la simulación."""

import subprocess
import sys

import pytest

from tele_ir_link.eventos import Direccion, Escenario, Estado, Evento, TipoEvento


def _temporizador(**cambios):
    base = dict(t=5e-6, t_salida=5e-6, direccion=Direccion.A_B, tipo=TipoEvento.TEMPORIZADOR,
                seq=3, estado=Estado.OK, descripcion="")
    base.update(cambios)
    return Evento(**base)


def test_evento_de_temporizador_valido():
    e = _temporizador()
    assert e.tipo is TipoEvento.TEMPORIZADOR and e.seq == 3
    assert e.enviada is None and e.recibida is None


@pytest.mark.parametrize("cambios", [
    dict(direccion=Direccion.B_A),                  # vence en A
    dict(t_salida=4e-6),                            # t debe ser igual a t_salida
    dict(enviada=b"\x7e"),                          # sin bytes
    dict(recibida=b"\x7e"),
    dict(estado=Estado.PERDIDA),                    # el estado no aplica
])
def test_evento_de_temporizador_invalido(cambios):
    with pytest.raises(ValueError):
        _temporizador(**cambios)


def test_no_hay_estado_temporizador():
    assert "TEMPORIZADOR" not in Estado.__members__          # lo dice el tipo, no el estado
    assert TipoEvento.TEMPORIZADOR in TipoEvento


def test_los_demas_eventos_no_cambian():
    e = Evento(1e-6, 0.0, Direccion.A_B, TipoEvento.DATOS, 0, Estado.PERDIDA, "Perdida",
               b"\x7e", None)
    assert e.recibida is None
    esc = Escenario([e], b"x" * 30, 12, "crc", "retroceda_n", 4, "par_trenzado_utp", 100.0)
    assert esc.total == 3 and [len(f) for f in esc.fragmentos] == [12, 12, 6]


def test_eventos_no_importa_nada_de_ui():
    codigo = ("import sys, tele_ir_link.eventos; "
              "malos = [m for m in sys.modules if m.startswith('tele_ir_link.ui')]; "
              "sys.exit(1 if malos else 0)")
    assert subprocess.run([sys.executable, "-I", "-c", codigo]).returncode == 0
