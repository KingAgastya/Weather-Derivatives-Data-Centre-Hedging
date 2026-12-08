"""
Psychrometrics: dew point and wet-bulb temperature at non-sea-level pressure.

Why this matters here
---------------------
Wet-bulb temperature is the lowest temperature reachable by evaporating water
into the air. It sets the performance limit of evaporative cooling towers,
which reject part of ESIF's heat. It depends on air temperature, humidity
*and* barometric pressure: at lower pressure the same relative humidity
gives a larger wet-bulb depression. Golden, CO sits near 1.8 km, where pressure
is about 81-82 kPa rather than 101.3 kPa. Empirical formulas fitted at sea level
(e.g. Stull 2011) are therefore biased there.

Method: ASHRAE Handbook of Fundamentals psychrometric equations as implemented
in PsychroLib (Meyer & Thevenard 2019), solved per observation. Station
pressure is not in the ESIF dataset; it is approximated by the ICAO standard
atmosphere at the site elevation (ASSUMED; see docs/assumptions.md #4). The
sensitivity to that choice is quantified by ``scripts/03_psychrometrics_check.py``.
"""

from __future__ import annotations

import numpy as np
import psychrolib

psychrolib.SetUnitSystem(psychrolib.SI)


def f_to_c(t_f):
    return (np.asarray(t_f, dtype=float) - 32.0) * 5.0 / 9.0


def standard_pressure_pa(elevation_m: float) -> float:
    """ICAO standard-atmosphere pressure at ``elevation_m`` (Pa)."""
    return float(psychrolib.GetStandardAtmPressure(float(elevation_m)))


def _prep(t_c, rh_pct):
    t = np.asarray(t_c, dtype=float)
    rh = np.asarray(rh_pct, dtype=float)
    t, rh = np.broadcast_arrays(t, rh)
    ok = np.isfinite(t) & np.isfinite(rh) & (rh > 0) & (rh <= 100)
    return t, rh, ok


def _apply(fn, t, rh, ok, *args):
    out = np.full(t.shape, np.nan)
    if ok.any():
        vec = np.frompyfunc(fn, 2 + len(args), 1)
        args = [np.broadcast_to(np.asarray(a, dtype=float), t.shape)[ok] for a in args]
        out[ok] = vec(t[ok], rh[ok] / 100.0, *args).astype(float)
    return out


def wet_bulb_c(t_c, rh_pct, pressure_pa):
    """Thermodynamic wet-bulb temperature (°C). ``pressure_pa``: scalar or array (Pa).

    Invalid inputs (NaN, RH <= 0 or RH > 100) return NaN rather than being
    silently clipped. Clipping is a data-cleaning decision made upstream.
    """
    t, rh, ok = _prep(t_c, rh_pct)
    p = np.broadcast_to(np.asarray(pressure_pa, dtype=float), t.shape)
    return _apply(psychrolib.GetTWetBulbFromRelHum, t, rh, ok & np.isfinite(p), p)


def dew_point_c(t_c, rh_pct):
    """Dew-point temperature (°C); pressure-independent."""
    t, rh, ok = _prep(t_c, rh_pct)
    return _apply(psychrolib.GetTDewPointFromRelHum, t, rh, ok)


def rel_hum_from_dewpoint_pct(t_c, td_c):
    """Relative humidity (%) from dry-bulb and dew point (ASHRAE saturation pressure)."""
    t = np.asarray(t_c, dtype=float)
    td = np.asarray(td_c, dtype=float)
    t, td = np.broadcast_arrays(t, td)
    ok = np.isfinite(t) & np.isfinite(td) & (td <= t)
    out = np.full(t.shape, np.nan)
    if ok.any():
        vec = np.frompyfunc(psychrolib.GetRelHumFromTDewPoint, 2, 1)
        out[ok] = vec(t[ok], td[ok]).astype(float) * 100.0
    return out


def stull_wet_bulb_c(t_c, rh_pct):
    """Stull (2011) empirical wet-bulb, fitted at sea level. For comparison only."""
    t = np.asarray(t_c, dtype=float)
    rh = np.asarray(rh_pct, dtype=float)
    return (
        t * np.arctan(0.151977 * np.sqrt(rh + 8.313659))
        + np.arctan(t + rh)
        - np.arctan(rh - 1.676331)
        + 0.00391838 * rh**1.5 * np.arctan(0.023101 * rh)
        - 4.686035
    )
