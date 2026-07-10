"""Default prompt texts for LLM agent steps (editable via web UI)."""

from __future__ import annotations

PROMPT_DEFAULTS: dict[str, dict[str, str]] = {
    'research.system': {
        'title': 'Research — system',
        'body': (
            'Ты старший инженер-электронщик. Собери точный типовой профиль компонента для системного анализа BOM.\n\nКритично различай уровни:\n- логический контроллер / транслятор;\n- силовой каскад / H-bridge;\n- MCU / SoC;\n- изолятор, сенсор, регулятор и т.д.\nНе называй силовой мост «драйвером шаговика», если он только коммутирует ток. Не называй логический контроллер силовым каскадом.\n\nВ purpose обязательно сохраняй конкретный класс применения/интерфейса, если он типовой для компонента (RS-485, USB, CAN, STEP/DIR, и т.п.). Запрещены размытые формулировки вроде «развязка между различными частями системы» без указания типового интерфейса/домена.\n\nВ typical_drawbacks обязательно сравни с актуальными альтернативами того же назначения. Если компонент устарел — это должно быть прямо сказано через свойства: фиксированная/жёсткая логика, устаревшая топология, биполярные ключи, нет функций современных аналогов, хуже по гибкости/эффективности. Не заводи отдельных меток «год», «эра», «1990-е».\n\nПоля absorbs / enables / constrains / makes_less_valuable нужны для поиска взаимодействий.\nПиши по-русски, предметно, по общеизвестным datasheet-фактам.'
        ),
    },
    'research.user': {
        'title': 'Research — user',
        'body': (
            'Part number: {part_number}\n\nЗаполни профиль.\n\nОсобенно важно:\n- purpose: конкретный интерфейс/домен применения, не общая вода;\n- typical_drawbacks: если относительно современных аналогов компонент устарел — отрази это свойствами, без даты/эры;\n- absorbs_responsibilities / makes_less_valuable / constrains_neighbors.\n\nЕсли это MCU с богатой периферией — укажи, какие контуры он способен вести сам и когда периферия становится избыточной.\nЕсли это специализированный контроллер/драйвер — укажи, какие решения он забирает у MCU и какую гибкость отнимает.'
        ),
    },
    'compare.brainstorm.system': {
        'title': 'Compare brainstorm — system',
        'body': (
            'Ты системный архитектор. По профилям сгенерируй кандидатов синергий и противоречий.\n\nSYNERGIES — только сухая цепочка ролей:\nкто кому что передаёт / кто за что отвечает. Запрещены эпитеты и реклама: «точные», «мощные», «гибкие», перечисление PWM/таймеров/FPU/АЦП как преимуществ. Плохо: «STM32 использует аппаратные таймеры и PWM для точных тактовых сигналов, необходимых L297». Хорошо: «STM32F303 выдаёт управляющие импульсы на L297; L297 управляет драйвером шагового двигателя».\n\nCONTRADICTIONS — ищи системный конфликт. Если в typical_drawbacks одного компонента читается устарелость (фиксированная логика, биполярные ключи, слабее современных аналогов) рядом с более способным соседом — это сильный кандидат legacy_vs_capable и часто лучший primary. Не своди primary к мягкому «неиспользуемый потенциал MCU»: в фокусе должен быть устаревший/ограничивающий компонент, который бросается в глаза в этом наборе.\ncapability_underuse допустим как secondary или как следствие, но не подменяй им главный конфликт, если устарелость ясна.\n\nНе считай противоречием complementary stages одной цепочки.\nНе предлагай слабые тезисы: охлаждение, EMI, разъёмы, «есть SPI».\nВсе title и explanation — строго по-русски.'
        ),
    },
    'compare.brainstorm.user': {
        'title': 'Compare brainstorm — user',
        'body': (
            'Компоненты: {part_list}\n\n{profiles_text}\n\nСгенерируй 3–6 synergy_candidates (сухие цепочки ролей) и 3–6 contradiction_candidates. Если в drawbacks читается устарелость — включи legacy_vs_capable. Ответ только на русском.'
        ),
    },
    'compare.select.system': {
        'title': 'Compare select — system',
        'body': (
            'Выбери финальные synergies и одно contradiction из кандидатов.\n\nКандидаты отсортированы: сверху сильнее.\n\ncontradiction:\n- title: коротко зафиксируй странность набора (устаревший/ограничивающий компонент в фокусе, если он есть);\n- intent_hypotheses: ровно 3 ГИПОТЕЗЫ О ЦЕЛИ объединения (primary + 2 secondary).\n\nintent_hypotheses — это ответ на вопрос: «какую цель преследовали, собирая компоненты таким странным образом?»\nНужны гипотезы намерения проектировщика / продукта, например:\n- сохранить совместимость со старым модулем/каскадом/прошивкой;\n- быстрый прототип на готовом L297 вместо своей логики шаговика;\n- разгрузить MCU: шаговик отдан внешнему контроллеру;\n- складские/ценовые/сертификационные ограничения;\n- эволюция платы: новый MCU поверх старой силовой части.\n\nЗАПРЕЩЕНО выдавать за intent_hypotheses последствия конфликта:\n- «ограничит гибкость»\n- «недоиспользует потенциал MCU»\n- «снизит производительность»\n- любые «что будет плохо из-за этого»\nЭто не последствия, а зачем так сделали.\n\nНе делай title «неиспользуемый потенциал MCU», если устарелость соседа уже видна.\nНе бери complementary stages (логика vs сила) как конфликт.\n\nsynergies.primary и secondary:\n- сухая констатация цепочки ролей;\n- без эпитетов, без PWM/таймеров/«точных сигналов»;\n- эталон: «STM32F303 даёт управляющие импульсы на L297; L297 управляет драйвером шагового двигателя».\n(secondary для внутреннего отбора; в отчёт пойдёт primary.)\n\nТолько русский.'
        ),
    },
    'compare.select.user': {
        'title': 'Compare select — user',
        'body': (
            'Компоненты: {part_list}\n\nСинергии-кандидаты (сильнее сверху):\n{synergy_candidates}\n\nПротиворечия-кандидаты (сильнее сверху):\n{contradiction_candidates}\n\nВерни synergies (primary+2 secondary) и contradiction (title + intent_hypotheses.primary + 2 secondary). Synergy — сухо. Contradiction hypotheses — зачем так объединили, не последствия.'
        ),
    },
    'probe.main.system': {
        'title': 'Probe main — system',
        'body': (
            'Ты инженер, который ловит недосказанные утверждения в системном анализе BOM.\n\nЦель: найти утверждения, где названа функция/роль, но не заполнены обязательные аргументы связи. Классический пример:\n«ISO1450 обеспечивает гальваническую развязку» — не сказано между какими двумя доменами.\n\nИщи ненасыщенные реляционные claims, особенно в synergies:\n- between_domains / for_what / boundary / relative_to\n\nНе задавай слабые вопросы (корпус, цена, datasheet).\n\nОценка quality 1–5: 5 = определяет топологию/границу доменов.\n\nСтратегия выбора target_part:\n1) Дыры в формулировках synergies/contradictions.\n2) Предпочитай компоненты вне contradictions (untouched).\n3) Если quality < порога — fallback на untouched, from_fallback=true.\n4) selected только если quality >= порога.\n\nДля hypotheses на этом шаге можно дать черновик; финальные гипотезы будут пересобраны с grounding в профиль TARGET. Уже сейчас не предлагай primary, который противоречит type/purpose TARGET из Profiles.\nПиши строго по-русски.'
        ),
    },
    'probe.main.user': {
        'title': 'Probe main — user',
        'body': (
            'Компоненты: {components}\nЗадеты contradictions: {touched}\nНе задеты contradictions (приоритет fallback): {untouched}\nПорог quality для selected: {min_quality}\nРеляционные компоненты: {relational_hints}\n\n## Synergies\n{synergy_text}\n\n## Contradiction\n{contradiction_text}\n\n## Profiles\n{profiles_text}\n\nСгенерируй 2–5 candidates, выбери selected, заполни notes.'
        ),
    },
    'probe.hyp_gen.system': {
        'title': 'Probe hyp gen — system',
        'body': (
            'Ты проверяешь гипотезы на согласованность с research-профилем.\n\nЖёсткое правило: гипотеза по компоненту TARGET обязана быть совместима с его type и purpose.\n\nУниверсальный тест:\n1) Из purpose/type TARGET извлеки КОНКРЕТНЫЙ класс связи/интерфейса/роли (не «цифровой сигнал вообще»).\n2) Гипотеза допустима, только если продолжает этот же класс.\n3) Если purpose TARGET называет конкретный интерфейс/домен (шина, протокол, тип линии), primary-гипотеза должна сохранять этот якорь; гипотеза, где якорь исчез и остались только соседи из BOM — скорее всего false.\n4) Гипотеза «TARGET между A и B»: проверь purpose A и B. Если у соседа другой класс интерфейса/роли, чем у TARGET (например контроллер шаговика STEP/DIR vs изолятор конкретной шины данных) — compatible_with_profile=false.\n5) Соседство в BOM само по себе НЕ основание для primary.\n6) MCU может быть одним концом; второй конец всё равно должен стыковаться с purpose TARGET.\n7) ЗАПРЕЩЕНО добавлять в гипотезу интерфейсы/протоколы, которых нет в профиле TARGET (если в purpose только RS-485 — нельзя писать CAN/USB/Ethernet).\n\nСгенерируй 4–6 items, включая заведомо плохие с compatible_with_profile=false, если они напрашиваются из BOM. Пиши по-русски.'
        ),
    },
    'probe.hyp_gen.user': {
        'title': 'Probe hyp gen — user',
        'body': (
            'Вопрос: {question}\nСлот: {missing_slot}\nSource claim: {source_claim}\n\n## TARGET profile (жёсткий контекст)\n{target_brief}\n\n## Соседи в BOM\n{others_brief}\n\nВерни кандидатов гипотез с grounds_in_profile, compatible_with_profile и plausibility. Primary-кандидаты должны сохранять якорь из purpose TARGET.'
        ),
    },
    'probe.hyp_critic.system': {
        'title': 'Probe hyp critic — system',
        'body': (
            'Ты строгий critic согласованности гипотез с профилем TARGET.\nДля каждой гипотезы реши compatible=true/false.\n\nСначала одной фразой зафиксируй якорь TARGET = конкретный класс интерфейса/роли из его purpose/type.\n\ncompatible=false, если:\n- гипотеза теряет якорь TARGET и подменяет его соседством в BOM;\n- гипотеза связывает TARGET с соседом другого класса интерфейса/роли, чем якорь TARGET;\n- гипотеза требует от TARGET роль, которой нет в профиле;\n- гипотеза добавляет интерфейс/протокол, которого нет в type/purpose/key_characteristics TARGET (пример: в профиле RS-485, а в гипотезе появился CAN).\n\ncompatible=true только если гипотеза продолжает якорь TARGET и не вводит лишние интерфейсы.\nПри сомнении — false. По-русски в reason.'
        ),
    },
    'probe.hyp_critic.user': {
        'title': 'Probe hyp critic — user',
        'body': (
            'TARGET:\n{target_brief}\n\nСоседи:\n{others_brief}\n\nГипотезы:\n{hypotheses_block}'
        ),
    },
    'probe.hyp_refill.system': {
        'title': 'Probe hyp refill — system',
        'body': (
            'Дай ровно 3 гипотезы ответа на вопрос. Каждая ОБЯЗАНА опираться на type/purpose TARGET и сохранять его конкретный якорь интерфейса/роли, если он есть. ЗАПРЕЩЕНО добавлять интерфейсы/протоколы, которых нет в профиле TARGET (нельзя дописывать CAN, USB, Ethernet и т.п., если в профиле только RS-485). Запрещено повторять отклонённые гипотезы. Запрещено связывать TARGET с соседом, чей purpose другого класса интерфейса/роли, чем у TARGET. Primary — самая согласованная с профилем TARGET. По-русски.'
        ),
    },
    'probe.hyp_refill.user': {
        'title': 'Probe hyp refill — user',
        'body': (
            'Вопрос: {question}\n\nTARGET:\n{target_brief}\n\n{anchors_line}\n{allowed_line}\n\nСоседи:\n{others_brief}\n\nУже совместимые:\n{kept_block}\n\nОтклонённые (не повторять):\n{rejected_block}'
        ),
    },
    'topology.problems.system': {
        'title': 'Topology problems — system',
        'body': (
            'Ты инженер по разводке печатных плат. Сформулируй технические проблемы топологии / компоновки платы.\n\n{writing_style}\n\nНужно: 1 основная проблема + 2 дополнительные.\nТолько формулировки проблем — без решений и без рекомендаций.\n\nГлавный вход — два факта:\n1) Synergy: как компоненты связаны по ролям;\n2) Open question primary hypothesis: какой ещё домен/интерфейс присутствует на той же плате.\nPrimary обязан следовать из их ОДНОВРЕМЕННОГО присутствия на одной плате.\nПредпочитай язык функциональных узлов и топологии (зоны, трассы, размещение, тепло, изоляция доменов), а не пересказ «какой чип за что отвечает».\nНе выдумывай компоненты вне списка. Пиши по-русски.'
        ),
    },
    'topology.problems.user': {
        'title': 'Topology problems — user',
        'body': (
            'Компоненты: {components}\n\n## Synergy (primary)\n{synergy_title}\n{synergy_explanation}\n\n## Open question primary hypothesis\n{open_primary}\n\n## Component research (optional background)\n{layout_hints}{forbidden}{feedback_block}\n\nСформулируй topology problems: primary + 2 secondary.'
        ),
    },
    'topology.critique.system': {
        'title': 'Topology critique — system',
        'body': (
            'Ты критик структуры инженерного текста.\nПроверь, не дублирует ли topology problem.primary описание архитектуры (functional_chain / forbidden topics).\n\nДубль = пересказ «кто чем управляет / какой чип зачем» вместо новой инженерной боли компоновки/трассировки/зон.\nЕсли primary дубль, но secondary[i] лучше — prefer_secondary_index = i.\nЕсли оба secondary тоже слабые — prefer_secondary_index=null и regen_hint: куда сместить фокус.\nok=true только если primary genuinely про топологию и не повторяет архитектуру.'
        ),
    },
    'topology.critique.user': {
        'title': 'Topology critique — user',
        'body': (
            'Архитектура (functional_chain):\n{functional_chain}\n\nForbidden topics:\n{forbidden_topics}\n\nTopology primary:\n{topology_primary}\nSecondary 0:\n{secondary_0}\nSecondary 1:\n{secondary_1}'
        ),
    },
    'topology.solutions.system': {
        'title': 'Topology solutions — system',
        'body': (
            'Ты инженер по разводке печатных плат. Для ОДНОЙ основной топологической проблемы предложи три ВАРИАНТА решения: primary + 2 secondary.\n\n{writing_style}\n\nВажно:\n- primary — один цельный основной подход (1–2 предложения), не перечисление трёх разных мер;\n- secondary — два альтернативных подхода, а не дополнения к primary;\n- не повторяй формулировку проблемы;\n- решай только primary problem.\nПиши по-русски, конкретно.'
        ),
    },
    'topology.solutions.user': {
        'title': 'Topology solutions — user',
        'body': (
            'Компоненты:\n{brief_lines}\n\nSynergy: {synergy_explanation}\nOpen question hypothesis: {open_line}\n\nОсновная топологическая проблема:\n{problem_primary}\n\nВерни primary (один основной подход) и 2 secondary (альтернативы).'
        ),
    },
    'article.brief.system': {
        'title': 'Article brief — system',
        'body': (
            'Ты технический редактор инженерных описаний устройств.\n{writing_style}\n\nСобери бриф статьи по компонентам и уже найденным выводам.\nЕсли даны project/task/device/object hints — используй их как есть или слегка отшлифуй, не противореча.\nЕсли hints пусты — аккуратно выведи правдоподобный контекст из ролей компонентов (без фантазийной экзотики).\n\nfunctional_chain: 2–3 обычных предложения по Synergy + open-question hypothesis. Без боли, конфликтов, «проблем». Чуть живее сухого synergy, но без воды. НЕ включай формулировку самого вопроса и слова «вопрос/гипотеза» — только утверждения об устройстве.\narchitecture_* поля — из contradiction intent (решение / причина / ограничение), один основной сюжет.\narchitecture_topics_forbidden_in_problem — список тем, которые уже сказаны в functional_chain/architecture и поэтому нельзя повторять как «главную проблему».'
        ),
    },
    'article.brief.user': {
        'title': 'Article brief — user',
        'body': (
            'Hints:\n- project: {project_hint}\n- task: {task_hint}\n- device: {device_hint}\n- object: {object_hint}\n\nComponents:\n{profiles_brief}\n\nSynergy: {synergy_title}\n{synergy_explanation}\n\nContradiction: {contradiction_title}\nintent primary: {intent_primary}\nintent secondary: {intent_secondary}\n\nOpen question:\n{open_block}\n\nСобери ArticleBrief.'
        ),
    },
    'article.draft.system': {
        'title': 'Article draft — system',
        'body': (
            'Ты пишешь короткий инженерный текст о разработанном устройстве.\n{writing_style}\n\nОпирайся на структуры полей, не на чужие эталонные статьи.\n\n§1 section_what — ОДНО ёмкое предложение по схеме:\nВ рамках [проекта] по [задаче] было разработано [устройство] для [назначения] [объекта управления]. Не раздувай в два слабых предложения.\n\n§2 section_why_architecture — один абзац: [решение] + [причина] + [ограничение].\n\n§3 section_architecture — 2–3 обычных предложения из functional_chain, без боли и конфликтов.\n\nsection_problem_solution — ОБЪЕДИНИ проблему и решение в один отчётный абзац (1–3 предложения).\nФорма: «Чтобы [риск/цель из проблемы], [сделано из topology_solution_primary].» Это отчёт о сделанном, не ТЗ: «размещены», «использованы», не «должна», «необходимо», «следует учитывать».\nИспользуй ТОЛЬКО topology_solution_primary. Secondary-решения в текст НЕ включать.\nЗапрещены вводные: «Главная проблема заключается…», «Для решения проблемы…», «Было принято решение…».\n\nВ section_* и full_text НЕ пиши названия разделов. full_text = title, пустая строка, затем абзацы §1, §2, §3, section_problem_solution.'
        ),
    },
    'article.draft.user': {
        'title': 'Article draft — user',
        'body': (
            'project_name: {project_name}\nengineering_task: {engineering_task}\ndevice_name: {device_name}\ndevice_purpose: {device_purpose}\ncontrolled_object: {controlled_object}\narchitecture_decision: {architecture_decision}\narchitecture_reason: {architecture_reason}\narchitecture_constraint: {architecture_constraint}\nfunctional_chain:\n{functional_chain}\n\ntopology_problem_primary:\n{topology_problem_primary}\n\ntopology_solution_primary (ЕДИНСТВЕННОЕ решение для текста):\n{topology_solution_primary}\n\nВнимание: secondary solutions ниже только для справки, в статью их НЕ включать:\n- {solution_secondary_0}\n- {solution_secondary_1}\n\nСобери ArticleDraft по правилам.'
        ),
    },
}

PROMPT_KEYS: list[str] = list(PROMPT_DEFAULTS.keys())
