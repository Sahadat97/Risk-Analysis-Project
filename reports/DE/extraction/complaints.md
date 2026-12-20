# Stage 1B: reading NHTSA complaint text

120 complaints: 60 random from all models and 60 random from the electric models.
**Labels were written by an AI assistant without seeing the NHTSA codes, and not checked by a person.** Scores are agreement, not accuracy.
The part list, the keywords and the prompt were written after reading these same complaints, so scores on new complaints would probably be lower.

## Agreement with the labels

| Field | Extractor | Agreement | Precision | Recall | Rows with a value |
| --- | --- | --- | --- | --- | --- |
| part | rules | 88% | 90% | 90% | 108 |
| part | qwen3:8b | 85% | 86% | 90% | 108 |
| lost_power | rules | 90% | 79% | 65% | 23 |
| lost_power | qwen3:8b | 92% | 100% | 57% | 23 |
| fire_smoke | rules | 100% | 100% | 100% | 3 |
| fire_smoke | qwen3:8b | 98% | 60% | 100% | 3 |
| crash | rules | 92% | 57% | 100% | 13 |
| crash | qwen3:8b | 100% | 100% | 100% | 13 |
| recall_wait | rules | 96% | 100% | 62% | 13 |
| recall_wait | qwen3:8b | 96% | 75% | 92% | 13 |

| Main part | All models | Electric models |
| --- | --- | --- |
| rules | 92% | 85% |
| qwen3:8b | 82% | 88% |

Model: prompt v1, 0 invalid replies, median 9.2 s per complaint (another job was using the model at the same time).

## Crash and fire: text against NHTSA's flags

| Fact | Text says yes | NHTSA says yes | Both | Only in text | Only in NHTSA |
| --- | --- | --- | --- | --- | --- |
| crash | 13 | 14 | 12 | 1 | 2 |
| fire_smoke | 3 | 2 | 2 | 1 | 0 |

## Main part in the text against NHTSA's codes

| Part in the text (labels) | Complaints | NHTSA code groups on those complaints |
| --- | --- | --- |
| airbags_seatbelts | 7 | restraints 7 |
| brakes | 12 | brakes 12, engine 1 |
| climate | 2 | other 2 |
| doors_body | 12 | body_structure 9, lighting_visibility 2, driver_assist_controls 1 |
| driver_assist | 2 | driver_assist_controls 2, body_structure 1 |
| electrical_other | 3 | electrical 3 |
| engine | 8 | engine 6, power_train 3, electrical 1 |
| fuel_emissions | 6 | fuel_system 5, engine 2, electrical 1 |
| high_voltage_battery | 6 | electrical 5, power_train 3, fuel_system 2, engine 1 |
| lights | 3 | lighting_visibility 3 |
| screen_computer | 23 | electrical 13, lighting_visibility 8, other 4, driver_assist_controls 4 |
| steering | 1 | steering 1 |
| suspension | 11 | suspension 11, steering 2 |
| tires_wheels | 1 | tires_wheels 1 |
| transmission_drivetrain | 11 | power_train 7, engine 4, driver_assist_controls 2, brakes 1 |
| unclear | 12 | driver_assist_controls 5, power_train 3, other 3, fuel_system 2 |

## Drive battery and charging on electric models

- Labels: 5 of 60 electric-model complaints (8%, 95% interval 4% to 18%).
- Keyword rules over all 3,881: 321 (8%).
- NHTSA codes naming electric or hybrid propulsion: 1.

Complaints are unverified owner reports. Some describe salvage-yard cars seen by third parties, not the writer's own car.
