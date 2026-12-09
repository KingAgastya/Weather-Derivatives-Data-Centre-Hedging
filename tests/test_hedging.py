import numpy as np
import pandas as pd
import pytest

from wxhedge.hedging import (
    bootstrap_indices,
    climatology_anomaly,
    fit_hedge,
    lasso_cd,
    lasso_select,
    seasonal_design,
    variance_reduction,
)


def _months(n, start="2016-01"):
    return pd.period_range(start, periods=n, freq="M")


def test_seasonal_design_shapes():
    m = _months(24)
    assert seasonal_design(m).shape == (24, 5)
    d = seasonal_design(m, "dummies")
    assert d.shape == (24, 12) and (d.sum(axis=1) == 1).all()


def test_climatology_anomaly_zero_mean_in_base_period():
    m = _months(36)
    idx = pd.DataFrame({"x": np.arange(36.0) % 12 * 10 + np.repeat([0.0, 1.0, 2.0], 12)}, index=m)
    a = climatology_anomaly(idx, "2016-01", "2018-12")
    assert np.allclose(a.groupby(a.index.month)["x"].mean(), 0.0)
    assert np.allclose(a["x"].iloc[:12], -1.0)


def test_hedge_ratio_matches_closed_form_min_variance():
    # with only a constant as base, h = Cov(C, P) / Var(P) and VR = rho^2
    rng = np.random.default_rng(1)
    p = rng.normal(size=200)
    c = 3.0 * p + rng.normal(size=200)
    m = _months(200)
    base = pd.DataFrame({"const": 1.0}, index=m)
    fit = fit_hedge(base, pd.DataFrame({"P": p}, index=m), pd.Series(c, index=m))
    h_closed = np.cov(c, p)[0, 1] / np.var(p, ddof=1)
    assert fit.hedge_ratios["P"] == pytest.approx(h_closed)
    assert fit.vr_train == pytest.approx(np.corrcoef(c, p)[0, 1] ** 2)
    e0, e1 = fit.residuals(base, pd.DataFrame({"P": p}, index=m), pd.Series(c, index=m))
    assert variance_reduction(e0, e1) == pytest.approx(fit.vr_train)


def test_lasso_orthogonal_design_soft_thresholds():
    # orthonormal-scaled X: solution is soft-thresholded OLS
    n = 100
    X = np.zeros((n, 2))
    X[:50, 0], X[50:, 0] = 1, -1
    X[::2, 1], X[1::2, 1] = 1, -1
    y = 2.0 * X[:, 0] + 0.1 * X[:, 1]
    b = lasso_cd(X, y, lam=0.5)
    assert b[0] == pytest.approx(1.5) and b[1] == 0.0


def test_lasso_select_finds_true_signal():
    rng = np.random.default_rng(3)
    n = 96
    m = _months(n)
    idx = pd.DataFrame(rng.normal(size=(n, 6)), index=m, columns=list("abcdef"))
    y = pd.Series(4.0 * idx["b"] + rng.normal(scale=0.5, size=n), index=m)
    base = seasonal_design(m)
    sel, lam, cv = lasso_select(base, idx, y, groups=np.asarray(m.year))
    assert "b" in sel and len(sel) <= 3


def test_block_bootstrap_shape_and_range():
    r = bootstrap_indices(10, 50, block=3, seed=0)
    assert r.shape == (50, 10) and r.min() >= 0 and r.max() <= 9
