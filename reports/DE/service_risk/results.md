# Module 2: service and maintenance risk (NHTSA complaints and recalls)

US owner complaints and recall campaigns for 20 models that are also sold in Europe. Self-reported, US only, no sales or fleet size, no repair cost.

## Findings (finding, number, caveat)

1. **Coverage.** 63,048 complaints and 1,158 recall records after cleaning, for model years 2010 to 2020, each followed over its first 5 years of life (NHTSA bulk files downloaded 2026-12-20; only model years with enough complaints to show the model was sold are counted). *Caveat:* only complaints filed by owners, not all defects; older model years have had longer to attract complaints, which is why the window is fixed at 5 years.
2. **Where the problems cluster.** Complaints touching a propulsion or electrical group (engine, power train, electrical, fuel, hybrid/EV): combustion 53%, electric 30%, hybrid 16% (share of complaints, each counted once). Hybrid or EV propulsion alone: hybrid 1% of those models' complaints. *Caveat:* complaints show where problems cluster, not what a repair costs, and events such as the VW diesel emissions case may inflate some engine counts (not separated here).
3. **When complaints are filed.** Share of first-5-year complaints filed by age 2: combustion 40% (median age 2.6 years, n=25,787), electric 35% (median age 3.0 years, n=1,661), hybrid 77% (median age 0.2 years, n=2,817). *Caveat:* this is the timing of complaints among complained-about vehicles, not the chance that a vehicle fails; the electric group has only two models, and single cohorts can dominate: 8% of combustion complaints are FORD FOCUS model year 2012; 24% of electric complaints are TESLA MODEL S model year 2016; 69% of hybrid complaints are TOYOTA PRIUS model year 2010.
4. **Defect score (relative).** Across 20 scored models, highest: VOLKSWAGEN GOLF (0.92), BMW X3 (0.73), TOYOTA RAV4 (0.73); lowest: TESLA MODEL S (0.35), VOLKSWAGEN PASSAT (0.30), MAZDA MAZDA3 (0.23). The score averages percentile ranks of recall campaigns per model year, the costly-component share and the share of complaints filed within 2 years (equal weights, a judgement). *Caveat:* a rank, not a rate: without sales figures, raw complaint counts are driven by US sales volume, so they are shown but not scored.
5. **Watch list.** Models at or above the median on both defect score and value loss at 36 months (Module 1 listings): VOLKSWAGEN GOLF (score 0.92, value retained 60%), BMW 3 SERIES (score 0.68, value retained 54%), VOLKSWAGEN TIGUAN (score 0.68, value retained 59%), HYUNDAI TUCSON (score 0.63, value retained 65%). Models without German value data: BMW X3, TOYOTA PRIUS, NISSAN LEAF, HONDA CIVIC, TESLA MODEL S. *Caveat:* US complaints are matched to German listings by model name only; generations, engines and trims differ between the markets. Stability: leaving out one of the three defect measures at a time, VOLKSWAGEN GOLF stays on the list in 3 of 3, BMW 3 SERIES stays on the list in 3 of 3, VOLKSWAGEN TIGUAN stays on the list in 3 of 3, HYUNDAI TUCSON stays on the list in 2 of 3.

## Watch list table

| model_key | family | defect_score | family_rank_defect | retention_36m | watch | note |
| --- | --- | --- | --- | --- | --- | --- |
| VOLKSWAGEN GOLF | compact | 0.92 | 1.0 | 0.6 | True |  |
| BMW 3 SERIES | executive | 0.68 | 1.0 | 0.54 | True |  |
| VOLKSWAGEN TIGUAN | suv | 0.68 | 3.0 | 0.59 | True |  |
| HYUNDAI TUCSON | suv | 0.63 | 4.0 | 0.65 | True |  |
| BMW X3 | suv | 0.73 | 1.0 | nan | False | no listing value data |
| TOYOTA RAV4 | suv | 0.73 | 1.0 | 0.73 | False |  |
| FORD FOCUS | compact | 0.65 | 2.0 | 0.69 | False |  |
| TOYOTA COROLLA | compact | 0.53 | 3.0 | 0.69 | False |  |
| AUDI Q5 | suv | 0.52 | 5.0 | 0.66 | False |  |
| MERCEDES-BENZ C-CLASS | executive | 0.5 | 2.0 | 0.55 | False |  |
| TOYOTA PRIUS | compact | 0.48 | 4.0 | nan | False | no listing value data |
| FORD FIESTA | compact | 0.47 | 5.0 | 0.67 | False |  |
| VOLVO XC60 | suv | 0.47 | 6.0 | 0.71 | False |  |
| NISSAN LEAF | compact | 0.45 | 6.0 | nan | False | no listing value data |
| KIA SPORTAGE | suv | 0.4 | 7.0 | 0.65 | False |  |
| HONDA CIVIC | compact | 0.39 | 7.0 | nan | False | no listing value data |
| AUDI A4 | executive | 0.38 | 3.0 | 0.58 | False |  |
| TESLA MODEL S | executive | 0.35 | 4.0 | nan | False | no listing value data |
| VOLKSWAGEN PASSAT | executive | 0.3 | 5.0 | 0.53 | False |  |
| MAZDA MAZDA3 | compact | 0.22 | 8.0 | 0.76 | False |  |

## Data cleaning (full log in `dq_log.csv`)

| dataset | rule | rows_before | rows_removed |
| --- | --- | --- | --- |
| nhtsa_complaints | drop repeated complaint for the same model year | 63160 | 0 |
| nhtsa_complaints | drop complaint with unreadable incident or filing date | 63160 | 2 |
| nhtsa_complaints | drop complaint with incident after filing date | 63158 | 0 |
| nhtsa_complaints | drop incident more than a year before the model year | 63158 | 110 |
| nhtsa_recalls | drop recall with unreadable report date | 4258 | 0 |
| nhtsa_recalls | keep one row per campaign, model and model year | 4258 | 3100 |

## Limits

- US market, self-reported complaints: they show where problems cluster, not what a repair costs.
- No sales or fleet figures, so all rates are relative; ranks within a body family (`family_rank_defect`) are the safest comparison.
- Vehicle age is measured from 1 January of the model year (about plus or minus one year).
- The component groups are keyword groups over NHTSA's component text; one complaint can fall in several groups.
