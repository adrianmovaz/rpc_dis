# Validación de la primera versión

## Resultado local

Comando ejecutado en macOS con el entorno existente del repositorio:

```sh
make test PYTHON=.venv/bin/python
```

Resultado: **56 pruebas pasan en 22.67 segundos**, incluida la prueba opcional de
video con ffmpeg, ffprobe y mpv instalados. Los servidores de prueba abren puertos
efímeros en loopback. No se usaron la película de 4 GB ni equipos Ubuntu físicos.

| Área | Comprobación realizada |
|---|---|
| Descargas | Archivo completo, último bloque parcial, archivo desconocido y offsets inválidos |
| Recuperación | Errores transitorios, corrupción, progreso entre ejecuciones y reconstrucción sin sidecar |
| Cambios locales | Archivo alterado después de guardar progreso: se repara desde el primer bloque incorrecto |
| Ciclo de vida | Matar y reiniciar un proceso real del servidor; la nueva petición comienza después de offset cero |
| Apagado | SIGTERM durante una transferencia; termina el proceso y falla el RPC activo de forma controlada |
| Cancelación | Se conserva progreso y se puede reanudar; no quedan turnos ni espectadores registrados |
| Cola | FIFO, posiciones, timeouts de notificación, cancelación antes y después de admisión |
| Integridad en Play | El bloque corrupto no se entrega al consumidor |
| Guardado | Copia completa idéntica al origen; copia interrumpida completable con Download |
| Escritores | Dos escritores sobre el mismo destino no pueden trabajar simultáneamente |
| Admisión | Se suman tasas de distintas versiones, se rechaza exceso y se recupera cupo al cancelar |
| Presupuesto | Descargas esperan si reproducción reserva todo; tráfico agregado limitado en transferencia mixta |
| Reproductor real | MP4 preparado con audio; mpv headless avanza su reloj antes de recibir el archivo completo |

## Carga local

La suite ejecutó 5, 10 y 50 clientes concurrentes en modo mixto, con un archivo
de 512 KiB más cuatro bytes y bloques de 64 KiB. La mitad de los clientes usa Play
y la otra mitad Download. Todos completaron y los contadores de cola, descargas
activas y espectadores quedaron en cero.

Esta prueba usa un presupuesto de 400 Mbps y un bitrate declarado de 4 Mbps para
aislar concurrencia e integridad. No demuestra que un enlace de 90 o 100 Mbps
soporte ese mismo contenido para 50 espectadores. La regulación agregada se
prueba además con un presupuesto de 1 MB/s; las tasas y la admisión tienen pruebas
unitarias con reloj controlado.

El consumidor simulado modela un búfer de dos bloques y registra pausas estimadas;
no decodifica audio/video. La prueba de mpv valida decodificación real con un solo
cliente, salidas de audio/video nulas y una muestra generada de 12 segundos.
No sustituye escuchar y observar la película en Ubuntu ni comprueba reproducción
sin pausas para 50 alumnos.

## Validación pendiente en el salón

1. Proporcionar la ruta de la película de 4 GB y ejecutar la preparación.
2. Medir duración, bitrate y tamaño de las dos versiones.
3. Medir capacidad sostenible del servidor por cable y por Wi-Fi si se usará así;
   ajustar `--capacity-mbps` dejando margen.
4. Probar con cinco equipos Ubuntu: instalación de mpv, audio/video, arranque,
   cierre, espacio libre y recuperación de copia interrumpida.
5. Ejecutar carga de descargas, reproducción y modo mixto sobre la red física;
   conservar reportes JSON y revisar pausas, errores, tiempos, CPU y RAM.
6. Ampliar a 50 equipos y registrar qué combinación de modos soporta el enlace.

La aceptación de carga en la red física (fase 5) sigue pendiente hasta obtener
esta evidencia; la preparación de la fase 0 ya se comprobó con movieTest.mp4. SRPT, concurrencia adaptativa y resolución adaptativa siguen pospuestos.

## Prueba con el video proporcionado: movieTest.mp4

Entrada local: `movies/movieTest.mp4`, 729,246,530 bytes (695.46 MiB), duración
1,872.32 segundos (31 min 12 s), H.264 1920×1080 a 60 fps y audio AAC. El bitrate
promedio informado por ffprobe es 3.116 Mbps.

Se extrajo un fragmento alrededor del minuto 2 y se preparó con el script del
proyecto. El MP4 original del fragmento tiene 5,773,439 bytes; la versión 720p,
2,573,895 bytes y aproximadamente 20 segundos de duración. Se probaron ambos
mediante un servidor gRPC local con presupuesto de 90 Mbps.

| Prueba con el fragmento | Resultado |
|---|---|
| Descargar, interrumpir y continuar | SHA-256 correcto; reanudó después de 2 MiB |
| mpv real sin ventana | Comenzó a reproducir a los 2.84 s, antes del fin de la transferencia |
| Guardar durante reproducción | Archivo completo verificado con SHA-256 |
| 50 clientes mixtos (25 Play + 25 Download) | 50 completaron correctamente en 23.37 s |
| Datos recibidos por los 50 clientes | 208,683,350 bytes |
| Arranque del consumidor simulado | Mediana 3.33 s; máximo 3.48 s |
| Pausas estimadas por el modelo | 0; no equivale a medir pausas de 25 reproductores reales |
| Recursos al finalizar | Cero descargas activas, cero en espera y cero espectadores |

Resultados conservados en [movieTest-clip.json](results/movieTest-clip.json) y
[movieTest-load.json](results/movieTest-load.json). Estos resultados siguen siendo
locales y no sustituyen el piloto con equipos Ubuntu.

### Preparación completa

La conversión de los 31 min 12 s terminó correctamente y generó en `media/`:

| Versión | Tamaño | Bitrate promedio medido | Video |
|---|---|---|---|
| Original preparado | 730,625,911 bytes | 3.122 Mbps | H.264, 1080p, 60 fps |
| Reproducción | 269,763,700 bytes | 1.153 Mbps | H.264, 720p, 60 fps |

Ambas conservan audio AAC y tienen manifiestos SHA-256 por bloques de 1 MiB.
La versión 720p ocupa aproximadamente 63 % menos. El original preparado puede
tener un tamaño distinto de la entrada porque se reorganiza el contenedor MP4
para faststart, sin recodificar sus pistas.

### Comprobación con la película completa

- Descarga original: se canceló después de 2 MiB y se reanudaron los 728,528,759
  bytes restantes en 73.54 s; hash final correcto.
- Reproducción: mpv avanzó más de dos segundos y se cerró automáticamente con
  4 MiB recibidos de los 269,763,700 bytes de la versión 720p. El arranque y esos
  primeros segundos tomaron en conjunto 19.76 s. El arranque observado en el
  fragmento corto no debe extrapolarse a la película completa; el objetivo de
  inicio inferior a 10 s no se había medido aisladamente en esa comprobación.
- Copia de reproducción: Download completó los 265,569,396 bytes restantes sobre
  el mismo destino y comprobó su SHA-256 final.
- Al terminar no quedaron descargas, turnos de espera ni espectadores registrados.

No se esperó a reproducir los 31 minutos hasta el final, ni se validó salida
audiovisual en pantalla: se usó mpv real con salidas nulas. El fragmento de
20 segundos sí se reprodujo hasta el final. Reporte completo:
[movieTest-full.json](results/movieTest-full.json).

### Arranque aislado de la película completa

Se midió desde antes de solicitar el manifiesto hasta observar por primera vez
`time-pos > 0` en mpv, con salidas de audio/video nulas y consulta cada 10 ms.
No es una medición de un cuadro visible en pantalla. Se utilizó el mismo archivo
720p completo, sin recodificar, un cliente local y presupuesto global de 90 Mbps.

| Medición | Antes | Con ráfaga mínima de 4 MiB |
|---|---:|---:|
| Primer mensaje recibido | 0.025 s | 0.025 s |
| Primer bloque completo recibido (1 MiB, antes del hash) | 2.790 s | 0.103 s |
| Reloj de reproducción de mpv empieza a avanzar | 13.159 s | 0.336 s |

El átomo `moov` ocupa 3,043,198 bytes al principio del MP4; el contenido `mdat`
empieza en el byte 3,043,238. Con 1.3 Mbps nominales, factor 1.25 y la ráfaga
anterior de 487,500 bytes, el tercer bloque de verificación no podía completarse
antes de unos 13.1 s. La medición coincide con esa espera.

Play ahora permite una ráfaga de al menos 4 MiB y al menos un bloque de
verificación, conservando una ráfaga mayor si corresponde por bitrate.
Cada byte sigue consumiendo el presupuesto global; el envío posterior mantiene
su ritmo. No cambia el manifiesto ni la verificación SHA-256. El objetivo de
menos de 10 s se observó para este cliente local; falta comprobarlo en Ubuntu
y con concurrencia en la red del salón. No se reprodujo toda la película.

Reportes: [antes](results/movieTest-startup-before.json) y
[después](results/movieTest-startup-after.json). Repetir con:

```sh
PYTHONPATH=generated:. .venv/bin/python tools/measure_startup.py \
  --media-dir media --file-id movie-720p --output /tmp/rpc-startup.json
```

La herramienta abre un servidor temporal en loopback, usa el cliente real,
cancela la reproducción tras observar el arranque y cierra servidor y mpv.

Validación posterior al cambio: `make test PYTHON=.venv/bin/python`,
**57 pruebas aprobadas en 20.56 s**, incluida la regresión de recepción temprana
de tres bloques verificados, el presupuesto agregado y mpv real.
