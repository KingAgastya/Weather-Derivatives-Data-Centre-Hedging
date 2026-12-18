"""Download Study 4 confirmation data (2022 on). Runs only after the freeze, with WXHEDGE_CONFIRM=1.

Group A only: NYISO N.Y.C. (MIS zips 2022-01 to 2026-11), PJM zones (EIA archive copies 2022-2025),
ICE next-day on-peak (2022-2025 final files and the 2026 current file). Group B is not downloaded.

Usage: WXHEDGE_CONFIRM=1 python scripts/25_acquire_confirmation.py
"""

import time

from wxhedge.data import acquisition
from wxhedge.data.acquisition import AcquisitionError, Resource, update_manifest
from wxhedge.data.power_markets import (
    RAW_EIA_ARCHIVE, RAW_NYISO, cdx_snapshots, download, eia_filename, eia_resource, nyiso_resource, rank_snapshots,
)
from wxhedge.data.sources import ICE_ARCHIVE
from wxhedge.holdout import confirmation_unlocked
from wxhedge.paths import DATA_RAW

RAW_ICE = DATA_RAW / "ice"


def main() -> None:
    assert confirmation_unlocked(), "confirmation is locked"
    recs = {"nyiso": [], "eia": [], "ice": []}
    for y in range(2022, 2027):
        for m in range(1, 13):
            if (y, m) > (2026, 11):
                break
            r = nyiso_resource(y, m)
            if not (RAW_NYISO / r.filename).exists():
                recs["nyiso"].append(download(r, RAW_NYISO, f"{y}-{m:02d}-01", f"{y}-{m:02d}-28"))
                time.sleep(0.5)
    for y in range(2022, 2026):
        f = eia_filename("pjm", "da", y)
        if not (RAW_EIA_ARCHIVE / f).exists():
            recs["eia"].append(download(eia_resource(f, rank_snapshots(cdx_snapshots(f))), RAW_EIA_ARCHIVE,
                                        f"{y}-01-01", f"{y}-12-31"))
            time.sleep(1)
    ice = [Resource(f"ice_electric-{y}final.xlsx", (ICE_ARCHIVE + f"ice_electric-{y}final.xlsx",),
                    "EIA ICE next-day on-peak, final") for y in range(2022, 2026)]
    ice.append(Resource("ice_electric-2026.xlsx", ("https://www.eia.gov/electricity/wholesale/xls/ice_electric-2026.xlsx",),
                        "EIA ICE next-day on-peak, current year"))
    for r in ice:
        if not (RAW_ICE / r.filename).exists():
            try:
                recs["ice"].append(acquisition.download_resource(r, RAW_ICE))
            except AcquisitionError as e:
                print("FAILED", r.filename, e)
    for d, k in ((RAW_NYISO, "nyiso"), (RAW_EIA_ARCHIVE, "eia"), (RAW_ICE, "ice")):
        if recs[k]:
            update_manifest(d, recs[k])
    print("confirmation data acquired:", {k: len(v) for k, v in recs.items()})


if __name__ == "__main__":
    main()
