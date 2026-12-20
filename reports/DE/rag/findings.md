# Stage 2 findings: question answering with sources

Automatic scores are in `results_dev.md` (first 50 questions, version v1 only) and `results_test.md` (40 new questions, v1 and v2). The search covers 63,534 documents: report sections, recall notices and owner complaints.
This page adds a reading of all 50 answers against their sources, done by an AI assistant,
not by a person.

**Finding.** Searching each document type separately and letting the model pick the best five works clearly better than plain
search. The system declines most questions it cannot answer, but a cited answer can still be wrong.

**Number.** A right document is in the top five for 30 of 40 questions, against 21 for keyword search and 22 for plain hybrid search.
The expected fact was present in 19 of 26 report and recall questions. 9 of 10 unanswerable questions were declined.

**Wrong answers the automatic checks did not flag: 3 of the 34 answers given.**
- Largest single claim: answered EUR 5.20m (a 99th percentile) instead of EUR 4,075,401. The number is in the cited text, so the number check passed.
- Value kept in Poland: gave the German figures as if they were Polish.
- Tesla doors after hitting a deer: said they could be opened. The cited complaint says they could not.

**Weaker points.**
- One answer gave a range (EUR 0.82m to 1.26m) where only EUR 0.82m applies. It counts as correct in the automatic score.
- Three answers about official recalls say "an owner reported", which is the wrong source.
- 7 answerable questions were declined. In 4 the right document never reached the model; in 3 it did.
- The only flagged number was a false alarm ("Document 2").

**Caveats.**
- The questions, expected answers and this review come from an AI assistant. A person should check them.
- 50 questions is a small test: differences of a few questions mean little.
- For complaint questions one complaint counts as right. At least 3 answers scored as misses cite another complaint that fits.
- Settings were not tuned on these questions. Any fix needs new questions to be tested fairly.
- About 29 seconds per question on this Mac, most of it for choosing the five documents.

**Run again.** `python -m src.modules.rag.run --country DE --eval`, or `--ask "your question"` (Ollama must be running)

## Version v2: quoted evidence and a second check

v2 must copy the sentences it relied on (code checks they are in the document), may not use a number missing from its sources,
and a second model call must agree that the answer matches its sources and the question. v2 was designed after reading the
first 50 answers, so it was tested on 40 new questions written before it was run. Every answer was read against its source,
by an AI assistant.

| On the 40 new questions | v1 | v2 |
| --- | --- | --- |
| Answers given | 26 | 17 |
| Right | 20 | 13 |
| Partly right (a second, wrong detail added) | 0 | 2 |
| Wrong | 6 | 2 |
| Unanswerable questions declined (of 14) | 10 | 12 |
| Seconds per question | about 29 | about 43 |

**Finding.** The checks halve the share of wrong answers (23% to 12%, or 24% counting partly right ones) but withhold 7 right answers.
On 40 questions this difference is not statistically clear.

- v1's wrong answers included German figures given for France and Italy, a Mercedes recall given for a Golf question, and a complaint
  read as saying the car was moving when it was parked. v2 stopped all six.
- v2 still gave German-data answers as if they were about Germany's insurance claims (the insurance data is French), and claimed the
  sources mention CO2 for petrol cars.
- The second check is itself unreliable. It rejected right answers (Toyota paid half of the RAV4 bill; a Tesla that did not slow down,
  which it misread as a BMW) and often rejected an answer for one extra sentence. One reply was not valid JSON.

**What this means.** A small local model can make answers safer by refusing more, but it cannot check itself well. Before anyone relies
on these answers, a person should read them, or a stronger model should do the checking. Any further change needs new test questions again.
