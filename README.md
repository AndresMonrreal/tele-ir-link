# Trama

Simulador de un enlace de datos entre dos extremos (A y B), hecho para la materia de
Teleproceso, unidad 2. Arma tramas reales (con encabezado, bandera y verificación de errores),
las manda por un canal simulado con ruido, y muestra con una interfaz de Tkinter qué pasa trama
por trama: cuáles llegan, cuáles se dañan, cuáles se detectan o se corrigen y cómo se recuperan.

Todo es Python estándar: el proyecto no tiene dependencias externas (solo `pytest` para
las pruebas).

## Temas que cubre

| # | Tema | Dónde está en el código | En la ventana |
|---|------|-------------------------|---------------|
| 1 | Simplex, semidúplex y dúplex | `canal.py` (`Sentido`) y `arq.py` | Siempre dúplex |
| 3 | Medios guiados (UTP, STP, coaxial, fibra multimodo y monomodo) | `canal.py` (`MEDIOS`) | No se eligen |
| 4 | Medios no guiados (infrarrojo y satélite geoestacionario) | `canal.py` (`MEDIOS`) | No se eligen |
| 5 | Ruido blanco y de impulso | `canal.py` (`ConfigRuido`), `experimentos.py` | Columna y pestaña Ruido |
| 6 | Atenuación en dB, relación S/N y BER | `canal.py` (`Medio`), `experimentos.py` | No se muestran |
| 7 | VRC y LRC | `deteccion.py` | Pestaña Detección |
| 8 | CRC | `deteccion.py`, `tramas.py` | Pestaña Detección |
| 9 | Control de errores con ARQ: pare y espere, retroceda N y rechazo selectivo | `arq.py` | Pestañas Enlace y Comparar ARQ |
| 10 | Código Hamming (7,4) y distancia de Hamming | `hamming.py` | Pestaña Hamming |

El tema 2 (transmisión asíncrona y síncrona) ya no está en el proyecto. `deteccion.py` también
tiene el checksum, pero no es un método elegible para las tramas (no está en `tramas.METODOS`).

La ventana usa un solo medio, `"enlace"` (sin ruido ni pérdida propios), para que se vea solo el
daño que se elige. Los demás medios, el simplex y el semidúplex se usan desde el código
(`arq.simular`).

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
  muestra las estadísticas del modo elegido, o de los tres.
- Las pruebas que abren ventanas necesitan pantalla; sin ella se omiten.

## La interfaz

**Toda la ventana es una sola transmisión vista desde varias pestañas.** La columna genera una
simulación con semilla fija (empieza en 2024): los mismos parámetros dan siempre el mismo
resultado. Cambiar la columna la vuelve a simular desde el inicio con la misma semilla;
**Reiniciar transmisión** pasa a la semilla siguiente.

### Columna de parámetros

- **Canal:** caso de daño, tipo de ruido (blanco o impulso), nivel (sin ruido, bajo, medio o
  alto) y retardo (corto, 100 m; largo, 2 km). Debajo, lo calculado para ese canal: propagación,
  transmisión por trama y la razón entre ambas.
- **Protocolo:** detección (ninguna, VRC, LRC, CRC-16 o Hamming), ARQ, ventana y tamaño del
  fragmento (1 a 255).
- **Mensaje:** el texto que A manda a B, de hasta 2 KB.

### Casos de daño

Con **Ruido aleatorio** (el de inicio) mandan el tipo y el nivel de ruido. Los demás casos apagan
el ruido, desactivan esos dos campos y meten un daño elegido en la simulación real, así que el
Enlace muestra su consecuencia completa. El daño cae en el primer envío de la trama 1; si no
tiene bytes suficientes, en la 0; si tampoco, la ventana avisa que el caso no está disponible.

| Caso | Qué hace (los bits se cuentan desde 0 en la bandera; los datos empiezan en el 32) |
|------|------------------------------------------------------------------------------------|
| Sin errores | Nada |
| 1 bit suelto | Invierte el bit 33 |
| 2 bits en un byte | Invierte los bits 33 y 34 (el VRC no lo ve) |
| Misma columna | Invierte los bits 33 y 41 (el LRC no lo ve) |
| Ráfaga | Invierte los bits 37 a 44 |
| Trama perdida | La trama no llega |
| Enlace cortado | Desde esa trama todo se pierde en ambos sentidos, con 3 reintentos en vez de 30 |

### Barra común

Está encima de todas las pestañas y hay un solo reloj para todas:

- Anterior, pausa, siguiente y cámara lenta.
- El encabezado «Evento N/M · Trama k · A→B · estado», la semilla y qué hace el receptor con la
  trama en foco (la acepta, la descarta por formato o por el CHECK, la corrige, etc.).
- La tira con todos los bits de esa trama, con los dañados en rojo (tres o más seguidos se ven
  como un bloque).

La **trama en foco** es la del evento actual si lleva bytes (datos, ACK o NAK). Si el evento es
un temporizador y la última copia de esa trama se perdió, es esa copia; si no, la última trama
de datos que llegó a B. Ruido, Detección y Hamming muestran siempre esa trama.

### Pestañas

La ventana abre en Enlace.

- **Enlace:** diagrama espacio-tiempo de A y B, cifras (eficiencia, tramas confirmadas,
  retransmisiones y errores), los fragmentos del mensaje con la ventana del emisor y la bitácora.
  Marca las tramas dañadas (detectadas o no), perdidas, descartadas y corregidas, y al terminar
  dice si el mensaje llegó correcto. «Ver la señal de la trama k» salta a ese evento y abre Ruido.
- **Ruido:** qué bits se dañaron y un osciloscopio de 2 bytes de la trama (clic en otro byte para
  verlo), cuyo barrido sigue el reloj.
- **Detección:** una animación de 7 pasos con 4 carriles en acordeón (Ninguno, VRC, LRC y
  CRC-16), uno desplegado por paso: A calcula el bit P de cada byte y el BCC, A divide el CRC-16
  real (0x11021) sobre la trama con una ventana de 17 bits, la trama viaja con el daño, y B
  revisa el VRC (cada byte en verde o rojo), el LRC (una barra recorre las columnas) y el CRC
  (la misma división: residuo 0 cuadra). Cada carril termina con un sello: DETECTADO, PASÓ SIN
  VERSE o SIN DAÑO. Los CHECK de los métodos que no son el de la columna van punteados (no
  viajan; se supone que A los calculó) y cada carril tiene «Usar este método». El reloj espera
  mientras corren los pasos solo en las tramas de datos dañadas.
- **Hamming:** una animación de 7 pasos de un bloque (un nibble) de la trama en foco, con la
  notación de clase (b4 b3 b2 k3 b1 k2 k1): A coloca los datos, cada círculo del diagrama de
  Venn calcula su k con paridad par, la palabra viaja, se ven los bits dañados, B revisa cada
  círculo (verde cuadra, rojo no), los rojos forman el síndrome y señalan la posición, y se
  corrige ese bit (con 2 errores corrige el equivocado; con errores que forman otra palabra
  válida ningún círculo se enciende). A la derecha, una diana con la palabra recibida al centro y
  las 16 palabras válidas en anillos según su distancia, con «la que mandó A» y «la que elige B».
  Por defecto muestra el primer bloque con bits dañados; los demás dañados van en botones. Con la
  reproducción corriendo el reloj espera mientras corren los pasos solo en las tramas de datos
  que llegaron con bits dañados; en las demás (ACK, NAK, tramas sin daño) se ve el resultado y
  sigue. Al saltar de evento se ve el resultado (paso 7). Con un método distinto de Hamming las k no viajan en la
  trama (se dibujan punteadas) y un botón cambia el método de la columna a Hamming; con Hamming,
  las k del bloque se subrayan en el CHECK de la tira.
- **Comparar ARQ:** los tres modos con la misma transmisión y el mismo reloj; el carril del modo
  de la columna es el mismo resultado del Enlace. Con ruido aleatorio hay además una tarjeta por
  modo y una conclusión con el promedio de varias corridas con otras semillas (20, o menos si el
  mensaje tiene muchas tramas). Con un caso de daño elegido las tarjetas se ocultan.

Si en el evento en foco la trama se perdió, Detección y Hamming avisan que no hay nada que
revisar, y Ruido muestra la señal que se mandó.

## Estructura de `src/tele_ir_link/`

| Módulo | Qué hace |
|--------|----------|
| `canal.py` | Interfaz `Canal`, `ConfigRuido` (ruido blanco, de impulso y pérdidas), `Medio` y `MEDIOS` (atenuación, S/N, BER, velocidad, retardo), `Sentido` y `CanalSimulado`. |
| `deteccion.py` | VRC, LRC, CRC y checksum. |
| `hamming.py` | Código Hamming (7,4), distancia de Hamming y mínima, y corrección de tramas (bits de paridad como CHECK). |
| `tramas.py` | Formato de trama (`7E`, SEQ, TIPO, LEN, datos, CHECK), `METODOS` (cómo se calcula el CHECK y cuánto ocupa), `armar_trama`, `leer_trama` y `leer_trama_detalle`. |
| `arq.py` | Los tres ARQ, en tiempo real (`enviar_mensaje`, `recibir_mensaje`, `transmitir_simulado`) y en tiempo virtual (`simular`, que devuelve el mensaje recibido, las estadísticas y un `Escenario`). |
| `eventos.py` | El contrato entre el ARQ y la interfaz (ver abajo). |
| `experimentos.py` | Curvas de atenuación, barridos de ruido contra el ARQ (como datos) y `comparar_modos`, el promedio que usa Comparar ARQ. |
| `main.py` | Menú de consola. |
| `ui/` | La interfaz (ver abajo). |

Dentro de `ui/`:

- **Ventana:** `app.py` (ventana y el único ciclo del reloj), `columna.py`, `theme.py` y `tabs/`
  (`barra_transmision.py`, una pestaña por archivo y piezas comunes; solo dibujan).
- **Lógica sin Tkinter:** `transmision.py` (la transmisión compartida: resultado, reloj y trama en
  foco), `parametros.py`, `casos.py` (los daños elegidos), `simulacion.py` (corre `arq.simular`),
  `enlace.py`, `comparar.py`, `escena.py`, `tira.py`, `senal.py`, `errores.py`, `redundancia.py`,
  `hamming_pasos.py` y `hamming_anim.py` (los 7 pasos y la diana).
- `demo.py` solo lo usan las pruebas.

## Contrato de eventos (`eventos.py`)

`arq.simular` devuelve un `Escenario`: la lista de `Evento` ordenada por tiempo más el contexto
para dibujarla (`mensaje`, `fragmento`, `deteccion`, `modo`, `ventana`, `medio`, `distancia_m`).
La interfaz solo lee este formato.

- `Evento`: `t` (llegada, o instante en que vence un temporizador), `t_salida` (cuando empezó a
  transmitirse), `direccion` (`A_B` o `B_A`), `tipo` (`DATOS`, `ACK`, `NAK` o `TEMPORIZADOR`),
  `seq` (índice del fragmento), `estado`, `descripcion` (frase para la bitácora), `enviada`,
  `recibida` y `aceptada_con_error`.
- `enviada` y `recibida`: los bytes de la trama tal como salieron de su emisor y como llegaron al
  otro extremo. Los llevan **los eventos de datos, ACK y NAK**. `recibida` es `None` si la trama
  se perdió; un temporizador no lleva ninguno de los dos.
- `Estado`: `OK`, `DANADA`, `PERDIDA` o `DESCARTADA`. Un temporizador siempre usa `OK`.
- `aceptada_con_error`: solo en datos. B aceptó la trama aunque no es la que salió de A (la
  verificación no la detectó, o Hamming la corrigió mal). Su estado sigue siendo `DANADA`.
- Una trama que llegó con bits invertidos y Hamming corrigió no tiene estado propio: se nota
  porque `recibida != enviada` y su estado no es `DANADA` (es `OK`, o `DESCARTADA` si además
  llegó repetida o fuera de orden).
- Si el enlace se cae, `simular` lanza `EnlaceCaido`, que trae las estadísticas y el escenario
  parcial.

## Meter un daño elegido: `simular(alterar=...)`

`arq.simular` tiene un parámetro opcional, solo por nombre: `alterar(enviada, recibida)`. Se
llama con cada trama que sale (datos, ACK y NAK, reenvíos incluidos) justo después de pasar por
el canal. `recibida` es lo que salió del canal (`None` si ya se perdió) y **lo que devuelva la
función es lo que llega**; `None` significa que se pierde. Los eventos y las estadísticas salen
de ese resultado. Sin `alterar` nada cambia. La versión en tiempo real no lo tiene.

La función se llama también en los reenvíos, así que para dañar una sola vez tiene que
recordarlo:

```python
from tele_ir_link.arq import simular

def perder_el_primer_envio_de_la_trama_1():
    hecho = False

    def alterar(enviada, recibida):
        nonlocal hecho
        # enviada = 7E, SEQ, TIPO, LEN, datos, CHECK (TIPO 0 = datos)
        if not hecho and enviada[1] == 1 and enviada[2] == 0:
            hecho = True
            return None
        return recibida

    return alterar

recibido, stats, escenario = simular(b"Hola, mundo", "retroceda_n", "crc", semilla=1,
                                     tam_fragmento=4,
                                     alterar=perder_el_primer_envio_de_la_trama_1())
```

Los casos de la columna usan este mecanismo (`ui/casos.py`).

## Equipo

- **Andrés:** `canal.py` y `tramas.py`; la interfaz; y la integración de Hamming al sistema (en
  `tramas.py` y `arq.py`, `bloques_hamming` en `hamming.py` y la parte de Hamming en la
  interfaz). También `alterar` y los bytes de ACK/NAK en `arq.py`. La interfaz, la integración y
  estos dos cambios, con apoyo de Claude Code.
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
- **El resumen de Detección mira solo la verificación.** Si el daño cae en la bandera, el LEN o
  el TIPO, B puede descartar la trama por formato aunque el resumen diga que un método no lo
  detecta; la línea «Qué hace B» de la barra es la que dice qué pasa.
- **El CRC paso a paso es didáctico:** usa un byte y un polinomio corto; la simulación usa
  CRC-16 sobre SEQ, TIPO, LEN y datos.
- **El promedio de Comparar ARQ no incluye los casos de daño**, por eso no se muestra con ellos.
- **Hamming (7,4) corrige un bit por bloque.** Con dos bits en un bloque corrige mal y con tres
  puede no notar el error; la trama puede acabar entregada con error.
- **Topes de la simulación:** el mensaje de la interfaz es de hasta 2 KB, el SEQ de la trama es de
  8 bits y, en rechazo selectivo, la ventana máxima es 128.
