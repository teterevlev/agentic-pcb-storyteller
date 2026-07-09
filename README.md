# agents-pcb-describer-v2

LangGraph-пайплайн: анализ BOM → бриф → топология → статья.

## Поток

1. Research / Compare / Probe
2. **synthesize_article_brief** — досбор для §1–§3 (проект, задача, устройство, объект; архитектура из contradiction; functional_chain из synergy + open question)
3. Topology problems → **critique** (не дублировать архитектуру; secondary или regen) → solutions
4. **generate_article** — текст по плану §1–§5
5. report

Опциональный вход для §1: `project_hint`, `task_hint`, `device_hint`, `object_hint`.

## Запуск

### LangGraph Studio

```bash
source .venv/bin/activate
langgraph dev
```

### Консоль

```bash
source .venv/bin/activate
pip install -e .

# авто-выбор вариантов (как в Studio)
python -m agent.cli L297 L298 ISO1450 STM32F303 \
  --project "система управления узлом поворота колеса робота" \
  --task "точное позиционирование привода" \
  --device "модуль управления шаговым приводом" \
  --object "шаговый привод / узел поворота колеса"

# HITL: на ключевых шагах — номер варианта или свой текст
python -m agent.cli --hitl L297 L298 ISO1450 STM32F303 \
  --project "..." --task "..." --device "..." --object "..."
```

Точки HITL: сначала собираются кандидаты, затем **одним блоком** вопросы 1–3
(гипотеза цели, open question, топологическая проблема); вопрос 4 (решение)
задаётся отдельно после ответа на 3.

## Вход

```json
{
  "part_numbers": ["L297", "L298", "ISO1450", "STM32F303"],
  "project_hint": "система управления узлом поворота колеса робота",
  "task_hint": "точное позиционирование привода",
  "device_hint": "модуль управления шаговым приводом",
  "object_hint": "шаговый привод / узел поворота колеса",
  "hitl": false
}
```
