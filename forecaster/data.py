"""Load the M5 sales table, or make a small synthetic one with the same shape.

Everything downstream works on a `Panel`: one row per item in a store, one column per day.
Day numbers follow the competition, so column 0 is d_1 and column 1940 is d_1941.
"""

from __future__ import annotations

import hashlib
import urllib.request
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np

URL = "https://huggingface.co/datasets/skforecast/m5_daily/resolve/main/m5_daily.parquet"
SHA256 = "43928a573ba2456c0f93a9545c6ee457d9f400cf772cf2464d6ea1639bcf6025"

LEVELS = ("item", "dept", "cat", "store", "state")


@dataclass
class Panel:
    sales: np.ndarray  # [series, day] units sold
    price: np.ndarray  # [series, day] shelf price, NaN while the item is not on sale
    codes: dict[str, np.ndarray]  # level name -> integer code per series
    names: dict[str, list[str]]  # level name -> label for each code
    dates: np.ndarray  # [day] datetime64[D]
    snap: np.ndarray  # [series, day] 1 if food benefits could be spent in that state that day
    event: np.ndarray  # [day] event code, 0 = none
    event_type: np.ndarray  # [day] event type code, 0 = none
    event_names: list[str]

    @property
    def n(self) -> int:
        return self.sales.shape[0]

    @property
    def days(self) -> int:
        return self.sales.shape[1]

    def with_days_ahead(self, extra: int) -> Panel:
        """Add a few blank days at the end, so the last order can look past the end of the data.

        Prices stay as they were. No event or benefit day falls in the days that follow (20 to 22 June 2016).
        """

        def pad(x: np.ndarray, fill: float = 0) -> np.ndarray:
            shape = (*x.shape[:-1], extra)
            return np.concatenate([x, np.full(shape, fill, x.dtype)], axis=-1)

        price = pad(self.price)
        price[:, self.days :] = self.price[:, -1:]
        return replace(
            self,
            sales=pad(self.sales),
            price=price,
            snap=pad(self.snap),
            event=pad(self.event),
            event_type=pad(self.event_type),
            dates=np.append(self.dates, self.dates[-1] + np.arange(1, extra + 1)),
        )

    def label(self, i: int) -> tuple[str, str]:
        return self.names["item"][self.codes["item"][i]], self.names["store"][self.codes["store"][i]]


def download(path: Path) -> Path:
    """Fetch the file once and refuse it if it is not the exact file the results were made from."""
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix(".part")
        urllib.request.urlretrieve(URL, part)
        part.rename(path)
    digest = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1 << 22):
            digest.update(chunk)
    if digest.hexdigest() != SHA256:
        raise ValueError(f"{path} is not the expected file (sha256 {digest.hexdigest()})")
    return path


def _encode(values: list[str | None]) -> tuple[np.ndarray, list[str]]:
    names = ["none"] + sorted({v for v in values if v})
    index = {name: i for i, name in enumerate(names)}
    return np.array([index[v or "none"] for v in values], dtype=np.int16), names


def load(path: Path) -> Panel:
    import pyarrow.parquet as pq

    def column(name: str):
        return pq.read_table(path, columns=[name]).column(0).combine_chunks()

    dates = column("datetime").to_numpy().astype("datetime64[D]")
    n = int((dates == dates[0]).sum())
    days = len(dates) // n
    if n * days != len(dates) or not (dates.reshape(days, n) == dates[::n, None]).all():
        raise ValueError("Expected one row per series for every day, sorted by day")

    def grid(name: str, dtype) -> np.ndarray:
        return np.ascontiguousarray(column(name).to_numpy(zero_copy_only=False).reshape(days, n).T, dtype)

    codes, names = {}, {}
    for level in LEVELS:
        col = column(f"{level}_id")
        labels = col.dictionary.to_pylist()
        codes[level] = col.indices.to_numpy(zero_copy_only=False).reshape(days, n)[0].astype(np.int32)
        names[level] = labels

    states = [names["state"][c] for c in codes["state"]]
    snap = np.zeros((n, days), dtype=np.int8)
    for state in set(states):
        flag = column(f"snap_{state}").to_numpy(zero_copy_only=False)[::n]
        snap[np.array(states) == state] = flag

    event, event_names = _encode(column("event_name_1").to_pylist()[::n])
    event_type, _ = _encode(column("event_type_1").to_pylist()[::n])
    return Panel(
        sales=grid("sales", np.float32),
        price=grid("sell_price", np.float32),
        codes=codes,
        names=names,
        dates=dates[::n],
        snap=snap,
        event=event,
        event_type=event_type,
        event_names=event_names,
    )


def synthetic(items: int = 30, days: int = 700, seed: int = 0) -> Panel:
    """Made-up shops with a weekly rhythm, price cuts and a known demand rate. For tests only."""
    rng = np.random.default_rng(seed)
    stores = ["AA_1", "AA_2", "BB_1"]
    n = items * len(stores)
    item = np.repeat(np.arange(items), len(stores)).astype(np.int32)
    store = np.tile(np.arange(len(stores)), items).astype(np.int32)
    dept = (item % 4).astype(np.int32)
    dates = np.datetime64("2014-01-04") + np.arange(days)
    dow = np.arange(days) % 7
    base = np.exp(rng.normal(0.5, 1.0, items))[item] * np.array([1.0, 1.4, 0.7])[store]
    week = np.array([1.6, 1.5, 0.9, 0.7, 0.7, 0.8, 1.2])[dow]
    price = np.round(np.exp(rng.normal(1.2, 0.5, items)), 2)[item][:, None] * np.ones((1, days))
    cut = np.repeat(rng.random((n, days // 7 + 1)) < 0.08, 7, axis=1)[:, :days]
    price = np.where(cut, price * 0.8, price)
    event = (rng.random(days) < 0.03).astype(np.int16)
    rate = base[:, None] * week * np.where(cut, 1.8, 1.0) * np.where(event, 1.3, 1.0)
    sales = rng.poisson(rate).astype(np.float32)
    return Panel(
        sales=sales,
        price=price.astype(np.float32),
        codes={"item": item, "dept": dept, "cat": dept // 2, "store": store, "state": store // 2},
        names={
            "item": [f"ITEM_{i:03d}" for i in range(items)],
            "dept": ["FOODS_1", "FOODS_2", "HOME_1", "HOME_2"],
            "cat": ["FOODS", "HOME"],
            "store": stores,
            "state": ["AA", "BB"],
        },
        dates=dates,
        snap=np.zeros((n, days), dtype=np.int8),
        event=event,
        event_type=event,
        event_names=["none", "Festival"],
    )
