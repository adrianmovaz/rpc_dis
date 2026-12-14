# Repository guide

## Session continuation
Read `docs/ESTADO_ACTUAL.md` when resuming: it records the latest commit, prepared
media, actual test results, uncommitted work and next steps. `plan.md` remains the
primary implementation plan. Do not rerun video conversion or begin optimizations
unless needed for the user's next request.

## Project layout
- Python asyncio/gRPC application for distributing media files with verified, resumable downloads.
- `proto/distribution/v1/distribution.proto`: RPC contract and message definitions.
- `generated/`: generated protobuf Python modules and type stubs; regenerate rather than edit manually.
- `server/`: CLI, catalog, gRPC service, FIFO scheduler, playback pacing and shared bandwidth budget.
- `client/`: CLI, retry policy, verified downloads, mpv playback, persistent progress and destination locks. `servicer.py` remains unused.
- `tools/`: manifest generation, video preparation, and client simulation utilities.
- `tests/unit/` and `tests/integration/`: pytest coverage, including real local gRPC servers and interrupted downloads.

## Development commands
Run commands from the repository root. The Makefile selects `.venv/bin/python`
when available, falling back to `python3`; `PYTHON=...` still overrides it.

```sh
make help
make install
make proto
make check
make test
```

Daily commands: `make serve`, `make list`, `make play`, `make download`.
Set `SERVER=host:port` in the environment or on the make command line for remote
clients. Use `FILE` to choose a catalog ID, `DEST` for download output and `SAVE`
for optional playback saving. `make prepare VIDEO="path.mp4"` prepares media;
`make load CLIENTS=5` runs a mixed load simulation. See README.md for options.

The makefile exports `PYTHONPATH=generated:.`. For direct invocations, set it explicitly:

```sh
PYTHONPATH=generated:. .venv/bin/python -m pytest -q tests/unit
PYTHONPATH=generated:. .venv/bin/python -m pytest -q tests/integration
PYTHONPATH=generated:. .venv/bin/python -m server.main --media-dir media
PYTHONPATH=generated:. .venv/bin/python -m client.main --server localhost:50051 list
PYTHONPATH=generated:. .venv/bin/python -m client.main --server localhost:50051 download FILE_ID --dest output.bin
```

`pytest.ini` at the repository root configures asyncio and imports. Integration tests bind local loopback ports. The optional `media` test requires ffmpeg, ffprobe and mpv; it validates actual playback without a window.

Generate a manifest beside each served file with `tools/generate_manifest.py PATH --file-id FILE_ID`; use `--bitrate 0` for files without streaming. `make testdata` creates a 64 MiB fixture and manifest; ordinary tests create their own temporary data.

## Change conventions
- Follow the existing four-space indentation, snake_case names, type hints, and asyncio patterns. No project-wide formatter or linter is currently configured.
- Keep protocol changes in the `.proto` source and regenerate stubs with `make proto`.
- Preserve SHA-256 chunk/file verification, aligned resume offsets, atomic progress writes, and cancellation/resource cleanup when modifying transfers.
- Use temporary directories for test data and ephemeral loopback ports for integration servers.
- Run checks relevant to changed behavior; report any checks blocked by environment restrictions.
- Preserve existing staged and unstaged work. Inspect the working tree before making changes.
- Avoid `make clean` unless cleanup is requested: it deletes generated stubs and test data.
