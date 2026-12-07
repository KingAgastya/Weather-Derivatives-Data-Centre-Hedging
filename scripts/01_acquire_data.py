"""
Stage B: acquire raw data with provenance.

Usage (from the repository root, with .venv active):

    python scripts/01_acquire_data.py esif            # try to download the ESIF files
    python scripts/01_acquire_data.py esif --register-only
        # files were downloaded by hand into data/raw/nlr/; hash and record them
    python scripts/01_acquire_data.py noaa            # GHCN-Daily settlement stations
    python scripts/01_acquire_data.py verify          # re-hash all raw files vs manifests

Existing raw files are never overwritten.
"""

import argparse
import sys

from wxhedge.data.acquisition import (
    AcquisitionError,
    download_resource,
    register_file,
    update_manifest,
    verify_manifest,
)
from wxhedge.data.sources import ESIF_RESOURCES, NOAA_DAILY_RESOURCES
from wxhedge.paths import RAW_NLR, RAW_NOAA


def acquire(resources, dest, register_only: bool) -> bool:
    ok = True
    records = []
    for res in resources:
        path = dest / res.filename
        if path.exists():
            records.append(register_file(path, res.urls[0], res.description))
            print(f"[present ] {res.filename}")
            continue
        if register_only:
            print(f"[MISSING ] {res.filename}  (download from {res.urls[0]})")
            ok = False
            continue
        try:
            rec = download_resource(res, dest)
            records.append(rec)
            print(f"[download] {res.filename}  {rec.bytes:,} bytes")
        except AcquisitionError as e:
            print(f"[FAILED  ] {e}")
            ok = False
    if records:
        print(f"manifest: {update_manifest(dest, records)}")
    return ok


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("target", choices=["esif", "noaa", "verify"])
    ap.add_argument("--register-only", action="store_true")
    a = ap.parse_args()

    if a.target == "verify":
        bad = False
        for d in (RAW_NLR, RAW_NOAA):
            for name, st in verify_manifest(d).items():
                print(f"[{st:8s}] {d.name}/{name}")
                bad |= st != "ok"
        return 1 if bad else 0

    if a.target == "esif":
        return 0 if acquire(ESIF_RESOURCES, RAW_NLR, a.register_only) else 1
    return 0 if acquire(NOAA_DAILY_RESOURCES, RAW_NOAA, a.register_only) else 1


if __name__ == "__main__":
    sys.exit(main())
