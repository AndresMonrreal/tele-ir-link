# Trama

Simulador de un enlace de datos entre dos extremos (A y B), hecho para la materia de
Teleproceso, unidad 2. Arma tramas reales (con encabezado, bandera y verificación de errores),
las manda por un canal simulado con ruido, y muestra con una interfaz de Tkinter qué pasa trama
por trama: cuáles llegan, cuáles se dañan, cuáles se detectan o se corrigen y cómo se recuperan.

Todo es Python estándar: el proyecto no tiene dependencias externas (solo `pytest` para
las pruebas).

## Temas que cubre

Unidad 2 de la materia, en tres temas:

| Tema | Dónde está en el código | Pestaña |
|------|-------------------------|---------|
| 2.3.1 Ruido (blanco y de impulso) | `canal.py` (`ConfigRuido`) | Ruido |
| 2.4 Detección de errores: VRC, LRC y CRC | `deteccion.py`, `tramas.py` | Detección |
| 2.5 Corrección: ARQ (pare y espere, retroceda N, rechazo selectivo) y código Hamming (7,4) | `arq.py`, `hamming.py` | Enlace, Hamming y Comparar ARQ |

El enlace siempre es dúplex y usa un solo medio sin ruido ni pérdida propios, para que se vea
solo el daño que se elige. No se simulan la transmisión asíncrona ni los medios de transmisión.
La versión anterior, con todos esos temas y las gráficas, está en la etiqueta `version-completa`.

## Instalación y uso

Hace falta [uv](https://docs.astral.sh/uv/) y Python 3.15 con Tkinter (el proyecto pide
`>=3.15`). No tiene dependencias externas; `pytest` es solo para las pruebas.

```
uv sync                                   # crea el entorno
uv run trama                              # abre la ventana
uv run pytest                             # pruebas normales (omite las marcadas "lento")
uv run pytest -m "lento or not lento"     # pruebas completas, con las lentas
uv run tele-ir-link                       # versión de consola (menú)
```

Las pruebas que abren ventanas necesitan pantalla; sin ella se omiten.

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

Son cinco, en este orden, y todas muestran la misma transmisión con el mismo reloj. La ventana
abre en Enlace.

1. **Enlace:** diagrama espacio-tiempo de A y B, cifras (eficiencia, tramas confirmadas,
   retransmisiones y errores), los fragmentos del mensaje con la ventana del emisor y la
   bitácora. Marca las tramas dañadas, perdidas, descartadas y corregidas, y al terminar dice si
   el mensaje llegó correcto.
2. **Ruido:** qué bits se dañaron y un osciloscopio de 2 bytes de la trama en foco.
3. **Detección:** animación de 7 pasos con un carril por método (Ninguno, VRC, LRC y CRC-16, con
   el CRC-16 real): A calcula, la trama viaja con el daño y B revisa. Cada carril termina en
   DETECTADO, PASÓ SIN VERSE o SIN DAÑO.
4. **Hamming:** animación de 7 pasos de un bloque (un nibble) de la trama en foco, con el diagrama
   de Venn y una diana con las 16 palabras válidas según su distancia a la recibida. Notación:
   b4 b3 b2 k3 b1 k2 k1.
5. **Comparar ARQ:** los tres modos con la misma transmisión y el mismo reloj, con el tiempo total
   de cada uno. Con ruido aleatorio añade el promedio de varias corridas con otras semillas.

Si en el evento en foco la trama se perdió, Ruido, Detección y Hamming lo avisan.

## Estructura de `src/tele_ir_link/`

| Módulo | Qué hace |
|--------|----------|
| `canal.py` | Interfaz `Canal`, `ConfigRuido` (ruido blanco, de impulso y pérdidas), `Medio` y `MEDIOS` (velocidad y retardo que usa el ARQ), `Sentido` y `CanalSimulado`. |
| `deteccion.py` | VRC, LRC, CRC y checksum. |
| `hamming.py` | Código Hamming (7,4), distancia de Hamming y mínima, y corrección de tramas (bits de paridad como CHECK). |
| `tramas.py` | Formato de trama (`7E`, SEQ, TIPO, LEN, datos, CHECK), `METODOS` (cómo se calcula el CHECK y cuánto ocupa), `armar_trama`, `leer_trama` y `leer_trama_detalle`. |
| `arq.py` | Los tres ARQ, en tiempo real (`enviar_mensaje`, `recibir_mensaje`, `transmitir_simulado`) y en tiempo virtual (`simular`, que devuelve el mensaje recibido, las estadísticas y un `Escenario`). |
| `eventos.py` | El contrato entre el ARQ y la interfaz (ver abajo). |
| `experimentos.py` | Barridos de ruido contra el ARQ (como datos) y `comparar_modos`, el promedio que usa Comparar ARQ. |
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

- **Raúl:** `hamming.py` (`codificar`, `decodificar`, las distancias y `corregir_hamming`).
- **Rodrigo:** `arq.py` y `experimentos.py`.
- **Andrés:** la interfaz y la integración de todo el sistema, con apoyo de Claude Code.

## Limitaciones

- **La señal del osciloscopio es ilustrativa.** `canal.py` trabaja con bits, no con muestras:
  la forma de onda se dibuja a partir de los bits enviados y recibidos, con una atenuación y un
  ruido de semilla fija.
- **Los tiempos de la interfaz son virtuales.** `simular` no usa hilos ni esperas: calcula los
  tiempos a partir de la velocidad y el retardo de cada medio, y con la misma semilla da siempre
  el mismo resultado. Solo la versión de consola corre en tiempo real.
- **El resumen de Detección mira solo la verificación.** Si el daño cae en la bandera, el LEN o
  el TIPO, B puede descartar la trama por formato aunque el resumen diga que un método no lo
  detecta; la línea «Qué hace B» de la barra es la que dice qué pasa.
- **El CRC de Detección es el real:** la animación divide, XOR por XOR, el mismo CRC-16
  (polinomio 0x11021) que la simulación calcula sobre SEQ, TIPO, LEN y datos.
- **El promedio de Comparar ARQ no incluye los casos de daño**, por eso no se muestra con ellos.
- **Hamming (7,4) corrige un bit por bloque.** Con dos bits en un bloque corrige mal y con tres
  puede no notar el error; la trama puede acabar entregada con error.
- **Topes de la simulación:** el mensaje de la interfaz es de hasta 2 KB, el SEQ de la trama es de
  8 bits y, en rechazo selectivo, la ventana máxima es 128.
