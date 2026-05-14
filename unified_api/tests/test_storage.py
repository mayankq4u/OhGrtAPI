"""Unit tests for the on-disk output storage helper."""

from __future__ import annotations

from pathlib import Path

import pytest

from app import storage


@pytest.fixture
def outputs_dir(tmp_path, monkeypatch):
    """Redirect storage to a fresh tmp dir per test."""
    monkeypatch.setattr(storage, "OUTPUTS_DIR", tmp_path)
    return tmp_path


def test_save_writes_bytes_and_returns_path(outputs_dir):
    p = storage.save("hello.bin", b"\x00\x01\x02 hello")
    assert p == outputs_dir / "hello.bin"
    assert p.read_bytes() == b"\x00\x01\x02 hello"


def test_save_overwrites_existing_file(outputs_dir):
    storage.save("a.txt", b"first")
    storage.save("a.txt", b"second")
    assert (outputs_dir / "a.txt").read_bytes() == b"second"


def test_path_for_returns_existing_file(outputs_dir):
    (outputs_dir / "x.png").write_bytes(b"")
    assert storage.path_for("x.png") == outputs_dir / "x.png"


def test_path_for_returns_none_for_missing(outputs_dir):
    assert storage.path_for("nope.png") is None


def test_path_for_blocks_parent_traversal(outputs_dir):
    """A `../leak.txt` filename must not return a path outside OUTPUTS_DIR."""
    sensitive = outputs_dir.parent / "leak.txt"
    sensitive.write_bytes(b"secret")
    try:
        assert storage.path_for("../leak.txt") is None
    finally:
        sensitive.unlink(missing_ok=True)


def test_path_for_blocks_absolute_path(outputs_dir, tmp_path_factory):
    """Absolute paths must not escape the outputs dir either."""
    other = tmp_path_factory.mktemp("other") / "elsewhere.bin"
    other.write_bytes(b"x")
    try:
        # On POSIX `Path("/tmp")/"/abs"` becomes "/abs"; on Windows `\abs` is rooted on current drive.
        # In both cases, resolve() lands outside OUTPUTS_DIR.
        absolute_str = str(other)
        result = storage.path_for(absolute_str)
        # Either rejected (None) or the path stays inside OUTPUTS_DIR — never the bare absolute file.
        assert result is None or outputs_dir in result.resolve().parents or result.resolve() == (outputs_dir / Path(absolute_str).name).resolve()
    finally:
        other.unlink(missing_ok=True)


def test_path_for_dotdot_segments_blocked(outputs_dir):
    """Filenames with embedded '../' should not escape."""
    outside = outputs_dir.parent / "outside.bin"
    outside.write_bytes(b"x")
    try:
        assert storage.path_for("subdir/../../outside.bin") is None
    finally:
        outside.unlink(missing_ok=True)
