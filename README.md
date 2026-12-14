# Distribución de video por RPC

Aplicación de consola en Python y gRPC para distribuir videos en una red local.
Permite descargar con reanudación, reproducir mientras llegan los datos y guardar
una copia durante la reproducción. Verifica la integridad con SHA-256 y controla
las descargas simultáneas y el uso del ancho de banda.

Servidor en Ubuntu o macOS; clientes Ubuntu con mpv. Cada usuario empieza a ver
el video cuando lo solicita. La calidad permanece fija durante la reproducción.

## Instalación

Requiere Python 3.11 o posterior y `make`. Desde la raíz del proyecto, en Ubuntu:

```sh
sudo apt install make python3-venv ffmpeg mpv
python3 -m venv .venv
make install
make check
```

En macOS, instalar las herramientas de video con `brew install ffmpeg mpv` y
ejecutar los mismos pasos desde `python3 -m venv .venv`.
ffmpeg y ffprobe se usan para preparar videos; mpv para reproducirlos.
Los comandos seleccionan `.venv` automáticamente, sin necesidad de activarla.

## Uso

**1. Preparar el video en el servidor, una sola vez:**

```sh
make prepare VIDEO="/ruta/pelicula.mp4"
```

Actualmente genera en `media/` una versión original para descargar y otra 720p
para reproducir, con sus manifiestos de verificación. Repetir este comando
reemplaza esos archivos; si ya están preparados, omitirlo. No modificar los
archivos mientras el servidor los sirve.

**2. Iniciar el servidor:**

```sh
make serve
```

**3. En una terminal de cada cliente:**

```sh
export SERVER=IP_SERVIDOR:50051
make list       # Consultar videos disponibles
make play       # Ver el video desde el principio
make download   # Descargar el original
```

Sustituir `IP_SERVIDOR` por la IP real y permitir TCP 50051 en el servidor.
Para probar en el mismo equipo, omitir `export SERVER`: usa `localhost:50051`.
La conexión está pensada para una red local de confianza, sin autenticación ni TLS.
Cerrar mpv detiene la reproducción; Ctrl+C detiene el cliente o el servidor.

## Comandos principales

| Comando | Qué hace |
|---|---|
| `make help` | Muestra los comandos disponibles. |
| `make list` | Lista los archivos y sus identificadores. |
| `make play` | Reproduce `movie-720p` sin guardar una copia permanente. |
| `make play SAVE=copia.mp4` | Reproduce y guarda el mismo video en una sola transferencia. |
| `make download` | Descarga o reanuda el original en `movie-original.mp4`. |
| `make download FILE=movie-720p DEST=copia.mp4` | Descarga o reanuda el video elegido en la ruta indicada. |
| `make serve CAPACITY=75` | Inicia el servidor con un presupuesto de 75 Mbps. |
| `make test` | Ejecuta las pruebas automatizadas. |
| `make load CLIENTS=5` | Simula cinco clientes mixtos y guarda `/tmp/rpc-load.json`. |

`FILE` elige el identificador del catálogo; `DEST` es la ruta de descarga y `SAVE`
la copia opcional durante reproducción. Usar comillas en rutas con espacios.
Se puede indicar el servidor por comando: `make list SERVER=192.168.1.10:50051`.

Para reanudar una descarga, repetir el mismo comando. `SAVE` necesita una ruta
nueva; si se interrumpe, completar la copia con:

```sh
make download FILE=movie-720p DEST=copia.mp4
```

## Capacidad y límites

El servidor usa `media/`, puerto 50051, 2 descargas activas y un máximo de
50 reproducciones, sujeto a capacidad disponible. Estos valores se ajustan con
`MEDIA`, `PORT`, `MAX_DOWNLOADS`, `MAX_STREAMS` y `CAPACITY` en `make serve`.

El presupuesto inicial es 90 Mbps; debe ajustarse a la red medida. Las pruebas
locales no garantizan 50 reproducciones fluidas en el salón. No hay cambio
automático de calidad ni búsqueda hacia partes todavía no recibidas.
La simulación de carga no reproduce audio/video y necesita espacio para las
descargas temporales.

El alcance está en [plan.md](plan.md), los resultados en
[docs/PRUEBAS.md](docs/PRUEBAS.md) y el estado para continuar en
[docs/ESTADO_ACTUAL.md](docs/ESTADO_ACTUAL.md).
