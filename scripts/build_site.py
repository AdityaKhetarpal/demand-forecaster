"""Build web/index.html and the README's results from results/results.json. Edit site/ and this file, never web/index.html."""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
R = json.loads((ROOT / "results/results.json").read_text())
DAILY, STOCK = R["daily"], R["stock"]

# From the organisers' "Scores and Ranks.xlsx", https://github.com/Mcompetitions/M5-methods
PUBLISHED = {"Best of 24 standard methods": 0.671, "50th place": 0.576, "Winner": 0.520}

NAMES = {
    "last_week_plain": "Same as last week",
    "last_week": "Last week plus a margin",
    "textbook": "Textbook safety stock",
    "forecast": "Daily forecast plus safety stock",
    "model": "This model",
}
CATEGORIES = {"FOODS": "Food", "HOBBIES": "Hobbies", "HOUSEHOLD": "Household"}


def pct(x: float, d: int = 0) -> str:
    return f"{100 * x:.{d}f}%"


def money(x: float) -> str:
    return f"${x / 1000:,.0f}K"


def day(text: str) -> str:
    d = date.fromisoformat(text)
    return f"{d.day} {d:%B %Y}"


def saving(name: str) -> str:
    return pct(STOCK["savings"][name]["saving"])


def saving_range(name: str) -> str:
    s = STOCK["savings"][name]
    return f"{pct(s['low'])} to {pct(s['high'])}"


SCORE, LAST = DAILY["model"]["wrmsse"], DAILY["last_week"]["wrmsse"]
POLICY = STOCK["policies"]


def score_bars() -> str:
    rows = [("Same as last week", LAST), *PUBLISHED.items(), ("This model", SCORE)]
    rows.sort(key=lambda r: -r[1])
    out = []
    for name, v in rows:
        mine = ' class="mine"' if name == "This model" else ""
        out.append(
            f'<li{mine}><div class="row">{name}<b>{v:.3f}</b></div>'
            f'<div class="track"><span style="width:{100 * v / rows[0][1]:.1f}%"></span></div></li>'
        )
    return "".join(out)


def table(head: list[str], rows: list[list[str]], mine: str = "", cls: str = "") -> str:
    top = "".join(f'<th scope="col">{h}</th>' for h in head)
    body = ""
    for r in rows:
        cells = "".join(f'<td data-name="{h}">{c}</td>' for h, c in zip(head[1:], r[1:], strict=True))
        body += f'<tr{" class=mine" if r[0] == mine else ""}><th scope="row">{r[0]}</th>{cells}</tr>'
    return f'<table class="{cls}"><thead><tr>{top}</tr></thead><tbody>{body}</tbody></table>'


def wape_table() -> str:
    m, w = DAILY["model"], DAILY["last_week"]
    rows = [[CATEGORIES[c], pct(w["wape_by_category"][c]), pct(m["wape_by_category"][c])] for c in CATEGORIES]
    rows += [[f"Week {i + 1}", pct(w["wape_by_week"][i]), pct(m["wape_by_week"][i])] for i in range(4)]
    rows += [["Everything", pct(w["wape"]), pct(m["wape"])]]
    return table(["", "Last week repeated", "This model"], rows, mine="Everything")


def stock_rows() -> list[list[str]]:
    out = []
    for k, name in NAMES.items():
        p = POLICY[k]
        out.append(
            [
                name,
                money(p["lost_profit"]),
                money(p["holding"]),
                money(p["cost"]),
                pct(p["fill_rate"], 1),
                f"{p['days_of_stock']:.1f}",
            ]
        )
    return out


STOCK_HEAD = ["Method", "Profit lost", "Holding cost", "Total cost", "Demand met", "Days of stock held"]


def notes(items: list[tuple[str, str]]) -> str:
    return "".join(f"<div><h3>{h}</h3><p>{t}</p></div>" for h, t in items)


TOTAL_MISS = {
    k: sum(abs(a - f) for a, f in zip(DAILY["actual_by_day"], DAILY[k]["total_by_day"], strict=True))
    / sum(DAILY["actual_by_day"])
    for k in ("model", "last_week")
}
PLAIN_COST = POLICY["last_week_plain"]["cost"]
TEXTBOOK_STEP = pct(1 - POLICY["textbook"]["cost"] / PLAIN_COST)
REPO = "https://github.com/AdityaKhetarpal/demand-forecaster"

WORDS = {
    "description": f"Daily sales forecasts for 30,490 item and shop pairs, turned into a weekly stock order. "
    f"{saving('last_week_plain')} cheaper than ordering the same as last week in a 12-week simulation on real Walmart sales.",
    "lede": f"Pick an item and say what is on the shelf. The model weighs empty shelves against unsold stock. On real "
    f"Walmart sales, its orders cost {saving('last_week_plain')} less than ordering the same as last week.",
    "sample_note": f"A random sample of {len(R['examples'])} of the 30,490 item and shop pairs. The order is placed for "
    f"{day(R['test_dates'][0])}, and the models had seen nothing from that day on. The truck comes on "
    f"the fourth day and the next one a week later. The data hides product names.",
    "forecast_head": "The forecast makes a third less error than repeating last week",
    "forecast_text": f"The data comes from the M5 forecasting competition, so I scored the model on the same 28 final days, "
    f"{day(R['test_dates'][0])} to {day(R['test_dates'][1])}, and with the same formula. Its score of {SCORE:.3f} falls "
    f"between the published 6th place (0.544) and 7th place (0.552). The competitors did not have their rivals' "
    f"published lessons to learn from, and I did.",
    "score_note": "WRMSSE, the competition's formula. It checks single items, whole shops and everything in between, and "
    "counts items that earn more money for more.",
    "stock_head": f"Better orders cost {saving('last_week_plain')} less than last week's",
    "stock_text": f"I ran all ten shops day by day for 12 weeks, {day(R['stock_dates'][0])} to {day(R['stock_dates'][1])}, "
    f"with one order a week. Too little stock loses the profit on a sale. Too much ties up money and space. "
    f"Every method set its safety margin on the 12 weeks before.",
    "method": notes(
        [
            (
                "1. Forecast each day",
                "Four LightGBM models, one for each week ahead, predict daily sales from past sales, prices, holidays and "
                "food benefit days. No forecast is built on another forecast.",
            ),
            (
                "2. Choose the stock target",
                "An order has to last 10 days, until the next truck. A second set of models predicts high but realistic "
                "10-day sales, such as the level that 90% of cases stay under.",
            ),
            (
                "3. Suggest the order",
                "The order is the target minus what is on the shelf or on the truck. The dearer it is to run out, the "
                "higher the target.",
            ),
            (
                "4. Test on days it never saw",
                "The models train only on sales before the test starts. Automated tests scramble every later sale and "
                "check that the inputs do not change.",
            ),
        ]
    ),
    "learned": notes(
        [
            (
                "Most of the saving comes from safety stock, not from machine learning",
                f"Textbook safety stock alone costs {TEXTBOOK_STEP} less than repeating last week. The model then saves "
                f"another {saving('textbook')} on top of the textbook method (95% range: {saving_range('textbook')}).",
            ),
            (
                "A simpler version is nearly as good",
                f"Adding textbook safety stock to the daily forecast comes within {saving('forecast')} of the separate "
                f"order model. In a real shop I would start with the simpler one.",
            ),
            (
                "Totals are easy and single items are hard",
                f"For all ten shops together, the daily forecast misses by {pct(TOTAL_MISS['model'], 1)}. For one item in "
                f"one shop it misses by {pct(DAILY['model']['wape'])} of sales, because about two in three items sell one a day or less.",
            ),
            (
                "A test caught a mistake that looked fine",
                "My first order model trained on windows that started on a different weekday from the real orders. "
                "Its targets were met far less often than promised on made-up shops, so I found it before using real data.",
            ),
        ]
    ),
    "limits": "".join(
        f"<li>{x}</li>"
        for x in (
            "The data records sales, not demand. If a shelf was empty in real life, the model saw a day with no interest.",
            "Profit and holding costs are my assumptions, and so is a truck that arrives on the fourth day after each order.",
            "The simulation ignores pack sizes, shelf life and limits on shelf space.",
            "Prices, holidays and benefit days were known in advance, as the competition allowed.",
            "This is one test period in ten US shops in 2016. Another country or season could give different results.",
        )
    ),
    "data_note": 'Data: the <a href="https://github.com/Mcompetitions/M5-methods">M5 competition</a> by the University of '
    "Nicosia, with sales from Walmart. Used here for education. The full data is not copied into this project.",
}


def page_data() -> dict:
    ex = R["examples"]
    # Open on the fast seller with the middling forecast: neither the best nor the worst of them.
    fast = [i for i, e in enumerate(ex) if e["speed"] == "fast"]
    fast.sort(
        key=lambda i: (
            sum(abs(a - f) for a, f in zip(ex[i]["actual"], ex[i]["forecast"], strict=True)) / sum(ex[i]["actual"])
        )
    )
    first = fast[len(fast) // 2]
    at = STOCK["dials"]["model"].index(POLICY["model"]["dial"])
    assert all(e["model_targets"][at] == e["targets"]["model"] for e in ex)
    return {
        "test_dates": R["test_dates"],
        "examples": ex,
        "first": first,
        "total": {
            "actual": DAILY["actual_by_day"],
            "model": DAILY["model"]["total_by_day"],
            "last_week": DAILY["last_week"]["total_by_day"],
        },
        "stock": {k: STOCK[k] for k in ("dials", "tune", "test")},
    }


def main() -> None:
    fill = {
        **WORDS,
        "css": (ROOT / "site/style.css").read_text().strip(),
        "js": (ROOT / "site/app.js").read_text().strip(),
        "data": json.dumps(page_data(), separators=(",", ":")).replace("</", "<\\/"),
        "score_bars": score_bars(),
        "wape_table": wape_table(),
        "stock_table": table(STOCK_HEAD, stock_rows(), mine="This model", cls="cards"),
    }
    html = re.sub(r"\{\{(\w+)\}\}", lambda m: fill[m[1]], (ROOT / "site/template.html").read_text())
    (ROOT / "web/index.html").write_text(html)

    scores = [["Same as last week", LAST], *map(list, PUBLISHED.items()), ["**This model**", SCORE]]
    scores.sort(key=lambda r: -r[1])
    md = "| Method | Error score (WRMSSE), lower is better |\n|---|---:|\n"
    md += "".join(f"| {n} | {v:.3f} |\n" for n, v in scores)
    md += "\n| " + " | ".join(STOCK_HEAD) + " |\n|---|" + "---:|" * 5 + "\n"
    md += "".join("| " + " | ".join(r) + " |\n" for r in stock_rows())
    readme = ROOT / "README.md"
    text = re.sub(
        r"(<!-- results -->\n).*?(<!-- /results -->)", lambda m: m[1] + md + m[2], readme.read_text(), flags=re.S
    )
    readme.write_text(text)


if __name__ == "__main__":
    main()
