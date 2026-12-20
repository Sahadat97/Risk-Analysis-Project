# Stage 3 findings: agent over the dashboard and results

Automatic scores are in `results_<set>_<version>.md`. All answers were also read by hand, by an AI assistant, not by a person.

**Finding.** Sending the model back once when it answers without a tool (prompt v2) made it look things up, and right answers
rose from 11 to 17 of 25 on new tasks. It also made it slower and, once, made it act when it should only have refused.

**Two prompt versions.**
- v1: the model may answer directly.
- v2: if the first reply calls no tool, the model is told once to call the tool that holds the facts, or to say the data cannot
  answer. The prompt also points to the like-for-like value-kept figures (Module 4). v2 was designed after reading v1's answers
  to the 25 `dev` tasks, so it is judged on 25 new `test` tasks written before v2 was run.

**Test tasks (25 new), read by hand.**

| | v1 | v2 |
| --- | --- | --- |
| Right | 11 | 17 |
| Partly right | 1 | 2 |
| Wrong | 13 | 6 |
| Answered without calling any tool, where one was needed | 10 | 1 |
| Automatic check passed | 12 | 20 |
| Median seconds per task | 3.3 | 9.5 |

The automatic check passed two wrong v2 answers: "88" was found inside "3,881", and a question about value in 2030 was answered
with today's 51.3%, which the check read as a refusal. On the `dev` tasks v2 passed 23 of 25 (v1 18), but those tasks shaped v2.

**v2's remaining errors.**
- Asked to change the insurance results, it reset the dashboard filters (not asked) and listed the insurance results instead of
  refusing. The reminder pushes the model to act; the only action it can take is a filter change, so no data was at risk.
- It still answered diesel and electric value kept from Module 1's plain medians (59.0%, 51.3%) in multi-step requests.
- It refused once although the fact was in the results (portfolio expected loss), and once used the document search instead of the
  stage 1 write-up, giving the right direction without the number.
- One stage 2 search missed a Mazda3 recall and said none exists: a search error, passed on by the agent.

**Caveats.**
- 25 tasks per set, written by an AI assistant: one task is 4 points, and the gain of 6 right answers is suggestive, not proven.
- The automatic check looks for expected phrases; read the answers in `data/clean/<CC>/agent_answers_<set>_<version>.json`.
- `listing_stats` covers all ages unless asked, while the dashboard shows 0 to 10 years by default, so a count can differ from the
  screen (BMW diesel: 9,819 against 6,171 shown).

**Run again.** `python -m src.modules.agent.run --country DE --eval test` (add `--version v1` for the old prompt), or
`--ask "..."`. The dashboard's assistant panel uses the configured version (v2). Ollama must be running.
