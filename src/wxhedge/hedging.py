"""Hedge-effectiveness tools for the index contest (protocol: research log 2026-12-09).

Model:  C_t = s(t) + b * IT_t + h' A_t + e_t
  s(t)  seasonal baseline (harmonics or calendar-month dummies), known in advance
  IT_t  mean IT load (MW), treated as known in advance
  A_t   index anomalies (index minus its calendar-month climatology)
  h     hedge ratios: $ of cost per unit of index anomaly. Holding -h contracts of payoff A_t
        (i.e. receiving h * A_t) offsets the weather-driven part of C_t.

All test-window quantities use coefficients frozen from the training window.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

# ---------------------------------------------------------------------------
# Design matrices
# ---------------------------------------------------------------------------


def seasonal_design(months: pd.PeriodIndex, kind: str = "harmonic") -> pd.DataFrame:
    """Known-in-advance seasonal baseline. 'harmonic': const + 2 harmonics; 'dummies': 12 months."""
    m = np.asarray(months.month, dtype=float)
    if kind == "harmonic":
        w = 2 * np.pi * m / 12.0
        return pd.DataFrame(
            {"const": 1.0, "s1": np.sin(w), "c1": np.cos(w), "s2": np.sin(2 * w), "c2": np.cos(2 * w)},
            index=months,
        )
    if kind == "dummies":
        d = pd.get_dummies(pd.Categorical(months.month, categories=range(1, 13)), prefix="m", dtype=float)
        d.index = months
        return d
    raise ValueError(kind)


def climatology_anomaly(index: pd.DataFrame, start: str, end: str) -> pd.DataFrame:
    """Index minus its calendar-month mean over [start, end] (monthly PeriodIndex)."""
    base = index[(index.index >= pd.Period(start, "M")) & (index.index <= pd.Period(end, "M"))]
    clim = base.groupby(base.index.month).mean()
    return index - clim.reindex(index.index.month).set_axis(index.index)


# ---------------------------------------------------------------------------
# OLS hedge fit and effectiveness
# ---------------------------------------------------------------------------


def ols(X: np.ndarray, y: np.ndarray) -> np.ndarray:
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    return beta


@dataclass
class HedgeFit:
    base_cols: list[str]
    index_cols: list[str]
    beta_base0: np.ndarray  # no-hedge fit (base only)
    beta_full: np.ndarray  # base + index
    vr_train: float
    n_train: int

    @property
    def hedge_ratios(self) -> pd.Series:
        return pd.Series(self.beta_full[len(self.base_cols):], index=self.index_cols)

    def residuals(self, base: pd.DataFrame, idx: pd.DataFrame, y: pd.Series) -> tuple[np.ndarray, np.ndarray]:
        """(unhedged, hedged) residuals of y using frozen training coefficients."""
        Xb = base[self.base_cols].to_numpy()
        e0 = y.to_numpy() - Xb @ self.beta_base0
        X = np.column_stack([Xb, idx[self.index_cols].to_numpy()]) if self.index_cols else Xb
        e1 = y.to_numpy() - X @ self.beta_full
        return e0, e1


def fit_hedge(base: pd.DataFrame, idx: pd.DataFrame, y: pd.Series) -> HedgeFit:
    Xb = base.to_numpy()
    yv = y.to_numpy()
    b0 = ols(Xb, yv)
    X = np.column_stack([Xb, idx.to_numpy()]) if idx.shape[1] else Xb
    b1 = ols(X, yv)
    ssr0 = float(np.sum((yv - Xb @ b0) ** 2))
    ssr1 = float(np.sum((yv - X @ b1) ** 2))
    return HedgeFit(list(base.columns), list(idx.columns), b0, b1, 1.0 - ssr1 / ssr0, len(yv))


def variance_reduction(e0: np.ndarray, e1: np.ndarray, centred: bool = True) -> float:
    """1 - Var(hedged)/Var(unhedged). centred=False uses mean squares (penalises level bias)."""
    if centred:
        return 1.0 - np.var(e1, ddof=1) / np.var(e0, ddof=1)
    return 1.0 - np.mean(e1**2) / np.mean(e0**2)


def bootstrap_indices(n: int, n_boot: int, block: int = 1, seed: int = 0) -> np.ndarray:
    """(n_boot, n) resample positions; moving blocks of length ``block`` (1 = iid)."""
    rng = np.random.default_rng(seed)
    if block <= 1:
        return rng.integers(0, n, size=(n_boot, n))
    n_blocks = int(np.ceil(n / block))
    starts = rng.integers(0, n - block + 1, size=(n_boot, n_blocks))
    pos = (starts[:, :, None] + np.arange(block)[None, None, :]).reshape(n_boot, -1)
    return pos[:, :n]


def bootstrap_vr(e0: np.ndarray, e1: np.ndarray, resamples: np.ndarray) -> np.ndarray:
    v0 = np.var(e0[resamples], axis=1, ddof=1)
    v1 = np.var(e1[resamples], axis=1, ddof=1)
    return 1.0 - v1 / v0


# ---------------------------------------------------------------------------
# LASSO (coordinate descent) for basket selection
# ---------------------------------------------------------------------------


def lasso_cd(X: np.ndarray, y: np.ndarray, lam: float, n_iter: int = 5000, tol: float = 1e-10) -> np.ndarray:
    """Minimise (1/2n)||y - X b||^2 + lam * ||b||_1. Expects centred y and centred X columns."""
    n, p = X.shape
    b = np.zeros(p)
    col_sq = (X**2).sum(axis=0) / n
    r = y.copy()
    for _ in range(n_iter):
        max_step = 0.0
        for j in range(p):
            if col_sq[j] == 0:
                continue
            old = b[j]
            rho = X[:, j] @ r / n + col_sq[j] * old
            new = np.sign(rho) * max(abs(rho) - lam, 0.0) / col_sq[j]
            if new != old:
                r -= X[:, j] * (new - old)
                b[j] = new
                max_step = max(max_step, abs(new - old))
        if max_step < tol:
            break
    return b


def partial_out(Z: np.ndarray, M: np.ndarray) -> np.ndarray:
    """Residualise columns of M on Z (unpenalised controls)."""
    return M - Z @ np.linalg.lstsq(Z, M, rcond=None)[0]


def lasso_select(
    base: pd.DataFrame,
    idx: pd.DataFrame,
    y: pd.Series,
    groups: np.ndarray,
    n_lambda: int = 40,
) -> tuple[list[str], float, pd.DataFrame]:
    """Choose lambda by leave-one-group-out CV, return selected columns.

    Controls (``base``) are partialled out of y and of the standardised indices within each
    fold's training part, so CV never sees held-out months when estimating anything.
    Returns (selected, lambda, cv_table).
    """
    Z, M, yv = base.to_numpy(), idx.to_numpy(), y.to_numpy()

    def prep(rows):
        Mz = partial_out(Z[rows], M[rows])
        sd = Mz.std(axis=0)
        sd[sd == 0] = 1.0
        yz = partial_out(Z[rows], yv[rows, None])[:, 0]
        return Mz / sd, yz, sd

    Ms, ys, _ = prep(np.arange(len(yv)))
    lam_max = np.max(np.abs(Ms.T @ ys)) / len(ys)
    lams = lam_max * np.logspace(0, -2.5, n_lambda)

    cv = []
    for lam in lams:
        sse = 0.0
        for g in np.unique(groups):
            tr, te = groups != g, groups == g
            Mtr, ytr, sd = prep(np.flatnonzero(tr))
            b = lasso_cd(Mtr, ytr, lam) / sd  # back to raw index units
            # predict held-out: controls fitted on training rows, plus index effect
            Ztr, Zte = Z[tr], Z[te]
            gamma = np.linalg.lstsq(Ztr, yv[tr] - M[tr] @ b, rcond=None)[0]
            pred = Zte @ gamma + M[te] @ b
            sse += float(np.sum((yv[te] - pred) ** 2))
        cv.append(sse)
    cv = pd.DataFrame({"lambda": lams, "cv_sse": cv})
    best = cv.loc[cv["cv_sse"].idxmin(), "lambda"]
    b = lasso_cd(Ms, ys, best)
    selected = [c for c, v in zip(idx.columns, b) if v != 0]
    return selected, float(best), cv
