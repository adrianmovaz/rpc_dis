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

No se marca terminada la aceptación física de las fases 0 y 5 hasta obtener esta
evidencia. SRPT, concurrencia adaptativa y resolución adaptativa siguen pospuestos.
