# Stage 2: question answering with sources (test questions)

63,534 documents. 40 questions written by an AI assistant, not checked by a person.

## Search: share of questions with a right document in the top 5

| Search | report (n=10) | recall (n=8) | complaint (n=8) | all (n=26) | MRR |
| --- | --- | --- | --- | --- | --- |
| keyword | 70% | 62% | 50% | 62% | 0.55 |
| embedding | 100% | 88% | 25% | 73% | 0.62 |
| hybrid | 90% | 88% | 50% | 77% | 0.65 |
| hybrid by type + rerank | 90% | 88% | 62% | 81% | 0.77 |

The candidates passed to the reranker contain a right document for 88% of questions, so reranking cannot do better than that.
Only one complaint counts as right for a complaint question even if others fit, so those scores are probably too low.

## Answers

v1 asks for citations only. v2 must quote its evidence and pass a second check.

| Measure | v1 | v2 |
| --- | --- | --- |
| Answered, of the answerable questions | 22 of 26 | 15 of 26 |
| Expected fact present (reports and recalls) | 13 of 18 | 12 of 18 |
| Cited a right document | 18 of 26 | 13 of 26 |
| Answers with a number missing from the cited documents | 1 of 22 | 0 of 15 |
| Declined when the documents hold no answer | 10 of 14 | 12 of 14 |

v2 gave no answer because of: verify 16, declined 6, invalid reply 1.
These checks do not tell whether an answer is true. That needs reading; see `findings.md`.

Median seconds per question: rerank 19.6, answer 9.7, answer v2 16.4, verify 7.2.
