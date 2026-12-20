# Stage 1A findings: reading fields from listing text

Numbers come from `scores.md`, `eda.md` and `price.md` in this folder.

**Finding.** A local model (`qwen3:8b`) did not clearly beat keyword rules.

| Field | Result on 200 rows | Caveat |
| --- | --- | --- |
| all-wheel drive | model 100% agreement, rules 98% | 30 positive rows |
| warranty | model 100%, rules 99% | only 7 positive rows |
| hybrid kind | rules 99%, model 94% | only 11 positive rows; the model often answered "unclear" for cars whose text mentions no hybrid |
| trim | rules 60%, model 55% exact; both 71% partial | trim is the most judgement-based label |
| damage | no positive rows | cannot be judged |

**Cost of the model.** About 2.7 seconds per listing on this Mac, so all 240,720 listings would take about 7.5 days. The rules take seconds.

**Do the fields lower price error?** 5-fold cross-validation, median error with and without the fields (`price.md`):
model fields -0.16 points (95% interval -0.67 to +0.42) and rule fields -0.08 (-0.60 to +0.43) on the same 2,000 listings;
rule fields on all 240,720 listings -0.22 (-0.25 to -0.19). Only the rules, on all listings, give a clear gain, and it is small.

**Data limit.** Descriptions are seller headlines of at most 50 characters, so most details are not stated.

**Caveats.**
- The labels were written by an AI assistant and not checked by a person. The scores are agreement, not accuracy.
- The prompt is version v1 and was not tuned on these 200 rows. Any tuning needs a separate set of labelled rows.

**Run again.**

    python -m src.pipeline.run --country DE
    python -m src.modules.extraction.run --country DE --step eda    # also: score, price

Needs Ollama running with `qwen3:8b`. Model replies are cached in `data/clean/`, which is not committed.
