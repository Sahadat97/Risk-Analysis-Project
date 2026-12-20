# Stage 2: question answering with sources

63,534 documents. 50 questions written by an AI assistant before any search was run, not checked by a person.

## Search: share of questions with a right document in the top 5

| Search | report (n=14) | recall (n=12) | complaint (n=14) | all (n=40) | MRR |
| --- | --- | --- | --- | --- | --- |
| keyword | 64% | 50% | 43% | 52% | 0.43 |
| embedding | 86% | 50% | 7% | 48% | 0.31 |
| hybrid | 79% | 58% | 29% | 55% | 0.46 |
| hybrid by type + rerank | 79% | 92% | 57% | 75% | 0.63 |

The candidates passed to the reranker contain a right document for 80% of questions, so reranking cannot do better than that.
Only one complaint counts as right for a complaint question even if others fit, so those scores are probably too low.

## Answers

- Answered: 33 of 40 answerable questions.
- Expected fact present: 19 of 26 report and recall questions.
- Cited a right document: 27 of 40.
- Answers with a number that is not in the cited documents: 1.
- Declined when the documents hold no answer: 9 of 10.

Median seconds per question: rerank 19.5, answer 9.2.
