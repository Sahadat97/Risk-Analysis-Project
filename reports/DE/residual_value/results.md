# Module 1: residual value (DE)

Asking prices from one scrape of German listings, read as a snapshot dated 2023-06-30 (an assumption). Not sale prices, no new-car list price, no listing date.

## Findings (finding, number, caveat)

1. **Prediction accuracy.** Gradient boosting predicts an unseen listing's asking price with a median error of 8.9% (regression: 13.7%), tested on 48,083 random hold-out listings. *Caveat:* 3.9% of hold-out listings have a same-description twin in the training data (the duplicate rule only removes exact copies), so the figure is slightly optimistic.
2. **New vehicle models are harder.** On vehicle models never seen in training, median error rises to 12.8% (boosting) and 19.5% (regression, which pools unseen models by make). *Caveat:* no time-based split is possible because the file has no listing date, so drift over time is untested.
3. **Value retained at age 36 to 47 months** (median asking price vs the youngest listings, under 12 months, of the same fuel type; only fuel types with at least 200 listings in both age groups): diesel 59.0% (n=8333), electric 51.3% (n=566), hybrid 88.8% (n=1483), petrol 74.7% (n=12451). *Caveat:* compares different cars at different ages (a cross-section), not one car over time; the youngest listings are not the new-car price, so retention is relative to a one-year-old market.
4. **Value range at 36 months.** The 10th to 90th percentile models cover 77.7% of hold-out listings (target 80%; 11.3% fall below the 10th, 11.0% above the 90th). Ranges for 215 vehicle models are in `value_range_36m.csv`; for single models with 30+ listings near that age the median forecast is 1.01x the actual median of those listings (80% of models between 0.93x and 1.07x, n=135). *Caveat:* 37 of the 215 ranges are pooled '<make> | other' groups (flagged `pooled`) whose single typical vehicle is not one real car, so treat those as indicative only. The range is the spread of asking prices, not of what cars sell for.
5. **Portfolio risk** (5,000 simulated vehicles, 10,000 simulated outcomes, contract residual value = median forecast): expected loss (mean shortfall of actual value below contract value) 5.2% of contract value, 95th percentile loss 10.4%, expected shortfall at 95% (average of the worst 5% of outcomes) 12.2%. *Caveat:* even with no shocks the expected loss is positive, because a median residual value is missed about half the time. 1.1% of simulated vehicles are models with under 20 listings near the horizon age (mostly new models), whose forecast is extrapolated. The tail depends on two **assumed** shocks (market 0.05, fuel type 0.05, in log-price terms) because the data cannot measure market-wide moves. Without them the tail is much smaller, see the sensitivity table.

## Segments driving the tail (worst 5% of outcomes)

Read with care: the market and fuel shocks are assumed equal for every fuel type, so differences between fuel types here come only from the spread of model errors, not from measured market risk.

By fuel type:

| segment | share_of_tail_loss | share_of_rv |
| --- | --- | --- |
| petrol | 59.8% | 55.3% |
| diesel | 18.3% | 19.6% |
| hybrid | 13.7% | 15.3% |
| electric | 7.4% | 8.7% |
| lpg | 0.7% | 0.9% |
| other | 0.1% | 0.1% |
| unknown | 0.0% | 0.0% |
| cng | 0.0% | 0.0% |

Largest makes:

| segment | share_of_tail_loss | share_of_rv |
| --- | --- | --- |
| volkswagen | 8.4% | 8.5% |
| audi | 8.3% | 8.2% |
| mercedes-benz | 7.4% | 7.5% |
| skoda | 6.6% | 6.4% |
| toyota | 6.3% | 6.7% |
| ford | 5.3% | 5.5% |
| land-rover | 4.5% | 4.6% |
| seat | 4.5% | 4.3% |

## Sensitivity (2,000 outcomes each)

| sigma_market | sigma_fuel | rv_uplift | expected_loss_pct_rv | p95_loss_pct_rv |
| --- | --- | --- | --- | --- |
| 0.0 | 0.0 | 0.0 | 4.4% | 4.6% |
| 0.0 | 0.0 | 0.05 | 7.0% | 7.3% |
| 0.0 | 0.0 | 0.1 | 10.1% | 10.4% |
| 0.05 | 0.05 | 0.0 | 5.1% | 10.2% |
| 0.05 | 0.05 | 0.05 | 7.6% | 13.7% |
| 0.05 | 0.05 | 0.1 | 10.5% | 17.2% |
| 0.1 | 0.05 | 0.0 | 6.1% | 15.9% |
| 0.1 | 0.05 | 0.05 | 8.5% | 19.6% |
| 0.1 | 0.05 | 0.1 | 11.1% | 23.0% |

## Data cleaning (full log in `dq_log.csv`)

| rule | rows_before | rows_removed |
| --- | --- | --- |
| drop unparseable registration date | 250748 | 0 |
| drop registration after snapshot date | 250748 | 4 |
| drop duplicate listings | 250744 | 9409 |
| drop price below 500 | 241335 | 103 |
| drop missing mileage or power | 241232 | 174 |
| drop extreme price outliers | 241058 | 338 |

## Limits

- Asking prices, not sale prices; no new-car list price (youngest listings are the reference point).
- One snapshot: no listing date, so no time-based back-test and no measured market-wide price risk.
- The simulated market and fuel shocks and the snapshot date are assumptions set in the country config.
- Mileage and age are as advertised; condition, options and trim are not in the data.
- The outlier rule removes obvious typos but can also remove a few real rarities such as hypercars; these are outside the scope of a lease portfolio.
