# Data sources, access and licence notes

Status values: **unverified** = I have not confirmed it myself. Read each source's own terms
before publishing anything built on it. None of this is BMW or Alphabet data.

| Module | Dataset | Access | Licence / terms | Status | Known limits |
| --- | --- | --- | --- | --- | --- |
| 1 | Germany Used Cars Dataset 2023 (Kaggle, scraped from AutoScout24) | Kaggle download, login needed | Not confirmed on the Kaggle page; scraped site data | unverified: read the Kaggle page; do not redistribute the file. Only a group summary is published (reports/DE/dashboard/listing_summary.csv: counts, and price and mileage percentiles for groups of 10 or more) | Asking prices, not sale prices; no new-car list price |
| 1 (upgrade) | RWI-GEO-CARMKT (RWI Essen) | Application via university, off-site use | Scientific use only | not applied for | Research use only |
| 2 | NHTSA recalls and complaints (ODI) | Bulk files `FLAT_CMPL.zip`, `FLAT_RCL_POST_2010.zip` from static.nhtsa.gov, no key | US government open data | unverified: check NHTSA terms | US market; self-reported; no repair costs |
| 3 | freMTPL2freq, freMTPL2sev (Hugging Face mirror `mabilton/fremtpl2`, also OpenML) | Free download | GPL-2.0 per the mirror page | unverified: confirm on the page | 195 claims without a policy; 9,117 policies with mismatched claim counts; private liability cover, no claim date |
| 4 | FuelEconomy.gov vehicle file | Free CSV download (`fueleconomy.gov/feg/ws`) | US government open data | unverified | US test cycle, not WLTP |
| 4, 5 | European Alternative Fuels Observatory | Public website | Check site terms | bulk download not confirmed | Countries report on different schedules |
| 5 | KBA vehicle stock statistics | Public statistics | Check KBA terms | format not confirmed (PDF/Excel) | Mostly PDF and Excel tables |

## Proxies stated up front

- No free public dataset exists for European service costs or lease residual outcomes.
  Module 2 uses defect and complaint rates as a proxy for maintenance risk.
  Module 1 uses asking prices as a proxy for resale value.

## Models and labels used by the AI stages

| Item | Source | Licence / terms | Status | Notes |
| --- | --- | --- | --- | --- |
| `qwen3:8b` | Ollama library (Qwen3 8B by Alibaba Qwen) | Apache 2.0 per the model card | unverified: confirm on the model page | Run locally; no data sent to any service |
| `nomic-embed-text` | Ollama library (Nomic AI) | Apache 2.0 per the model card | unverified: confirm on the model page | 768-dimension text embeddings |
| Labels for stage 1 (200 listings, 120 complaints) | Written by an AI assistant for this project | Project's own | Not checked by a person | Kept in `data/clean/labelling/`, not committed, because they quote listing text |
| Test questions and tasks for stages 2 and 3 | Written by an AI assistant for this project | Project's own | Not checked by a person | In `config/rag/` and `config/agent/` |

Stage 2 answers and model caches quote complaint and listing text, so they stay in `data/clean/` and are not committed.
