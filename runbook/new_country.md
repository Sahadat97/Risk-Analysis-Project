# Runbook: adding a country

A new country needs a config file and data. It must not need a code change. If it does, fix the code so the
setting lives in the config, and add a test.

## 1. Before you start

- [ ] Read the licence and terms of the new data source and record them in `DATA_SOURCES.md`.
- [ ] Put the raw files in `data/raw/`. Never edit them.

## 2. Write `config/<CC>.yaml` (copy `config/DE.yaml`)

| Key | What to change |
| --- | --- |
| `country`, `currency`, `market_name`, `output_dir` | The new market |
| `fuel_labels` | Every raw fuel label in the file, mapped to a standard label |
| `datasets.*.path`, `columns` | File location and standard name to raw column name |
| `cleaning` | Which rows are corrupt or implausible here. Inspect the data first, do not copy thresholds blindly |
| `checks.ranges`, `checks.dates` | Price, mileage, power and date limits in local terms |
| `modules.residual_value` | `snapshot_date` (when the listings were collected), `min_price`, `min_model_listings` |
| Other `modules` blocks | Include a block only if you have the data for that module. Delete the rest |

## 3. Run

```bash
python -m src.run --country <CC>
```

The first run stops with a list of missing columns or unmapped fuel labels if the config is wrong.

## 4. Checks that must pass

| Check | If it fails |
| --- | --- |
| Required columns, missing share | Fix the column mapping, or find out why values are missing |
| Ranges and dates | Look at the failing rows. Add a logged cleaning rule, or change the limit with a written reason |
| Fuel labels | Map the new label |
| Duplicates | Find out whether they are re-listings |
| Row count and distribution shift (price, mileage, vehicle age) against the last clean run | Confirm the change is real before accepting it |

No model runs while a check fails. To accept a confirmed change in the data, delete `reports/<CC>/last_run.json` and write down why.

## 5. Review and sign-off

| Step | Who | What they confirm |
| --- | --- | --- |
| Data | Data owner | Source, licence, `dq_log.csv`, cleaning rules |
| Model | Model owner | Back-test errors, segments with few listings, assumptions in the config |
| Risk | Risk reviewer (not the model owner) | Limits are stated next to the numbers; results make sense against local knowledge |

Fill in names when the process is used. This project has one author, so no independent review has taken place.

## 6. Comparing countries

Compare back-test error, value retained and error by segment. With a small sample, say that the comparison
shows whether the pipeline and models are stable, not what the market is worth.
