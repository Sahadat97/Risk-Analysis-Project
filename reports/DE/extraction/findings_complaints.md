# Stage 1B findings: reading fields from NHTSA complaint text

Full tables are in `complaints.md`.

**Finding.** Complaint text shows drive-battery and charging problems that NHTSA's codes do not separate out.
For most other parts the codes already agree with the text.

**Number.** 5 of 60 random electric-model complaints (8%, 95% interval 4% to 18%) are about the drive battery, its range or
charging. Keyword rules give the same share, 321 of 3,881. NHTSA codes name electric or hybrid propulsion on only 1 of the 3,881;
the labelled battery complaints are mostly coded as electrical system or power train.

**Model against keyword rules.** Neither clearly wins on the main part (model 85%, rules 88%). The model was better at telling a real
crash from a near miss (rules wrongly flagged 10 complaints as crashes) and found more owners waiting for a recall repair
(12 of 13 against 8 of 13). Both missed many cases of lost power (found 13 and 15 of 23).

**Caveats.**
- Labels were written by an AI assistant and not checked by a person, so scores are agreement, not accuracy.
- The part list, keywords and prompt were written after reading the same 120 complaints. New complaints are needed for a fair test.
- The rule count of 321 rests on only 5 labelled battery cases from electric models.
- Two electric models only (Nissan Leaf, Tesla Model S), US market. Complaints are unverified and are not failure rates.

**Run again.** `python -m src.modules.extraction.complaints --country DE` (after Module 2, with Ollama running)
