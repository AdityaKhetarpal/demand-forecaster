# Demand Forecaster

**Daily sales forecasts for every item in every shop, turned into a weekly stock order. Tested on real Walmart sales.**

**Live site:** https://demand-forecaster-ak.vercel.app

[![CI](https://github.com/AdityaKhetarpal/demand-forecaster/actions/workflows/ci.yml/badge.svg)](https://github.com/AdityaKhetarpal/demand-forecaster/actions/workflows/ci.yml)

## Results

The forecast is scored on the final 28 days of the M5 competition (23 May to 19 June 2016) with the competition's own
formula. The stock orders are simulated for 12 weeks (28 March to 19 June 2016) in all ten shops.

<!-- results -->
| Method | Error score (WRMSSE), lower is better |
|---|---:|
| Same as last week | 0.847 |
| Best of 24 standard methods | 0.671 |
| 50th place | 0.576 |
| **This model** | 0.547 |
| Winner | 0.520 |

| Method | Profit lost | Holding cost | Total cost | Demand met | Days of stock held |
|---|---:|---:|---:|---:|---:|
| Same as last week | $444K | $199K | $643K | 85.0% | 5.8 |
| Last week plus a margin | $215K | $304K | $520K | 92.8% | 8.9 |
| Textbook safety stock | $140K | $298K | $439K | 95.0% | 8.7 |
| Daily forecast plus safety stock | $110K | $298K | $408K | 96.1% | 8.7 |
| This model | $104K | $294K | $398K | 96.3% | 8.6 |
<!-- /results -->

The costs assume 25% profit on each sale and a holding cost of 0.3% of the shelf price a day. The live site lets you change
both. Published scores come from the organisers' [Scores and Ranks.xlsx](https://github.com/Mcompetitions/M5-methods).

The score falls between the published 6th place (0.544) and 7th place (0.552). That is not the same as having competed: I
could read the winners' published lessons first.

## What I learned

- **Most of the saving comes from safety stock, not from machine learning.** Textbook safety stock alone does most of the
  work. The model adds a smaller saving on top.
- **A simpler version is nearly as good.** Adding textbook safety stock to the daily forecast comes within about 2% of the
  separate order model. In a real shop I would start with that.
- **Totals are easy and single items are hard.** About two in three items sell one a day or less in a given shop.
- **A test caught a mistake that looked fine.** The first order model trained on windows that started on a different weekday
  from the real orders, so its targets were met far less often than promised. Tests on made-up shops showed it.

## How it works

| Part | What it does |
|---|---|
| [`forecaster/data.py`](forecaster/data.py) | Downloads the data, checks it is the exact file, and makes shops up for the tests |
| [`forecaster/metrics.py`](forecaster/metrics.py) | The competition's error score. It matches the organisers' published "same as last week" score on all 12 levels |
| [`forecaster/features.py`](forecaster/features.py) | Model inputs, using only what was known when the forecast was made |
| [`forecaster/daily.py`](forecaster/daily.py) | Four LightGBM models, one for each week ahead |
| [`forecaster/orders.py`](forecaster/orders.py) | Quantile models for 10-day sales, the stock order, and the day-by-day shop simulation |
| [`forecaster/evaluate.py`](forecaster/evaluate.py) | Every comparison, with 95% ranges from redrawing items |

**Keeping the test honest.** The training settings were fixed before any result was seen. Each method, including the simple
ones, sets its safety margin on the 12 weeks before the test. The final days were scored once.

## Run it yourself

You need Python 3.11 or newer and 16 GB of memory.

```bash
pip install -e .
forecaster run                     # downloads 300 MB, trains 34 models, writes results/results.json
python scripts/build_site.py       # rebuilds the website and the tables above
```

One machine needs a few hours. The [Measure on the real data](.github/workflows/measure.yml) workflow shares the training
between 20 machines and takes about 25 minutes. The published numbers come from it.

To run the tests, which use made-up shops and need no download:

```bash
pip install -e ".[dev]"
pytest
```

## Limits

- The data records sales, not demand. If a shelf was empty in real life, the model saw a day with no interest.
- Profit, holding cost and the delivery schedule (one order a week, arriving on the fourth day) are assumptions.
- The simulation ignores pack sizes, shelf life and limits on shelf space.
- Prices, holidays and benefit days were known in advance, as the competition allowed.
- One test period in ten US shops in 2016.

## Data and licence

The data is from the [M5 competition](https://github.com/Mcompetitions/M5-methods) by the University of Nicosia, with sales
provided by Walmart. It is downloaded from a [public copy](https://huggingface.co/datasets/skforecast/m5_daily) of the
organisers' release and is meant for research and education. This repository holds only results and a sample of 36 items for
the website. My code is under the [MIT licence](LICENSE). The Barlow font is under the
[SIL Open Font License](web/fonts/OFL.txt).

> Makridakis, S., Spiliotis, E. and Assimakopoulos, V. (2022). M5 accuracy competition: Results, findings, and conclusions.
> *International Journal of Forecasting*, 38(4), 1346-1364.
