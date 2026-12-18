"""
Study 4 discovery ML: learn how daily wholesale prices respond to weather, then use that shape
to pick one contractible index (I6). Discovery data only.

Target: daily implied heat rate, log(daily price / gas price of the month), minus its
market x calendar-month mean in the training years. Features: home-city Tmax/Tmin/Tavg,
1-2 day lags, run length above 90 F, number of basket cities above 90 F, day of week.
Model: scikit-learn HistGradientBoostingRegressor, yearly walk-forward. Benchmarks: a
linear model on the same features, and CDD alone.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import LinearRegression

from wxhedge.study4 import BASKETS, SUMMER, daily_f

FEATURES = ["tmax", "tmin", "tavg", "tmax_l1", "tmax_l2", "run90", "basket_hot", "dow", "month"]


def run_length(flag: pd.Series) -> pd.Series:
    out, cur = [], 0
    for v in flag.fillna(False).astype(bool):
        cur = cur + 1 if v else 0
        out.append(cur)
    return pd.Series(out, index=flag.index, dtype=float)


def daily_features(home: pd.DataFrame, basket_daily: list[pd.DataFrame]) -> pd.DataFrame:
    d = daily_f(home)
    f = pd.DataFrame(index=d.index)
    f["tmax"], f["tmin"], f["tavg"] = d["tmax"], d["tmin"], d["tavg"]
    f["tmax_l1"], f["tmax_l2"] = d["tmax"].shift(1), d["tmax"].shift(2)
    f["run90"] = run_length(d["tmax"] >= 90)
    hot = pd.concat([(daily_f(b)["tmax"] >= 90).astype(float).where(daily_f(b)["tmax"].notna())
                     for b in basket_daily], axis=1)
    f["basket_hot"] = hot.reindex(f.index).sum(axis=1, min_count=1)
    f["dow"] = f.index.day_of_week.astype(float)
    f["month"] = f.index.month.astype(float)
    return f


def daily_target(price_daily: pd.Series, gas_month: pd.Series) -> pd.Series:
    """log(price / gas of the month); non-positive prices dropped."""
    p = price_daily[price_daily > 0]
    g = gas_month.reindex(p.index.to_period("M")).to_numpy()
    return pd.Series(np.log(p.to_numpy() / g), index=p.index)


def panel(markets: dict[str, tuple[pd.Series, pd.DataFrame]], gas_month: pd.Series) -> pd.DataFrame:
    """markets: key -> (daily price indexed by date, daily features). Summer weekdays only."""
    rows = []
    for k, (price, feats) in markets.items():
        y = daily_target(price, gas_month)
        t = feats.join(y.rename("y"), how="inner")
        t = t[t.index.month.isin(SUMMER) & (t.index.day_of_week < 5)].dropna()
        rows.append(t.assign(market=k))
    return pd.concat(rows)


def _demean(train: pd.DataFrame, test: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    mu = train.groupby(["market", "month"])["y"].mean()
    key = lambda t: pd.MultiIndex.from_arrays([t["market"], t["month"]])  # noqa: E731
    return train["y"] - mu.reindex(key(train)).to_numpy(), test["y"] - mu.reindex(key(test)).to_numpy()


def walk_forward_ml(p: pd.DataFrame, first_test_year: int) -> pd.DataFrame:
    """Out-of-sample R^2 by year for GBM, linear model and CDD-only linear model."""
    out = []
    for y in sorted(set(p.index.year)):
        if y < first_test_year:
            continue
        tr, te = p[p.index.year < y], p[p.index.year == y]
        if len(te) == 0:
            continue
        ytr, yte = _demean(tr, te)
        Xtr = pd.get_dummies(tr[FEATURES + ["market"]], columns=["market"], dtype=float)
        Xte = pd.get_dummies(te[FEATURES + ["market"]], columns=["market"], dtype=float).reindex(
            columns=Xtr.columns, fill_value=0.0)
        gbm = HistGradientBoostingRegressor(max_iter=300, learning_rate=0.05, max_leaf_nodes=15,
                                            min_samples_leaf=40, random_state=0).fit(Xtr, ytr)
        lin = LinearRegression().fit(Xtr, ytr)
        cdd = lambda t: np.column_stack([(t["tavg"] - 65).clip(lower=0)])  # noqa: E731
        lc = LinearRegression().fit(cdd(tr), ytr)
        sst = float(((yte - yte.mean()) ** 2).sum())
        r2 = lambda pred: 1 - float(((yte - pred) ** 2).sum()) / sst  # noqa: E731
        out.append({"year": y, "n": len(te), "r2_gbm": r2(gbm.predict(Xte)), "r2_linear": r2(lin.predict(Xte)),
                    "r2_cdd": r2(lc.predict(cdd(te)))})
    return pd.DataFrame(out)


def shap_summary(p: pd.DataFrame, out_png=None) -> pd.DataFrame:
    """Fit on all discovery rows; mean |SHAP| per feature, and SHAP dependence of tmax (for I6 design)."""
    import shap

    ytr, _ = _demean(p, p.iloc[:0])
    X = pd.get_dummies(p[FEATURES + ["market"]], columns=["market"], dtype=float)
    gbm = HistGradientBoostingRegressor(max_iter=300, learning_rate=0.05, max_leaf_nodes=15,
                                        min_samples_leaf=40, random_state=0).fit(X, ytr)
    sample = X.sample(min(4000, len(X)), random_state=0)
    sv = shap.TreeExplainer(gbm).shap_values(sample)
    imp = pd.Series(np.abs(sv).mean(axis=0), index=X.columns).sort_values(ascending=False)
    dep = pd.DataFrame({"tmax": sample["tmax"].to_numpy(), "shap_tmax": sv[:, list(X.columns).index("tmax")]})
    if out_png is not None:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        fig, ax = plt.subplots(figsize=(6, 4))
        ax.scatter(dep["tmax"], dep["shap_tmax"], s=4, alpha=0.4)
        ax.set_xlabel("Daily maximum temperature at home city (°F)")
        ax.set_ylabel("Effect on log heat rate (SHAP)")
        ax.set_title("Discovery: how heat moves summer power prices")
        fig.tight_layout()
        fig.savefig(out_png, dpi=150)
        plt.close(fig)
    return imp.to_frame("mean_abs_shap"), dep
