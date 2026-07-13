# Agentic PCB storyteller

I decided to build a portfolio of my hardware designs. After all, I spent years working as an electronics engineer and completed a lot of interesting projects. The photos survived. The descriptions... not so much.
Continue: [Part 1](https://www.linkedin.com/posts/teterevlev_hardwareengineering-embeddedai-langgraph-activity-7480636931098333184-aY72), [Part2](https://www.linkedin.com/posts/teterevlev_part-two-the-first-complete-content-generation-activity-7481199939977633792-Zypm), [Part3](https://www.linkedin.com/posts/teterevlev_part-three-at-first-glance-the-results-activity-7481760426708549632-Em8n), [Part 4](https://www.linkedin.com/posts/teterevlev_i-started-wondering-how-i-would-write-descriptions-share-7482223158176145408-hN1i/)

![Agents Diagram](./pic/diagram.png)

## Architecture

BOM analysis → brief → topology → article. Two processes: **UI** (one-shot) and **worker** (queue drain), shared state in SQLite.

Default language for prompts, UI, and generated free text is **English**. Use `--lang ru` (or the web select) when you need Russian article output.

1. `pcb-ui submit` creates a job in SQLite and spawns the worker.
2. The worker runs stages and writes artifacts; in HITL mode it stores questions and sets the job to `waiting_hitl`.
3. `pcb-ui questions` / `answer` — a human answers; the UI spawns the worker again.
4. After question 4, the worker writes article/report → `done`.
5. `pcb-ui results` reads the outcome.

By default `submit` is **auto**: the worker always takes primary and does not ask. HITL is opt-in: `--hitl`.

Generation language (profiles, hypotheses, article) is per job: `--lang en|ru`, default **`en`**. Agent instruction prompts are English; `{output_language}` enforces the chosen output language.

## Setup

```bash
source .venv/bin/activate
pip install -e ".[dev]"
# .env: OPENAI_API_KEY, models (see .env.example)
```

Default DB: `data/pcb.db` (or `PCB_DB` / `--db`).

## Commands

```bash
# auto (default): primary, no questions + spawn worker
pcb-ui submit L297 L298 ISO1450 STM32F303 \
  --project "robot wheel steering control system" \
  --task "precise actuator positioning" \
  --device "stepper drive control module" \
  --object "stepper drive / wheel steering joint"

# Russian article output
pcb-ui submit --lang ru L297 L298 ISO1450 STM32F303 \
  --project "..." --task "..." --device "..." --object "..."

# HITL: ask the user
pcb-ui submit --hitl L297 L298 ISO1450 STM32F303 \
  --project "..." --task "..." --device "..." --object "..."

# pending questions (with job / BOM context)
pcb-ui questions

# answer: 1-based option index or custom text
pcb-ui answer <question_id> --index 1
pcb-ui answer <question_id> --text "custom wording"

# status and results
pcb-ui status
pcb-ui results [job_id]
pcb-ui results [job_id] --article-only

# worker manually (usually not needed — UI spawns it)
pcb-worker --db data/pcb.db
```

## Web console

```bash
# in .env: WEB_PASSWORD=...
pcb-web
# http://127.0.0.1:8080
```

Pages: jobs / artifact history, new job (generation language en/ru, project/task/device/object presets), HITL questions, agent prompt editor (system/user text, not schemas).

HITL points: questions 1–3 (intent, open question, topology problem) after candidates; question 4 (solution) after answering 3.

## LangGraph Studio

```bash
langgraph dev
```

Studio graph is the auto path (no SQLite HITL). HITL goes through `pcb-ui` / `pcb-worker`.

## Modules

| Module | Role |
|--------|------|
| `agent/models.py` | schemas |
| `agent/research\|compare\|probe\|topology\|article\|report` | stages |
| `agent/hitl_logic.py` | primary selection without interrupt |
| `agent/pipeline.py` | worker orchestration |
| `agent/db.py` | SQLite |
| `agent/prompts/` | editable prompts |
| `agent/worker.py` / `agent/ui.py` | CLI processes |
| `agent/web/` | web console |
| `agent/graph.py` | Studio wiring |

## Tests

```bash
pytest
```
