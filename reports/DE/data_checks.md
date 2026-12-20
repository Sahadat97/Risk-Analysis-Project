# Data checks: DE

Run: 2026-12-20 17:12

## used_cars  (pass)

| Check | Result | Detail |
| --- | --- | --- |
| required_columns | pass | all present |
| missing[price] | pass | 0.00% missing (limit 5.00%) |
| missing[mileage_km] | pass | 0.02% missing (limit 5.00%) |
| missing[registration_date] | pass | 0.00% missing (limit 5.00%) |
| missing[make] | pass | 0.00% missing (limit 5.00%) |
| missing[model] | pass | 0.00% missing (limit 5.00%) |
| missing[fuel_type] | pass | 0.00% missing (limit 5.00%) |
| range[price] | pass | 0 values outside [100, 10000000] |
| range[mileage_km] | pass | 0 values outside [0, 500000] |
| range[power_kw] | pass | 0 values outside [4, 1000] |
| duplicates | pass | 9409 duplicate rows (3.75%, limit 10.00%) |
| labels[fuel_type] | pass | all labels mapped |
| row_count | pass | 250748 rows vs 250748 before (0.0% change, limit 20%) |
| dates[registration_date] | pass | 0 unreadable or outside 1995-01-01 to 2023-12-31 |
| shift[price] | pass | PSI 0.000 (limit 0.25) |
| shift[mileage_km] | pass | PSI 0.000 (limit 0.25) |
| shift[registration_date] | pass | no previous run to compare |

## fremtpl2_freq  (pass)

| Check | Result | Detail |
| --- | --- | --- |
| required_columns | pass | all present |
| missing[policy_id] | pass | 0.00% missing (limit 0.00%) |
| missing[claim_count] | pass | 0.00% missing (limit 0.00%) |
| missing[exposure] | pass | 0.00% missing (limit 0.00%) |
| missing[vehicle_age] | pass | 0.00% missing (limit 0.00%) |
| missing[driver_age] | pass | 0.00% missing (limit 0.00%) |
| missing[bonus_malus] | pass | 0.00% missing (limit 0.00%) |
| range[claim_count] | pass | 0 values outside [0, 50] |
| range[exposure] | pass | 0 values outside [0, 1.0] |
| range[vehicle_age] | pass | 0 values outside [0, 100] |
| range[driver_age] | pass | 0 values outside [18, 110] |
| unique[policy_id] | pass | 0 repeated keys |
| row_count | pass | 678013 rows vs 678013 before (0.0% change, limit 5%) |

## fremtpl2_sev  (pass)

| Check | Result | Detail |
| --- | --- | --- |
| required_columns | pass | all present |
| missing[policy_id] | pass | 0.00% missing (limit 0.00%) |
| missing[claim_amount] | pass | 0.00% missing (limit 0.00%) |
| range[claim_amount] | pass | 0 values outside [0, 100000000] |
| row_count | pass | 26639 rows vs 26639 before (0.0% change, limit 5%) |
| claims_without_policy | pass | 195 child rows without a parent (logged, not removed) |
