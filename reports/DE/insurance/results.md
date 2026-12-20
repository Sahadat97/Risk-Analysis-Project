# Module 3: self-funded insurance risk

French motor liability data for private cars (freMTPL2). It shows the method. The numbers do not transfer to a fleet or leasing book or another country.

## Findings (finding, number, caveat)

1. **Data.** 678,013 policies and 26,444 claim amounts after cleaning. Policies report 36,056 claims, so only 73% of reported claims have an amount. *Caveat:* what the others cost is unknown, so results are shown both ways.
2. **Frequency.** Rating factors reduce hold-out Poisson deviance by 5.3% (GLM) and 7.0% (boosting) against a single average rate. Ranked into risk deciles of equal exposure, actual to predicted lies between 0.86 and 1.09, and actual claims per year rise from 0.043 to 0.276. *Caveat:* most of the variation between policies stays unexplained. R's glm gives the same coefficients as Python: largest difference 6.8e-09 over 23 terms (R version 4.2.2 (2022-10-31)).
3. **The exposure assumption fails.** Policies lasting up to one month claim at 0.44 per policy-year, full-year policies at 0.07. The Poisson offset assumes these are equal. *Caveat:* the reason is not in the data (claims ending a policy early is one possibility, not verified). It changes the fleet result, so both bases are shown below.
4. **Severity.** 88 claims above EUR 50,000 carry 23% of all cost (largest EUR 4,075,401). On the hold-out, actual loss is 1.13x predicted without the cap and 1.04x predicted with it. *Caveat:* many claims are fixed standard amounts, which a Gamma model fits poorly, and large claims are too rare to model by rating factor.
5. **Self-funded fleet of 5,000 vehicles** (10,000 simulated years). Expected annual loss is EUR 0.80m if the fleet behaves like full-year policies (F, 0.070 claims per vehicle) and EUR 1.29m on the all-policy model rate (A, 0.114). The 99th percentile is EUR 4.65m to EUR 5.20m, so about EUR 3.85m to EUR 3.92m above the expected loss to cover a 1-in-100 year. *Caveat:* assumes claims without an amount cost like the others; if they cost nothing the figures are lower (E and H).
6. **The bad year is a few very large claims.** A simulated year contains the single largest observed claim with probability 2.1%, and removing that one claim moves the 99th percentile from EUR 5.20m to EUR 2.64m. Capping each claim at EUR 50,000 (what excess cover would do) gives a 99th percentile of EUR 0.82m to EUR 1.26m. *Caveat:* the price of that cover is not in the data, and a reserve built on a handful of observed claims is very uncertain.

## Claims per policy-year by policy duration

| duration | policies | claims | exposure | claims_per_policy_year |
| --- | --- | --- | --- | --- |
| up to 1 month | 114793 | 2795 | 6317.0 | 0.442 |
| 1-3 months | 108019 | 4316 | 18647.0 | 0.231 |
| 3-6 months | 131302 | 6463 | 51389.0 | 0.126 |
| 6-9 months | 92494 | 5968 | 58575.0 | 0.102 |
| 9-12 months | 62056 | 4692 | 54083.0 | 0.087 |
| full year | 169349 | 11822 | 169349.0 | 0.07 |

## Scenarios

| scenario | expected_loss | expected_claims | p95 | p99 | reserve_above_expected_p99 |
| --- | --- | --- | --- | --- | --- |
| A. model rate, all reported claims cost like recorded ones | EUR 1.29m | 570.0 | EUR 2.36m | EUR 5.20m | EUR 3.92m |
| B. as A, claims capped per event | EUR 1.00m | 570.0 | EUR 1.18m | EUR 1.26m | EUR 0.26m |
| C. as A, without the single largest observed claim | EUR 1.20m | 570.0 | EUR 1.98m | EUR 2.64m | EUR 1.44m |
| D. as A, plus assumed year-to-year swing 0.1 | EUR 1.29m | 570.0 | EUR 2.37m | EUR 5.21m | EUR 3.92m |
| E. as A, only claims with a recorded amount cost money | EUR 0.94m | 418.0 | EUR 1.71m | EUR 4.81m | EUR 3.87m |
| F. fleet drawn from full-year policies at their claim rate, all reported claims | EUR 0.80m | 350.0 | EUR 1.41m | EUR 4.65m | EUR 3.85m |
| G. as F, claims capped per event | EUR 0.61m | 350.0 | EUR 0.75m | EUR 0.82m | EUR 0.20m |
| H. as F, only claims with a recorded amount cost money | EUR 0.58m | 256.0 | EUR 0.95m | EUR 2.10m | EUR 1.52m |

## Calibration of predicted loss by risk decile, capped (hold-out)

| decile | exposure | predicted | actual | predicted_per_year | actual_per_year | actual_to_predicted |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | 7160.0 | 423457.0 | 322437.0 | 59.1 | 45.0 | 0.76 |
| 2 | 7160.0 | 523136.0 | 500642.0 | 73.1 | 69.9 | 0.96 |
| 3 | 7160.0 | 584441.0 | 530419.0 | 81.6 | 74.1 | 0.91 |
| 4 | 7160.0 | 638899.0 | 609000.0 | 89.2 | 85.1 | 0.95 |
| 5 | 7160.0 | 692257.0 | 886712.0 | 96.7 | 123.8 | 1.28 |
| 6 | 7159.0 | 753283.0 | 668467.0 | 105.2 | 93.4 | 0.89 |
| 7 | 7161.0 | 835923.0 | 915687.0 | 116.7 | 127.9 | 1.1 |
| 8 | 7160.0 | 963919.0 | 1103417.0 | 134.6 | 154.1 | 1.14 |
| 9 | 7160.0 | 1281043.0 | 1496530.0 | 178.9 | 209.0 | 1.17 |
| 10 | 7160.0 | 2495007.0 | 2522196.0 | 348.5 | 352.2 | 1.01 |

## Data cleaning (full log in `dq_log.csv`)

| dataset | rule | rows_removed | note |
| --- | --- | --- | --- |
| claims | drop claims without a policy | 195 |  |
| claims | drop claims with no positive amount | 0 |  |
| policies | flag claim count that disagrees with the claims file | 0 | 9117 policies flagged (kept) |
| policies | cap claim count at 4 | 0 | 9 policies capped (kept) |

## Limits

- French private motor liability, not fleet or leasing damage cover.
- No claim dates: no trend, inflation or claims still developing; the year-to-year swing is an assumption.
- Claim amounts are resampled from what was observed, so losses larger than the largest claim cannot occur.
- Claims are simulated independently: no single event that damages many vehicles (hail, flood).
