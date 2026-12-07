"""
Quantify two wet-bulb modelling choices on a grid of Golden-like conditions.

  (a) Elevation/pressure uncertainty: site elevation is ASSUMED. The NREL SRRL
      on the South Table Mountain mesa top is 1,828.8 m; ESIF sits lower on the
      same campus (exact elevation not sourced). Range tested: 1,730 to 1,830 m.
  (b) Formula choice: sea-level-fitted Stull (2011) vs ASHRAE/PsychroLib at
      site pressure.

Usage:  python scripts/03_psychrometrics_check.py
Output: results/data_quality/wetbulb_sensitivity.json
"""

import json

import numpy as np

from wxhedge.features.psychrometrics import standard_pressure_pa, stull_wet_bulb_c, wet_bulb_c
from wxhedge.paths import RESULTS

ELEV_LO, ELEV_HI = 1730.0, 1830.0

T, RH = np.meshgrid(np.arange(-10, 40.1, 1.0), np.arange(5, 100.1, 5.0))
T, RH = T.ravel(), RH.ravel()
warm = T >= 20  # conditions in which cooling towers matter most

p_lo, p_hi = standard_pressure_pa(ELEV_HI), standard_pressure_pa(ELEV_LO)
wb_hi_elev = wet_bulb_c(T, RH, p_lo)
wb_lo_elev = wet_bulb_c(T, RH, p_hi)
wb_sea = wet_bulb_c(T, RH, 101325.0)
stull = stull_wet_bulb_c(T, RH)

ok = np.isfinite(wb_hi_elev) & np.isfinite(wb_lo_elev) & (RH >= 5) & (RH <= 99) & (T >= -10)
st_ok = ok & (T >= -20) & (RH >= 5)  # Stull's stated validity domain (approx.)


def summ(x):
    x = x[np.isfinite(x)]
    return {"mean": round(float(x.mean()), 3), "max_abs": round(float(np.abs(x).max()), 3)}


res = {
    "pressure_pa": {"elev_1730m": round(p_hi), "elev_1830m": round(p_lo), "sea_level": 101325},
    "elevation_uncertainty_1730_vs_1830m_degC": {
        "all": summ((wb_lo_elev - wb_hi_elev)[ok]),
        "T>=20C": summ((wb_lo_elev - wb_hi_elev)[ok & warm]),
    },
    "sea_level_pressure_error_at_1830m_degC": {
        "all": summ((wb_sea - wb_hi_elev)[ok]),
        "T>=20C": summ((wb_sea - wb_hi_elev)[ok & warm]),
    },
    "stull_minus_ashrae_at_1830m_degC": {
        "all": summ((stull - wb_hi_elev)[st_ok]),
        "T>=20C": summ((stull - wb_hi_elev)[st_ok & warm]),
    },
    "grid": "T -10..40 °C step 1; RH 5..95 % step 5 (RH 100 excluded)",
}
out = RESULTS / "data_quality" / "wetbulb_sensitivity.json"
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(res, indent=2) + "\n")
print(json.dumps(res, indent=2))
