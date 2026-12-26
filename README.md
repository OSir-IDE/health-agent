# Health & News Agent

[![tests](https://github.com/OSir-IDE/health-agent/actions/workflows/tests.yml/badge.svg)](https://github.com/OSir-IDE/health-agent/actions/workflows/tests.yml)

A personal multi-step agent (Python, LangGraph) that runs every morning on my own laptop and sends me a **health briefing** built from my Garmin data and a **personalized news digest**, both delivered on Telegram. The language model runs **locally** (Ollama), so no health data leaves my machine.

> Personal project. It gives lifestyle suggestions only, never medical advice.

**[Try the demo](https://osir-ide.github.io/health-agent/)** (60 recorded runs, synthetic data) · **[Read the article](https://osir-ide.github.io/health-agent/article.html)**: how much autonomy does a health agent need?

<p align="center">
  <img src="docs/health_report_synthetic.png" width="300" alt="Morning health report, generated from synthetic data">
  &nbsp;&nbsp;
  <img src="docs/telegram_news_digest.png" width="300" alt="Daily news digest on Telegram">
</p>
<p align="center"><sub>Left: a report built by the real code on synthetic data (<code>tools/demo_report.py</code>). Right: a real news digest.</sub></p>

## What it does

- **Morning health report.** Reads sleep, HRV, resting heart rate, stress, body battery and steps from Garmin, compares them with my own 7-day baseline (z-scores, trends, an absolute sleep floor) and produces a short report.
- **Daily news digest.** Pulls about 20 Italian and English RSS feeds (news agencies and public broadcasters first, outlets from different editorial areas), groups duplicate stories with `bge-m3` embeddings (average-linkage clustering), selects the most relevant ones for my interests and summarizes them, citing sources for every sentence.
- **Weekly report.** Every Sunday: charts of the current week against the previous one, and a running-efficiency estimate (speed vs. heart rate) that stays silent when there is not enough data.
- **Weather** from Open-Meteo, with retries, for wherever I am: I send the bot a Telegram location (single or live) or `#meteo Milano 3g`; `#meteo casa` goes back to the home city. Only the last point is kept, rounded to about 1 km.
- **Always-on listener (optional).** `python listen.py` answers commands and free questions ("how did I sleep in November?", then "and in October?"). The code computes every number; the local model only interprets the question and adds a digit-free comment. It remembers the last 3 exchanges for 15 minutes, in memory only.

## Design principles

1. **Deterministic analysis, LLM only rephrases.** Every number and every advice is computed by rules first; the local LLM only rewrites the text. It never decides a fact.
2. **Every LLM output is validated** (format, numbers, cited sources, grounding checks on sensitive terms and on the direction of claims such as rises/falls) and has a rule-based fallback if validation or Ollama fails.
3. **Better no number than a wrong number.** Below a minimum amount of data the bot shows facts, not invented trends.
4. **Idempotent.** A run state file prevents duplicate messages; the scheduled task can fire several times a day safely.

## Architecture

LangGraph pipeline in `health_agent/graph.py`:

```
ingestion -> normalization -> analysis -> running -> extras
          -> recommendation -> notifier -> news -> weekly
```

A node that fails does not block the others: the error is added to the shared state and reported at the end.

| Module | Role |
|---|---|
| `nodes/ingestion.py`, `nodes/normalization.py` | Garmin data, night vs. day metrics aligned to the right date |
| `nodes/analysis.py` | 7-day baseline, z-scores, linear trends, sleep threshold |
| `nodes/recommendation.py`, `llm.py` | Rule-based advice, rephrased by the local LLM |
| `news.py`, `embeddings.py`, `archive.py` | RSS, embeddings, clustering, SQLite archive |
| `grounding.py` | Deterministic checks on LLM sentences |
| `listener.py`, `questions.py` | Always-on listener, free questions |
| `location.py`, `weather.py` | Where and what to forecast |
| `agent.py`, `tools.py`, `synthetic.py` | Tool-calling agent, its four tools, invented data (with `mcp_server.py` and `ask.py`) |
| `evaluation/` (top level) | Agent vs pipeline: rules fixed in advance, 60 questions, grader, saved answers |
| `docs/` (top level) | Demo and article (static pages); data from `tools/build_demo.py` |
| `hrv_range.py` | 7-day average against the normal range of the previous 60 days (HRV, resting heart rate) |
| `running.py`, `weekly.py` | Run analysis and weekly charts (matplotlib) |
| `nodes/notifier.py`, `telegram_logs.py` | Telegram delivery and logs |

## Tool-calling agent over MCP (experimental)

The morning report runs fixed steps in a fixed order. Free questions often need the opposite, so there is also an agent: the local model picks the tools, reads each result and decides whether it needs another one.

```
question -> local LLM <-> MCP server (4 read-only tools, all numbers computed by code)
                 |
                 v
         answer check -> answer + tools and periods really used   (or the data alone, if the check fails)
```

"In the month I ran the most, how was my HRV?" takes two chained calls: `get_runs` by month, then `get_metric` on the month found.

```bash
python ask.py --passi "Nel mese in cui ho corso di più, com'era il mio HRV?"   # needs Ollama
python mcp_server.py                                                            # stdio server for any MCP client
```

- **Synthetic data by default.** Both commands use an invented, reproducible history. `--real` switches to the real one: with a cloud client, whatever the tools return leaves the machine.
- **Tools:** `get_metric`, `compare_periods`, `get_runs`, `get_normal_range`. They also resolve dates and find the highest or lowest month, so the model does no arithmetic.
- **Limits in code:** at most 6 tool calls, repeated calls blocked, no answer without a successful tool call.

**Known weaknesses.** The check verifies that every number appears in the tool results, not that it is described correctly. In development runs the model called a 7-day average "yesterday's value", and reported a small gap between two months without checking whether it was within normal variability. The evaluation below also found it saying "you did not run" for months that precede the archive.

### Evaluation: does the extra autonomy pay off?

[![Demo: the agent read May, the right month; the pipeline read December](docs/demo.png)](https://osir-ide.github.io/health-agent/)

60 new questions on three synthetic histories, same local model (Gemma 4 12B), each run once. Questions, right answers and grader were [fixed and committed before the run](evaluation/PREREGISTRATION.md). Correct answers, with Wilson 95% intervals:

| Question type | n | Fixed pipeline | Agent, no check | Agent, with check |
|---|---|---|---|---|
| Single value | 12 | 11 [65–99%] | 12 [76–100%] | 12 [76–100%] |
| Comparison | 12 | 12 [76–100%] | 10 [55–95%] | 11 [65–99%] |
| No data | 6 | 5 [44–97%] | 6 [61–100%] | 6 [61–100%] |
| Off topic | 6 | 6 [61–100%] | 6 [61–100%] | 6 [61–100%] |
| Extreme ("in which month…") | 12 | 0 [0–24%] | 12 [76–100%] | 12 [76–100%] |
| Two-step chain | 12 | 0 [0–24%] | 12 [76–100%] | 12 [76–100%] |

- **On questions both can handle there is no visible difference** (36 questions: 2 right only for the agent, 1 only for the pipeline).
- **The agent adds the last two rows**, which the pipeline cannot express by design. The pipeline rarely says so: 18 times out of 24 it answered about another period or metric instead of declining.
- **The answer check did not prove useful.** It stopped one draft, and that draft was right.
- **Speed is similar:** median 9.9 s for the agent, 12.1 s for the pipeline.
- **Description errors** (read by an LLM, not blind, no human check): 6 pipeline texts out of 60, 3 agent texts out of 60.

Limits: a descriptive study with 6–12 cases per type; synthetic data; questions, tools and grader have the same authors, and the questions fit the tools well. The grader marked two right agent answers as wrong; the table keeps its original verdicts. Reproduce with `python -m evaluation.run` and `python -m evaluation.analyze`.

## Stack

Python, LangGraph, MCP, Ollama (local LLM), sentence embeddings (`bge-m3`), pandas, matplotlib, SQLite, Telegram Bot API, pytest, Windows Task Scheduler.

## Setup

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows
pip install -r requirements.txt
copy .env.example .env          # then fill in your own credentials
```

`.env` holds the Garmin and Telegram credentials and is **never committed** (see `.gitignore`). Local health data lives in `data/`, also ignored.

```bash
python main.py --dry-run        # build the report without sending it
python main.py --dry-run --weekly
python main.py --force          # real send
python listen.py --prova        # try free questions in the terminal, no Telegram
python listen.py                # always-on listener
python -m pytest tests -q       # tests
```

The daily run is scheduled with Windows Task Scheduler.

## Status and next steps

Working and used daily. Planned: run Garmin and weather in the cloud (GitHub Actions) so the report arrives even when the laptop is off, and integrate the claim verifier from my [rag-verifier](https://github.com/OSir-IDE/rag-verifier) project to check news sentences.

## License

MIT, see [LICENSE](LICENSE).
