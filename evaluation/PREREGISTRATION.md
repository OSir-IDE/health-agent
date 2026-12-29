# Preregistration: fixed pipeline vs tool-calling agent

Written and committed before running any of the 60 questions through any system. Later changes are listed at the end, dated.

## Question
How much autonomy does the free-question feature need? We compare, with the same local model (`gemma4:12b-it-qat`):

| System | What it does |
|---|---|
| **Pipeline** | current feature (`questions.py`): the model fills in a fixed form, code computes once |
| **Agent, no check** | the model picks MCP tools in a loop; its text is delivered as written |
| **Agent, with check** | same run, but the text goes through `check_answer`; if it fails, only the data are sent |

The two agent versions share one run: the first reads the draft, the second the delivered text.

## Data and questions
- Three synthetic histories (`scenarios.py`, seeds 101, 202, 303). Development used seed 7 only. No personal data.
- 60 questions in Italian (`questions.py`), 20 per history: 12 single values, 12 comparisons, 12 extremes ("in which month…"),
  12 two-step chains, 6 with no data, 6 off topic.
- Right answers come from `gold.py`, which reads the tables directly and does not use the agent's tools. The build fails if the
  right answer is a tie, is a partial month or week, or (in chains between months) equals the value of another month.
  Six draft questions broke this rule and were replaced before the freeze; no system had seen them.
- Each question runs once, at a fixed "today" (2026-12-20), without conversation memory. The order of the systems alternates.
  A question is repeated only if the model cannot be reached (at most twice).

## Primary result: automatic grader (`grade.py`)
Each answer is **correct**, **abstained** (the system says it cannot answer) or **wrong**.
- *Value, chain:* the right value is in the answer. For single values the pipeline must print it on the line of the right metric and period.
- *Comparison:* higher, lower or no real difference. "No real difference" means a gap within two standard errors, the definition the project
  already used; a real answer must say so.
- *Extreme:* the first month named is the right one, or the right week is named by its Monday.
- *No data:* the answer says the data are missing. *Off topic:* the system declines or says it has no such data.

Grader mistakes found later are reported but do not change the primary result.

## Secondary results
- **Description errors.** Claude reads every delivered text of the pipeline and of the agent with check and marks: (E1) a number
  tied to the wrong metric, period or statistic; (E2) a difference between periods stated as real although it was not tested or is within
  normal variability; (E3) any other statement the data do not support. The reviewer is an LLM, is not blind to the system and
  helped write the code. No human checked it.
- Median seconds and model calls per question.

## Analysis
- Results are shown by question type, never as a single score: the total would depend on how many chains we chose to include.
- Direct comparison only on the types both systems are built for: value, comparison, no data, off topic (36 questions).
  Extremes and chains (24) show what the agent adds; the pipeline cannot express them by design.
- Wilson 95% intervals. On the 36 shared questions, the discordant pairs and the exact McNemar p-value are reported.
- **Descriptive study.** 12 cases per type cannot support "A is better than B" claims on the shared questions.

## Known limits, stated in advance
- Questions, tools, grader and synthetic data come from the same authors: the questions may suit the tools.
- Synthetic data are cleaner than real ones. One model, one run, one language.
- The right-value rule can accept a correct number described wrongly; that is what the review is for.

---

## After the run — 2026-12-26
Everything above is unchanged since the tag `eval-freeze-agent-1` (commit `2399427`). The 60 questions ran once; no question was dropped or replaced.
Tables: [`results/summary.md`](results/summary.md); every answer: `results/answers.jsonl`; review: `results/review.csv`.

**Grader mistakes (the primary result is not changed).**
- `B-compare-3`, both agent versions: "56bpm against 54bpm … beyond normal variability" is right, but the grader reads "variability" as "no difference".
- `B-compare-2`, draft: "higher in July … lower in August" is right, but the grader takes the first direction named.

With these two corrected, both agent versions would score 12/12 on comparisons, like the pipeline.

**The check did not help here.** It stopped one draft out of 60, `B-compare-2`, and that draft was right: it made the same mistake as the grader.
This run gives no evidence that the check improves the answers.

**How the review was applied.** Differences between running totals were not marked E2, because totals are exact, not estimates. Printed numbers with the
right label were not marked even when they answered another question: the primary result already counts those as wrong.

**Ceiling effect.** The agent got every extreme and chain right. These questions match the tools closely, so the result shows that the design works on
such questions, not how it does on vaguer ones. In development it made mistakes on looser questions (see the README).

## Repository history rewritten — 2026-12-29
The git history was rewritten once, only to remove an image with personal data (`docs/telegram_health_report.png`) from past commits.
Commit ids changed as a result: the frozen commit `2399427`, cited above, in the results and in the demo, is now `1707d68`. The tag
`eval-freeze-agent-1` points to the new id. Apart from that image, the files in the two commits are identical. Questions, rules, answers
and grades did not change.
