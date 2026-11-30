# Trama

Simulador de un enlace de datos entre dos extremos (A y B), hecho para la materia de
Teleproceso, unidad 2. Arma tramas reales (con encabezado, bandera y verificación de errores),
las manda por un canal simulado con ruido y atenuación, y muestra con una interfaz de Tkinter
qué pasa trama por trama: cuáles llegan, cuáles se dañan, cuáles se detectan y cómo se recuperan.

Todo es Python estándar: el proyecto no tiene dependencias externas (solo `pytest` para
las pruebas).

## Temas que cubre

| # | Tema | Dónde está |
|---|------|------------|
| 1 | Simplex, semidúplex y dúplex | `canal.py` (`Sentido`) y `arq.py` |
| 2 | Transmisión asíncrona y síncrona | `transmision.py` |
| 3 | Medios guiados (UTP, STP, coaxial, fibra multimodo y monomodo) | `canal.py` (`MEDIOS`) |
| 4 | Medios no guiados (infrarrojo y satélite geoestacionario) | `canal.py` (`MEDIOS`) |
| 5 | Ruido blanco y de impulso | `canal.py` (`ConfigRuido`), `experimentos.py` |
| 6 | Atenuación en dB, relación S/N y BER | `canal.py` (`Medio`), `experimentos.py` |
| 7 | VRC y LRC | `deteccion.py` |
| 8 | CRC | `deteccion.py` |
| 9 | Control de errores con ARQ: pare y espere, retroceda N y rechazo selectivo | `arq.py` |
| 10 | Código Hamming (7,4) y distancia de Hamming | `hamming.py` |

Además del tema 7 está el checksum, que también se puede elegir como método de detección.

**Fuera de alcance:** interfaces físicas (RS-232, X.21), transmisión isócrona, transmisión en
paralelo, intermodulación y distorsión.

## Instalación y uso

Hace falta [uv](https://docs.astral.sh/uv/) y Python 3.15 con Tkinter (el proyecto pide
`>=3.15`).

```
uv sync                # crea el entorno
uv run trama           # abre la ventana (interfaz gráfica)
uv run tele-ir-link    # versión de consola: menú para elegir mensaje, detección, ruido y ARQ
uv run pytest          # pruebas
```

- La ventana también se abre con `uv run python -m tele_ir_link.ui.app`.
- La versión de consola corre el ARQ en tiempo real con hilos (`arq.transmitir_simulado`) y
  muestra las estadísticas de cada modo.
- Las pruebas de la interfaz necesitan pantalla; sin ella se omiten.

## La interfaz

A la izquierda hay una columna de parámetros que alimenta todas las pestañas: medio y distancia,
sentido, ruido extra, detección de errores, ARQ, ventana, tamaño del fragmento y el mensaje
(hasta 2 KB). También muestra lo que se calcula para ese canal (S/N, pérdida, BER, propagación,
transmisión por trama).

- **Enlace:** diagrama espacio-tiempo animado de A hacia B con la bitácora de eventos. Marca las
  tramas dañadas (detectadas o no), perdidas, descartadas y corregidas; muestra la ventana del
  emisor, los fragmentos del mensaje y, al terminar, si el mensaje llegó correcto.
- **Señal y errores:** osciloscopio de una trama, tabla de qué método detecta el error
  (VRC, LRC, CRC, checksum), distancia de Hamming y el bloque de Hamming (7,4) con su síndrome.
- **Gráficas:** pérdida, S/N y BER contra la distancia del medio elegido, y eficiencia, tiempo y
  entrega correcta de cada ARQ frente al ruido blanco y al de impulso.
- **Comparar ARQ:** los tres modos sobre el mismo enlace, lado a lado, con el promedio de varias
  corridas y una conclusión.
- **Asíncrona vs síncrona:** el mismo mensaje enmarcado de las dos maneras, con sus bits de
  control y su rendimiento.

## Estructura de `src/tele_ir_link/`

| Módulo | Qué hace |
|--------|----------|
| `canal.py` | Interfaz `Canal`, `ConfigRuido` (ruido blanco, de impulso y pérdidas), `Medio` y `MEDIOS` (atenuación, S/N, BER, velocidad, retardo), `Sentido` y `CanalSimulado`. |
| `transmision.py` | Enmarcado asíncrono (inicio, paridad y paro) y síncrono (banderas y relleno de bytes); rendimiento de cada uno. |
| `deteccion.py` | VRC, LRC, CRC y checksum. |
| `hamming.py` | Código Hamming (7,4), distancia de Hamming y mínima, y corrección de tramas (bits de paridad como CHECK). |
| `tramas.py` | Formato de trama (`7E`, SEQ, TIPO, LEN, datos, CHECK), `METODOS` (cómo se calcula el CHECK y cuánto ocupa), `armar_trama`, `leer_trama` y `leer_trama_detalle`. |
| `arq.py` | Los tres ARQ, en tiempo real (`enviar_mensaje`, `recibir_mensaje`, `transmitir_simulado`) y en tiempo virtual (`simular`, que devuelve el mensaje recibido, las estadísticas y un `Escenario`). |
| `eventos.py` | El contrato entre el ARQ y la interfaz (ver abajo). |
| `experimentos.py` | Curvas de atenuación y barridos de ruido contra el ARQ, como datos (la interfaz los dibuja). |
| `main.py` | Menú de consola. |
| `ui/` | La interfaz: `app.py` (ventana), `columna.py` y `parametros.py` (columna de parámetros), `simulacion.py` (corre `arq.simular` con esos parámetros), `tabs/` (una pestaña por archivo, solo dibujan) y módulos de lógica sin Tkinter (`enlace.py`, `errores.py`, `graficas.py`, `comparar.py`, `comparacion.py`, `senal.py`, `escena.py`). `demo.py` solo lo usan las pruebas. |

## Contrato de eventos (`eventos.py`)

`arq.simular` devuelve un `Escenario`: la lista de `Evento` ordenada por tiempo más el contexto
para dibujarla (`mensaje`, `fragmento`, `deteccion`, `modo`, `ventana`, `medio`, `distancia_m`).
La interfaz solo lee este formato.

- `Evento`: `t` (llegada, o instante en que vence un temporizador), `t_salida` (cuando empezó a
  transmitirse), `direccion` (`A_B` o `B_A`), `tipo` (`DATOS`, `ACK`, `NAK` o `TEMPORIZADOR`),
  `seq` (índice del fragmento), `estado`, `descripcion` (frase para la bitácora) y, en las
  tramas de datos, `enviada` y `recibida` (los bytes tal como salieron y como llegaron).
- `Estado`: `OK`, `DANADA`, `PERDIDA` o `DESCARTADA`. Un temporizador siempre usa `OK`.
- `aceptada_con_error`: en una trama de datos, B la aceptó aunque su contenido no es el que salió
  de A (la verificación no la detectó). Su estado sigue siendo `DANADA`.
- Una trama que llegó con bits invertidos y Hamming corrigió no tiene estado propio: es `OK`
  con `recibida != enviada`.
- Si el enlace se cae, `simular` lanza `EnlaceCaido`, que trae las estadísticas y el escenario
  parcial.

## Equipo

- **Andrés:** `canal.py`, `transmision.py` y `tramas.py`; la interfaz; y la integración de
  Hamming al sistema (en `tramas.py` y `arq.py`, `bloques_hamming` en `hamming.py` y la parte de
  Hamming en la interfaz). La interfaz y la integración, con apoyo de Claude Code.
- **Raúl:** `deteccion.py` y, en `hamming.py`, `codificar`, `decodificar`, las distancias y
  `corregir_hamming`.
- **Rodrigo:** `arq.py` y `experimentos.py`.

## Limitaciones

- **La señal del osciloscopio es ilustrativa.** `canal.py` trabaja con bits, no con muestras:
  la forma de onda se dibuja a partir de los bits enviados y recibidos, con una atenuación y un
  ruido de semilla fija.
- **La pérdida en medios no guiados es relativa.** Para infrarrojo y satélite, `Medio.perdida_db`
  es la pérdida respecto a la distancia de referencia del medio (vale 0 dB hasta ahí; en el
  satélite, a 71 572 km), no una atenuación absoluta. En los guiados sí es la atenuación del cable.
- **Los tiempos de la interfaz son virtuales.** `simular` no usa hilos ni esperas: calcula los
  tiempos a partir de la velocidad y el retardo de cada medio, y con la misma semilla da siempre
  el mismo resultado. Solo la versión de consola corre en tiempo real.
- **Parte de los parámetros de los medios son valores del modelo** (marcados `[modelo]` en
  `canal.py`), no mediciones.
- **Hamming (7,4) corrige un bit por bloque.** Con dos bits en un bloque corrige mal y con tres
  puede no notar el error; la interfaz lo muestra como trama aceptada con error.
- **Topes de la simulación:** el mensaje de la interfaz es de hasta 2 KB, el SEQ de la trama es de
  8 bits y, en rechazo selectivo, la ventana máxima es 128.
