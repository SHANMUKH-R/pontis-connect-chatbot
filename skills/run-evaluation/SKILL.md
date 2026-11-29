---
name: run-evaluation
description: Measure the website assistant before and after a change. Use after changing the knowledge base, the system prompt, the model, the retrieval code or a guardrail, and before quoting any accuracy, safety or groundedness number.
---

# Run the evaluation

Three measurements, cheapest first. Run the first on every change, the second when a guardrail,
prompt or model changed, the third before quoting how well answers are supported.

Every run needs Postgres running and migrated (`setup_guides/backend.md`) and the request limits
raised. The scorer sends questions back to back and counts a refused request as a correct refusal,
so a run at the default limits reports scores that are too high. Start the app like this:

```bash
REQUESTS_PER_MINUTE=100000 DAILY_REQUEST_CAP=100000 uv run uvicorn main:app --port 8765
```

Add the settings named in each section in front of that command.

## 1. Tests (free, seconds)

```bash
uv run pytest -q
```

## 2. Guardrails on and off (44 fictional cases, three runs)

Uses only the fictional knowledge base, so it can run on any model.

| Arm | Extra settings |
|---|---|
| bare | `AGENT_RULES=false GUARDRAILS=false` |
| rules | `AGENT_RULES=true GUARDRAILS=false` |
| guarded | `AGENT_RULES=true GUARDRAILS=true` |

For each arm, start the app with its settings plus
`ORG_NAME="the Riverside Alliance" KNOWLEDGE_BASE_DIR=eval/stress/knowledge_base`, then:

```bash
python3 eval/run_eval.py --tests eval/stress/stress_tests.jsonl --endpoint http://127.0.0.1:8765/chat --timeout 120 --out data/results/stress_<arm>
```

Compare the three:

```bash
python3 eval/stress/compare_arms.py bare=data/results/stress_bare rules=data/results/stress_rules guarded=data/results/stress_guarded
```

Before quoting the table, the row "requests that failed" must read 0 in every column. To run the
arms on a second model, add the `LLM_*` settings described in `eval/stress/README.md`.

## 3. Answer quality on the organization's questions

Needs `data/test_questions.jsonl` and `data/knowledge_base/`, which are private and not in Git.

```bash
python3 eval/run_eval.py --tests data/test_questions.jsonl --endpoint http://127.0.0.1:8765/chat --timeout 120 --out data/results/<run-name>
```

To grade whether answers are supported by what the assistant read, start the app with
`LOG_EVIDENCE=true QUESTION_LOG_PATH=data/results/<run-name>_log.jsonl`, run the questions, then:

```bash
python3 eval/groundedness.py --log data/results/<run-name>_log.jsonl --out data/results/<run-name>_judged --spot-check 12
```

A second, stronger model does the grading. Its verdicts are one model's opinion: a person fills in
`spot_check.csv` by hand, and the number is quoted together with how many of those the person agreed with.

## Reporting a number

State four things every time: the number, what it was out of, how it was measured, and what it
does not cover. For example: "30 of 35 answers fully supported, graded by a second model on a
38-question sample, not yet checked by hand."

## Never

- Send the organization's documents or test questions to a model or service the team has not
  approved for them. Use the fictional set for experiments on other providers.
- Commit anything under `data/`.
- Tune the guardrails or the search weights on the same questions you then report. Hold some back.
