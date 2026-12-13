from google.protobuf.internal import containers as _containers
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Iterable as _Iterable, Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class ListFilesRequest(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class ListFilesResponse(_message.Message):
    __slots__ = ("files",)
    FILES_FIELD_NUMBER: _ClassVar[int]
    files: _containers.RepeatedCompositeFieldContainer[FileInfo]
    def __init__(self, files: _Optional[_Iterable[_Union[FileInfo, _Mapping]]] = ...) -> None: ...

class FileInfo(_message.Message):
    __slots__ = ("file_id", "total_size", "bitrate_bps", "description")
    FILE_ID_FIELD_NUMBER: _ClassVar[int]
    TOTAL_SIZE_FIELD_NUMBER: _ClassVar[int]
    BITRATE_BPS_FIELD_NUMBER: _ClassVar[int]
    DESCRIPTION_FIELD_NUMBER: _ClassVar[int]
    file_id: str
    total_size: int
    bitrate_bps: int
    description: str
    def __init__(self, file_id: _Optional[str] = ..., total_size: _Optional[int] = ..., bitrate_bps: _Optional[int] = ..., description: _Optional[str] = ...) -> None: ...

class ManifestRequest(_message.Message):
    __slots__ = ("file_id",)
    FILE_ID_FIELD_NUMBER: _ClassVar[int]
    file_id: str
    def __init__(self, file_id: _Optional[str] = ...) -> None: ...

class Manifest(_message.Message):
    __slots__ = ("file_id", "total_size", "chunk_size", "hashes", "file_hash", "bitrate_bps")
    FILE_ID_FIELD_NUMBER: _ClassVar[int]
    TOTAL_SIZE_FIELD_NUMBER: _ClassVar[int]
    CHUNK_SIZE_FIELD_NUMBER: _ClassVar[int]
    HASHES_FIELD_NUMBER: _ClassVar[int]
    FILE_HASH_FIELD_NUMBER: _ClassVar[int]
    BITRATE_BPS_FIELD_NUMBER: _ClassVar[int]
    file_id: str
    total_size: int
    chunk_size: int
    hashes: _containers.RepeatedScalarFieldContainer[bytes]
    file_hash: bytes
    bitrate_bps: int
    def __init__(self, file_id: _Optional[str] = ..., total_size: _Optional[int] = ..., chunk_size: _Optional[int] = ..., hashes: _Optional[_Iterable[bytes]] = ..., file_hash: _Optional[bytes] = ..., bitrate_bps: _Optional[int] = ...) -> None: ...

class DownloadRequest(_message.Message):
    __slots__ = ("file_id", "student_id", "from_offset")
    FILE_ID_FIELD_NUMBER: _ClassVar[int]
    STUDENT_ID_FIELD_NUMBER: _ClassVar[int]
    FROM_OFFSET_FIELD_NUMBER: _ClassVar[int]
    file_id: str
    student_id: str
    from_offset: int
    def __init__(self, file_id: _Optional[str] = ..., student_id: _Optional[str] = ..., from_offset: _Optional[int] = ...) -> None: ...

class DownloadEvent(_message.Message):
    __slots__ = ("queued", "chunk")
    QUEUED_FIELD_NUMBER: _ClassVar[int]
    CHUNK_FIELD_NUMBER: _ClassVar[int]
    queued: Queued
    chunk: Chunk
    def __init__(self, queued: _Optional[_Union[Queued, _Mapping]] = ..., chunk: _Optional[_Union[Chunk, _Mapping]] = ...) -> None: ...

class Queued(_message.Message):
    __slots__ = ("position", "waiting")
    POSITION_FIELD_NUMBER: _ClassVar[int]
    WAITING_FIELD_NUMBER: _ClassVar[int]
    position: int
    waiting: int
    def __init__(self, position: _Optional[int] = ..., waiting: _Optional[int] = ...) -> None: ...

class PlayRequest(_message.Message):
    __slots__ = ("file_id", "student_id", "from_offset")
    FILE_ID_FIELD_NUMBER: _ClassVar[int]
    STUDENT_ID_FIELD_NUMBER: _ClassVar[int]
    FROM_OFFSET_FIELD_NUMBER: _ClassVar[int]
    file_id: str
    student_id: str
    from_offset: int
    def __init__(self, file_id: _Optional[str] = ..., student_id: _Optional[str] = ..., from_offset: _Optional[int] = ...) -> None: ...

class Chunk(_message.Message):
    __slots__ = ("offset", "data")
    OFFSET_FIELD_NUMBER: _ClassVar[int]
    DATA_FIELD_NUMBER: _ClassVar[int]
    offset: int
    data: bytes
    def __init__(self, offset: _Optional[int] = ..., data: _Optional[bytes] = ...) -> None: ...
