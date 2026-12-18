"""Freeze Study 4 before confirmation: record the hashes of the plan, the discovery fits and the code.

Writes docs/study4_freeze.json. After this, any change to docs/study4_plan.md keeps confirmation locked.
Run after committing the discovery code and results (the commit id is recorded).

Usage: python scripts/24_study4_freeze.py
"""

import hashlib
import json
import subprocess
from datetime import datetime, timezone

from wxhedge.holdout import FREEZE, PLAN
from wxhedge.paths import RESULTS, ROOT

FITS = RESULTS / "study4" / "discovery_fits.json"
CODE = ["src/wxhedge/study4.py", "src/wxhedge/study4_inputs.py", "src/wxhedge/holdout.py",
        "scripts/25_acquire_confirmation.py", "scripts/26_study4_confirm.py",
        "src/wxhedge/data/power_markets.py", "src/wxhedge/data/ice.py", "src/wxhedge/data/gas.py"]


def sha(path) -> str:
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def main() -> None:
    if FREEZE.exists():
        raise SystemExit(f"{FREEZE} already exists: the design is frozen once.")
    status = subprocess.run(["git", "status", "--porcelain", "--", *CODE, str(FITS.relative_to(ROOT)),
                             str(PLAN.relative_to(ROOT))], cwd=ROOT, capture_output=True, text=True).stdout
    if status.strip():
        raise SystemExit("Commit the plan, code and discovery fits before freezing:\n" + status)
    disc = json.loads(FITS.read_text())
    rec = {
        "frozen_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "git_commit": subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip(),
        "plan_sha256": sha(PLAN),
        "discovery_fits_sha256": sha(FITS),
        "code_sha256": {c: sha(ROOT / c) for c in CODE},
        "w_spec": disc["w_spec"], "i6": disc["i6"], "flagship": disc["flagship"], "kappa": disc["kappa"],
        "candidates": ["G+W", "W", "G"],
        "pass_rule": "VR > 0.05 and lower 80% limit > 0 (pooled Group A or flagship); VR > 0 in >= 3 of 5 "
                     "leave-one-year-out runs; cost ratio < 1 at loading 0.10. Headline order G+W, W, G.",
    }
    FREEZE.write_text(json.dumps(rec, indent=1))
    print(json.dumps(rec, indent=1))


if __name__ == "__main__":
    main()
