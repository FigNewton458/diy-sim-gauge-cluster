import pytest

from recording import MAGIC, RecordingError, RecordingWriter, read_recording


def test_round_trip(tmp_path):
    path = tmp_path / "r.fh6rec"
    records = [(0.0, b"abc"), (0.008, b""), (1.5, bytes(range(256)) * 2)]
    with RecordingWriter(path) as w:
        for t, p in records:
            w.write(t, p)
    assert list(read_recording(path)) == records


def test_bad_magic(tmp_path):
    path = tmp_path / "bad.fh6rec"
    path.write_bytes(b"NOTAREC\x01\x00")
    with pytest.raises(RecordingError, match="bad magic"):
        list(read_recording(path))


def test_bad_version(tmp_path):
    path = tmp_path / "v.fh6rec"
    path.write_bytes(MAGIC + b"\x09\x00")
    with pytest.raises(RecordingError, match="version"):
        list(read_recording(path))


@pytest.mark.parametrize("cut", [3, 12])  # inside a record header / inside the payload
def test_truncated(tmp_path, cut):
    path = tmp_path / "t.fh6rec"
    with RecordingWriter(path) as w:
        w.write(0.0, b"x" * 10)
        w.write(0.1, b"y" * 10)
    data = path.read_bytes()
    path.write_bytes(data[: len(data) - 20 + cut])  # second record is 10 header + 10 payload bytes
    it = read_recording(path)
    assert next(it) == (0.0, b"x" * 10)
    with pytest.raises(RecordingError, match="truncated"):
        next(it)
