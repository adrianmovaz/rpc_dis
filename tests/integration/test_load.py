import grpc
import pytest
from distribution.v1 import distribution_pb2_grpc as pb_grpc

from server.catalog import Catalog
from server.servicer import DistributionServicer
from tools.generate_manifest import build_manifest, write_json_atomic
from tools.simulate_clients import simulate


@pytest.mark.parametrize("clients", [5, 10, 50])
async def test_concurrent_mixed_transfers(tmp_path, clients):
    media = tmp_path / "media"
    media.mkdir()
    source = media / "sample.bin"
    source.write_bytes(bytes(range(256)) * 2048 + b"tail")
    write_json_atomic(media / "sample.bin.manifest.json",
                      build_manifest(source, "sample", 64 * 1024, bitrate_bps=4_000_000))
    catalog = Catalog.load(media)
    servicer = DistributionServicer(catalog, max_downloads=2, capacity_bytes_s=50_000_000)
    server = grpc.aio.server()
    pb_grpc.add_DistributionServicer_to_server(servicer, server)
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    try:
        report = await simulate(f"127.0.0.1:{port}", "sample", clients,
                                mode="mixed", output=tmp_path / "copies", timeout=15)
        assert report["successful"] == clients, report
        assert report["bytes"] == source.stat().st_size * clients
        assert servicer.scheduler.active == servicer.scheduler.waiting == 0
        assert servicer.bandwidth.spectators == 0
    finally:
        await server.stop(None)
        catalog.close()
