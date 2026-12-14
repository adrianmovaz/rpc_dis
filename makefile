PYTHON   ?= $(if $(wildcard .venv/bin/python),.venv/bin/python,python3)
PROTO    := proto/distribution/v1/distribution.proto
TESTDATA := tests/data/test_64m.bin

SERVER ?= localhost:50051
HOST ?= 0.0.0.0
PORT ?= 50051
MEDIA ?= media
CAPACITY ?= 90
MAX_DOWNLOADS ?= 2
MAX_STREAMS ?= 50
CLIENTS ?= 5
MODE ?= mixed
PLAY_FILE ?= movie-720p
TIMEOUT ?= 21600
REPORT ?= /tmp/rpc-load.json
TEST_ARGS ?=

# Pass paths and options through the environment so spaces remain intact.
export SERVER HOST PORT MEDIA CAPACITY MAX_DOWNLOADS MAX_STREAMS
export FILE DEST SAVE VIDEO CLIENTS MODE PLAY_FILE TIMEOUT REPORT
export PYTHONPATH := generated:.

.PHONY: help install proto check testdata test clean serve serve-test list play download prepare load

help:
	@echo 'Uso: make COMANDO [VARIABLE=valor]'
	@echo ''
	@echo '  install                 Instalar dependencias Python'
	@echo '  check                   Generar y comprobar stubs gRPC'
	@echo '  prepare VIDEO=ruta.mp4   Preparar versiones original y 720p (reemplaza las existentes)'
	@echo '  serve                   Iniciar servidor; CAPACITY=90, MEDIA=media'
	@echo '  list                    Listar archivos disponibles'
	@echo '  play                    Reproducir movie-720p; FILE=otro-id, SAVE=copia.mp4'
	@echo '  download                Descargar/reanudar movie-original; FILE=otro-id, DEST=copia.mp4'
	@echo '  load                    Simular CLIENTS=5, MODE=mixed; REPORT=/tmp/rpc-load.json'
	@echo '  test                    Ejecutar pruebas; TEST_ARGS="-m media" para solo video'
	@echo ''
	@echo 'Cliente remoto: export SERVER=192.168.1.10:50051'
	@echo 'Python: usa .venv/bin/python si existe; se puede cambiar con PYTHON=ruta'

install:
	"$(PYTHON)" -m pip install -r requirements.txt

proto:
	mkdir -p generated
	"$(PYTHON)" -m grpc_tools.protoc -I proto \
		--python_out=generated \
		--pyi_out=generated \
		--grpc_python_out=generated \
		$(PROTO)

check: proto
	PYTHONPATH=generated "$(PYTHON)" -c \
		"from distribution.v1 import distribution_pb2, distribution_pb2_grpc; print('stubs OK')"

testdata:
	mkdir -p tests/data
	"$(PYTHON)" -c "import os; open('$(TESTDATA)', 'wb').write(os.urandom(64 * 1024 * 1024))"
	"$(PYTHON)" tools/generate_manifest.py $(TESTDATA) --file-id test-64m --bitrate 0

test: proto
	"$(PYTHON)" -m pytest -q $(TEST_ARGS)

serve:
	"$(PYTHON)" -m server.main --host "$$HOST" --port "$$PORT" \
		--media-dir "$$MEDIA" --capacity-mbps "$$CAPACITY" \
		--max-downloads "$$MAX_DOWNLOADS" --max-streams "$$MAX_STREAMS"

serve-test: MEDIA = tests/data
serve-test: serve

list:
	"$(PYTHON)" -m client.main --server "$$SERVER" list

play:
	@set --; if [ -n "$$SAVE" ]; then set -- --save "$$SAVE"; fi; \
	"$(PYTHON)" -m client.main --server "$$SERVER" play "$${FILE:-movie-720p}" "$$@"

download:
	@set --; if [ -n "$$DEST" ]; then set -- --dest "$$DEST"; fi; \
	"$(PYTHON)" -m client.main --server "$$SERVER" download "$${FILE:-movie-original}" "$$@"

prepare:
	@test -n "$$VIDEO" || { echo 'Uso: make prepare VIDEO="ruta/pelicula.mp4"' >&2; exit 1; }
	PYTHON="$(PYTHON)" bash tools/prepare_video.sh "$$VIDEO" "$$MEDIA"

load:
	@default_file=movie-original; if [ "$$MODE" = play ]; then default_file=$$PLAY_FILE; fi; \
	"$(PYTHON)" tools/simulate_clients.py --server "$$SERVER" \
		--mode "$$MODE" --clients "$$CLIENTS" --file-id "$${FILE:-$$default_file}" \
		--play-file-id "$$PLAY_FILE" --timeout "$$TIMEOUT" --report "$$REPORT"

clean:
	rm -rf generated tests/data .pytest_cache
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
