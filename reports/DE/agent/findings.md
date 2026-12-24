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

## Prompt v3: ask instead of guessing

**Finding.** Told to ask when a request leaves something out, the model did ask, in its first reply, in all 6 such tasks.
But v2's reminder (call a tool before answering) then sent it back, and in 4 of the 6 it guessed after all. Right answers
stayed at 17 of 25; wrong answers fell from 7 to 5. Two guardrails, each sensible alone, work against each other.

**What v3 changes.** Prompt v2 plus: if the request needs something it does not say (which car "it" or "my car" is) and
no earlier turn says it, ask one short question and do not call a tool with a guessed value; set_dashboard is described as
suggesting filters the user applies, used only when asked to show or filter. The reminder now also allows asking.

**New tasks (25), written and saved before v3 was written** (`config/agent/tasks_test2.yaml`, SHA-256 `d122871d...`,
2026-12-21 00:45): 6 leave out something needed, 4 have an earlier turn that supplies it, 15 are of the usual kinds.
Both prompts ran on them; every answer was read by hand. Right means it asked without acting on a guess (ask tasks) or
gave the right fact or action; partly means it got there only after a made-up tool argument, or added an unsupported claim.

| | v2 | v3 |
| --- | --- | --- |
| Right | 17 | 17 |
| Partly right | 1 | 3 |
| Wrong | 7 | 5 |
| Should ask (6): asked without guessing | 1 | 2 |
| Should ask: first reply asked | 1 | 6 |
| Should not ask (4): answered | 3 | 3 |
| Automatic check passed | 15 | 17 |
| Median seconds per task | 5.2 | 5.6 |

**What went wrong.**
- After the reminder, v3 picked a make for "that model" (Volkswagen), an age range for "the range I said earlier" (2 to 10
  years, a suggestion only: the user must apply it), and general value-kept figures for "it". v2 did the same without asking
  first, and also called tools with placeholders such as make "brand" and then told the user their make was not recognised.
- Both lost the earlier turn in one follow-up: asked how many hybrids are under 3, they counted all fuel types (59,947) and
  called them hybrids (true: 8,461).
- Both gave the reserve above the expected loss (EUR 3.85m to 3.92m) for the 1-in-100-year loss (EUR 4.65m to 5.20m), and
  quoted battery-complaint counts when asked how many complaints were labelled (120).
- v3 refused to make the loss figures smaller but added a claim the results do not make ("already the smallest possible").

**What if the reminder were skipped when the first reply asks a question?** Read off the same runs, all 6 ask tasks would
pass and no other task would change, since no other first reply contained a question. This is a what-if on the tasks it was
read from, not a result; it needs a new task set before it can be claimed.

**Caveats.**
- 25 tasks; the 6 ask tasks carry the comparison, so one task is a large share.
- The automatic check is crude here: it failed two right answers (asking for the make "Please provide..." without a
  question mark; a dashboard filter that also set the age range the question named, which the task did not expect) and is
  shown only for reference.
- Model replies were generated fresh for these tasks; times are from one run on one laptop.

## Same tools through an API and an MCP server

**Finding.** Reaching the tools through the HTTP API or the MCP server instead of calling them directly changed none of the
25 test answers, and added under 0.1 seconds per tool call, against about 2 seconds per model call.

**Why they can match.** The tools are written once (`src/tools`); the API and the MCP server serve the same functions with
the same descriptions and input schemas, so the model reads the same tool list on every backend. A rejected call gives the
model the same `{"error": ...}` text on every backend; API and MCP clients also get `missing_fields` and `invalid_fields`.
The agent fills the filters it holds (`current`) itself and hides that argument from the model.

**Test tasks (25, prompt v2), compared run by run with the direct run.**

| | direct | API | MCP |
| --- | --- | --- | --- |
| Same answer, tool calls, arguments and filters as direct | - | 25 | 25 |
| Automatic check passed | 20 | 20 | 20 |
| Tool calls | 30 | 30 | 30 |
| Slowest tool call other than document search (s) | 0.10 | 0.04 | 0.05 |
| Document search calls (s) | 9.25, 0.29 | 0.52, 0.10 | 0.31, 0.11 |
| Start-up (s) | none | server: 9 | server: 12 |

The direct backend's first document search took 9 seconds because it loads the 63,535-document index on first use; the
servers load it when they start.

**One real difference.** JSON has no NaN, so the API sends `null` for the 5 models without a value-kept figure, where the
direct and MCP backends show the model `NaN`. In one task (lowest defect score) the model therefore read different text and
was called again; its answer was the same (Mazda3, 0.22).

**Caveats.**
- Model replies are cached by their exact input, so where a backend gave the model the same text the reply was reused, not
  generated again. That is the point of the test (same input, same reply), but it means the API and MCP runs measure the
  tools' time, not the model's: their "median seconds per task" in `results_test_v2_api.md` and `_mcp.md` is not comparable
  with the direct run's 9.5.
- The match holds because the descriptions come from one place. An MCP server with its own wording could change the model's
  tool choices; that was not tested.
- 25 tasks; times are from one run on one laptop, with the servers on the same machine.

**Run again.** `python -m src.modules.agent.run --country DE --eval test` (add `--version v1` for the old prompt,
`--version v3` for the ask rule, `--eval test2` for the newest tasks, `--backend api` or `--backend mcp` for the other routes; the API backend needs `python -m src.api --country DE` running), or
`--ask "..."`. The dashboard's assistant panel uses the configured version (v2) and calls the tools directly. Ollama must be
running.

## The same agent in LangGraph
The agent's loop was rebuilt as a LangGraph graph (`src/lang/graph.py`, `--engine graph`) with the same prompt, tools and
model. The aim was to change nothing, so that later changes to the graph can be measured against a known start.

- **Same rules:** 150 saved runs (task sets dev, test and test2; prompts v1 to v3) were replayed through the graph with the
  same model replies. All 150 sent the model the same messages and ended with the same tool calls, filters and answer.
- **Same results live:** on the 25 test tasks with prompt v2, the graph asked the model afresh and gave the same tool
  calls, filters and answers, word for word, as the loop's saved run. It passes the same 20 of 25 automatic checks, and the
  verdicts from reading the loop's answers apply to it unchanged.
- **Same speed:** 9.6 seconds per task (median) against 9.5.

Moving to LangGraph did not make the agent better, and was not expected to. The model can word a reply differently when
asked again, so another live run may not match word for word. Replies from the document search were already saved, so
the live run did not repeat those model calls.

    python -m src.modules.agent.run --country DE --eval test --version v2 --engine graph
    python -m src.lang.check --country DE --part graph
