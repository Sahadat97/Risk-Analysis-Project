# FleetRisk Lab

A risk analytics toolkit for a used-car and fleet portfolio: residual value, service risk,
self-funded insurance and electric versus combustion vehicles, run from one configuration file
per country.

This is a personal portfolio project built **only on public data**. It demonstrates method;
none of the figures is an estimate for a real lessor's portfolio.

## Results

Germany configuration (`config/DE.yaml`). Read each result with its limit.

| Question | Result | Limit |
| --- | --- | --- |
| How accurately can a used car's price be predicted? | Median error 8.9% on unseen listings (gradient boosting), 12.8% on unseen models | Asking prices from one snapshot; no test over time |
| What is the residual value risk at 36 months? | Expected shortfall against contract value 5.2%; average of the worst 5% of outcomes 12.2% | Simulated, and the tail rests on two assumed market shocks |
| Which models score high on both defects and value loss? | VW Golf, BMW 3 Series, VW Tiguan, Hyundai Tucson | US self-reported complaints; a rank, not a failure rate |
| What does self-funding 5,000 vehicles cost? | Expected EUR 0.80m to 1.29m a year; 99th percentile EUR 4.65m to 5.20m | French private motor liability data, used to show the method |
| Do electric cars lose value faster? | Value kept from 6 months to 3 years: electric 71%, petrol 77% | Same model and power, but different cars at different ages |

Full findings with caveats are in `reports/DE/summary.md`.

## Dashboard

**[Open the dashboard → http://localhost:8501](http://localhost:8501)**

Explore the results yourself: pick a make, fuel type or vehicle age and see how asking prices and
value ranges change, then look through service risk, insurance loss and the electric versus
combustion comparison.

The link works only on your own computer while the dashboard is running. There is no hosted
version, because the data is not included in this repository. After following
[Getting started](#getting-started) and running every module, start it with:

```bash
streamlit run dashboard/app.py --server.address localhost
```

## Modules

| # | Module | What it does |
| --- | --- | --- |
| 1 | Residual value | Cleans listings, compares regression with gradient boosting, gives a 36-month value range, simulates portfolio loss |
| 2 | Service and maintenance | Loads NHTSA complaints and recalls, compares models and components, builds a watch list |
| 3 | Self-funded insurance | Poisson claim frequency and Gamma severity, calibration, fleet loss simulation, frequency model repeated in R |
| 4 | Electric versus combustion | Value loss by fuel type and complaint themes by powertrain |
| 5 | Country rollout | One config per country, data checks before any model, one run command, [runbook](runbook/new_country.md) |

## Getting started

Needs Python 3.10 or newer. R is optional and only used to repeat the Module 3 frequency model.

```bash
make setup
source .venv/bin/activate
make test
```

The data is not included. Download the files listed below into `data/raw/`:

| File in `data/raw/` | Source |
| --- | --- |
| `germany_used_cars.csv` | Kaggle, `wspirat/germany-used-cars-dataset-2023` |
| `freMTPL2freq.csv`, `freMTPL2sev.csv` | Hugging Face `mabilton/fremtpl2`, or OpenML |

Then fetch the NHTSA files (once, about 400 MB):

```bash
python -m src.modules.service_risk.fetch
```

## Running it

Check the data and run every module (several minutes):

```bash
python -m src.run --country DE
```

Build the workbook, report, slides and Power BI tables:

```bash
python -m src.deliverables.build --country DE
```

Open the dashboard on this computer only:

```bash
streamlit run dashboard/app.py --server.address localhost
```

If a check fails, no model runs; see `reports/DE/data_checks.md`. A single module can be run on
its own with `python -m src.modules.<name>.run --country DE`, where `<name>` is
`residual_value`, `service_risk`, `insurance` or `powertrain`.

## Outputs

The deliverables are not stored in the repository; the build command above creates them.

| Path | Holds |
| --- | --- |
| `reports/DE/summary.md` | Check status and the findings of every module |
| `reports/DE/<module>/` | Results, tables, charts and cleaning log for one module |

## Project layout

| Folder | Holds |
| --- | --- |
| `config/` | One YAML file per country: paths, column names, fuel labels, rules, check limits, module settings |
| `src/pipeline/` | Config and data loading, validation, data quality log |
| `src/modules/` | One package per risk module |
| `dashboard/` | Streamlit app |
| `tests/` | pytest suite, with a GitHub Actions workflow in `.github/` |
| `runbook/` | How to add a country |

Raw files are never changed; cleaned tables go to `data/clean/`. The code holds no country
names, and a test enforces this.

## Limits

- Listings show asking prices, not sale prices, and carry no listing date or new-car list price.
- Complaint data has no sales volume, fleet size or repair cost.
- Claims data is French private motor liability, not fleet damage cover, and 27% of reported
  claims have no amount.
- The three datasets describe different markets and cannot be combined into one portfolio loss.
- Country rollout is tested end to end on a synthetic second market only. No second real
  dataset has been used, and no independent review has taken place.

## Not included

- Running cost, CO2, range and charge time (FuelEconomy.gov was down for maintenance).
- Registration shares by country (no bulk download confirmed).
- SAS, real European maintenance costs, real lease residual outcomes.

## Data and licences

Sources, access and licence status are in [DATA_SOURCES.md](DATA_SOURCES.md). **The licence
terms have not been confirmed.** The used-car file is scraped site data: do not redistribute
it, and check the terms before publishing data or results.
