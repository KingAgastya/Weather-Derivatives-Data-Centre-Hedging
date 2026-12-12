import numpy as np
import pytest

from wxhedge.plant import AIR_COOLED, KW_PER_TON, WATER_COOLED, PlantSpec, plant_power, york_approach


@pytest.mark.parametrize("ch,y", [(WATER_COOLED, 29.44), (AIR_COOLED, 35.0)])
def test_reference_point_returns_reference_cop(ch, y):
    # Curves should equal 1 at reference conditions. The published Carrier fit is 1.5 % off there.
    assert ch.power(1000.0, 1000.0, 6.67, y) == pytest.approx(1000.0 / ch.cop_ref, rel=0.02)


def test_york_design_point():
    # tower rated near 3.9 C approach at 25.6 C wet-bulb, 5.6 C range
    assert york_approach(25.6, 5.56) == pytest.approx(3.9, abs=0.2)


def _run(kind, t, **kw):
    t = np.asarray(t, dtype=float)
    return plant_power(np.full(t.shape, 1000.0), t, t, 1000.0, PlantSpec(kind=kind, **kw))


@pytest.mark.parametrize("kind,temps", [("water", [12, 18, 24, 28]), ("air", [10, 20, 30, 40])])
def test_overhead_rises_with_temperature(kind, temps):
    assert (np.diff(_run(kind, temps)["overhead"]) > 0).all()


def test_drivers_are_separate():
    it, a, b = np.full(2, 1000.0), np.array([20.0, 20.0]), np.array([10.0, 18.0])
    water = plant_power(it, b, a, 1000.0, PlantSpec("water"))["overhead"]
    air = plant_power(it, a, b, 1000.0, PlantSpec("air"))["overhead"]
    assert water[0] == water[1] and air[0] == air[1]


def test_economizer_saves_only_when_cold():
    cold, hot = _run("water", [0.0, 26.0]), _run("water", [0.0, 26.0], economizer=True)
    assert hot["compressor"][0] == 0 and hot["overhead"][0] < cold["overhead"][0]
    assert hot["overhead"][1] == pytest.approx(cold["overhead"][1])


def test_plant_efficiency_is_plausible():
    # DOE guide benchmarks: 0.6-0.8 kW/ton; allow a wide band, excluding nothing by tuning
    r = _run("water", [22.0])
    kw_ton = r["overhead"][0] / ((1000.0 + r["room_fan"][0]) / KW_PER_TON)
    assert 0.5 < kw_ton < 1.1


def test_missing_weather_stays_missing():
    assert np.isnan(_run("water", [np.nan])["overhead"][0])
