"""Steady-state chiller-plant power for the comparison sites. All output is SIMULATED.

Inputs and sources: docs/chiller_site_design.md. Everything scales with IT load; results are
for a facility averaging ``it_kw`` of IT. Temperatures in C, power in kW.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np

KW_PER_TON = 3.5168525
HP_KW = 0.7457


@dataclass(frozen=True)
class ChillerCurves:
    """DOE-2 / EnergyPlus Chiller:Electric:EIR curves. x = leaving chilled water, y = condenser entering."""

    name: str
    cop_ref: float
    capft: tuple[float, ...]
    eirft: tuple[float, ...]
    eirfplr: tuple[float, ...]
    y_range: tuple[float, float]
    plr_range: tuple[float, float]

    @staticmethod
    def _biq(c, x, y):
        return c[0] + c[1] * x + c[2] * x**2 + c[3] * y + c[4] * y**2 + c[5] * x * y

    def power(self, load_kw, q_ref_kw, t_chw, t_cond):
        """Compressor power (kW) for a plant of total reference capacity q_ref_kw."""
        y = np.clip(t_cond, *self.y_range)
        q_avail = q_ref_kw * self._biq(self.capft, t_chw, y)
        plr = np.minimum(np.asarray(load_kw, dtype=float) / q_avail, self.plr_range[1])
        cycling = np.minimum(plr / self.plr_range[0], 1.0)
        p = np.maximum(plr, self.plr_range[0])
        f = self.eirfplr[0] + self.eirfplr[1] * p + self.eirfplr[2] * p**2
        return q_avail / self.cop_ref * self._biq(self.eirft, t_chw, y) * f * cycling


# EnergyPlus v24.1 datasets/Chillers.idf, "ElectricEIRChiller Carrier 19XR 1407kW/6.04COP/VSD"
WATER_COOLED = ChillerCurves(
    "Carrier 19XR 1407kW/6.04COP/VSD",
    6.04,
    (1.042261, 2.644821e-3, -1.468026e-3, 1.366256e-2, -8.302334e-4, 1.573579e-3),
    (1.026340, -1.612819e-2, -1.092591e-3, -1.784393e-2, 7.961842e-4, -9.586049e-5),
    (1.188880e-1, 6.723542e-1, 2.068754e-1),
    (12.78, 32.22),
    (0.20, 1.04),
)
# Curves: EnergyPlus v24.1 testfiles/RefBldgLargeHotelNew2004_Chicago.idf ("Air-Cooled Default 90.1-2004",
# "Air-Cooled Trane Screw EIR_fPLR"). COP: ASHRAE 90.1-2019 air-cooled minimum, 10.1 EER (condenser fans included).
AIR_COOLED = ChillerCurves(
    "Air-cooled screw, 90.1-2004 default curves, 10.1 EER",
    10.1 / 3.412142,
    (1.0433811, 0.0407077, 0.0004506, -0.0041514, -0.0000886, -0.0003467),
    (0.5961915, -0.0099496, 0.0007888, 0.0004506, 0.0004875, -0.0007623),
    (0.0727, 0.953, -0.0266),
    (0.0, 50.0),
    (0.15, 1.0),
)

# EnergyPlus Engineering Reference, YorkCalc approach correlation: sum over Twb^i Tr^j LG^k.
_YORK = np.array([
    -0.359741205, -0.055053608, 0.0023850432, 0.173926877, -0.0248473764, 0.00048430224,
    -0.005589849456, 0.0005770079712, -1.342427256e-05, 2.84765801111111, -0.121765149, 0.0014599242,
    1.680428651, -0.0166920786, -0.0007190532, -0.025485194448, 4.87491696e-05, 2.719234152e-05,
    -0.06537662555556, -0.002278167, 0.0002500254, -0.0910565458, 0.00318176316, 3.8621772e-05,
    -0.0034285382352, 8.56589904e-06, -1.516821552e-06,
]).reshape(3, 3, 3)  # [k LG][j Tr][i Twb]


def york_approach(twb, t_range, lg=1.0):
    twb = np.clip(np.asarray(twb, dtype=float), -34.4, 26.7)
    out = np.zeros_like(twb)
    for k in range(3):
        for j in range(3):
            for i in range(3):
                out = out + _YORK[k, j, i] * twb**i * t_range**j * lg**k
    return out


@dataclass(frozen=True)
class PlantSpec:
    kind: str = "water"  # "water" | "air"
    t_chw: float = 10.0  # ASSUMED (upper limit of the water-cooled curve)
    approach: float = 10.0 / 3.0  # 6 F, DOE/NREL guide 5-7 F
    tower: str = "fixed"  # "fixed" | "york"
    economizer: bool = False
    hx_approach: float = 2.0 / 1.8  # ASSUMED 2 F
    chw_range: float = 12.0 / 1.8  # 12 F, 90.1 App. G (44/56 F)
    cw_range: float = 10.0 / 1.8  # 10 F, 90.1 App. G
    chw_pump_w_gpm: float = 22.0  # 9 + 13, 90.1-2019 addendum bt
    cw_pump_w_gpm: float = 19.0  # openstudio-standards, 90.1 PRM
    tower_gpm_hp: float = 40.2  # 90.1-2019 axial open tower
    room_fan_kw_per_kw: float = 0.75 * 3412.142 / (1.08 * 20.0) / 1000.0  # 0.75 W/cfm (DOE), 20 F rise ASSUMED
    oversize: float = 1.25  # ASSUMED reference capacity / peak load

    def variant(self, **kw):
        return replace(self, **kw)


def plant_power(it_kw, t_db, t_wb, it_peak_kw: float, spec: PlantSpec) -> dict[str, np.ndarray]:
    """Hourly component power (kW). ``it_peak_kw`` fixes equipment size and constant-flow pumps."""
    it_kw = np.asarray(it_kw, dtype=float)
    t_db, t_wb = np.asarray(t_db, dtype=float), np.asarray(t_wb, dtype=float)
    fan = it_kw * spec.room_fan_kw_per_kw
    load = it_kw + fan
    peak = it_peak_kw * (1 + spec.room_fan_kw_per_kw)
    q_ref = spec.oversize * peak
    tons = peak / KW_PER_TON
    chw_gpm = tons * 12000.0 / (500.0 * spec.chw_range * 1.8)
    chw_pump = np.full(it_kw.shape, chw_gpm * spec.chw_pump_w_gpm / 1000.0)

    if spec.kind == "air":
        comp = AIR_COOLED.power(load, q_ref, spec.t_chw, t_db)
        zero = np.zeros_like(comp)
        out = {"compressor": comp, "tower_fan": zero, "cw_pump": zero}
    else:
        appr = spec.approach if spec.tower == "fixed" else york_approach(t_wb, spec.cw_range)
        t_cw = t_wb + appr
        t_min = WATER_COOLED.y_range[0]
        chiller_load, econ_on = load, np.zeros(it_kw.shape, dtype=bool)
        if spec.economizer:
            t_ret = spec.t_chw + spec.chw_range
            frac = np.clip((t_ret - (t_cw + spec.hx_approach)) / spec.chw_range, 0.0, 1.0)
            chiller_load, econ_on = load * (1 - frac), frac > 0
        comp = WATER_COOLED.power(chiller_load, q_ref, spec.t_chw, t_cw)
        cw_gpm = tons * (1 + 1 / WATER_COOLED.cop_ref) * 12000.0 / (500.0 * spec.cw_range * 1.8)
        fan_design = 0.9 * cw_gpm / spec.tower_gpm_hp * HP_KW / 0.9  # bhp 90 % of nameplate; motor 90 % ASSUMED
        # Below the minimum condenser temperature the fans slow: flow ~ approach ratio, power ~ flow^3 (ASSUMED).
        flow = np.where(econ_on, 1.0, np.clip(appr / np.maximum(t_min - t_wb, 1e-6), 0.0, 1.0))
        flow = np.where(t_cw >= t_min, 1.0, flow)
        out = {"compressor": comp, "tower_fan": fan_design * flow**3,
               "cw_pump": np.full(it_kw.shape, cw_gpm * spec.cw_pump_w_gpm / 1000.0)}
    out |= {"chw_pump": chw_pump, "room_fan": fan, "it": it_kw}
    out["overhead"] = sum(out[k] for k in ("compressor", "tower_fan", "cw_pump", "chw_pump", "room_fan"))
    nan = np.isnan(t_db) | np.isnan(t_wb) | np.isnan(it_kw)
    return {k: np.where(nan, np.nan, v) for k, v in out.items()}
