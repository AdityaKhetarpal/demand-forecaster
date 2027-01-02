"""Measure everything once, on days no model saw, and write one JSON file that the website and README read."""

from __future__ import annotations

import numpy as np

from . import daily, orders
from .data import Panel
from .features import Calendar, History
from .metrics import wape, wrmsse

TEST = 1941  # days known before the competition's final 28-day test
VALIDATION = 1913  # the 28 days before that, used to choose the daily model's settings
WEEKS = 12  # length of each stock simulation
STOCK_TEST = 1885  # the 12 weeks the stock results come from
STOCK_TUNE = STOCK_TEST - 7 * WEEKS  # the 12 weeks before, used to set every policy's safety dial

MARGIN = 0.25  # assumed profit on a sale, as a share of the shelf price
HOLDING = 0.003  # assumed cost of holding stock for a day, as a share of the shelf price

POLICIES = ("last_week", "textbook", "forecast", "model")
DIALS = {
    "last_week": orders.MARGINS,
    "textbook": orders.ZS,
    "forecast": orders.ZS,
    "model": orders.QUANTILES,
}


def same_as_last_week(p: Panel, origin: int, horizon: int = 28) -> np.ndarray:
    return np.tile(p.sales[:, origin - 7 : origin], horizon // 7)


def daily_scores(p: Panel, forecast: np.ndarray, origin: int) -> dict:
    actual = p.sales[:, origin : origin + 28]
    guess = same_as_last_week(p, origin)
    out = {}
    for name, f in (("model", forecast), ("last_week", guess)):
        levels = wrmsse(p, f, origin)
        out[name] = {
            "wrmsse": float(np.mean(levels)),
            "levels": levels,
            "wape": wape(actual, f),
            "wape_by_week": [wape(actual[:, w : w + 7], f[:, w : w + 7]) for w in range(0, 28, 7)],
            "wape_by_category": {
                c: wape(actual[p.codes["cat"] == i], f[p.codes["cat"] == i]) for i, c in enumerate(p.names["cat"])
            },
            "bias": float(f.sum() / actual.sum() - 1),
            "total_by_day": np.round(f.sum(0)).tolist(),
        }
    out["actual_by_day"] = actual.sum(0).tolist()
    return out


def rolling_ten_days(p: Panel, hist: History, cal: Calendar, models: dict, origins: np.ndarray) -> np.ndarray:
    return np.stack(
        [daily.predict(p, hist, cal, models, int(o), orders.COVER).sum(1) for o in origins],
        axis=1,
    )


class StockTest:
    """Every policy at every dial setting, over one 12-week period."""

    def __init__(self, inputs: orders.OrderInputs, models: dict, ten_days: np.ndarray, start: int):
        p = inputs.p
        self.p, self.start = p, start
        self.nights = orders.order_days(start, WEEKS)
        days = slice(start, start + 7 * WEEKS)
        self.demand = p.sales[:, days]
        seen = ~np.isnan(p.price[:, days])
        self.price = np.nan_to_num(p.price[:, days]).sum(1) / np.maximum(seen.sum(1), 1)
        self.targets = {
            "last_week": orders.last_week_targets(p, self.nights),
            "textbook": orders.textbook_targets(p, self.nights),
            "forecast": orders.textbook_targets(p, self.nights, ten_days),
            "model": orders.model_targets(inputs, models, self.nights),
        }
        self.outcomes = {k: [orders.simulate(self.demand, t) for t in v] for k, v in self.targets.items()}

    def money(self, policy: str, i: int) -> tuple[np.ndarray, np.ndarray]:
        """Shelf value of lost sales, and of stock held overnight, per series."""
        o = self.outcomes[policy][i]
        return o.lost * self.price, o.stock * self.price

    def cost(self, policy: str, i: int, margin: float = MARGIN, holding: float = HOLDING) -> np.ndarray:
        lost, stock = self.money(policy, i)
        return margin * lost + holding * stock

    def best_dial(self, policy: str, margin: float = MARGIN, holding: float = HOLDING) -> int:
        return int(np.argmin([self.cost(policy, i, margin, holding).sum() for i in range(len(DIALS[policy]))]))

    def grid(self) -> dict:
        """Totals by category, so the website can price any pair of costs without the raw data."""
        cat = self.p.codes["cat"]
        out = {}
        for policy in POLICIES:
            rows = [self.money(policy, i) for i in range(len(DIALS[policy]))]
            out[policy] = {
                "lost": [[round(float(x)) for x in np.bincount(cat, r[0])] for r in rows],
                "stock": [[round(float(x)) for x in np.bincount(cat, r[1])] for r in rows],
            }
        return out


def saving_range(items: np.ndarray, base: np.ndarray, new: np.ndarray, draws: int = 2000, seed: int = 0) -> dict:
    """Saving from `new` against `base`, with a 95% range from redrawing whole items (all their stores together)."""
    a, b = np.bincount(items, base), np.bincount(items, new)
    rng = np.random.default_rng(seed)
    shares = []
    for _ in range(draws):
        w = np.bincount(rng.integers(0, len(a), len(a)), minlength=len(a))
        shares.append(1 - (w @ b) / (w @ a))
    low, high = np.quantile(shares, (0.025, 0.975))
    return {"saving": float(1 - b.sum() / a.sum()), "low": float(low), "high": float(high)}


def stock_results(tune: StockTest, test: StockTest) -> dict:
    p = test.p
    sold = float((test.demand.sum(1) * test.price).sum())
    chosen, costs = {}, {}
    plain = orders.MARGINS.index(1.0)
    rows = [("last_week_plain", "last_week", plain)]
    rows += [(k, k, tune.best_dial(k)) for k in POLICIES]
    for name, policy, i in rows:
        lost, stock = test.money(policy, i)
        o = test.outcomes[policy][i]
        costs[name] = test.cost(policy, i)
        chosen[name] = {
            "dial": DIALS[policy][i],
            "lost_profit": float(MARGIN * lost.sum()),
            "holding": float(HOLDING * stock.sum()),
            "cost": float(costs[name].sum()),
            "fill_rate": float(1 - o.lost.sum() / test.demand.sum()),
            "stock_value": float(stock.sum() / (7 * WEEKS)),
            "days_of_stock": float(stock.sum() / sold),
        }
    items = p.codes["item"]
    return {
        "margin": MARGIN,
        "holding": HOLDING,
        "sales_value": sold,
        "policies": chosen,
        "savings": {k: saving_range(items, costs[k], costs["model"]) for k in costs if k != "model"},
        "dials": {k: list(v) for k, v in DIALS.items()},
        "categories": p.names["cat"],
        "tune": tune.grid(),
        "test": test.grid(),
        "coverage": coverage(test),
    }


def coverage(test: StockTest) -> list[dict]:
    """How often 10-day demand stayed within the model's target, against how often it promised to."""
    p, out = test.p, []
    nights = test.nights[test.nights + orders.COVER <= test.start + 7 * WEEKS]
    demand = np.stack([p.sales[:, o : o + orders.COVER].sum(1) for o in nights], axis=1)
    for q, t in zip(orders.QUANTILES, test.targets["model"], strict=True):
        out.append({"promised": q, "kept": float((demand <= np.floor(t[:, : len(nights)] + 0.5)).mean())})
    return out


def examples(p: Panel, forecast: np.ndarray, test: StockTest, dials: dict, per_group: int = 4, seed: int = 7) -> list:
    """A small random sample for the website: in each category, some slow, medium and fast sellers."""
    rng = np.random.default_rng(seed)
    rate = p.sales[:, TEST - 56 : TEST].mean(1)
    night = int(np.flatnonzero(test.nights == TEST)[0])
    out = []
    for c, cat in enumerate(p.names["cat"]):
        for speed, low, high in (("slow", 0.1, 0.7), ("medium", 0.7, 3), ("fast", 3, 1e9)):
            pool = np.flatnonzero((p.codes["cat"] == c) & (rate >= low) & (rate < high))
            for i in sorted(rng.choice(pool, min(per_group, len(pool)), replace=False)):
                item, store = p.label(i)
                out.append(
                    {
                        "item": item,
                        "store": store,
                        "category": cat,
                        "speed": speed,
                        "price": round(float(p.price[i, TEST - 1]), 2),
                        "before": p.sales[i, TEST - 28 : TEST].astype(int).tolist(),
                        "actual": p.sales[i, TEST : TEST + 28].astype(int).tolist(),
                        "forecast": np.round(forecast[i], 2).tolist(),
                        "targets": {k: int(np.floor(test.targets[k][dials[k], i, night] + 0.5)) for k in POLICIES},
                        # The model's target at every dial, so the website can change the costs.
                        "model_targets": [int(np.floor(t[i, night] + 0.5)) for t in test.targets["model"]],
                        "ten_days": int(p.sales[i, TEST : TEST + orders.COVER].sum()),
                    }
                )
    return out
