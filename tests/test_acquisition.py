"""Tests for raw-data acquisition: no partial files, no silent overwrites, tamper detection."""

import json

import pytest
import requests

from wxhedge.data import acquisition as acq
from wxhedge.data.acquisition import (
    AcquisitionError,
    Resource,
    download_resource,
    register_file,
    update_manifest,
    verify_manifest,
)


class FakeResponse:
    def __init__(self, status=200, body=b"", ctype="application/octet-stream", length=None):
        self.status_code = status
        self._body = body
        self.headers = {"Content-Type": ctype}
        if length is not None:
            self.headers["Content-Length"] = str(length)

    def iter_content(self, n):
        for i in range(0, len(self._body), n):
            yield self._body[i : i + n]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def fake_get(responses):
    """requests.get replacement returning responses keyed by URL."""

    def _get(url, stream=True, timeout=None):
        r = responses[url]
        if isinstance(r, Exception):
            raise r
        return r

    return _get


def test_download_success_records_hash(tmp_path, monkeypatch):
    body = b"x" * 3_000_000
    monkeypatch.setattr(acq.requests, "get", fake_get({"u1": FakeResponse(body=body, length=len(body))}))
    rec = download_resource(Resource("f.bin", ("u1",)), tmp_path)
    assert (tmp_path / "f.bin").read_bytes() == body
    assert rec.bytes == len(body) and rec.method == "download" and len(rec.sha256) == 64
    assert not list(tmp_path.glob("*.part"))


def test_html_error_page_rejected_then_mirror_used(tmp_path, monkeypatch):
    monkeypatch.setattr(
        acq.requests,
        "get",
        fake_get(
            {
                "primary": FakeResponse(body=b"<html>busy</html>", ctype="text/html"),
                "mirror": FakeResponse(body=b"DATA", length=4),
            }
        ),
    )
    rec = download_resource(Resource("f.bin", ("primary", "mirror")), tmp_path)
    assert rec.source_url == "mirror"


def test_all_sources_fail_leaves_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(
        acq.requests,
        "get",
        fake_get(
            {
                "a": FakeResponse(status=503),
                "b": requests.ConnectionError("dns"),
                "c": FakeResponse(body=b"abc", length=10),  # truncated
            }
        ),
    )
    with pytest.raises(AcquisitionError, match="All sources failed"):
        download_resource(Resource("f.bin", ("a", "b", "c")), tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_never_overwrites(tmp_path):
    (tmp_path / "f.bin").write_bytes(b"orig")
    with pytest.raises(AcquisitionError, match="never overwritten"):
        download_resource(Resource("f.bin", ("u",)), tmp_path)
    assert (tmp_path / "f.bin").read_bytes() == b"orig"


def test_manifest_register_verify_and_tamper(tmp_path):
    f = tmp_path / "data.csv"
    f.write_text("a,b\n1,2\n")
    update_manifest(tmp_path, [register_file(f, "http://src", "test")])
    m = json.loads((tmp_path / "manifest.json").read_text())
    assert m["files"][0]["method"] == "manual"
    assert verify_manifest(tmp_path) == {"data.csv": "ok"}

    f.write_text("a,b\n1,3\n")
    assert verify_manifest(tmp_path) == {"data.csv": "MODIFIED"}
    with pytest.raises(AcquisitionError, match="SHA-256 differs"):
        update_manifest(tmp_path, [register_file(f, "http://src")])

    f.unlink()
    assert verify_manifest(tmp_path) == {"data.csv": "missing"}
