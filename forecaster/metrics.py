"""The M5 competition's own error score (WRMSSE), plus a plain percentage error.

WRMSSE adds the forecasts up in 12 ways (all stores together, by state, by department, down to each item in
each store). At every level each series' squared error is divided by the squared error of a "same as yesterday"
guess over its own history, and series that earn more money count for more. Lower is better.
"""

from __future__ import annotations

import numpy as np

from .data import Panel

GROUPS = (
    (),
    ("state",),
    ("store",),
    ("cat",),
    ("dept",),
    ("state", "cat"),
    ("state", "dept"),
    ("store", "cat"),
    ("store", "dept"),
    ("item",),
    ("item", "state"),
    ("item", "store"),
)


def group_codes(p: Panel, by: tuple[str, ...]) -> np.ndarray:
    key = np.zeros(p.n, dtype=np.int64)
    for level in by:
        key = key * (int(p.codes[level].max()) + 1) + p.codes[level]
    return np.unique(key, return_inverse=True)[1]


def _sum_rows(x: np.ndarray, codes: np.ndarray) -> np.ndarray:
    order = np.argsort(codes, kind="stable")
    starts = np.flatnonzero(np.r_[True, np.diff(codes[order]) > 0])
    return np.add.reduceat(x[order].astype(np.float64), starts, axis=0)


def wrmsse(p: Panel, forecast: np.ndarray, origin: int) -> list[float]:
    """Score a forecast of the days right after `origin` (the number of days known). One value per level."""
    h = forecast.shape[1]
    known, actual = p.sales[:, :origin], p.sales[:, origin : origin + h]
    recent = slice(origin - 28, origin)
    money = (p.sales[:, recent] * np.nan_to_num(p.price[:, recent])).sum(1)
    out = []
    for by in GROUPS:
        codes = group_codes(p, by)
        history = _sum_rows(known, codes)
        first = (history > 0).argmax(1)
        change = np.diff(history, axis=1) ** 2
        change[np.arange(change.shape[1]) < first[:, None]] = 0
        scale = change.sum(1) / np.maximum(origin - 1 - first, 1)
        mse = ((_sum_rows(actual, codes) - _sum_rows(forecast, codes)) ** 2).mean(1)
        weight = _sum_rows(money[:, None], codes)[:, 0]
        ok = scale > 0
        out.append(float((weight[ok] * np.sqrt(mse[ok] / scale[ok])).sum() / weight.sum()))
    return out


def wape(actual: np.ndarray, forecast: np.ndarray) -> float:
    """Total units missed, over or under, as a share of total units sold."""
    return float(np.abs(actual - forecast).sum() / actual.sum())
