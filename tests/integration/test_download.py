import os

import grpc
import pytest
import pytest_asyncio
from distribution.v1 import distribution_pb2 as pb
from distribution.v1 import distribution_pb2_grpc as pb_grpc

from client.download import CorruptChunkError, download_file
from server.catalog import Catalog
from server.servicer import DistributionServicer
from tools.generate_manifest import build_manifest, write_json_atomic

pytestmark = pytest.mark.asyncio

CHUNK = 64 * 1024              # small chunks keep the tests fast
SIZE = 5 * CHUNK + 1234        # the last chunk is partial


@pytest.fixture
def media_dir(tmp_path):
    media = tmp_path / "media"
    media.mkdir()
    source = media / "sample.bin"
    source.write_bytes(os.urandom(SIZE))
    write_json_atomic(media / "sample.bin.manifest.json",
                      build_manifest(source, "sample", chunk_size=CHUNK))
    return media


async def start_server(media_dir, servicer_cls=DistributionServicer):
    catalog = Catalog.load(media_dir)
    server = grpc.aio.server()
    pb_grpc.add_DistributionServicer_to_server(servicer_cls(catalog), server)
    port = server.add_insecure_port("127.0.0.1:0")  # port 0 = any free port
    await server.start()
    return server, catalog, f"127.0.0.1:{port}"


@pytest_asyncio.fixture
async def stub(media_dir):
    server, catalog, address = await start_server(media_dir)
    async with grpc.aio.insecure_channel(address) as channel:
        yield pb_grpc.DistributionStub(channel)
    await server.stop(None)
    catalog.close()


async def test_list_files(stub):
    response = await stub.ListFiles(pb.ListFilesRequest())

    assert [f.file_id for f in response.files] == ["sample"]
    assert response.files[0].total_size == SIZE


async def test_download_complete(stub, media_dir, tmp_path):
    dest = tmp_path / "out.bin"
    result = await download_file(stub, "sample", dest)

    assert result.total_bytes == SIZE
    assert dest.read_bytes() == (media_dir / "sample.bin").read_bytes()


async def test_unknown_file_is_not_found(stub):
    with pytest.raises(grpc.aio.AioRpcError) as err:
        await stub.GetManifest(pb.ManifestRequest(file_id="nope"))

    assert err.value.code() == grpc.StatusCode.NOT_FOUND


async def test_misaligned_offset_is_rejected(stub):
    with pytest.raises(grpc.aio.AioRpcError) as err:
        async for _ in stub.Download(pb.DownloadRequest(file_id="sample", from_offset=123)):
            pass

    assert err.value.code() == grpc.StatusCode.INVALID_ARGUMENT


async def test_download_from_offset_starts_there(stub):
    request = pb.DownloadRequest(file_id="sample", from_offset=2 * CHUNK)
    chunks = [event.chunk async for event in stub.Download(request)]

    assert chunks[0].offset == 2 * CHUNK
    assert sum(len(c.data) for c in chunks) == SIZE - 2 * CHUNK


class CorruptingServicer(DistributionServicer):
    """Test double: flips one byte of the third chunk."""

    async def Download(self, request, context):
        async for event in super().Download(request, context):
            if event.chunk.offset == 2 * CHUNK:
                data = event.chunk.data
                event.chunk.data = bytes([data[0] ^ 0xFF]) + data[1:]
            yield event


async def test_corrupt_chunk_is_detected(media_dir, tmp_path):
    server, catalog, address = await start_server(media_dir, CorruptingServicer)
    try:
        async with grpc.aio.insecure_channel(address) as channel:
            with pytest.raises(CorruptChunkError) as err:
                await download_file(pb_grpc.DistributionStub(channel), "sample",
                                    tmp_path / "out.bin")
        assert err.value.index == 2
    finally:
        await server.stop(None)
        catalog.close()