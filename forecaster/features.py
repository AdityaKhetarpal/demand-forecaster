"""Turn the sales table into model inputs, using only what was known when the forecast was made.

`origin` always means "the number of days already known". A forecast for day `t` made `gap` days ahead may read
sales up to day `t - gap` and nothing later. Prices, events and benefit days are planned in advance, so they are
read for day `t` itself, as the competition allowed.
"""

from __future__ import annotations

import numpy as np

from .data import Panel
from .metrics import group_codes

LAGS = (0, 1, 2, 3, 4, 5, 6)
WINDOWS = (7, 14, 28, 56, 168)
CATEGORICAL = ("item", "dept", "cat", "store", "state", "weekday", "event", "event_type")


def rolling_sum(x: np.ndarray, w: int) -> np.ndarray:
    """Sum of the last `w` days ending on each day. Shorter at the start of the history."""
    c = np.cumsum(x, axis=1, dtype=np.float64)
    c[:, w:] = c[:, w:] - c[:, :-w].copy()
    return c.astype(np.float32)


class History:
    """Running summaries of past sales, each indexed by the last day it uses."""

    def __init__(self, p: Panel, start: int):
        """Keep summaries from day index `start` on, to save memory. Earlier sales still feed the windows."""
        self.start = start
        y = p.sales
        on_sale = ~np.isnan(p.price)
        keep = slice(start, None)
        self.sales = y[:, keep]
        self.mean, self.sd = {}, {}
        square = y * y
        for w in WINDOWS:
            m = rolling_sum(y, w) / w
            self.mean[w] = m[:, keep]
            if w in (28, 56):
                var = rolling_sum(square, w) / w - m * m
                self.sd[w] = np.sqrt(np.maximum(var, 0))[:, keep]
        self.empty = (rolling_sum((y == 0).astype(np.float32), 28) / 28)[:, keep]
        sold = np.where(y > 0, np.arange(p.days), -1)
        last = np.maximum.accumulate(sold, axis=1)
        self.since_sale = np.where(last < 0, 999, np.arange(p.days) - last).astype(np.float32)[:, keep]
        self.same_weekday = self._same_weekday(y, 4)[:, keep]
        self.same_weekday_8 = self._same_weekday(y, 8)[:, keep]
        self.item = self._share(p, ("item",), self.mean[28])
        self.shelf = self._share(p, ("store", "dept"), self.mean[7]) / (
            self._share(p, ("store", "dept"), self.mean[56]) + 1e-3
        )
        first = np.where(on_sale.any(1), on_sale.argmax(1), p.days)
        self.first = first.astype(np.int32)

    @staticmethod
    def _same_weekday(y: np.ndarray, weeks: int) -> np.ndarray:
        out = np.zeros_like(y)
        for k in range(weeks):
            out[:, 7 * k :] += y[:, : y.shape[1] - 7 * k]
        return out / weeks

    @staticmethod
    def _share(p: Panel, by: tuple[str, ...], x: np.ndarray) -> np.ndarray:
        codes = group_codes(p, by)
        total = np.zeros((codes.max() + 1, x.shape[1]), np.float32)
        np.add.at(total, codes, x)
        return (total / np.bincount(codes)[:, None])[codes]

    def at(self, x: np.ndarray, days: np.ndarray) -> np.ndarray:
        """Column(s) of a summary for absolute day indexes."""
        if (days < self.start).any():
            raise IndexError("This history does not reach that far back")
        return x[:, days - self.start]


class Calendar:
    """Things known in advance for each day: prices, events, benefit days and the date itself."""

    def __init__(self, p: Panel):
        self.p = p
        price = np.nan_to_num(p.price)
        self.top = np.maximum.accumulate(price, axis=1)
        self.usual = rolling_sum(price, 28) / np.maximum(rolling_sum((price > 0).astype(np.float32), 28), 1)
        self.weekday = ((p.dates.astype(int) + 3) % 7).astype(np.float32)
        months = p.dates.astype("datetime64[M]")
        self.monthday = (p.dates - months).astype(int).astype(np.float32) + 1
        self.month = (months.astype(int) % 12 + 1).astype(np.float32)
        self.next_event = np.r_[p.event[1:], 0].astype(np.float32)


def daily_names() -> list[str]:
    return (
        [f"sold {k} days before the cut-off" for k in LAGS]
        + [f"average of last {w} days" for w in WINDOWS]
        + ["spread, 28 days", "spread, 56 days", "share of days with no sale", "days since last sale"]
        + ["same weekday, 4 weeks", "same weekday, 8 weeks", "item in all stores", "department trend"]
        + ["price", "price against its highest", "price against last 28 days", "days on sale"]
        + ["month", "day of month", "benefit day", "event tomorrow"]
        + list(CATEGORICAL)
    )


def daily_rows(
    p: Panel, hist: History, cal: Calendar, days: np.ndarray, gap: int, rows: np.ndarray | None = None
) -> np.ndarray:
    """Inputs for every series on each target day, in series-then-day order. `gap` is a multiple of 7."""
    if gap % 7:
        raise ValueError("gap must be a whole number of weeks, so weekdays line up")
    days = np.asarray(days)
    cut = days - gap
    n, d = p.n, len(days)
    blocks = [hist.at(hist.sales, cut - k) for k in LAGS]
    blocks += [hist.at(hist.mean[w], cut) for w in WINDOWS]
    blocks += [hist.at(x, cut) for x in (hist.sd[28], hist.sd[56], hist.empty, hist.since_sale)]
    blocks += [hist.at(x, cut) for x in (hist.same_weekday, hist.same_weekday_8, hist.item, hist.shelf)]
    price = p.price[:, days]
    blocks += [
        price,
        price / np.maximum(cal.top[:, days], 0.01),
        price / np.maximum(cal.usual[:, days], 0.01),
    ]
    blocks += [days[None, :] - hist.first[:, None]]
    blocks += [cal.month[days], cal.monthday[days], p.snap[:, days], cal.next_event[days]]
    blocks += [p.codes[k][:, None] for k in ("item", "dept", "cat", "store", "state")]
    blocks += [cal.weekday[days], p.event[days], p.event_type[days]]
    size = n * d if rows is None else len(rows)
    out = np.empty((size, len(blocks)), np.float32)
    for j, b in enumerate(blocks):
        full = np.broadcast_to(b, (n, d)).reshape(-1)
        out[:, j] = full if rows is None else full[rows]
    return out
