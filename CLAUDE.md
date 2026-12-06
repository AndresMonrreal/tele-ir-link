# Trama — reglas del proyecto

Simulador Trama, materia TELE (Teleproceso), unidad 2. Python 3.15 con uv, interfaz en Tkinter.
Qué hace y cómo se usa: ver README.md.

## Forma de trabajar

- No hacer commits ni instalaciones (ni `uv add`, ni `pip install`).
- Trabajar por pasos y detenerse al final de cada uno, esperando el OK.
- No tocar sin preguntar: `hamming.py` (Raúl) y `arq.py`, `experimentos.py`, `main.py` (Rodrigo).
- Revisar el aspecto con capturas. Al terminar, dar: archivos cambiados, la salida de
  `uv run pytest` y qué revisar en pantalla.

## Principio de la interfaz

- Una sola transmisión y un solo reloj para todas las pestañas.
- Cada pestaña es una animación con una línea de texto por paso; la teoría va en el .md de
  estudio, no en la pantalla.

## Hamming

Notación de clase: `b4 b3 b2 k3 b1 k2 k1` (posiciones 7..1).

## Pruebas

- Normal: `uv run pytest` (omite las marcadas `lento`).
- Completo: `uv run pytest -m "lento or not lento"`.
- Lo combinatorio (casos × métodos × modos, o muchas semillas) se marca `@pytest.mark.lento`.
