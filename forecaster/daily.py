"""The daily forecast: units each item will sell in each store on each of the next 28 days.

Four LightGBM models, one per week ahead. The week-1 model may use sales up to 7 days before the target day, the
week-4 model only up to 28 days before, so no forecast ever feeds on another forecast.
"""

from __future__ import annotations

import lightgbm as lgb
import numpy as np

from .data import Panel
from .features import CATEGORICAL, Calendar, History, daily_names, daily_rows

PARAMS = {
    "objective": "tweedie",
    "tweedie_variance_power": 1.1,
    "learning_rate": 0.05,
    "num_leaves": 255,
    "min_data_in_leaf": 500,
    "feature_fraction": 0.5,
    "bagging_fraction": 0.7,
    "bagging_freq": 1,
    "lambda_l2": 1.0,
    "max_cat_threshold": 64,
    "cat_smooth": 50,
    "verbose": -1,
}


def train(
    p: Panel,
    hist: History,
    cal: Calendar,
    origin: int,
    week: int,
    days: int = 728,
    share: float = 0.5,
    rounds: int = 600,
    seed: int = 0,
    **params,
) -> lgb.Booster:
    """Fit the model for one week ahead on target days that ended before `origin`."""
    target = np.arange(max(origin - days, hist.start + 7 * week + 7), origin)
    rng = np.random.default_rng(seed + week)
    on_sale = ~np.isnan(p.price[:, target])
    rows = np.flatnonzero((on_sale & (rng.random(on_sale.shape) < share)).reshape(-1))
    x = daily_rows(p, hist, cal, target, 7 * week, rows)
    y = p.sales[:, target].reshape(-1)[rows]
    data = lgb.Dataset(
        x,
        y,
        feature_name=[n.replace(",", "").replace(" ", "_") for n in daily_names()],
        categorical_feature=_cats(),
        free_raw_data=True,
    )
    return lgb.train({**PARAMS, "seed": seed, **params}, data, rounds)


def _cats() -> list[int]:
    names = daily_names()
    return [names.index(c) for c in CATEGORICAL]


def predict(
    p: Panel, hist: History, cal: Calendar, models: dict[int, lgb.Booster], origin: int, horizon: int = 28
) -> np.ndarray:
    """Forecast the `horizon` days after `origin`."""
    out = np.empty((p.n, horizon), np.float32)
    for week, model in models.items():
        h = np.arange(7 * (week - 1), min(7 * week, horizon))
        if len(h):
            out[:, h] = model.predict(daily_rows(p, hist, cal, origin + h, 7 * week)).reshape(p.n, len(h))
    return out
