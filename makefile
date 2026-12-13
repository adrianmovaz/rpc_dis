PYTHON   ?= python3
PROTO    := proto/distribution/v1/distribution.proto
TESTDATA := tests/data/test_64m.bin

export PYTHONPATH := generated:.

.PHONY: install proto check testdata test clean serve serve-test

install:
	$(PYTHON) -m pip install -r requirements.txt

proto:
	mkdir -p generated
	$(PYTHON) -m grpc_tools.protoc -I proto \
		--python_out=generated \
		--pyi_out=generated \
		--grpc_python_out=generated \
		$(PROTO)

check: proto
	PYTHONPATH=generated $(PYTHON) -c \
		"from distribution.v1 import distribution_pb2, distribution_pb2_grpc; print('stubs OK')"

testdata:
	mkdir -p tests/data
	$(PYTHON) -c "import os; open('$(TESTDATA)', 'wb').write(os.urandom(64 * 1024 * 1024))"
	$(PYTHON) tools/generate_manifest.py $(TESTDATA) --file-id test-64m --bitrate 0

test: proto
	$(PYTHON) -m pytest -q

serve: proto
	$(PYTHON) -m server.main --media-dir media

serve-test: proto
	$(PYTHON) -m server.main --media-dir tests/data

clean:
	rm -rf generated tests/data .pytest_cache
	find . -name __pycache__ -type d -prune -exec rm -rf {} +