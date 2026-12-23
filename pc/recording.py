"""Raw-packet recording file (.fh6rec).

Format: MAGIC (7 bytes) + uint16 version, then one record per packet:
float64 t (seconds since recording start), uint16 length, `length` raw bytes.
All little-endian. Stores raw packets so recordings stay valid if the parser changes.
"""

from __future__ import annotations

import struct
from pathlib import Path
from typing import BinaryIO, Iterator

MAGIC = b"FH6REC\0"
VERSION = 1
_HEADER = struct.Struct("<H")
_RECORD = struct.Struct("<dH")


class RecordingError(ValueError):
    """The file is not a valid recording, or is truncated."""


class RecordingWriter:
    """Writes packets to a recording. Use as a context manager."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._f: BinaryIO = open(self.path, "wb")
        self._f.write(MAGIC + _HEADER.pack(VERSION))
        self.count = 0

    def write(self, t: float, packet: bytes) -> None:
        if len(packet) > 0xFFFF:
            raise ValueError(f"packet too long to record: {len(packet)} bytes")
        self._f.write(_RECORD.pack(t, len(packet)))
        self._f.write(packet)
        self.count += 1

    def close(self) -> None:
        if not self._f.closed:
            self._f.close()

    def __enter__(self) -> RecordingWriter:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


def read_recording(path: str | Path) -> Iterator[tuple[float, bytes]]:
    """Yield (t, packet) for each record. Raises RecordingError on bad magic/version or truncation."""
    path = Path(path)
    with open(path, "rb") as f:
        head = f.read(len(MAGIC) + _HEADER.size)
        if len(head) < len(MAGIC) + _HEADER.size or head[: len(MAGIC)] != MAGIC:
            raise RecordingError(f"{path}: not an FH6 recording (bad magic)")
        (version,) = _HEADER.unpack(head[len(MAGIC):])
        if version != VERSION:
            raise RecordingError(f"{path}: unsupported recording version {version} (expected {VERSION})")
        index = 0
        while True:
            rec = f.read(_RECORD.size)
            if not rec:
                return
            if len(rec) < _RECORD.size:
                raise RecordingError(f"{path}: truncated in header of record {index}")
            t, length = _RECORD.unpack(rec)
            data = f.read(length)
            if len(data) < length:
                raise RecordingError(
                    f"{path}: truncated in record {index} (expected {length} bytes, got {len(data)})"
                )
            yield t, data
            index += 1
