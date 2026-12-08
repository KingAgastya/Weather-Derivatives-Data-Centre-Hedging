import numpy as np
import pytest

from wxhedge.features import psychrometrics as ps

P0 = 101325.0
P_GOLDEN = ps.standard_pressure_pa(1829.0)


def test_standard_pressure():
    assert ps.standard_pressure_pa(0.0) == pytest.approx(101325, abs=1)
    assert 80_000 < P_GOLDEN < 83_000


def test_sea_level_reference_point():
    # Standard psychrometric chart: 25 °C dry bulb, 50 % RH -> ~17.9 °C wet bulb.
    assert ps.wet_bulb_c(25.0, 50.0, P0) == pytest.approx(17.9, abs=0.1)


def test_saturated_air_wet_bulb_equals_dry_bulb():
    for t in (-5.0, 10.0, 30.0):
        assert ps.wet_bulb_c(t, 100.0, P_GOLDEN) == pytest.approx(t, abs=0.05)


def test_ordering_dewpoint_le_wetbulb_le_drybulb():
    rng = np.random.default_rng(0)
    t = rng.uniform(-20, 38, 500)
    rh = rng.uniform(5, 100, 500)
    twb = ps.wet_bulb_c(t, rh, P_GOLDEN)
    tdp = ps.dew_point_c(t, rh)
    assert np.all(tdp <= twb + 1e-6)
    assert np.all(twb <= t + 1e-6)


def test_lower_pressure_lowers_wet_bulb():
    t, rh = np.array([10.0, 25.0, 35.0]), np.array([20.0, 50.0, 15.0])
    assert np.all(ps.wet_bulb_c(t, rh, P_GOLDEN) < ps.wet_bulb_c(t, rh, P0))


def test_invalid_inputs_are_nan_not_clipped():
    out = ps.wet_bulb_c([np.nan, 20.0, 20.0, 20.0], [50.0, 0.0, 101.0, 50.0], P_GOLDEN)
    assert np.isnan(out[:3]).all() and np.isfinite(out[3])


def test_f_to_c():
    assert ps.f_to_c(212.0) == pytest.approx(100.0)
    assert ps.f_to_c(32.0) == pytest.approx(0.0)


def test_array_pressure_matches_scalar():
    t, rh = np.array([10.0, 30.0]), np.array([40.0, 20.0])
    arr = ps.wet_bulb_c(t, rh, np.array([P_GOLDEN, P0]))
    assert arr[0] == pytest.approx(ps.wet_bulb_c(10.0, 40.0, P_GOLDEN))
    assert arr[1] == pytest.approx(ps.wet_bulb_c(30.0, 20.0, P0))


def test_rh_from_dewpoint_roundtrip():
    t, rh = np.array([5.0, 25.0, 35.0]), np.array([80.0, 50.0, 10.0])
    td = ps.dew_point_c(t, rh)
    assert ps.rel_hum_from_dewpoint_pct(t, td) == pytest.approx(rh, abs=0.01)
    assert np.isnan(ps.rel_hum_from_dewpoint_pct(10.0, 12.0))  # Td > T rejected
