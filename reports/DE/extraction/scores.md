# Extraction: agreement with the labels

200 random listings. **The labels were written by an AI assistant and not checked by a person**, so this is agreement, not accuracy.
The keyword fields of the labels were also cross-checked with keyword patterns, which favours the rule baseline on those fields.

| Field | Extractor | Accuracy | Precision | Recall | Rows with a value | Accuracy if always empty |
| --- | --- | --- | --- | --- | --- | --- |
| trim | rules | 60% (71% partial) | 75% | 50% | 150 | 25% |
| trim | qwen3:8b | 55% (71% partial) | 57% | 53% | 150 | 25% |
| all_wheel | rules | 98% | 100% | 90% | 30 | 85% |
| all_wheel | qwen3:8b | 100% | 100% | 100% | 30 | 85% |
| hybrid_type | rules | 99% | 90% | 82% | 11 | 94% |
| hybrid_type | qwen3:8b | 94% | 38% | 73% | 11 | 94% |
| warranty | rules | 99% | 100% | 71% | 7 | 96% |
| warranty | qwen3:8b | 100% | 100% | 86% | 7 | 96% |
| damage | rules | 100% | n/a | n/a | 0 | 100% |
| damage | qwen3:8b | 100% | n/a | n/a | 0 | 100% |

Model run: prompt v1, 0 invalid replies, median 2.7 s per listing (95th percentile 3.2 s), 54,358 tokens in and 8,698 out.

Fields with only a handful of labelled rows cannot be judged.
