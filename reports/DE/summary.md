# Risk summary: DE

Run: 2026-12-20 17:13

Data checks: passed (see `data_checks.md`).

| Module | Status |
| --- | --- |
| Module 1: residual value | done |
| Module 2: service and maintenance | done |
| Module 3: self-funded insurance | done |
| Module 4: electric versus combustion | done |

## Module 1: residual value

Asking prices from one scrape of German listings, read as a snapshot dated 2023-06-30 (an assumption). Not sale prices, no new-car list price, no listing date.

1. **Prediction accuracy.** Gradient boosting predicts an unseen listing's asking price with a median error of 8.9% (regression: 13.7%), tested on 48,083 random hold-out listings. *Caveat:* 3.9% of hold-out listings have a same-description twin in the training data (the duplicate rule only removes exact copies), so the figure is slightly optimistic.
2. **New vehicle models are harder.** On vehicle models never seen in training, median error rises to 12.8% (boosting) and 19.5% (regression, which pools unseen models by make). *Caveat:* no time-based split is possible because the file has no listing date, so drift over time is untested.
3. **Value retained at age 36 to 47 months** (median asking price vs the youngest listings, under 12 months, of the same fuel type; only fuel types with at least 200 listings in both age groups): diesel 59.0% (n=8333), electric 51.3% (n=566), hybrid 88.8% (n=1483), petrol 74.7% (n=12451). *Caveat:* compares different cars at different ages (a cross-section), not one car over time; the youngest listings are not the new-car price, so retention is relative to a one-year-old market.
4. **Value range at 36 months.** The 10th to 90th percentile models cover 77.7% of hold-out listings (target 80%; 11.3% fall below the 10th, 11.0% above the 90th). Ranges for 215 vehicle models are in `value_range_36m.csv`; for single models with 30+ listings near that age the median forecast is 1.01x the actual median of those listings (80% of models between 0.93x and 1.07x, n=135). *Caveat:* 37 of the 215 ranges are pooled '<make> | other' groups (flagged `pooled`) whose single typical vehicle is not one real car, so treat those as indicative only. The range is the spread of asking prices, not of what cars sell for.
5. **Portfolio risk** (5,000 simulated vehicles, 10,000 simulated outcomes, contract residual value = median forecast): expected loss (mean shortfall of actual value below contract value) 5.2% of contract value, 95th percentile loss 10.4%, expected shortfall at 95% (average of the worst 5% of outcomes) 12.2%. *Caveat:* even with no shocks the expected loss is positive, because a median residual value is missed about half the time. 1.1% of simulated vehicles are models with under 20 listings near the horizon age (mostly new models), whose forecast is extrapolated. The tail depends on two **assumed** shocks (market 0.05, fuel type 0.05, in log-price terms) because the data cannot measure market-wide moves. Without them the tail is much smaller, see the sensitivity table.

## Module 2: service and maintenance

US owner complaints and recall campaigns for 20 models that are also sold in Europe. Self-reported, US only, no sales or fleet size, no repair cost.

1. **Coverage.** 63,048 complaints and 1,158 recall records after cleaning, for model years 2010 to 2020, each followed over its first 5 years of life (NHTSA bulk files downloaded 2026-12-20; only model years with enough complaints to show the model was sold are counted). *Caveat:* only complaints filed by owners, not all defects; older model years have had longer to attract complaints, which is why the window is fixed at 5 years.
2. **Where the problems cluster.** Complaints touching a propulsion or electrical group (engine, power train, electrical, fuel, hybrid/EV): combustion 53%, electric 30%, hybrid 16% (share of complaints, each counted once). Hybrid or EV propulsion alone: hybrid 1% of those models' complaints. *Caveat:* complaints show where problems cluster, not what a repair costs, and events such as the VW diesel emissions case may inflate some engine counts (not separated here).
3. **When complaints are filed.** Share of first-5-year complaints filed by age 2: combustion 40% (median age 2.6 years, n=25,787), electric 35% (median age 3.0 years, n=1,661), hybrid 77% (median age 0.2 years, n=2,817). *Caveat:* this is the timing of complaints among complained-about vehicles, not the chance that a vehicle fails; the electric group has only two models, and single cohorts can dominate: 8% of combustion complaints are FORD FOCUS model year 2012; 24% of electric complaints are TESLA MODEL S model year 2016; 69% of hybrid complaints are TOYOTA PRIUS model year 2010.
4. **Defect score (relative).** Across 20 scored models, highest: VOLKSWAGEN GOLF (0.92), BMW X3 (0.73), TOYOTA RAV4 (0.73); lowest: TESLA MODEL S (0.35), VOLKSWAGEN PASSAT (0.30), MAZDA MAZDA3 (0.23). The score averages percentile ranks of recall campaigns per model year, the costly-component share and the share of complaints filed within 2 years (equal weights, a judgement). *Caveat:* a rank, not a rate: without sales figures, raw complaint counts are driven by US sales volume, so they are shown but not scored.
5. **Watch list.** Models at or above the median on both defect score and value loss at 36 months (Module 1 listings): VOLKSWAGEN GOLF (score 0.92, value retained 60%), BMW 3 SERIES (score 0.68, value retained 54%), VOLKSWAGEN TIGUAN (score 0.68, value retained 59%), HYUNDAI TUCSON (score 0.63, value retained 65%). Models without German value data: BMW X3, TOYOTA PRIUS, NISSAN LEAF, HONDA CIVIC, TESLA MODEL S. *Caveat:* US complaints are matched to German listings by model name only; generations, engines and trims differ between the markets. Stability: leaving out one of the three defect measures at a time, VOLKSWAGEN GOLF stays on the list in 3 of 3, BMW 3 SERIES stays on the list in 3 of 3, VOLKSWAGEN TIGUAN stays on the list in 3 of 3, HYUNDAI TUCSON stays on the list in 2 of 3.

## Module 3: self-funded insurance

French motor liability data for private cars (freMTPL2). It shows the method. The numbers do not transfer to a fleet or leasing book or another country.

1. **Data.** 678,013 policies and 26,444 claim amounts after cleaning. Policies report 36,056 claims, so only 73% of reported claims have an amount. *Caveat:* what the others cost is unknown, so results are shown both ways.
2. **Frequency.** Rating factors reduce hold-out Poisson deviance by 5.3% (GLM) and 7.0% (boosting) against a single average rate. Ranked into risk deciles of equal exposure, actual to predicted lies between 0.86 and 1.09, and actual claims per year rise from 0.043 to 0.276. *Caveat:* most of the variation between policies stays unexplained. R's glm gives the same coefficients as Python: largest difference 6.8e-09 over 23 terms (R version 4.2.2 (2022-10-31)).
3. **The exposure assumption fails.** Policies lasting up to one month claim at 0.44 per policy-year, full-year policies at 0.07. The Poisson offset assumes these are equal. *Caveat:* the reason is not in the data (claims ending a policy early is one possibility, not verified). It changes the fleet result, so both bases are shown below.
4. **Severity.** 88 claims above EUR 50,000 carry 23% of all cost (largest EUR 4,075,401). On the hold-out, actual loss is 1.13x predicted without the cap and 1.04x predicted with it. *Caveat:* many claims are fixed standard amounts, which a Gamma model fits poorly, and large claims are too rare to model by rating factor.
5. **Self-funded fleet of 5,000 vehicles** (10,000 simulated years). Expected annual loss is EUR 0.80m if the fleet behaves like full-year policies (F, 0.070 claims per vehicle) and EUR 1.29m on the all-policy model rate (A, 0.114). The 99th percentile is EUR 4.65m to EUR 5.20m, so about EUR 3.85m to EUR 3.92m above the expected loss to cover a 1-in-100 year. *Caveat:* assumes claims without an amount cost like the others; if they cost nothing the figures are lower (E and H).
6. **The bad year is a few very large claims.** A simulated year contains the single largest observed claim with probability 2.1%, and removing that one claim moves the 99th percentile from EUR 5.20m to EUR 2.64m. Capping each claim at EUR 50,000 (what excess cover would do) gives a 99th percentile of EUR 0.82m to EUR 1.26m. *Caveat:* the price of that cover is not in the data, and a reserve built on a handful of observed claims is very uncertain.

## Module 4: electric versus combustion

**Partial:** running cost and CO2 (FuelEconomy.gov) and registration shares (EAFO) are not in yet. Value loss uses German asking prices; complaints are US.

1. **Value kept** from 0.5 years / 5,000 km to 3.0 years / 45,000 km, same model and power: petrol 77% (95% interval 76% to 78%, n=90,195), diesel 73% (95% interval 71% to 74%, n=53,392), hybrid 77% (95% interval 74% to 80%, n=11,591), electric 71% (95% interval 67% to 74%, n=5,656). Clearly different from petrol: diesel, electric. Not clearly different from petrol: hybrid. *Caveat:* one snapshot of asking prices, comparing different cars at different ages. Young listings may carry list-price or dealer premiums, and subsidies changed what buyers paid. Hybrids mix plug-in and full hybrids.
2. **Complaint themes** (combustion: 25,787 complaints from 17 models, electric: 1,661 complaints from 2 models, hybrid: 2,817 complaints from 1 model). Battery and charging complaints on electric models: traction battery 0 (0.0%), charging 0 (0.0%). *Caveat:* far too few electric and hybrid models to generalise; shares reflect those particular cars, and owners' component coding is rough.
