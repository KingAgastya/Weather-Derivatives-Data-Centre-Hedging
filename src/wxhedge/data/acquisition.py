"""
Raw-data acquisition with provenance.

Principles
----------
* Raw files are written once and never modified.
* A download goes to ``<name>.part`` first and is renamed only after it has
  fully arrived, so a failed download never leaves a file that looks complete.
* Every raw folder has a ``manifest.json`` recording, per file: source URL,
  retrieval time (UTC), size in bytes and SHA-256. ``verify_manifest`` can later
  prove the files are unchanged.
* Files downloaded by hand (e.g. when a host blocks scripted access) are
  *registered*: hashed and recorded with ``method = "manual"``. They are never
  rewritten.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

import requests

MANIFEST_NAME = "manifest.json"
CHUNK = 1 << 20  # 1 MiB


@dataclass(frozen=True)
class Resource:
    """A remote file we want a local copy of."""

    filename: str
    urls: tuple[str, ...]  # tried in order (mirrors)
    description: str = ""
    expect_binary: bool = True  # True: an HTML response is treated as an error page


@dataclass
class FileRecord:
    filename: str
    source_url: str | None
    retrieved_utc: str
    bytes: int
    sha256: str
    method: str  # "download" | "manual"
    description: str = ""


class AcquisitionError(RuntimeError):
    pass


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(CHUNK), b""):
            h.update(block)
    return h.hexdigest()


def _now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def download_resource(resource: Resource, dest_dir: Path, timeout: float = 60.0) -> FileRecord:
    """Download ``resource`` into ``dest_dir``, trying each mirror URL in order.

    An existing destination file is not overwritten. Raises ``AcquisitionError``
    if every mirror fails; no partial file is left behind.
    """
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / resource.filename
    if dest.exists():
        raise AcquisitionError(
            f"{dest} already exists; raw files are never overwritten. "
            "Use register/verify instead, or delete it deliberately."
        )
    part = dest.with_name(dest.name + ".part")
    errors: list[str] = []

    for url in resource.urls:
        try:
            with requests.get(url, stream=True, timeout=timeout) as r:
                if r.status_code != 200:
                    errors.append(f"{url}: HTTP {r.status_code}")
                    continue
                ctype = r.headers.get("Content-Type", "").lower()
                if resource.expect_binary and "text/html" in ctype:
                    errors.append(f"{url}: got HTML (likely an error/landing page), not data")
                    continue
                expected = r.headers.get("Content-Length")
                n = 0
                with open(part, "wb") as f:
                    for block in r.iter_content(CHUNK):
                        f.write(block)
                        n += len(block)
            if n == 0:
                raise AcquisitionError("empty response")
            if expected is not None and int(expected) != n:
                raise AcquisitionError(f"truncated: got {n} of {expected} bytes")
            part.rename(dest)
            return FileRecord(
                filename=resource.filename,
                source_url=url,
                retrieved_utc=_now_utc(),
                bytes=dest.stat().st_size,
                sha256=sha256_file(dest),
                method="download",
                description=resource.description,
            )
        except (requests.RequestException, AcquisitionError, OSError) as e:
            errors.append(f"{url}: {e}")
        finally:
            if part.exists():
                part.unlink()

    raise AcquisitionError(f"All sources failed for {resource.filename}:\n  " + "\n  ".join(errors))


def register_file(path: Path, source_url: str | None, description: str = "") -> FileRecord:
    """Record a file that is already present (e.g. downloaded manually in a browser)."""
    if not path.is_file():
        raise AcquisitionError(f"{path} not found")
    return FileRecord(
        filename=path.name,
        source_url=source_url,
        retrieved_utc=datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        ),
        bytes=path.stat().st_size,
        sha256=sha256_file(path),
        method="manual",
        description=description,
    )


def load_manifest(dest_dir: Path) -> dict[str, dict]:
    p = dest_dir / MANIFEST_NAME
    if not p.exists():
        return {}
    return {rec["filename"]: rec for rec in json.loads(p.read_text())["files"]}


def update_manifest(dest_dir: Path, records: Iterable[FileRecord]) -> Path:
    """Add records to the manifest. Refuses to silently change the hash of a known file."""
    existing = load_manifest(dest_dir)
    for rec in records:
        old = existing.get(rec.filename)
        if old is not None and old["sha256"] != rec.sha256:
            raise AcquisitionError(
                f"{rec.filename}: SHA-256 differs from the manifest. The raw file has changed; "
                "investigate before re-registering."
            )
        if old is None:
            existing[rec.filename] = asdict(rec)
    p = dest_dir / MANIFEST_NAME
    p.write_text(
        json.dumps({"files": [existing[k] for k in sorted(existing)]}, indent=2) + "\n"
    )
    return p


def verify_manifest(dest_dir: Path) -> dict[str, str]:
    """Return {filename: status} with status in {"ok", "missing", "MODIFIED"}."""
    status = {}
    for name, rec in load_manifest(dest_dir).items():
        p = dest_dir / name
        if not p.exists():
            status[name] = "missing"
        elif sha256_file(p) != rec["sha256"]:
            status[name] = "MODIFIED"
        else:
            status[name] = "ok"
    return status
