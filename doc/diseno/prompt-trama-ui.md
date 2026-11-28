# Interfaz Tkinter de "Trama" (simulador de enlace de datos)

Referencias visuales (léelas antes de empezar):
- docs/diseno/trama-enlace-final.png
- docs/diseno/trama-senal-final.png

## Reglas

- Primero explora el repo sin editar nada. Dime qué existe en canal.py, transmision.py,
  deteccion.py, hamming.py, arq.py, main.py y las tramas, qué firmas tienen y qué le falta
  a la interfaz. Propón un plan y espera mi OK.
- No modifiques la lógica de simulación sin preguntarme: somos 3 (yo, Raúl y Rodrigo).
- La interfaz no calcula la simulación: llama a los módulos del repo. Lo que todavía no
  exista usa un módulo demo separado con la misma interfaz, o se muestra como "Pendiente"
  con una frase que diga qué falta.
- Proyecto con uv. No hagas commits, merges ni instalaciones: dame los comandos.
- Avanza por fases y detente al final de cada una para que yo pruebe.

## Alcance: 10 temas (estado que debes verificar en el repo)

| # | Tema | Módulo | Estado | Dónde se ve en la interfaz |
|---|------|--------|--------|----------------------------|
| 1 | Simplex, semidúplex, dúplex | canal.py (Sentido), arq.py | falta simplex en ARQ | Columna y Enlace |
| 2 | Asíncrona vs síncrona | transmision.py | en main | Su pestaña |
| 3 | Medios guiados | canal.py (MEDIOS) | en main | Columna: Medio |
| 4 | Medios no guiados | canal.py (MEDIOS) | en main | Columna: Medio |
| 5 | Ruido blanco y de impulso | canal.py (ConfigRuido) | faltan experimentos | Señal y errores, Gráficas |
| 6 | Atenuación en dB | canal.py (perdida_db, snr_db, BER) | en main | Columna: valores calculados, Gráficas |
| 7 | VRC y LRC | deteccion.py | en main | Señal y errores |
| 8 | CRC | deteccion.py, tramas | en main | Señal y errores, bitácora |
| 9 | ARQ (3 variantes) | arq.py, main.py | en feat/arq, no en main | Enlace, Comparar ARQ |
| 10 | Hamming y distancia | hamming.py | falta integrarlo a tramas y la distancia | Señal y errores |

Fuera de alcance: interfaces físicas (RS-232, X.21), isócrona, paralelo, intermodulación
y distorsión. No agregues Checksum salvo que ya exista en deteccion.py.

## Fases (en orden de lo que ya está disponible)

1. Base: ventana, tema, pestañas y columna de parámetros conectada a canal.py.
2. Pestaña "Señal y errores".
3. Pestaña "Asíncrona vs síncrona" con transmision.py.
4. Pestaña "Enlace" con datos demo.
5. "Enlace" real y "Comparar ARQ", cuando feat/arq esté en main.
6. "Gráficas" (ruido y atenuación), cuando existan los experimentos.

Las pestañas sin imagen (Asíncrona vs síncrona, Comparar ARQ, Gráficas) siguen el mismo
tema; descríbeme el acomodo antes de programarlas.

## Ventana común (1440x960, px)

- Encabezado alto 56: logo (dos nodos y una trama), "Trama", pestañas Enlace, Señal y
  errores, Gráficas, Comparar ARQ, Asíncrona vs síncrona; estado a la derecha.
- Columna izquierda ancho 280, fondo panel:
  Canal: Medio, Distancia (deslizador), Sentido, Ruido extra, y recuadro "Calculado para
  este canal": S/N, pérdida en dB, BER, propagación, transmisión por trama, a.
  Protocolo: Detección, ARQ, Ventana, Fragmento. Mensaje (texto, bytes y nº de tramas).
  Botón "Reiniciar transmisión" abajo.
- Las listas de medios, sentidos y ruido salen del repo, no se escriben a mano.
- Área principal de x=304 a x=1416.

## Pestaña Enlace

- y=72 título y leyenda; y=100 Canvas del diagrama 1112x270.
- y=378 reproducción: anterior, pausar, siguiente, "Evento N de M", descripción, cámara lenta.
- y=440 cuatro cifras: eficiencia (confirmadas/enviadas), confirmadas, retransmisiones, errores.
- y=515 "Mensaje fragmentado": 8 celdas (y=551, alto 52) confirmada, en vuelo o sin enviar,
  con llave sobre la ventana del emisor.
- y=628 bitácora a todo el ancho: 12 filas de 23 desde y=673, evento actual resaltado, y
  enlace "Ver la señal de la trama N" que abre la otra pestaña en esa trama.

Diagrama (coordenadas del Canvas):
- x(t)=64+57*t (18 us visibles; si dura más, desplaza para seguir el cursor).
  Línea A y=60, línea B y=180. Rejilla cada 1 us (y 36 a 218), etiquetas cada 2 us.
- Datos que salen en s: (x(s),60) (x(s+Tf),60) (x(s+Tf+Tp),180) (x(s+Tp),180).
  Secuencia centrada en x(s+0.79), y=76.
- ACK/NAK: flecha de (x(s+Ta),180) a (x(s+Ta+Tp),60); borde blanco 6 y color 2.5 encima.
  Etiqueta sobre la llegada, y=48.
- Correcta: relleno datos. Dañada: error con zigzag. Descartada: datos_suave. Perdida:
  punteada, llega a media altura, con X. Lo posterior al cursor en contorno gris
  (recorta los polígonos en el cursor).
- Cursor vertical con etiqueta amarilla del tiempo; anotaciones de retroceso, reenvío,
  CRC no coincide, perdida y descartada.
- Simplex no lleva flechas de respuesta; semidúplex no traslapa ambos sentidos.

## Pestaña Señal y errores

- y=68 título "Señal de la trama N"; y=100 reproducción; y=148 Canvas 1112x468.
- Osciloscopio: tira con todos los bytes (y 46 a 76, x 120 a 1096). Clic en un byte amplía
  ese y el siguiente (16 bits); por defecto el primer byte dañado. Líneas de zoom hasta
  (120,100) y (1096,100).
- 16 bits de 61 px desde x=120, rejilla de y 102 a 432. Trazas centradas en y=150 "A envía",
  y=262 "Llega a B", y=374 "B interpreta". Amplitud 24 (recibida 19, tope 50). Bits en
  y=112 y y=419, tiempo en ns en y=448, zona de impulso de y 206 a 320.
- NRZ-L: 1=+V, 0=-V, MSB primero, en una función fácil de cambiar (confírmame qué usa
  transmision.py o canal.py).
- Los bits invertidos los decide canal.py. Si el canal trabaja con bits y no con muestras,
  la interfaz dibuja una señal ILUSTRATIVA a partir de los bits enviados y recibidos
  (atenuación + ruido, con semilla fija) cuyo muestreo al centro (v>0 es 1) reproduzca
  exactamente los recibidos. Indícalo en pantalla como señal ilustrativa. No cambies el
  canal para esto.
- Dibujo progresivo con after(): las trazas avanzan muestra por muestra con línea de
  barrido y cada bit aparece al muestrearse. Unos 5 s por tramo, ajustable; pausar congela.
- Para fibra, infrarrojo y satélite pregúntame cómo representar la señal.
- y=636 "¿Qué método detecta este error?" (x 304 a 1016): filas de 60 desde y=685 para VRC,
  LRC y CRC, calculadas con deteccion.py sobre la trama enviada y la recibida. Resalta el
  método en uso. Debajo, distancia de Hamming (Pendiente si no existe la función).
- x=1060 a 1416 panel "Corrección con Hamming (7,4)" usando hamming.py: ejemplo con 0110,
  se invierte la posición 5, celdas 46x34 (enviado y=708, recibido y=774), síndrome y
  corrección. Respeta el orden de bits de hamming.py.

## Estilo (en un módulo theme)

papel #FFFFFF, panel #F5F6F7, tinta #16191D, tinta2 #58616C, regla #D5DAE0,
regla_suave #ECEEF1, datos #2447B8, datos_suave #E7ECF9, ack #17714F,
ack_suave #E4F1EB, error #BE2F1E, error_suave #FAE7E4, perdida #8B939D, resaltador #FFE45C

Osciloscopio: fondo #0F1922, rejilla #243642, texto #E9EEF2, tenue #93A7B6,
envia #55C8F0, canal #FFE45C, recibe #62D6A0, error #FF7060, rafaga #3B2129

Fuentes: IBM Plex Sans e IBM Plex Mono (respaldo Segoe UI y Consolas). Tamaños en px
(negativos en Tkinter): marca 20, título 15, cuerpo 13, etiqueta 12, dato mono 12,
cifra mono 22. Para Medium y SemiBold revisa los nombres de familia instalados.
Sin sombras, transparencias ni tarjetas redondeadas. Activa DPI awareness en Windows y
contempla pantallas más chicas que la ventana.

## Datos demo (us)

Tf=1.44, Tp=0.51, Ta=0.48. Retroceda N, ventana 4. Evento actual 12 de 20, t=11.58.
Mensaje: "Hola desde el simulador de enlace de datos de TELE U2, este es un mensaje de prueba final."
Datos (salida, seq, estado): (0,0,ok) (1.44,1,ok) (2.88,2,ok) (4.32,3,dañada)
(5.76,4,perdida) (7.20,5,descartada) (8.64,3,ok) (10.08,4,ok) (11.52,5,ok)
(12.96,6,ok) (14.40,7,ok)
Respuestas (salida): ACK0 1.95, ACK1 3.39, ACK2 4.83, NAK3 6.27, ACK3 10.59,
ACK4 12.03, ACK5 13.47, ACK6 14.91, ACK7 16.35
Trama 3 de ejemplo: 7E | 01 03 0C | 12 bytes de datos | CRC. CRC-16/CCITT-FALSE sobre
dirección, secuencia, longitud y datos = B545. Error: XOR 0x1E y 0xF0 en los bytes de
datos 5 y 6 (índices 4 y 5); CRC calculado 3978. Con eso VRC no detecta, LRC sí (difiere
en EE), CRC sí, y la distancia de Hamming es 8.
Estos formatos y valores (incluida la pérdida de 22.0 dB) son de maqueta: si el repo
define otros, usa los del repo y avísame.

## Verificación

Con la demo, ambas pestañas deben coincidir con las imágenes. Agrega pruebas para x(t),
el muestreo de la señal y la conexión de la tabla de detección.