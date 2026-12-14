# Distribución de película por RPC

Servidor Python con gRPC asíncrono y cliente de consola para descargar o ver una
película desde el principio mientras llegan los datos. Clientes Ubuntu; servidor
Ubuntu o macOS. El alcance y las fases están en [plan.md](plan.md).

## Instalar

Usar Python 3.11 o posterior y ejecutar los comandos desde la raíz del proyecto.
En Ubuntu, instalar las herramientas de video en los equipos que las necesiten:

```sh
sudo apt install python3-venv ffmpeg mpv
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
make check PYTHON=.venv/bin/python
```

En macOS, las herramientas de video pueden instalarse con `brew install ffmpeg
mpv`. El servidor no necesita mpv; ffmpeg/ffprobe se usan para preparar el contenido.
Regenerar los stubs con el entorno que se utilizará para ejecutar la aplicación.

## Preparar la película

```sh
PYTHON=.venv/bin/python bash tools/prepare_video.sh /ruta/pelicula.mp4 media
```

Produce `movie_720p.mp4` para reproducción, `movie_original.mp4` para descarga y
sus manifiestos. La versión 720p usa H.264/AAC con bitrate limitado y MP4 faststart;
el original conserva los codecs y debe ser compatible con MP4. Se admite video
sin pista de audio. La preparación recodifica una sola vez, antes de servir.
Los archivos generados existentes se reemplazan al repetir este comando.

No modificar el contenido mientras el servidor lo sirve. Si cambia, regenerar
el manifiesto y reiniciar el servidor. El catálogo rechaza manifiestos cuyo tamaño
o fecha de modificación ya no coincide con el archivo.

## Servidor

```sh
PYTHONPATH=generated:. .venv/bin/python -m server.main \
  --host 0.0.0.0 --port 50051 --media-dir media \
  --max-downloads 2 --capacity-mbps 90 --max-streams 50
```

`--capacity-mbps` es el presupuesto de datos de la aplicación, no una medición de
la red. El valor 90 es inicial: reemplazarlo por una capacidad sostenible medida,
dejando margen para otros usos y sobrecarga. Las descargas comparten el presupuesto
que no está reservado a reproducción. Los envíos iniciales también consumen el
presupuesto global. `--max-downloads` limita descargas activas y el resto espera
en FIFO; `--max-streams` añade un máximo de reproducciones, además del límite por
bitrate. Si no hay capacidad para un espectador, Play responde RESOURCE_EXHAUSTED.

Play permite una ráfaga inicial de al menos 4 MiB y un bloque de verificación
para recibir pronto las cabeceras MP4. Esa ráfaga comparte el límite global;
el arranque con muchos espectadores depende de la capacidad disponible.

Permitir TCP 50051 en el firewall del servidor para la red local. Sustituir
`IP_SERVIDOR` en los clientes por su dirección accesible. La conexión actual usa
gRPC sin TLS, para el escenario de red local del proyecto.

## Cliente Ubuntu

```sh
PYTHONPATH=generated:. .venv/bin/python -m client.main --server IP_SERVIDOR:50051 list
PYTHONPATH=generated:. .venv/bin/python -m client.main --server IP_SERVIDOR:50051 download movie-original --dest pelicula.mp4
PYTHONPATH=generated:. .venv/bin/python -m client.main --server IP_SERVIDOR:50051 play movie-720p
PYTHONPATH=generated:. .venv/bin/python -m client.main --server IP_SERVIDOR:50051 play movie-720p --save copia-720p.mp4
```

Cada espectador empieza desde el principio cuando lo solicita. mpv recibe los
datos por stdin después de verificar cada bloque. Adelantar a partes todavía no
recibidas no está soportado. Cerrar mpv detiene el RPC y libera su cupo.

`--save` requiere una ruta nueva y conserva la misma versión reproducida. Ante
una interrupción, completar la copia mediante `download movie-720p --dest
copia-720p.mp4`. Volver a ejecutar `play --save` no sobrescribe un archivo existente.
Si Play falla por red o por falta de capacidad, informa el error; se puede repetir
el comando desde el principio. La reanudación automática corresponde a Download.

Las descargas verifican SHA-256, guardan progreso en `.progress` y se reanudan al
repetir el mismo comando. El tamaño del archivo preasignado no indica progreso.
Antes de reanudar se verifica el prefijo local, lo que también detecta cambios
posteriores pero puede tardar con archivos grandes. Los archivos `.lock` evitan
dos escritores sobre el mismo destino; pueden permanecer vacíos tras terminar.

## Verificar

```sh
make test PYTHON=.venv/bin/python
.venv/bin/python -m pytest -q -m 'not media'
.venv/bin/python -m pytest -q -m media
```

Las pruebas de integración abren puertos en loopback. La prueba `media` genera un
video con audio, prepara ambas versiones y comprueba con mpv real, sin ventana,
que reproduce antes de completar la transferencia. Se omite si faltan ffmpeg,
ffprobe o mpv. No sustituye una revisión audiovisual en un cliente Ubuntu.

## Carga

```sh
PYTHONPATH=generated:. .venv/bin/python tools/simulate_clients.py \
  --server IP_SERVIDOR:50051 --mode mixed --clients 50 \
  --file-id movie-original --play-file-id movie-720p \
  --timeout 21600 --report /tmp/rpc-load.json
```

En modo `mixed`, la mitad reproduce y la otra mitad descarga. También existen
`--mode download` y `--mode play`. Las copias se guardan en un directorio temporal
y se eliminan al terminar; `--output RUTA` permite conservarlas. Asegurar espacio:
25 copias de 4 GB ocupan aproximadamente 100 GB. El JSON informa tiempos, bytes,
errores y pausas de un modelo de búfer; este consumidor no decodifica video.

La suite comprueba carga mixta con 5, 10 y 50 clientes locales sobre un archivo
pequeño. Queda pendiente la película real de 4 GB y un piloto con cinco clientes
Ubuntu, seguido de 50 en la red física. Medir por separado servidor por cable y
por Wi-Fi antes de prometer 50 reproducciones sin pausas.

