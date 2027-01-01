"""`forecaster run` downloads the data, trains every model, measures them and writes results/results.json."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import lightgbm as lgb
import numpy as np

from . import daily, orders
from .data import Panel, download, load
from .evaluate import (
    POLICIES,
    STOCK_TEST,
    STOCK_TUNE,
    TEST,
    VALIDATION,
    WEEKS,
    StockTest,
    daily_scores,
    examples,
    rolling_ten_days,
    stock_results,
)
from .features import Calendar, History

ORDER_SLICES = 4
PARTS = [f"daily:{origin}:{week}" for origin in (VALIDATION, TEST) for week in (1, 2, 3, 4)]
PARTS += [f"daily:{origin}:{week}" for origin in (STOCK_TUNE, STOCK_TEST) for week in (1, 2)]
PARTS += [f"order:{cutoff}:{k}" for cutoff in (STOCK_TUNE, STOCK_TEST) for k in range(ORDER_SLICES)]


class Run:
    def __init__(self, data: Path, work: Path):
        self.clock = time.time()
        self.work = work
        work.mkdir(parents=True, exist_ok=True)
        self.p: Panel = load(download(data)).with_days_ahead(orders.COVER)
        self.hist = History(self.p, 980)
        self.cal = Calendar(self.p)
        self.inputs = orders.OrderInputs(self.p, self.hist, self.cal)
        self.log("data ready")

    def log(self, message: str) -> None:
        print(f"[{time.time() - self.clock:6.0f}s] {message}", flush=True)

    def daily_model(self, origin: int, week: int) -> lgb.Booster:
        """Train one model, or reuse the saved one from an earlier step."""
        path = self.work / f"daily_{origin}_week{week}.txt"
        if not path.exists():
            daily.train(self.p, self.hist, self.cal, origin, week).save_model(path)
            self.log(f"trained daily model, week {week}, on sales up to day {origin}")
        return lgb.Booster(model_file=path)

    def order_models(self, cutoff: int, quantiles=orders.QUANTILES) -> dict[float, lgb.Booster]:
        paths = {q: self.work / f"order_{cutoff}_{q}.txt" for q in quantiles}
        missing = tuple(q for q, path in paths.items() if not path.exists())
        if missing:
            for q, model in orders.train(self.inputs, cutoff, missing).items():
                model.save_model(paths[q])
            self.log(f"trained order models {missing} on sales up to day {cutoff}")
        return {q: lgb.Booster(model_file=path) for q, path in paths.items()}

    def train_part(self, part: str) -> None:
        """One slice of the training, so that many machines can share it. See PARTS."""
        kind, cutoff, which = part.split(":")
        if kind == "daily":
            self.daily_model(int(cutoff), int(which))
        else:
            self.order_models(int(cutoff), orders.QUANTILES[int(which) :: ORDER_SLICES])

    def forecast(self, origin: int) -> np.ndarray:
        models = {w: self.daily_model(origin, w) for w in (1, 2, 3, 4)}
        return daily.predict(self.p, self.hist, self.cal, models, origin)

    def stock_test(self, start: int) -> StockTest:
        models = self.order_models(start)
        two_weeks = {w: self.daily_model(start, w) for w in (1, 2)}
        ten_days = rolling_ten_days(self.p, self.hist, self.cal, two_weeks, orders.order_days(start, WEEKS))
        test = StockTest(self.inputs, models, ten_days, start)
        self.log(f"simulated {WEEKS} weeks from day {start}")
        return test


def run(data: Path, work: Path, out: Path) -> dict:
    r = Run(data, work)
    p = r.p
    validation = daily_scores(p, r.forecast(VALIDATION), VALIDATION)
    r.log(f"validation score {validation['model']['wrmsse']:.4f}")
    tune, test = r.stock_test(STOCK_TUNE), r.stock_test(STOCK_TEST)
    forecast = r.forecast(TEST)
    scores = daily_scores(p, forecast, TEST)
    r.log(f"test score {scores['model']['wrmsse']:.4f}, last week {scores['last_week']['wrmsse']:.4f}")
    dials = {k: tune.best_dial(k) for k in POLICIES}
    result = {
        "series": p.n,
        "items": len(p.names["item"]),
        "stores": len(p.names["store"]),
        "rows": p.n * (TEST + 28),
        "test_dates": [str(p.dates[TEST]), str(p.dates[TEST + 27])],
        "stock_dates": [str(p.dates[STOCK_TEST]), str(p.dates[STOCK_TEST + 7 * WEEKS - 1])],
        "events": {str(p.dates[d]): p.event_names[p.event[d]] for d in range(TEST - 28, TEST + 28) if p.event[d]},
        "validation": {k: validation[k]["wrmsse"] for k in ("model", "last_week")},
        "daily": scores,
        "stock": stock_results(tune, test),
        "examples": examples(p, forecast, test, dials),
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, separators=(",", ":")) + "\n")
    r.log(f"wrote {out}")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(prog="forecaster", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    everything = sub.add_parser("run", help="download, train, measure")
    everything.add_argument("--out", type=Path, default=Path("results/results.json"))
    part = sub.add_parser("train", help="train one part only, to share the work between machines")
    part.add_argument("part", choices=PARTS)
    sub.add_parser("parts", help="list the parts as JSON")
    for cmd in (everything, part):
        cmd.add_argument("--data", type=Path, default=Path("data/raw/m5_daily.parquet"))
        cmd.add_argument("--work", type=Path, default=Path("work"), help="where trained models are kept")
    a = parser.parse_args()
    if a.command == "parts":
        print(json.dumps(PARTS))
    elif a.command == "train":
        Run(a.data, a.work).train_part(a.part)
    else:
        run(a.data, a.work, a.out)


if __name__ == "__main__":
    main()
