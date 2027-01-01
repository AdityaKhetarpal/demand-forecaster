"""The stock order: how much of each item each store should have on the way, once a week.

The shop orders on the same night every week and the truck arrives before opening on the fourth day after. An order
therefore has to last until the next truck, 10 days later. Each policy names a target ("order up to this many"),
and the order is the target minus what is already on the shelf or on the truck.

Two costs pull against each other: profit lost when the shelf is empty, and the cost of holding stock. The best
target is a high quantile of 10-day demand, so the model is trained on exactly that (pinball loss, in dollars).
"""

from __future__ import annotations

from dataclasses import dataclass
from statistics import NormalDist

import lightgbm as lgb
import numpy as np

from .data import Panel
from .features import Calendar, History, rolling_sum

REVIEW = 7  # days between orders
LEAD = 3  # full days on sale between placing an order and the truck arriving
COVER = REVIEW + LEAD

QUANTILES = (0.5, 0.6, 0.7, 0.8, 0.85, 0.9, 0.93, 0.95, 0.97, 0.98, 0.99)
MARGINS = tuple(np.round(np.arange(0.6, 4.01, 0.1), 2).tolist())  # multiples of last week's sales
ZS = tuple(np.round(np.arange(-0.5, 3.51, 0.1), 2).tolist())  # safety stock, in standard deviations

PARAMS = {
    "objective": "quantile",
    "learning_rate": 0.06,
    "num_leaves": 31,
    "min_data_in_leaf": 300,
    "feature_fraction": 0.6,
    "bagging_fraction": 0.7,
    "bagging_freq": 1,
    "lambda_l2": 1.0,
    "verbose": -1,
}


def order_days(start: int, weeks: int) -> np.ndarray:
    """Order nights as origins: the number of days already known when each order is placed."""
    return start + REVIEW * np.arange(weeks)


class OrderInputs:
    """Inputs for one (series, order night): past sales, the plan for the 10 days ahead, and what the item is."""

    names = (
        ["last 7 days", "last 14 days", "last 28 days", "last 56 days", "last 168 days"]
        + ["spread, 28 days", "spread, 56 days", "share of days with no sale", "days since last sale"]
        + ["highest 10 days", "busy 10 days", "spread of 10 days", "item in all stores", "department trend"]
        + ["same 10 days last year", "price", "price against its highest", "price against last 28 days"]
        + ["next week's price change", "days on sale", "benefit days ahead", "events ahead", "first event"]
        + ["month", "day of month", "dept", "store", "usual 10 days"]
    )

    def __init__(self, p: Panel, hist: History, cal: Calendar):
        self.p, self.hist, self.cal = p, hist, cal
        self.ten = rolling_sum(p.sales, COVER)

    def scale(self, origin: int) -> np.ndarray:
        """Typical 10-day sales. Targets are divided by it so that big and small sellers can share a model."""
        return self.hist.at(self.hist.mean[56], np.array([origin - 1]))[:, 0] * COVER + 1

    def rows(self, origin: int) -> np.ndarray:
        p, h, cal = self.p, self.hist, self.cal
        last = np.array([origin - 1])
        ahead = np.arange(origin, min(origin + COVER, p.days))
        scale = self.scale(origin)

        def past(x):
            return h.at(x, last)[:, 0]

        ten = self.ten[:, origin - 84 : origin]
        year = self.ten[:, origin + COVER - 1 - 364]
        year_level = rolling_year(p, origin)
        price = np.nan_to_num(p.price[:, origin - 1])
        plan = np.nan_to_num(p.price[:, ahead[-1]])
        events = p.event[ahead]
        first_event = events[events > 0][0] if (events > 0).any() else 0
        day = cal.monthday[origin]
        cols = [past(h.mean[w]) * COVER / scale for w in (7, 14, 28, 56, 168)]
        cols += [past(h.sd[28]) / scale, past(h.sd[56]) / scale, past(h.empty), past(h.since_sale)]
        cols += [ten.max(1) / scale, np.quantile(ten, 0.8, axis=1) / scale, ten.std(1) / scale]
        cols += [past(h.item) * COVER / scale, past(h.shelf), year / (year_level * COVER + 1)]
        cols += [price, price / np.maximum(cal.top[:, origin - 1], 0.01)]
        cols += [price / np.maximum(cal.usual[:, origin - 1], 0.01), plan / np.maximum(price, 0.01)]
        cols += [origin - h.first, p.snap[:, ahead].sum(1), (events > 0).sum(), first_event]
        cols += [cal.month[origin], day, p.codes["dept"], p.codes["store"], np.log(scale)]
        return np.stack([np.broadcast_to(np.asarray(c, np.float32), (p.n,)) for c in cols], axis=1)

    def demand(self, origin: int) -> np.ndarray:
        return self.p.sales[:, origin : origin + COVER].sum(1)


def rolling_year(p: Panel, origin: int) -> np.ndarray:
    """Average daily sales in the 56 days before the same date last year."""
    end = origin - 364
    return p.sales[:, max(end - 56, 0) : end].mean(1)


def train(
    inputs: OrderInputs,
    cutoff: int,
    quantiles: tuple[float, ...] = QUANTILES,
    weeks: int = 100,
    rounds: int = 200,
    seed: int = 0,
) -> dict[float, lgb.Booster]:
    """One model per quantile. Every 10-day window used for training has ended by `cutoff`.

    Training nights fall on the same weekday as the real order nights. A 10-day window holds three weekdays twice,
    so a model trained on Mondays would misjudge orders placed on Fridays.
    """
    p = inputs.p
    origins = [
        o for o in (cutoff - REVIEW * (k + 2) for k in range(weeks)) if o - 84 > inputs.hist.start and o >= 420
    ]
    xs, ys, ws = [], [], []
    for o in origins:
        live = (inputs.hist.first <= o - 28) & ~np.isnan(p.price[:, o - 1])
        scale = inputs.scale(o)[live]
        xs.append(inputs.rows(o)[live])
        ys.append(inputs.demand(o)[live] / scale)
        ws.append(scale * p.price[live, o - 1])
    x, y, w = np.concatenate(xs), np.concatenate(ys), np.concatenate(ws)
    cats = [inputs.names.index(c) for c in ("dept", "store", "first event")]
    names = [n.replace(",", "").replace(" ", "_") for n in inputs.names]
    data = lgb.Dataset(
        x, y, weight=w / w.mean(), feature_name=names, categorical_feature=cats, free_raw_data=False
    ).construct()
    return {q: lgb.train({**PARAMS, "alpha": q, "seed": seed}, data, rounds) for q in quantiles}


def model_targets(inputs: OrderInputs, models: dict[float, lgb.Booster], origins: np.ndarray) -> np.ndarray:
    """Order-up-to levels, [quantile, series, order]. Sorted so a higher service level never orders less."""
    out = np.empty((len(models), inputs.p.n, len(origins)), np.float32)
    for j, o in enumerate(origins):
        x, scale = inputs.rows(o), inputs.scale(o)
        for i, m in enumerate(models.values()):
            out[i, :, j] = m.predict(x) * scale
    return np.sort(np.maximum(out, 0), axis=0)


def last_week_targets(p: Panel, origins: np.ndarray, margins=MARGINS) -> np.ndarray:
    """Same as last week, stretched to 10 days and multiplied by a safety margin."""
    week = np.stack([p.sales[:, o - 7 : o].sum(1) for o in origins], axis=1) * COVER / 7
    return np.stack([week * m for m in margins])


def textbook_targets(p: Panel, origins: np.ndarray, mean10: np.ndarray | None = None, zs=ZS) -> np.ndarray:
    """Expected 10-day sales plus z standard deviations. Expected sales default to the last 28 days' average."""
    recent = np.stack([p.sales[:, o - 28 : o] for o in origins], axis=1)
    mean = recent.mean(2) * COVER if mean10 is None else mean10
    sd = recent.std(2) * np.sqrt(COVER)
    return np.stack([np.maximum(mean + z * sd, 0) for z in zs])


@dataclass
class Outcome:
    """What one policy did to each series over the whole test."""

    lost: np.ndarray  # units customers wanted and did not find
    stock: np.ndarray  # units on the shelf at closing time, added up over the days
    ordered: np.ndarray


def simulate(demand: np.ndarray, target: np.ndarray) -> Outcome:
    """Run the shop day by day. `target` is [series, order]; order k is placed just before day 7k opens.

    Every policy starts with its own first target on the shelf. Unmet demand is lost, not saved for later.
    """
    n, days = demand.shape
    target = np.floor(target + 0.5)
    shelf = target[:, 0].astype(np.float64)
    truck = np.zeros((n, days + COVER + 1))
    lost, stock, ordered = np.zeros(n), np.zeros(n), shelf.copy()
    for day in range(days):
        if day and day % REVIEW == 0:
            k = day // REVIEW
            on_the_way = truck[:, day : day + LEAD].sum(1)
            order = np.maximum(target[:, k] - shelf - on_the_way, 0)
            truck[:, day + LEAD] += order
            ordered += order
        shelf += truck[:, day]
        sold = np.minimum(shelf, demand[:, day])
        lost += demand[:, day] - sold
        shelf -= sold
        stock += shelf
    return Outcome(lost, stock, ordered)


def critical_ratio(margin: float, holding: float) -> float:
    """Share of weeks that should end without running out, if a leftover unit waits one more week."""
    return margin / (margin + holding * REVIEW)


def z_for(level: float) -> float:
    return NormalDist().inv_cdf(level)
