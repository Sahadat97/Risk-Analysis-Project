# Do the extracted fields lower price error?

5-fold cross-validation of a boosting model on the same rows. Change is in percentage points of median error; negative is better.

| Fields added | Listings | Error without | Error with | Change (95% interval) |
| --- | --- | --- | --- | --- |
| qwen3:8b | 2,000 | 13.21% | 13.05% | -0.16 (-0.67 to +0.42) |
| keyword rules | 2,000 | 13.21% | 13.13% | -0.08 (-0.60 to +0.43) |
| keyword rules, all listings | 240,720 | 9.10% | 8.88% | -0.22 (-0.25 to -0.19) |

An interval that includes zero means no clear effect. Errors on a small sample are higher than Module 1's, which trains on far more rows.
