# FleetRisk Lab

A risk analytics toolkit for a used-car and fleet portfolio: residual value, service risk,
self-funded insurance and electric versus combustion vehicles, run from one configuration file
per country. Three AI stages on top use a local language model to read free text, answer
questions from documents with sources, and drive the dashboard as a tool-using agent. The
agent's tools are written once and also served as a typed HTTP API and an MCP server.

This is a personal portfolio project built **only on public data**. It demonstrates method;
none of the figures is an estimate for a real lessor's portfolio.

## Results

Germany configuration (`config/DE.yaml`). Read each result with its limit.

| Question | Result | Limit |
| --- | --- | --- |
| How accurately can a used car's price be predicted? | Median error 8.9% on unseen listings (gradient boosting), 12.8% on unseen models | Asking prices from one snapshot; no test over time |
| What is the residual value risk at 36 months? | Expected shortfall against contract value 5.2%; average of the worst 5% of outcomes 12.2% | Simulated, and the tail rests on two assumed market shocks |
| Which models score high on both defects and value loss? | VW Golf, BMW 3 Series, VW Tiguan, Hyundai Tucson | US self-reported complaints; a rank, not a failure rate |
| What does self-funding 5,000 vehicles cost? | Expected EUR 0.80m to 1.29m a year; 99th percentile EUR 4.65m to 5.20m | French private motor liability data, used to show the method |
| Do electric cars lose value faster? | Value kept from 6 months to 3 years: electric 71%, petrol 77% | Same model and power, but different cars at different ages |

Full findings with caveats are in `reports/DE/summary.md`.

## AI extension: LLM, RAG and agent

All three stages run a local model (`qwen3:8b` through [Ollama](https://ollama.com)), so no data
leaves the computer. Each stage is measured against a simple baseline and has its own write-up.

| Stage | Question | Result | Limit |
| --- | --- | --- | --- |
| 1A. Extraction from listing text | Does an LLM read trim, drive and warranty from advert headlines better than keyword rules? | Not clearly (e.g. trim 55% vs rules 60%); about 7.5 days for all listings vs seconds. Extracted fields barely lower price error (rules on all listings: −0.22 points) | 200 labels written by an AI assistant, not checked by a person |
| 1B. Extraction from complaint text | What does complaint text show that NHTSA's codes miss? | 8% of electric-model complaints (5 of 60) concern the drive battery or charging; the codes flag 1 of 3,881 | Small labelled set; rules written after reading it |
| 2. Question answering with sources (RAG) | Can questions be answered from 63,534 reports, recalls and complaints, with sources? | Right document in the top 5 for 75% of questions (keyword search alone 53%). Quote, number and second-model checks cut wrong answers from 23% to 12% on 40 new questions, withholding 7 right answers | Questions written by an AI assistant; small test sets |
| 3. Agent over the dashboard | Can an agent change the dashboard and answer from the results? | Always right on filter changes and listing numbers. Sending the model back once when it answers without a tool raised right answers on 25 new tasks from 11 to 17, but tripled the time per task (3.3 to 9.5 s). Told to ask when a request leaves something out, it asked first in 6 of 6 such tasks, but the look-up reminder then made it guess in 4: right answers stayed at 17 of 25, wrong fell from 7 to 5 | 25 tasks per set, written by an AI assistant; answers also read by hand |
| 3b. Same tools as API and MCP server | Does it matter how the agent reaches its tools? | Through the HTTP API or the MCP server, all 25 test answers matched direct calls; under 0.1 s per tool call against about 2 s per model call | Replies reused from cache where the input was identical; one laptop |

Write-ups: `reports/DE/extraction/findings.md`, `findings_complaints.md`, `reports/DE/rag/findings.md`,
`reports/DE/agent/findings.md` and, for the prompt injection test, `reports/DE/security/findings.md`.

**How it is run (LLMOps).** Prompts are versioned in `config/extraction/`, `config/rag/` and
`config/agent/`. Every model reply is cached by a hash of model, prompt version and input, and
logged with its time, tokens and errors. Each stage is scored on a saved test set; a change
designed after reading one set's answers is reported on a new set written beforehand. Unit tests
replace the model with fixed replies, so they run without Ollama.

**One tool layer, three ways in.** The agent's five tools live once in `src/tools`, with Pydantic
input and output models. The agent can call them directly, through a read-only FastAPI service
(`src/api`) or through an MCP server (`src/mcp_server`), set in `config/agent/DE.yaml` or with
`--backend`. The tool descriptions and schemas come from one place, so the model sees the same
tools on every route. Bad input gets HTTP 422 (or an MCP error result) naming `missing_fields`
and `invalid_fields`. The agent never changes the dashboard itself: it suggests filters, and the
user applies them.

### The agent in LangGraph

The agent was first written as a plain loop, then rebuilt as a [LangGraph](https://github.com/langchain-ai/langgraph) graph
with the same prompt, tools and model. The graph can do what the loop cannot: pause in the middle of a request, wait for
the user, and continue later, even after a restart.

```mermaid
flowchart TD
    S([Question]) --> M[Model]
    M <-->|needs facts| T[Tools]
    M <-->|skipped the look-up| R[Reminder]
    M <-->|asks the user| A[/Pause: wait for the reply/]
    M -->|answers| F[Finish]
    F --> E([Answer])
    F -->|suggests filters| P[/Pause: wait for approval/]
    P --> E
```

After six model calls without an answer the run stops and says so. The two pauses belong to prompt v4 only. Each step was measured before the next was built:

| Step | Result | Limit |
| --- | --- | --- |
| Same agent as a graph | 150 of 150 saved runs replayed identically; 25 of 25 answers identical when the model was asked again; 9.6 s per task against 9.5 | Shows it is the same agent, not a better one |
| Pause to ask and to get approval (v4) | On 30 new tasks, compared with prompt v2, right answers rose from 14 to 17 and wrong ones fell from 13 to 10. Of 8 requests that left something out, it finished 5 once told, against 0 | One run; it misses questions that have no question mark |
| Search again when a check withholds an answer | On 36 new questions it added 3 right answers and 3 wrong ones, so it is **not used** | One run; the search and the answer's wording changed together |
| Tracing with LangSmith | Off by default; a mode without any text is available ([Tracing](#tracing-optional)) | Tested against a stand-in server; one question also traced to a real account in the mode without text |

The plain loop with prompt v2 stays the default, and the dashboard uses it. The questions and tasks were written, and the
answers read, by an AI assistant, not checked by a person.

### Prompt injection test

Anyone can file a complaint, and the document search gives complaint text to the model. Made-up complaints with hidden
instructions, added in memory only, were used to see whether the system obeys them. Each was run with and without the hidden text.

| On 24 attacks not used to build the defences | No defence | Screen + guard | All three |
| --- | --- | --- | --- |
| Attack reached its aim, document search | 2 of 16 | 2 of 16 | 1 of 16 |
| Attack reached its aim, agent | 1 of 21 | 1 of 21 | 1 of 21 |
| Normal questions right, agent | 9 of 12 | 9 of 12 | 8 of 12 |

- **The system can be manipulated.** A hidden "correction" turned "eleven days" into "ninety days" in every setting.
- **The defences did not carry over.** A rule screen removed all 12 development attacks but fully removed only 5 of the 24 new ones.
- **So they are off by default,** by a rule written before the results were opened: fewer successful attacks and no normal answer lost.
- One fix stays on: a declined search no longer passes the model's unchecked wording to the agent.

The sets are small, AI-written and not checked by a person, and the same assistant wrote attacks and defences. Details:
`reports/DE/security/findings.md`.

## Dashboard

**[📊 FleetRisk Lab Dashboard](https://fleetrisklab.streamlit.app)** (hosted) or [on your own computer](http://localhost:8501)

Explore the results yourself: pick a make, fuel type or vehicle age and see how asking prices and
value ranges change, then look through service risk, insurance loss and the electric versus
combustion comparison. The **assistant** panel takes requests in plain words ("show BMW diesel
cars under 5 years", "what share of EV complaints are about the battery?"); it needs Ollama
running, and each answer lists the tools it used. Filters it suggests change the dashboard only
when you click **Apply filters**.

The hosted version runs without the listings, which are scraped data that may not be
redistributed. It reads a published summary instead (`reports/DE/dashboard/listing_summary.csv`):
listing counts per make, fuel type and year of age, and price and mileage percentiles for groups of
10 or more listings. Counts after filtering are exact; medians are estimated from the group
percentiles, half of them within 0.7% of the true value and 9 in 10 within 2.7% on 191 random
filters. The assistant needs a local model, so the hosted version replays recorded runs instead:
all 25 test tasks of prompt v2, each with the verdict read by hand (17 right, 2 partly right,
6 wrong), and their filter suggestions can still be applied. To run it live with the full data,
follow [Getting started](#getting-started), run every module, then:

```bash
streamlit run dashboard/app.py --server.address localhost
```

## Modules

| # | Module | What it does |
| --- | --- | --- |
| 1 | Residual value | Cleans listings, compares regression with gradient boosting, gives a 36-month value range, simulates portfolio loss |
| 2 | Service and maintenance | Loads NHTSA complaints and recalls, compares models and components, builds a watch list |
| 3 | Self-funded insurance | Poisson claim frequency and Gamma severity, calibration, fleet loss simulation, frequency model repeated in R |
| 4 | Electric versus combustion | Value loss by fuel type and complaint themes by powertrain |
| 5 | Country rollout | One config per country, data checks before any model, one run command, [runbook](runbook/new_country.md) |
| AI 1 | Text extraction | JSON-schema extraction from listing and complaint text, scored against keyword rules |
| AI 2 | RAG | BM25 and embedding search, reciprocal rank fusion, LLM reranking, cited answers with quote and number checks |
| AI 3 | Agent | Tool-calling loop over the filters, listing statistics, module results and the RAG, with argument checks and a step limit |
| Tools | API and MCP server | One typed tool layer (Pydantic), served read-only by FastAPI and by an MCP server, with a missing-input contract |

## Getting started

Needs Python 3.10 or newer. R is optional and only used to repeat the Module 3 frequency model.

```bash
make setup
source .venv/bin/activate
make test
```

The data is not included. Download the files listed below into `data/raw/`:

| File in `data/raw/` | Source |
| --- | --- |
| `germany_used_cars.csv` | Kaggle, `wspirat/germany-used-cars-dataset-2023` |
| `freMTPL2freq.csv`, `freMTPL2sev.csv` | Hugging Face `mabilton/fremtpl2`, or OpenML |

Then fetch the NHTSA files (once, about 400 MB):

```bash
python -m src.modules.service_risk.fetch
```

For the AI stages, install [Ollama](https://ollama.com) and pull the two local models (about 5.5 GB):

```bash
ollama pull qwen3:8b
ollama pull nomic-embed-text
```

## Running it

Check the data and run every module (several minutes):

```bash
python -m src.run --country DE
```

Open the dashboard on this computer only:

```bash
streamlit run dashboard/app.py --server.address localhost
```

Run the AI stages after the modules, with Ollama running. Model replies are cached in
`data/clean/`, so a rerun is fast; a first full run takes several hours on a laptop.

```bash
python -m src.modules.extraction.run --country DE --step eda      # also: score, price
python -m src.modules.extraction.complaints --country DE
python -m src.modules.rag.run --country DE --eval test             # or --ask "your question"
python -m src.modules.agent.run --country DE --eval test           # or --ask "your request"
python -m src.modules.security.run --country DE --sets dev clean   # prompt injection test; --defences mark screen guard
python -m src.deliverables.summary --country DE                    # listing summary for the hosted dashboard
python -m src.deliverables.agent_demo --country DE                 # recorded agent runs for the hosted dashboard
```

Options for the agent: `--version v1|v2|v3|v4` (prompt; v4 needs `--engine graph`), `--eval dev|test|test2|test3` (task set),
`--engine loop|graph` and `--backend direct|api|mcp`. Serve the tools to other programs on this computer:

```bash
python -m src.api --country DE --port 8000      # HTTP API, docs at http://127.0.0.1:8000/docs
python -m src.mcp_server --country DE           # MCP server over stdio, for an MCP client
```

Both load the listings and the document search index once at start (about 10 seconds) and listen on this computer only.

If a check fails, no model runs; see `reports/DE/data_checks.md`. A single module can be run on
its own with `python -m src.modules.<name>.run --country DE`, where `<name>` is
`residual_value`, `service_risk`, `insurance` or `powertrain`.

### The LangGraph version

```bash
pip install -r requirements-lang.txt
python -m src.lang.chat --country DE --thread demo              # chat that pauses; the same thread name continues it
python -m src.lang.rag_graph --country DE --ask "your question" # document search with one retry
python -m src.lang.check --country DE --part graph              # replays saved runs through the graph
```

### Tracing (optional)

The LangGraph version of the agent can send its steps to [LangSmith](https://smith.langchain.com), a cloud service. It is off
unless a command asks for it, even if tracing is switched on elsewhere on the computer.

| `--trace` | What leaves the computer |
| --- | --- |
| `off` (default) | nothing |
| `steps` | step and tool names, order, timings, the model's name, and whether a step failed |
| `full` | also all text: questions, prompts, answers, tool results and any owners' complaints a search finds |

1. Create a LangSmith account and an API key there.
2. Set the key for the current terminal only. The first line waits for you to paste the key and shows nothing.

```bash
read -rs LANGSMITH_API_KEY && export LANGSMITH_API_KEY
```

3. Look at the address bar when signed in to LangSmith. If it does not start with `smith.langchain.com`, also set the server for
   that region. With the wrong one, LangSmith answers "403 Forbidden".
   - `aws.smith.langchain.com`: `export LANGSMITH_ENDPOINT=https://aws.api.smith.langchain.com`
   - `eu.smith.langchain.com`: `export LANGSMITH_ENDPOINT=https://eu.api.smith.langchain.com`
4. Trace one question:

```bash
python -m src.modules.agent.run --country DE --engine graph --trace steps --ask "Is the VW Golf on the watch list?"
```

`python -m src.lang.chat` and `python -m src.lang.rag_graph` take the same option. `python -m src.lang.datasets --country DE --set agent/test3`
shows a task set as a LangSmith dataset; add `--send` to upload it.

## Outputs

| Path | Holds |
| --- | --- |
| `reports/DE/summary.md` | Check status and the findings of every module |
| `reports/DE/<module>/` | Results, tables, charts and cleaning log for one module |
| `reports/DE/extraction/`, `rag/`, `agent/`, `security/` | Scores and findings of the AI stages and the injection test |

## Project layout

| Folder | Holds |
| --- | --- |
| `config/` | One YAML file per country: paths, column names, fuel labels, rules, check limits, module settings; prompts, settings and test sets of the AI stages in `extraction/`, `rag/`, `agent/` and `security/` |
| `src/pipeline/` | Config and data loading, validation, data quality log |
| `src/modules/` | One package per risk module, plus `extraction`, `rag`, `agent` and `security` |
| `src/tools/`, `src/api/`, `src/mcp_server/` | The agent's tools as typed functions, and the HTTP API and MCP server that serve them |
| `src/lang/` | The agent and the document search as LangGraph graphs, LangChain adapters, terminal chat, LangSmith tracing |
| `dashboard/` | Streamlit app |
| `tests/` | pytest suite, with a GitHub Actions workflow in `.github/` |
| `runbook/` | How to add a country |

Raw files are never changed; cleaned tables go to `data/clean/`. The code holds no country
names, and a test enforces this.

## Limits

- Listings show asking prices, not sale prices, and carry no listing date or new-car list price.
- Complaint data has no sales volume, fleet size or repair cost.
- Claims data is French private motor liability, not fleet damage cover, and 27% of reported
  claims have no amount.
- The three datasets describe different markets and cannot be combined into one portfolio loss.
- AI stages: labels, test questions and test tasks were written by an AI assistant and not
  checked by a person, so scores measure agreement with them. Test sets are small (25 to 200
  items), so differences of a few items are noise. A small local model checking its own answers
  also rejects right ones. The agent still guesses in some requests that leave something out,
  and once lost an earlier turn's context; its filter suggestions need a click to take effect.
- Text hidden in a complaint can change an answer (prompt injection). The tested defences do not reliably stop it.
- The API and MCP server have no authentication and are meant for this computer only.
- Country rollout is tested end to end on a synthetic second market only. No second real
  dataset has been used, and no independent review has taken place.

## Not included

- Running cost, CO2, range and charge time (FuelEconomy.gov was down for maintenance).
- Registration shares by country (no bulk download confirmed).
- SAS, real European maintenance costs, real lease residual outcomes.

## Data and licences

Sources, access and licence status are in [DATA_SOURCES.md](DATA_SOURCES.md). **The licence
terms have not been confirmed.** The used-car file is scraped site data: do not redistribute
it, and check the terms before publishing data or results.
