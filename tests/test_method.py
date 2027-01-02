"""The tests use made-up shops, where the right answer is known. No download is needed."""

import numpy as np
import pytest

from forecaster import daily, orders
from forecaster.data import synthetic
from forecaster.features import Calendar, History, daily_names, daily_rows, rolling_sum
from forecaster.metrics import GROUPS, wape, wrmsse


@pytest.fixture(scope="module")
def shop():
    return synthetic()


@pytest.fixture(scope="module")
def parts(shop):
    return shop, History(shop, 200), Calendar(shop)


def test_rolling_sum_matches_a_plain_loop():
    x = np.random.default_rng(1).poisson(3, (4, 50)).astype(np.float32)
    want = [[x[i, max(0, t - 6) : t + 1].sum() for t in range(50)] for i in range(4)]
    np.testing.assert_allclose(rolling_sum(x, 7), want, rtol=1e-5)


def test_a_perfect_forecast_scores_zero(shop):
    assert wrmsse(shop, shop.sales[:, 672:700], 672) == [0.0] * len(GROUPS)


def test_worst_level_of_wrmsse_by_hand(shop):
    """The store-item level, worked out one series at a time."""
    origin, guess = 672, np.ones((shop.n, 28))
    top = bottom = 0.0
    for i in range(shop.n):
        past = shop.sales[i, :origin]
        past_from_first_sale = past[np.flatnonzero(past)[0] :]
        scale = np.mean(np.diff(past_from_first_sale) ** 2)
        money = (past[-28:] * shop.price[i, origin - 28 : origin]).sum()
        top += money * np.sqrt(np.mean((shop.sales[i, origin : origin + 28] - 1) ** 2) / scale)
        bottom += money
    assert wrmsse(shop, guess, origin)[-1] == pytest.approx(top / bottom, rel=1e-5)


@pytest.mark.parametrize("gap", [7, 28])
def test_daily_inputs_never_see_sales_after_the_cut_off(shop, gap):
    """Scramble every sale after the cut-off. If any input changes, the forecast was cheating."""
    day, origin = 600, 600 - gap + 1
    spoiled = synthetic()
    spoiled.sales[:, origin:] = 999
    a = daily_rows(shop, History(shop, 200), Calendar(shop), np.array([day]), gap)
    b = daily_rows(spoiled, History(spoiled, 200), Calendar(spoiled), np.array([day]), gap)
    np.testing.assert_array_equal(a, b)
    assert a.shape == (shop.n, len(daily_names()))


def test_order_inputs_never_see_sales_after_the_order_night(shop):
    origin = 600
    spoiled = synthetic()
    spoiled.sales[:, origin:] = 999
    rows = [orders.OrderInputs(s, History(s, 200), Calendar(s)).rows(origin) for s in (shop, spoiled)]
    np.testing.assert_array_equal(*rows)
    assert rows[0].shape[1] == len(orders.OrderInputs.names)


def test_training_windows_end_before_the_cut_off(parts):
    """Scramble everything after the cut-off and train again: the model must not change."""
    shop, hist, cal = parts
    spoiled = synthetic()
    spoiled.sales[:, 600:] = 999
    a = orders.train(orders.OrderInputs(shop, hist, cal), 600, weeks=30, rounds=5)
    b = orders.train(orders.OrderInputs(spoiled, History(spoiled, 200), cal), 600, weeks=30, rounds=5)
    assert a[0.9].model_to_string() == b[0.9].model_to_string()


def test_daily_model_beats_last_week_on_shops_with_a_rhythm(parts):
    shop, hist, cal = parts
    small = {"num_leaves": 15, "min_data_in_leaf": 50}
    models = {w: daily.train(shop, hist, cal, 672, w, days=300, share=1.0, rounds=120, **small) for w in (1, 2, 3, 4)}
    forecast = daily.predict(shop, hist, cal, models, 672)
    actual = shop.sales[:, 672:700]
    same_as_last_week = np.tile(shop.sales[:, 665:672], 4)
    assert wape(actual, forecast) < 0.85 * wape(actual, same_as_last_week)
    assert np.mean(wrmsse(shop, forecast, 672)) < np.mean(wrmsse(shop, same_as_last_week, 672))


def test_order_targets_cover_demand_as_often_as_promised(parts):
    shop, hist, cal = parts
    inputs = orders.OrderInputs(shop, hist, cal)
    models = orders.train(inputs, 574, weeks=30, rounds=40)
    nights = orders.order_days(574, 16)
    target = orders.model_targets(inputs, models, nights)
    demand = np.stack([inputs.demand(o) for o in nights], axis=1)
    covered = [(demand <= t).mean() for t in target]
    assert (np.diff(covered) >= 0).all()
    assert covered[orders.QUANTILES.index(0.5)] == pytest.approx(0.5, abs=0.1)
    assert covered[orders.QUANTILES.index(0.9)] == pytest.approx(0.9, abs=0.06)


def test_simulation_by_hand():
    """One item selling 2 a day, always topped up to 20, never runs out and the arithmetic is checkable."""
    demand = np.full((1, 14), 2.0)
    out = orders.simulate(demand, np.array([[20.0, 20.0]]))
    # 20 on the shelf; after 7 days 6 are left, so 14 are ordered and arrive before day 11 opens.
    shelf = [18, 16, 14, 12, 10, 8, 6, 4, 2, 0, 12, 10, 8, 6]
    assert out.lost[0] == 0
    assert out.stock[0] == sum(shelf)
    assert out.ordered[0] == 34


def test_simulation_loses_sales_when_the_shelf_is_empty():
    out = orders.simulate(np.full((1, 7), 3.0), np.array([[10.0]]))
    assert out.lost[0] == 11  # 21 wanted, 10 stocked
    assert out.stock[0] == 7 + 4 + 1


def test_no_stock_appears_or_vanishes(shop):
    demand = shop.sales[:, 600:684]
    target = np.random.default_rng(0).uniform(0, 30, (shop.n, 12))
    out = orders.simulate(demand, target)
    sold = demand.sum(1) - out.lost
    assert (out.ordered >= sold - 1e-9).all()
    assert (out.lost >= 0).all() and (out.stock >= 0).all()


def test_dearer_stock_means_a_lower_service_level():
    assert orders.critical_ratio(0.25, 0.003) == pytest.approx(0.9225, abs=1e-3)
    assert orders.critical_ratio(0.25, 0.01) < orders.critical_ratio(0.25, 0.003)


def test_the_whole_run_from_start_to_finish(tmp_path, monkeypatch):
    """Every step on made-up shops with tiny models, so a broken step shows up here first."""
    from forecaster import cli

    monkeypatch.setattr(cli, "download", lambda path: path)
    monkeypatch.setattr(cli, "load", lambda path: synthetic(items=12, days=1969))
    monkeypatch.setitem(daily.PARAMS, "num_leaves", 4)
    monkeypatch.setitem(orders.PARAMS, "num_leaves", 4)
    monkeypatch.setattr(daily.train, "__defaults__", (100, 0.5, 5, 0))
    monkeypatch.setattr(orders.train, "__defaults__", (orders.QUANTILES, 20, 5, 0))
    cli.Run(tmp_path, tmp_path / "work").train_part("order:1885:1")
    result = cli.run(tmp_path, tmp_path / "work", tmp_path / "results.json")
    stock = result["stock"]
    assert stock["savings"]["last_week_plain"]["low"] <= stock["savings"]["last_week_plain"]["saving"]
    for name, policy in stock["policies"].items():
        assert policy["cost"] == pytest.approx(policy["lost_profit"] + policy["holding"], rel=1e-6), name
    for e in result["examples"]:
        assert len(e["forecast"]) == 28
        assert e["model_targets"] == sorted(e["model_targets"])
        assert e["model_targets"][orders.QUANTILES.index(stock["policies"]["model"]["dial"])] == e["targets"]["model"]
