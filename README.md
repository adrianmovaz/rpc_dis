# Distribución de video por RPC

Aplicación de consola en Python y gRPC para distribuir videos en una red local.
Permite descargar con reanudación, reproducir mientras llegan los datos y guardar
una copia durante la reproducción. Verifica la integridad con SHA-256 y controla
las descargas simultáneas y el uso del ancho de banda.

Servidor en Ubuntu o macOS; clientes Ubuntu con mpv. Cada usuario empieza a ver
el video cuando lo solicita. La calidad permanece fija durante la reproducción.

Requiere Python 3.11 o posterior. Conecta el servidor y las PC por cable a la
misma red. Ejecuta los comandos desde la carpeta del proyecto.

## Servidor

**1. Instalar en Ubuntu:**

```sh
sudo apt update
sudo apt install git make python3 python3-venv ffmpeg
git clone https://github.com/adrianmovaz/rpc_dis.git
cd rpc_dis
python3 --version  # Debe ser 3.11 o posterior.
python3 -m venv .venv
make install
make check
```

Si ya tienes el proyecto, omite la clonación. En macOS necesitas Python 3.11+,
Git y `make`; instala ffmpeg con `brew install ffmpeg` y ejecuta los pasos desde
`python3 -m venv .venv` dentro del proyecto. `make check` debe mostrar `stubs OK`.

**2. Preparar el video una sola vez:**

```sh
make prepare VIDEO="/ruta/pelicula.mp4"
```

Genera el original y la versión 720p con sus manifiestos en `media/`.
Si ya están preparados, omite este paso. Al cambiar de servidor, copia toda
la carpeta `media/`: no se incluye en Git. Preparar de nuevo reemplaza los
archivos existentes; no los modifiques mientras se sirven.

**3. Configurar la red e iniciar:**

Consulta la IP Ethernet con `ip -br addr` en Ubuntu o en Configuración del
Sistema → Red → Ethernet en macOS. Los clientes usarán esa IP y el puerto
TCP 50051. Si el firewall está activo, permite ese puerto desde la red del salón.
Conviene reservar la IP del servidor en el router.

```sh
make serve HOST=0.0.0.0 CAPACITY=90 MAX_DOWNLOADS=2 MAX_STREAMS=50
```

Mantén la terminal abierta y el servidor sin suspensión; `Ctrl+C` lo detiene.
`CAPACITY` es el presupuesto compartido en Mbps; `MAX_DOWNLOADS` limita las
descargas activas (las demás esperan en FIFO) y `MAX_STREAMS` las reproducciones,
sujetas a capacidad disponible. Los 90 Mbps son un valor inicial: ajústalo tras
medir la red y probar primero con 5 PC antes de aumentar hasta 50.

## Cliente (cada PC Ubuntu)

**1. Instalar:**

```sh
sudo apt update
sudo apt install git make python3 python3-venv mpv
git clone https://github.com/adrianmovaz/rpc_dis.git
cd rpc_dis
python3 --version  # Debe ser 3.11 o posterior.
python3 -m venv .venv
make install
make check
```

Cada PC crea su propia `.venv`; no necesita copiar los videos ni iniciar un
servidor. Los comandos usan `.venv` automáticamente, sin activarla.

**2. Conectar y usar:**

```sh
export SERVER=192.168.1.10:50051  # Sustituir por la IP real del servidor.
make list
make play
```

Repite el `export` al abrir otra terminal. Para probar en el propio servidor,
puedes usar `localhost:50051`.

| Comando | Qué hace |
|---|---|
| `make help` | Muestra los comandos disponibles. |
| `make list` | Lista los archivos y sus identificadores. |
| `make play` | Reproduce `movie-720p` sin guardar una copia permanente. |
| `make play SAVE=copia.mp4` | Reproduce y guarda el mismo video en una sola transferencia. |
| `make download` | Descarga o reanuda el original en `movie-original.mp4`. |
| `make download FILE=movie-720p DEST=copia.mp4` | Descarga o reanuda el video elegido en la ruta indicada. |

`FILE` elige el identificador del catálogo; `DEST` es la ruta de descarga y `SAVE`
la copia opcional durante reproducción. Usar comillas en rutas con espacios.
Se puede indicar el servidor por comando: `make list SERVER=192.168.1.10:50051`.

Para reanudar una descarga, repetir el mismo comando. `SAVE` necesita una ruta
nueva; si se interrumpe, completar la copia con:

```sh
make download FILE=movie-720p DEST=copia.mp4
```

Cerrar mpv detiene la reproducción; `Ctrl+C` detiene el cliente. Si aparece
`UNAVAILABLE`, revisa que el servidor esté activo, su IP y el firewall. Si no
aparecen videos, revisa `media/` y sus manifiestos en el servidor.
La conexión está pensada para una red local de confianza, sin autenticación ni TLS.
