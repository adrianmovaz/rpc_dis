# Punto de continuación — 13 de diciembre de 2026

## Objetivo y decisiones vigentes

Distribuir una película por RPC a 50 alumnos. Priorizar sencillez y funcionamiento.
`plan.md` es la referencia principal; este documento registra el estado de la sesión.

- Python `grpc.aio`, un servidor Ubuntu/macOS y clientes exclusivamente Ubuntu.
- CLI y mpv externo; sin interfaz gráfica ni autenticación obligatoria.
- Cada alumno elige cuándo descargar o reproducir desde el principio. No sincronizar espectadores.
- Guardado opcional durante reproducción con la misma transferencia; guarda la versión reproducida.
- Versiones original y 720p preparadas antes de servir, sin transcodificación por cliente.
- Mantener FIFO, límites configurables y presupuesto de red compartido.
- Posponer SRPT, concurrencia adaptativa, carril lento, resolución adaptativa y búsqueda por tiempo.

## Implementación y commit

Commit base: `6766735` — `Add verified playback, FIFO downloads and shared bandwidth control`.
Incluye fases locales 0–4 y la herramienta/pruebas locales de carga de la fase 5.
La entrega que contiene este documento añade el ajuste de arranque y los
resultados con movieTest; consultar `git log -1 --oneline` para su identificador.

Implementado: descarga verificada y reanudable, backoff, sidecar de progreso,
protección contra escritores simultáneos, FIFO, Play con verificación previa a
mpv, guardado opcional, admisión por bitrate y presupuesto global de tráfico.
Cerrar mpv cancela el RPC y libera recursos. Una copia interrumpida se completa
con Download sobre el mismo destino. Play no reanuda automáticamente su pipe MP4.

Última suite completa tras el ajuste de arranque: `make test PYTHON=.venv/bin/python`,
**57 pruebas pasan en 20.56 s** (antes: 56 en 22.67 s).
Incluye reinicio real del proceso servidor, SIGTERM, cancelaciones,
carga mixta local de 5/10/50 clientes y mpv real sin ventana con un video generado.
Después del commit se hicieron pruebas manuales con el video del usuario.
La continuación de arranque descrita abajo sí modifica el servidor y se incluye
en esta entrega.

## Video real del usuario, ya preparado

Entrada: `movies/movieTest.mp4`, 729,246,530 bytes, 31 min 12 s, H.264 1080p
a 60 fps, audio AAC. No confundirlo con un clip corto ni con la prueba pendiente de 4 GB.

Archivos listos, no volver a recodificar salvo que sea necesario:

| Archivo | ID | Tamaño | Uso |
|---|---|---|---|
| `media/movie_original.mp4` | `movie-original` | 730,625,911 bytes | Descargar |
| `media/movie_720p.mp4` | `movie-720p` | 269,763,700 bytes | Reproducir/descargar |

Ambos tienen sus `*.manifest.json`. La versión 720p conserva 60 fps y audio AAC;
bitrate promedio medido 1.153 Mbps y bitrate nominal del manifiesto 1.3 Mbps.
El original preparado es ligeramente mayor por el remultiplexado MP4 faststart.
No modificar archivos servidos sin regenerar manifiestos y reiniciar el servidor.

## Evidencia con el video del usuario

- Fragmento de unos 20 s extraído alrededor del minuto 2 y preparado con el script:
  descarga interrumpida/reanudada, reproducción completa por mpv y copia íntegra.
  Inicio de reproducción real a los 2.84 s antes de terminar la transferencia.
- 50 clientes locales sobre ese fragmento: 25 consumidores Play simulados y
  25 descargas; 50 correctos en 23.37 s, 208,683,350 bytes recibidos, presupuesto
  de 90 Mbps. Modelo de búfer: cero pausas; no son 25 reproductores reales.
- Original completo: interrupción tras 2 MiB, reanudación de 728,528,759 bytes
  en 73.54 s y SHA-256 final correcto.
- Versión 720p completa: mpv avanzó más de 2 s y se cerró automáticamente con
  4 MiB recibidos. Inicio y esos primeros segundos tomaron juntos **19.76 s**.
  No es una medición aislada del tiempo de arranque ni de toda la película.
- La copia parcial 720p se completó con Download, verificando SHA-256 final.
- Todos los servidores y reproductores temporales de estas comprobaciones terminaron;
  sus contadores quedaron en cero. No se dejó un servidor de aplicación activo.

Reportes duraderos: `docs/PRUEBAS.md` y `docs/results/movieTest-{clip,load,full}.json`.
Los scripts/fragmentos/copias usados manualmente están en `/tmp/rpc-movie-check/`;
pueden desaparecer y no deben considerarse parte de la aplicación.

## Siguiente trabajo sugerido

1. Arranque investigado y ajustado en la continuación: véase el apartado de abajo.
   Falta comprobar el arranque en Ubuntu y con concurrencia en la red física.
2. Ver y escuchar la película en un cliente Ubuntu. La prueba automática utilizó
   mpv con salidas nulas; no fue una revisión audiovisual manual ni de los 31 min completos.
3. Medir la red real, ajustar capacidad y hacer piloto de 5 y luego 50 equipos.
   Las pruebas locales no garantizan rendimiento en Wi-Fi ni en el salón.
4. Validar un archivo de 4 GB cuando esté disponible.

El usuario pidió continuar con lo pendiente manteniendo la solución sencilla.
Se atendió el arranque; los siguientes pasos requieren cliente Ubuntu, red física
y el archivo de 4 GB. No iniciar otras optimizaciones sin una necesidad medida.

## Continuación: arranque de la película completa

- Herramienta reproducible: `tools/measure_startup.py`, servidor loopback y mpv
  real con salidas nulas; detiene la reproducción tras observar `time-pos > 0`.
- Antes: primer mensaje 0.025 s, primer bloque recibido 2.790 s y reloj de
  reproducción avanzando a los 13.159 s, medidos desde antes de pedir manifiesto.
- Causa: `moov` ocupa 3,043,198 bytes; el tercer bloque de 1 MiB se retrasaba
  unos 13.1 s por el pacing y la ráfaga inicial de solo 487,500 bytes.
- Cambio sencillo en `server/servicer.py`: ráfaga mínima de 4 MiB y al menos
  un bloque de verificación. Conserva el presupuesto global y el ritmo sostenido.
- Después: primer bloque recibido 0.103 s; reloj de mpv avanzando a los 0.336 s.
  Una medición local por variante; no valida imagen/sonido en Ubuntu, concurrencia
  física ni reproducción completa. No se recodificó ningún video.
- Reportes: `docs/results/movieTest-startup-{before,after}.json`.
- Prueba de regresión: tres bloques verificados a 1.3 Mbps nominales llegan
  dentro de 3 s con red local disponible. El límite global conserva su prueba.
- Cambios incluidos en esta entrega: servidor, prueba de reproducción,
  herramienta de medición y documentación/resultados.

## Archivos incluidos en la entrega

Se incluyen también los cambios de documentación preparados después del commit base:

- `.gitignore`: excluye `/movies/`, `/media/` y `.DS_Store`.
- `plan.md`: avance actualizado con movieTest.
- `docs/PRUEBAS.md` y `docs/results/`: resultados de las pruebas reales.
- `docs/ESTADO_ACTUAL.md` y referencia en `AGENTS.md`: esta entrega de contexto.

`.codex/` es configuración local no versionada y queda fuera de esta entrega.
No añadir videos al control de versiones.

## Comandos para retomar

Continuación de usabilidad: el Makefile ahora elige la `.venv` automáticamente
y ofrece `help`, `list`, `play`, `download`, `prepare` y `load`, además de `serve`.
README.md contiene los ejemplos cortos y las variables configurables.
Se validaron los argumentos y rutas con espacios sin convertir videos, `make check`
y `make test TEST_ARGS=tests/unit`: **27 pruebas pasan en 0.06 s**.
La suite completa registrada arriba corresponde al cambio de arranque.
Esta simplificación de comandos se incluye en la entrega de usabilidad junto
con el README resumido. Por solicitud posterior del usuario, `AGENTS.md`,
`plan.md` y `.junie/` se retiran del seguimiento de Git y se conservan localmente.
`.gitignore` los excluye junto con `.codex/`.

Desde la raíz, con la `.venv` existente. ffmpeg, ffprobe y mpv están instalados
en este Mac; mpv se instaló con Homebrew durante la implementación.

```sh
# Terminal 1: servidor local con las versiones ya preparadas
make serve HOST=127.0.0.1

# Terminal 2: cliente
make list
make play
make play SAVE=/tmp/copia-nueva-720p.mp4
```

`SAVE` necesita una ruta nueva. Para terminar una copia existente:

```sh
make download FILE=movie-720p DEST=/tmp/copia-nueva-720p.mp4
```

90 Mbps es un presupuesto inicial de datos, no una capacidad de red medida. Las
pruebas de integración requieren permiso para abrir puertos locales fuera del
sandbox. No repetir toda la conversión ni la carga salvo que un cambio lo justifique.
