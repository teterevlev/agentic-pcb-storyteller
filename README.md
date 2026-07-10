# agents-pcb-describer-v2

Анализ BOM → бриф → топология → статья. Два процесса: **интерфейс** (одноразовый) и **воркер** (drain очереди), общее состояние в SQLite.

## Архитектура

1. `pcb-ui submit` создаёт job в SQLite и spawn’ит воркер.
2. Воркер прогоняет этапы, пишет артефакты; в HITL-режиме кладёт вопросы в БД и ставит job в `waiting_hitl`.
3. `pcb-ui questions` / `answer` — человек отвечает; UI снова spawn’ит воркер.
4. После ответа на вопрос 4 воркер пишет article/report → `done`.
5. `pcb-ui results` читает итог.

По умолчанию `submit` — **auto**: воркер всегда берёт primary, пользователя не спрашивает. HITL включается явно: `--hitl`.

## Установка

```bash
source .venv/bin/activate
pip install -e ".[dev]"
# .env: OPENAI_API_KEY, модели (см. .env.example)
```

БД по умолчанию: `data/pcb.db` (или `PCB_DB` / `--db`).

## Команды

```bash
# auto (по умолчанию): primary без вопросов + spawn воркера
pcb-ui submit L297 L298 ISO1450 STM32F303 \
  --project "система управления узлом поворота колеса робота" \
  --task "точное позиционирование привода" \
  --device "модуль управления шаговым приводом" \
  --object "шаговый привод / узел поворота колеса"

# HITL: вопросы пользователю
pcb-ui submit --hitl L297 L298 ISO1450 STM32F303 \
  --project "..." --task "..." --device "..." --object "..."

# неотвеченные вопросы (с контекстом job / BOM)
pcb-ui questions

# ответ: номер варианта (1-based) или свой текст
pcb-ui answer <question_id> --index 1
pcb-ui answer <question_id> --text "своя формулировка"

# статус и результаты
pcb-ui status
pcb-ui results [job_id]
pcb-ui results [job_id] --article-only

# воркер вручную (обычно не нужно — UI сам spawn’ит)
pcb-worker --db data/pcb.db
```

## Веб-консоль

```bash
# в .env: WEB_PASSWORD=...
pcb-web
# http://127.0.0.1:8080
```

Страницы: jobs / история артефактов, новый job (пресеты project/task/device/object), HITL-вопросы, редактор промптов агентов (system/user, без схем).

Точки HITL: вопросы 1–3 (intent, open question, topology problem) после сбора кандидатов; вопрос 4 (solution) — после ответа на 3.

## LangGraph Studio

```bash
langgraph dev
```

Граф в Studio — auto-путь (без SQLite HITL). HITL — через `pcb-ui` / `pcb-worker`.

## Модули

| Модуль | Роль |
|--------|------|
| `agent/models.py` | схемы |
| `agent/research|compare|probe|topology|article|report` | этапы |
| `agent/hitl_logic.py` | выбор primary без interrupt |
| `agent/pipeline.py` | оркестрация для воркера |
| `agent/db.py` | SQLite |
| `agent/prompts/` | редактируемые промпты |
| `agent/worker.py` / `agent/ui.py` | CLI процессы |
| `agent/web/` | веб-консоль |
| `agent/graph.py` | wiring для Studio |

## Тесты

```bash
pytest
```
