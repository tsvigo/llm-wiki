# Исследование готовых решений LLM Wiki (задание №12.5.4)

Дата исследования: 2026-12-23, Europe/Moscow.
Исполнитель: OpenCode V2 Cloud. Методические инструкции: `projectdocs2`, `philosophical-instruction`.
Статус: исследование выполнено; **решение о выборе направления принимает владелец**.

Назначение документа: выяснить, какие готовые решения позволяют сократить или исключить
собственную разработку LLM Wiki, и представить варианты дальнейшего развития.

Обозначения достоверности: 🟢 подтверждено надёжным источником или проверяемой логикой;
🟡 правдоподобно, но не подтверждено; 🔴 предположение или устаревшие сведения;
⬛ сведений недоступно. В таблицах раздела 6 используются обозначения задания:
🟢 возможность подтверждена исходниками, 🟡 ограничена или требует настройки,
🔴 отсутствует по подтверждённым данным, ⬛ проверить не удалось.
Сведения, заявленные только авторами проекта, помечены словом «авторы».

---

## 1. Методика и журнал поиска

### 1.1. Порядок работ

1. Изучены действующая документация проекта (`STATUS.md`, `docs/00-decisions.md`,
   `docs/01-requirements.md`, `docs/05-progress.md`, `docs/06-analog-research.md`),
   требования владельца (задание №12.5.4) и существующая реализация
   (`.config/llm-wiki/bin/`, `.config/llm-wiki/prompts/`, `.opencode/agents/llm-wiki-automation.md`).
2. Проверены прежние результаты исследования аналогов (`docs/06-analog-research.md`)
   — ответ на вопрос, почему проекты не рассматривались ранее, приведён в разделе 2.
3. Выполнен поиск по 9 обязательным проектам и самостоятельный поиск
   на русском и английском языках (журнал — раздел 1.3).
4. Для кандидатов получены метаданные GitHub API, README, а для части —
   исходники скачаны в `.tmp/llm-wiki-research/` и прочитаны (раздел 4).
   Скачанный код не исполнялся, не устанавливался и не запускался.
5. Составлены сравнительные таблицы (раздел 6), анализ собственных компонентов
   (раздел 7), варианты развития (раздел 9).

### 1.2. Площадки и фактический результат

| Площадка | Фактические действия 23.12.2026 | Результат |
|---|---|---|
| GitHub API | метаданные репозиториев: 9 обязательных + 15+ дополнительных; README через raw/API | 🟢 работал (core API) |
| codeload.github.com | скачивание 12 репозиториев в `.tmp/llm-wiki-research/` | 🟢 12/12 распакованы, код не запускался |
| npm registry | метаданные `@jehudarajasa/memex-skills`, поиск `llm wiki karpathy` (10 пакетов) | 🟢 |
| SearXNG (локальный) | 14 запросов ru/en (раздел 1.3) | 🟡 частично: часть запросов с пустой выдачей при живом инстансе; ошибки не признаны отсутствием решений |
| PyPI | `pypi.org/search/?q=llm-wiki` | 🟡 HTTP 200, страница выдачи; отдельные карточки пакетов проверены по метаданным GitHub (kytmanov) |
| llm-wiki.net | главная и структура ссылок | 🟢 HTTP 200; сайт принадлежит `github.com/nvk/llm-wiki` |
| Официальный материал Карпатого | gist `442a6bf555914893e9891c11519de94f`, karpathy.ai/llmwiki | 🟢 упоминается всеми исследованными проектами как источник концепции |
| Codeberg | — | 🔴 недоступен (ограничение прежних исследований сохраняется) |
| SourceForge | — | 🔴 автоматические запросы блокируются (HTTP 403, прежнее ограничение) |
| F-Droid | — | 🔴 прежняя ошибка 502 не перепроверялась; приложений Notion в F-Droid ранее не найдено |
| websearch (встроенный) | — | 🔴 HTTP 402 — платный; запрещён заданием, не использовался |
| GitLab / каталоги навыков OpenCode | — | ⬛ отдельный перечень не выгружался; найденные OpenCode-навыки обнаружены через GitHub/npm (nvk, memex, Astro-Han) |

### 1.3. Журнал поисковых запросов (SearXNG, 23.12.2026)

| # | Запрос | Язык | Результат (топ) |
|---|---|---|---|
| 1 | Karpathy LLM Wiki implementation | en | Medium-обзор 5 реализаций; lucasastorian/llmwiki; falconer.com; Reddit |
| 2 | Notion LLM Wiki automation | en | Notion Marketplace шаблон; sintesi.studio (Notion + агенты); HemachandranD/notionwiki |
| 3 | LLM Wiki local LLM llama.cpp | en | (частично пусто; закрыто запросами 9–12) |
| 4 | готовая реализация LLM Wiki | ru | Habr, обзоры ru |
| 5 | автоматическое ведение базы знаний Notion | ru | sintesi.studio, обзоры |
| 6 | OpenCode knowledge management skill | en | Astro-Han, llm-wiki.net, praneybehl |
| 7 | Karpathy LLM Wiki Notion | en | Notion Marketplace; sintesi.studio; andrewchow.ca; palette.team |
| 8 | LLM Wiki SQLite knowledge base | en | Oshayr/LLM-Wiki; ra-h.app (БД вместо файлов); Reddit Obsidian |
| 9 | LLM Wiki knowledge graph self hosted | en | nashsu/llm_wiki; deepset.ai; bholmes.dev; swarmvault.ai |
| 10 | OpenCode LLM Wiki skill | en | skillsllm.com; Astro-Han; llm-wiki.net; praneybehl |
| 11 | Notion automatic knowledge management AI agent | en | Notion Agent (официальные страницы Notion) |
| 12 | ЛКБ локальная база знаний с нейросетью | ru | нецелевые результаты (научные сборники) — нет проектов |
| 13 | автоматическое связывание знаний wiki нейросеть | ru | Habr (X5Tech, Raft), обзоры ru |
| 14 | автоматическая обработка источников база знаний | ru | обзоры SaaS, Habr, Yandex Cloud (RAG) |

Запросы, закрытые через GitHub/npm API: `llm wiki karpathy` (npm), метаданные
Oshayr/LLM-Wiki, SamurAIGPT/llm-wiki-agent, atomicstrata/llm-wiki-compiler,
kytmanov/synto, alirezarezvani/claude-skills, llm-wiki-mcp, create-opc-wiki,
pi-llm-wiki, kenhuangus/llm-wiki.

### 1.4. Ограничения методики

1. Скачаны и прочитаны 12 репозиториев из 25+ найденных; остальные оценены
   по метаданным и README — их технические выводы помечены 🟡/⬛.
2. Скачанный код не запускался, сборка и тесты не выполнялись (запрет задания) —
   работоспособность не подтверждена, только статическое чтение.
3. Codeberg, SourceForge, F-Droid, платный websearch недоступны — полнота
   выборки не гарантируется. Ошибка поисковика не означает отсутствия решений.
4. Не проверялась фактическая работа интеграций с OpenCode V2 `2.6.3`
   (установка запрещена) — только чтение манифестов и README.
5. Метаданные GitHub получены «на лету» 23.12.2026; количество звёзд и даты
   push могут измениться.

---

## 2. Почему перечисленные проекты не рассматривались ранее

Прежние исследования (`docs/06-analog-research.md`, задания №3, №4, №10.1.x, №12.5)
решали **узкие задачи**, а не задачу выбора полной реализации LLM Wiki:

| Прежнее исследование | Задача | Почему проекты №12.5.4 не входили в выборку |
|---|---|---|
| №3 — резервирование Notion | Как копировать Notion | Искались инструменты бэкапа (pagesafe и др.), а не wiki-системы |
| №4 — аудит pagesafe | Безопасность конкретного инструмента | Область — один пакет |
| №10.1.1 — Notion → SQLite | Локальное зеркало/база | Искались мосты Notion→СУБД; полные LLM Wiki-системы не были целью (в выборке — 21 запрос `notion …`, не `karpathy llm wiki`) |
| №10.1.2 — Notcrawl | Углублённый аудит зеркала | Область — один инструмент |
| №12.5 — безопасная запись | Как безопасно писать в Notion | Поиск шёл по безопасности записи/интеграциям Notion; вывод «существенно лучшего готового решения нет» (docs/05-progress.md, №12.5) относился **к задаче безопасной записи**, а не к задаче «вся LLM Wiki целиком». Девять проектов №12.5.4 в тех заданиях не перечислялись и не проверялись |
| №12.1 — поиск для автоматизаций | Готовые планировщики/агенты | Найден `different-ai/opencode-scheduler`; wiki-системы вне области |

Таким образом, пробел не в ошибке прежнего выбора, а в **смене задачи**:
раньше искались компоненты (бэкап, зеркало, запись), теперь — полные реализации
концепции Карпатого. Документ `docs/06-analog-research.md` сохраняется без изменений.

---

## 3. Перечень найденных проектов (ссылки)

### 3.1. Обязательные проекты задания

| № | Проект | Ссылка | Лицензия (факт) | Метаданные 23.12.2026 |
|---|---|---|---|---|
| 1 | karpathy-llm-wiki (Astro-Han) | https://github.com/Astro-Han/karpathy-llm-wiki | MIT | 2 970★, Python, push 23.07.2026, 12 issues |
| 2 | llm-wiki-plugin (praneybehl) | https://github.com/praneybehl/llm-wiki-plugin | MIT | 137★, Python+TS, push 29.10.2026 |
| 3 | memex-skills (npm) | https://www.npmjs.com/package/@jehudarajasa/memex-skills | MIT | 1.2.1, изменён 07.12.2026, 4 версии, repo `jehudarajasa/skills` |
| 4 | llm-wiki.net | https://llm-wiki.net/ | MIT (сайт → `github.com/nvk/llm-wiki`) | сайт HTTP 200; репозиторий 1 637★, Python, push 25.10.2026 |
| 5 | llm-wiki (micuintus) | https://github.com/micuintus/llm-wiki | MIT | 38★, push 26.10.2026, npm-пакет |
| 6 | llm_wiki (nashsu) | https://github.com/nashsu/llm_wiki | **GPLv3** (LICENSE прочитан; API — NOASSERTION) | 22 422★, TypeScript, push 21.10.2026, 40 МБ |
| 7 | llm-wiki (ddsyasas) | https://github.com/ddsyasas/llm-wiki | MIT | 78★, сайт llmwiki.cc, BYOK/OpenRouter (авторы) |
| 8 | llmwiki (lucasastorian) | https://github.com/lucasastorian/llmwiki | Apache-2.0 | 1 846★, Python+TS, local+remote, MCP |
| 9 | **Notion-wiki (kashyaparjun)** | https://github.com/kashyaparjun/Notion-wiki | **лицензии нет** | 1★, 1 коммит; SKILL.md 281 стр. — прямая работа с Notion |

### 3.2. Дополнительно найденные проекты (самостоятельный поиск)

| Проект | Ссылка | Лицензия | Метаданные 23.12.2026 | Приоритет |
|---|---|---|---|---|
| nvk/llm-wiki | https://github.com/nvk/llm-wiki | MIT | 1 637★, Python, push 25.10.2026, плагины Claude/Codex/DSH/**OpenCode** | высокий |
| HemachandranD/notionwiki | https://github.com/HemachandranD/notionwiki | MIT | Python, npm-пакет `notionwiki`, мост Notion → `raw/` | высокий (Notion) |
| SamurAIGPT/llm-wiki-agent | https://github.com/SamurAIGPT/llm-wiki-agent | MIT | 3 805★, Python, push 21.12.2026 | высокий |
| atomicstrata/llm-wiki-compiler | https://github.com/atomicstrata/llm-wiki-compiler | MIT | 2 343★, TypeScript, push 23.12.2026, npm `llm-wiki-compiler@1.7.0` | средний |
| GD4AI/obsidian-llm-wiki | https://github.com/GD4AI/obsidian-llm-wiki | Apache-2.0 | 918★, TypeScript, push 17.12.2026, Obsidian-плагин, **русский** | средний |
| kytmanov/obsidian-llm-wiki-local | https://github.com/kytmanov/obsidian-llm-wiki-local | MIT | 863★, Python/PyPI, **maintenance mode** → synto | средний |
| kytmanov/synto | https://github.com/kytmanov/synto | MIT | 274★, Python, 100% local с Ollama | средний |
| pi-llm-wiki (zosmaai) | https://github.com/zosmaai/pi-llm-wiki | MIT | 649★, TypeScript, OKF v0.2 | низкий |
| Oshayr/LLM-Wiki | https://github.com/Oshayr/LLM-Wiki | MIT | 51★, Python, push 26.04.2026 | низкий |
| llm-wiki-mcp | https://github.com/sumitroajiprabowo/llm-wiki-mcp | MIT | 6★, TypeScript, push 23.12.2026 | низкий |
| create-opc-wiki (npm) | https://www.npmjs.com/package/create-opc-wiki | MIT | 5★, TypeScript, 26.04.2026 | низкий |
| @harrylabs/llm-wiki-karpathy (npm) | npm | ⬛ не проверена | 0.4.4, 13.04.2026, Obsidian/Obsidian-CLI/MCP | низкий |
| @equationalapplications/core-llm-wiki (npm) | npm | ⬛ не проверена | 9.23.1, 08.12.2026, OKF-конформанс | низкий |
| kenhuangus/llm-wiki | https://github.com/kenhuangus/llm-wiki | **нет** | 24★, Python, push 06.04.2026 | низкий |
| alirezarezvani/claude-skills | https://github.com/alirezarezvani/claude-skills | MIT | 31 574★ (монорепо, включает llm-wiki skill) | низкий |
| Notion Marketplace «LLM Wiki Template» | https://www.notion.com/templates/llm-wiki | ⬛ шаблон | шаблон Notion без кода | справочно |
| sintesi.studio: LLM Wiki в Notion | https://www.sintesi.studio/blog/karpathy-llm-wiki-notion-custom-agents | статья | опыт создания LLM Wiki в Notion кастом-агентами | справочно |
| SamurAIGPT и др. конкуренты из GD4AI | direct-competitors в README_GD4AI | — | nashsu, SamurAIGPT, atomicstrata подтверждены как основные конкуренты | справочно |

---

## 4. Результаты проверки исходников (не только README)

Скачано в `.tmp/llm-wiki-research/` (код не исполнялся):

| Каталог | Объём | Что прочитано |
|---|---|---|
| `kashyaparjun_Notion-wiki/` | 84 КБ, 15 файлов | **SKILL.md целиком (281 стр.)**, оба bash-скрипта, шаблоны references/ |
| `HemachandranD_notionwiki/` | 932 КБ, 85 файлов | README, `pyproject.toml`, `src/notion_wiki/token.py`, структура src/ (3 923 стр. Python), tests/ (2 438 стр.) |
| `Astro-Han_karpathy-llm-wiki/` | 428 КБ, 16 файлов | **SKILL.md целиком (233 стр.)**, `scripts/check_evidence.py` (шапка+регулярные выражения), tests, references/ |
| `praneybehl_llm-wiki-plugin/` | 6,1 МБ, 252 файла | SKILL.md (211 стр.), состав skills/ (18 скриптов Python, 7 925 стр.), server/src (TS, 7 896 стр.) |
| `nvk_llm-wiki/` | 9,0 МБ, 998 файлов | README (установка для OpenCode), структура plugins/llm-wiki-opencode (SKILL.md + 23 references), profiles/, benchmarks/, tests/ |
| `lucasastorian_llmwiki/` | 8,1 МБ, 494 файла | README (локальный режим, MCP-тулзы, архитектура), состав api/ mcp/ converter/ (~18 131 стр. Python, ~27 556 стр. TS) |
| `kytmanov_obsidian-llm-wiki-local/` | 1,5 МБ, 114 файлов | README (Ollama по умолчанию, OpenAI-compatible, maintenance mode), список tests/ |
| `jehudarajasa_skills/` | 548 КБ, 62 файла | `plugins/memex-skills/index.js` целиком, состав skills/ (ingest, lint-wiki, digest), tests JS |
| `GD4AI_obsidian-llm-wiki/` | 14 МБ, 1008 файлов | README (метаданные: 15+ провайдеров, 14 языков, PPR-поиск, PDF/Office ingest), структура src/ |
| `SamurAIGPT_llm-wiki-agent/` | 352 КБ, 36 файлов | `pyproject.toml` (markitdown, tqdm), состав tools/ (ingest/query/lint/refresh/heal/build_graph/pdf2md), tests/ |
| `micuintus_llm-wiki/` | 100 КБ, 15 файлов | состав: SKILL.md + 7 references (минимальный skill), package.json |
| `atomicstrata_llm-wiki-compiler/` | 41 МБ, 4064 файла | README (1.7.0, защита от SSRF, провайдеры, viewer, MCP), ARCHITECTURE.md, SOURCES_CONTRACT.md |

### 4.1. kashyaparjun/Notion-wiki — особое внимание (Notion)

**Назначение.** Skill для агента: ведение Karpathy-стиля wiki **внутри одного корневого
страничного узла Notion**. Четыре операции: `init`, `update`, `query`, `lint`
(`SKILL.md`, строки 8–13).

**Фактические возможности (по SKILL.md):**

- Хранение: Notion; структура `Raw / Articles / Archives / System` под корневой
  страницей; системные страницы `index` и `log` (строки 57–74).
- Ключ апсерта — метаданное поле `Slug` в теле страницы; поля `Type`, `Topic`,
  `Summary`, `Source URL`, `Published`, `Collected`, `Updated`, `Raw Slugs`,
  `Related Slugs` (строки 76–86).
- `update`: две фазы — захват raw (неизменяемый) и компиляция статей; слияние
  по тезису, каскадные обновления, пересчёт обратных ссылок; билинейные бэклинки
  с требованием «настоящих» link-объектов Notion (строки 128–194).
- `query`: чтение `index`, синтез ответа, архивация по явной просьбе (строки 197–224).
- `lint`: детерминированные автоправки (index, ссылки, Raw Slugs, симметрия
  бэклинков) + эвристические отчёты (противоречия, устаревание, сироты) —
  отчёт без автоправки (строки 227–266).
- Протокол валидации после записи: перечитывание структуры и проверка
  link-объектов (строки 268–279).
- Два скрипта `scripts/validate_notion_wiki_quality.sh` (73 стр.) и
  `scripts/verify_source_types.sh` (22 стр.): Notion REST API
  (`api.notion.com/v1`, `Notion-Version: 2022-06-28`), токен из
  `NOTION_API_KEY`, `curl` + `jq`.

**Инструменты записи.** Skill рассчитан на MCP-инструменты рантайма:
`notion-search`, `notion-fetch`, `notion-create-pages`, `notion-update-page`;
при их отсутствии требует явно сообщить об этом (строки 34–52). Настройка
описана для Codex (`codex mcp add notion --url https://mcp.notion.com/mcp`).

**Оценка:**

- 🟢 самая прямая реализация «LLM Wiki в Notion» из найденных; модельные
  операции описаны строго, есть инварианты (append-only log, raw неизменяем).
- 🔴 **лицензии нет** — юридически не свободен к заимствованию; 1★, 1 коммит —
  сопровождение и качество не подтверждены.
- 🔴 **запись выполняется моделью напрямую** через MCP-инструменты: нет
  детерминированного исполнителя, нет журнала intent до записи, нет проверки
  состояний целей, нет разделения «черновик плана / подтверждение / исполнение»,
  нет резервирования перед изменением, нет защиты от повторного исполнения
  сверх идемпотентности апсерта по Slug.
- 🔴 скрипты валидации используют полный токен интеграции и читают структуру
  напрямую; предварительного просмотра изменений не предусмотрено.
- ⬛ поведение при обрыве записи, при ручных правках владельца, при
  конкурирующих агентах — в исходниках не описано.
- 🟡 совместимость с OpenCode V2: инструменты `notion-*` у нас присутствуют
  (Notion MCP настроен), но штатная установка skill для Codex; ручное
  подключение возможно, **настройки OpenCode в №12.5.4 не изменялись**.

**Вывод:** ближайший кандидат на **основу** вариантов В/Г/Е для Notion-части,
но без наших гарантий безопасности записи; лицензионный статус блокирует
прямое заимствование кода.

### 4.2. Astro-Han/karpathy-llm-wiki

**Назначение.** Agent-Skills-совместимый skill: `raw/` (неизменяемые источники)
→ `wiki/` (статьи), запросы со ссылками, lint.

**Факты по исходникам:**

- `SKILL.md` (233 стр.): операции Ingest (Fetch → Triage → Compile →
  Cascade → Post-Ingest), Research, Query (с архивацией), Lint; конвенции
  структуры `wiki/<topic>/<article>.md`, `index.md`, `log.md`.
- **Grounding Invariant** (строки 44–46): каждое «нагружающее» утверждение
  должно существовать дословно в связанных raw-файлах; компиляция —
  «locate before you write», lint — механическая проверка.
- `scripts/check_evidence.py` (report-only, не модифицирует файлы): три прохода —
  fidelity (кандидаты: цитаты 15+ символов, ISO-даты, «специфичные» числа),
  evidence errors (недоступные raw), inventory (raw без ссылок);
  границы проверки заморожены в docstring.
- `tests/test_check_evidence.py` — тесты на скрипт; `references/` — 4 шаблона.
- Зависимости: Python 3 стандартная библиотека (скрипт), сам skill — без кода.

**Оценка:** 🟢 качество исходников высокое, документация строгая; 🟢 MIT;
🟡 дата последнего push 23.07.2026 — активность средняя (12 открытых issues);
🔴 Notion-поддержки нет (только файлы); ⬛ русского интерфейса нет (EN);
🟡 локальная LLM возможна — skill агент-независим, ограничений на провайдера нет.
**Наиболее заимствуемый компонент: `check_evidence.py` + методология lint.**

### 4.3. praneybehl/llm-wiki-plugin

**Назначение.** Skill + Claude Code plugin + MCP-сервер (hosted) для wiki
в любой точке файловой системы или по URL.

**Факты по исходникам:**

- `skills/llm-wiki/SKILL.md` (211 стр.): три слоя (raw / wiki / schema
  `SCHEMA.md`), три операции (ingest / query / lint); два бэкенда — локальная
  папка или hosted URL через MCP-тулзы (`wiki_overview`, `wiki_read`,
  `wiki_search`, `wiki_commit`, `wiki_history`, `wiki_graph`, `wiki_lint`,
  `wiki_raw`); опциональный decision-layer (по умолчанию выключен).
- 18 Python-скриптов в `skills/llm-wiki/scripts/` (7 925 стр.): `init_wiki.py`,
  `wiki_lint.py`, `wiki_search.py` (гибридный поиск), `wiki_graph_extract.py`,
  `wiki_graph_lint.py`, `wiki_evolve*.py` (улучшение скилла по опыту задач),
  `wiki_remote.py` (stdlib-only клиент hosted-режима), `wiki_decide.py`.
- Граф-слой: `graph/` (nodes.jsonl, edges.jsonl, graph.sqlite, graph.graphml),
  `ontology.yaml`; типизированные рёбра требуют источника и цитаты.
- `server/src/` (TS, 7 896 стр.): `core/bm25.ts`, `core/vectors.ts`,
  `core/lint.ts`, `core/graph*.ts`, `mcp/server.ts`, `oauth/authorize.ts`,
  `http/auth.ts` — hosted-сервер с авторизацией.
- Упомянуты FastEmbed и sqlite-vec (по README/докам) — локальные эмбеддинги.

**Оценка:** 🟢 MIT, богатый функционал, есть тесты и CI; 🟡 push 29.10.2026;
🟡 сложность высокая (Python + TS-сервер + OAuth + hosted) — сопровождение
тяжёлое; 🔴 Notion нет; ⬛ русского нет; 🟡 локальная LLM — только через
самого агента и эмбеддинги; сервер hosted — облачный (данные на своей
инфраструктуре или self-host через Cloudflare).

### 4.4. npm `@jehudarajasa/memex-skills`

**Факты:** MIT, v1.2.1 (07.12.2026), 4 версии; репозиторий
`github.com/jehudarajasa/skills`, каталог `plugins/memex-skills`.

- `index.js` (прочитан целиком): OpenCode-плагин — добавляет
  `skills.paths` к каталогу скиллов. Совместимость с OpenCode заявлена
  (`opencode-plugin` в keywords), установка —
  `opencode plugin --global @jehudarajasa/memex-skills`.
- Три скилла: `skills/ingest/SKILL.md`, `skills/lint-wiki/SKILL.md`,
  `skills/digest/SKILL.md` + `references/vault.md`, `AGENTS.example.md`,
  `test/` (JS-тесты, `fetch_transcript.sh`).

**Оценка:** 🟢 минимальный объём, честный MIT, тесты; 🟡 только skill-слой
(без исполнителя и журналов); 🔴 Notion нет; ⬛ глубина проверки ограничена
прочтением обвязки и состава; 🔴 установка — изменение настроек OpenCode,
**в №12.5.4 запрещена**; API `config.skills.paths` в V2 `2.6.3` не проверялся ⬛.

### 4.5. llm-wiki.net → nvk/llm-wiki

**Факты:** сайт HTTP 200, все ссылки ведут на `github.com/nvk/llm-wiki` (MIT,
1 637★, Python, push 25.10.2026). Значок «LLM Wiki» на X (@LLMWIKI).

- README: Ideas → Research → Projects (промоушен одобренных брифов), параллельные
  исследования, каталоги коллекционеров, session memory, ingestion, compilation,
  audits, querying, артефакты; совместимость с Obsidian; **пять рантаймов**:
  Claude Code, Codex, DeepSeek Harness, **OpenCode**, portable agents.
- Установка для OpenCode (README, строки 144–179): запись URL SKILL.md в
  `instructions` проектного или глобального `opencode.json` + `permission.
  external_directory` для хаба; либо локальная копия в `~/.config/opencode/AGENTS.md`;
  query-only пресет; web search — `OPENCODE_ENABLE_EXA=1`.
- Состав: `plugins/llm-wiki-opencode/` (SKILL.md wiki-manager + 23 references:
  ingestion, linting, indexing, compilation, refresh, checkpoints, sessions,
  audit, specialists, datasets…), `plugins/llm-wiki/`, `profiles/` (ds4,
  query-lite), `benchmarks/`, `tests/`, `bin/llm-wiki`, changelog до v1.0.0
  («Stable identity, honest provenance»).

**Оценка:** 🟢 самая широкая реализация из найденных, есть OpenCode-упаковка,
тесты, бенчмарки; 🟢 MIT; 🟡 push 25.10.2026; 🔴 Notion нет (Obsidian/файлы);
🟡 требует правки `opencode.json` (в №12.5.4 запрещено) и, возможно, внешних
каталогов; ⬛ локальная LLM не заявлена явно — профиль `ds4` намекает на
DeepSeek, но llama-server/Qwen не подтверждены; ⬛ русского интерфейса нет.

### 4.6. micuintus/llm-wiki

Минимальный agent-agnostic skill: `llm-wiki/SKILL.md` + 7 references
(synthesis-and-archive, quality, source/SCHEMA templates, session-recipes),
npm-пакет, MIT, 38★, push 26.10.2026. 🟢 чистый и мелкий; 🔴 Notion нет,
исполнителя/журналов нет; ⬛ функции подтверждены только составом файлов.

### 4.7. nashsu/llm_wiki

Десктопное кроссплатформенное приложение (TypeScript, 22 422★, 40 МБ,
push 21.10.2026). README: двухшаговый CoT-ingest с трассируемостью источников
и инкрементальным кэшем, мультимодальный захват изображений из PDF с подписями
от vision-LLM, изображения в поиске с превью; README на EN/CN/JA/KO.

**Лицензия: GNU GPL v3** — файл `LICENSE` прочитан напрямую (GNU GENERAL
PUBLIC LICENSE Version 3, «Copyright (C) 2024-2026 Yong Su»); GitHub API
показывает `NOASSERTION` из-за нестандартной шапки.

**Оценка:** 🟢 крупнейшая реализация по звёздам; 🔴 GPL v3 — заимствование
кода в наш проект создаёт копилейные обязательства; 🔴 Notion нет; ⬛
локальная LLM и русский не проверялись (не скачивался — 40 МБ); ⬛ установка —
десктопное приложение (дистрибутивы), Ubuntu — «авторы» заявляют кроссплатформенность.

### 4.8. ddsyasas/llm-wiki

MIT, 78★, сайт llmwiki.cc; по README (изучен ранее): BYOK (OpenRouter),
деплой своего wiki-сайта. 🔴 Notion нет; ⬛ локальная LLM не подтверждена
(BYOK подразумевает облачные ключи); ⬛ исходники не скачивались.

### 4.9. lucasastorian/llmwiki

Автономное «личное Википедии»: nightly-синтез, клиппер, MCP.

**Факты по исходникам:** Apache-2.0; Python ~18 131 стр. (`api/`, `converter/`,
`mcp/`) + TS ~27 556 стр. (`web/`, `extension/`); `docker-compose.yml`;
локальный режим: `./llmwiki open <папка>` → API на `127.0.0.1`, SQLite +
файловая система (`VaultFS`), loopback-only; hosted: Postgres + S3; MCP-тулзы
(`guide`, `create_knowledge_base`, `search`, `read`, `create`, `edit`,
`append`…); конвертер PDF/Office (LibreOffice, опц. `MISTRAL_API_KEY` —
README, строка 38); Chrome-расширение; «Writes go to the source of truth
first».

**Оценка:** 🟢 качество и полнота высокие, локальный режим без облака;
🔴 **ориентация на Claude**: nightly Claude Routine, Claude Desktop/Cowork —
автономная работа с Qwen через llama-server не подтверждена ⬛ (MCP-сервер
технически подключаем к любому клиенту, но расписания и рутины — Claude);
🔴 тяжёлые зависимости (Node 20+, Python 3.11+, LibreOffice, Supabase для
hosted); ⬛ русского нет; 🟡 Ubuntu — «авторы» заявляют macOS/Linux.

### 4.10. HemachandranD/notionwiki — мост Notion → raw-слой

**Назначение (README):** однонаправленный мост: опрашивает Notion, конвертирует
страницы в Markdown, раскладывает по `raw/notion/`; **записи в Notion нет**;
Notion — источник истины, wiki строится ассистентом локально.

**Факты по исходникам:**

- MIT; `pyproject.toml`: `notionwiki` 0.1.6, Python ≥3.11, зависимости httpx,
  keyring, pyyaml, typer, rich, tomli-w, questionary; опционально graph
  (fastapi/uvicorn) и daemon (apscheduler); dev: pytest, respx, ruff.
- Команды: `init`, `pull` (`--full`, `--json`), `status`, `open`, `graph`
  (`--serve` на 127.0.0.1:7777), `lint`, `service install|uninstall|status`
  (systemd timer на Linux — `src/notion_wiki/schedule/linux.py`), `daemon`.
- Токен: `src/notion_wiki/token.py` — **OS keyring**, не в конфиге;
  `NOTION_WIKI_TOKEN` как переменная окружения.
- Состав src/ (3 923 стр.): `notion/client.py`, `rate_limit.py`,
  `ingest/pull.py`, `poller.py`, `writer.py`, `store/db.py`, `archive.py`,
  `lock.py`, `convert/blocks.py`, `database.py`, `assets.py`, `graph/*`,
  `daemon.py`; tests/ — 2 438 стр. (клиент, конвертер, локи, архив, daemon,
  scope, lint, schedule).
- Архитектура: три слоя (Notion → bridge → raw/wiki), raw неизменяем,
  архивация при перезаписи (`store/archive.py`), журнал `daemon_log.md`,
  файловый лок (`store/lock.py`).

**Оценка:** 🟢 лучший найденный **готовый мост Notion → локальная Wiki**;
🟢 MIT, ключевой подход (keyring, локи, архив, тесты) — качество высокое;
🟡 0.1.6 — молодой проект, push в GitHub не сверялся по дате ⬛;
🔴 запись в Notion отсутствует (намеренно); 🔴 наша задача записи им не
закрывается; ⬛ русского нет; 🟡 Ubuntu — systemd-планировщик поддерживается;
🟡 замена/дополнение к Notcrawl: Notcrawl даёт зеркало всей базы в SQLite
(FTS5, снимки), notionwiki — слой `raw/` markdown для агента. Это разные
роли, конфликт не очевиден.

### 4.11. SamurAIGPT/llm-wiki-agent

MIT, 3 805★, Python, push 21.12.2026 (самый свежий из крупных). Состав:
`tools/` — `ingest.py`, `query.py`, `lint.py`, `refresh.py`, `heal.py`,
`build_graph.py`, `pdf2md.py`, `file_to_md.py`, `health.py`; `wiki/`
(overview/index/log), `raw/`, `graph/`, `tests/` (health, нормализация
имён сущностей, pdf2md); `pyproject.toml`: Python ≥3.10,<3.14, зависимости
`markitdown[all]`, `tqdm`. Есть CLAUDE.md/GEMINI.md/AGENTS.md — мультиагентная
упаковка, `docs/automated-sync.md`.

**Оценка:** 🟢 инструментальный подход (детерминированные скрипты вокруг
LLM), свежая активность, тесты; 🟢 MIT; 🔴 Notion нет; ⬛ русский/локальная
LLM не проверялись; 🟡 качество кода по составу — среднее+ (скрипты-тулзы,
без сервера).

### 4.12. atomicstrata/llm-wiki-compiler

MIT, 2 343★, TypeScript, npm `llm-wiki-compiler@1.7.0` (22.12.2026), 41 МБ.
README: локальная Markdown-wiki из заметок/PDF/транскриптов/веб-страниц,
цитаты первоисточников, MCP (`llmwiki serve --http`), viewer,
Lifecycle Profiles, снятие утверждений при изменении источника
(«changed sources withdraw what they no longer support»), защита web-ingest
от SSRF (запрет loopback/private без `--allow-private-origin`, лимиты
32 MiB/5 редиректов/30 с), провайдеры чата/тулзов отдельно от эмбеддингов,
`llmwiki proof` — проверка факта без API-ключа. ARCHITECTURE.md,
SOURCES_CONTRACT.md, CI, bun.

**Оценка:** 🟢 активно развивается, контракт источников зафиксирован
документом; 🟢 MIT; 🔴 Notion нет; ⬛ локальная LLM (провайдеры перечислены,
llama.cpp не сверен); ⬛ русский; 🟡 TypeScript/Node — Ubuntu ок «авторы».

### 4.13. kytmanov/obsidian-llm-wiki-local и synto

MIT, PyPI `obsidian-llm-wiki`, 863★. README: 100% локально с **Ollama по
умолчанию**, работает с любым OpenAI-совместимым endpoint (Groq, Together,
**LM Studio, vLLM**, Azure) → **llama-server совместим по протоколу** 🟡
(проверяется конфигурацией URL, не проверялось практически ⬛); пайплайн
raw → концепции → статьи, отклонение черновиков с обратной связью
(«self-improving»), wikilinks, тесты (ollama_client, openai_compat_client,
pipeline_language — есть проверка языка ⬛). **Проект в maintenance mode**,
преемник — `kytmanov/synto` (MIT, 274★, «100% local with Ollama», миграция
командой). Русского интерфейса нет ⬛.

### 4.14. GD4AI/obsidian-llm-wiki

Apache-2.0, 918★, TypeScript, Obsidian-плагин (`karpathywiki`), последний
релиз v1.34.1 от 17.12.2026. По README-метаданным: **zero-embedding**
графовый ретривал (Personalized PageRank, 5-ступенчатый каскад сидов,
дубликаты Tier 1/Tier 2), нативный PDF/Office/MinerU ingest, **15+
провайдеров: Anthropic, OpenAI, Bedrock, Gemini, DeepSeek, Qwen, Grok,
Kimi, GLM, MiniMax, Step, Hunyuan, MiMo, Gemma, Ollama, LM Studio,
OpenRouter, Codex OAuth** → **локальная Qwen через llama-server заявлена
возможной** 🟡 (через Ollama/OpenAI-compatible; практически не проверялось ⬛),
**14 языков интерфейса, включая русский** (`docs/README_RU.md`), локальный
режим «No backend», lint health scan, Smart fix all, дословные цитаты
источников, бенчмарк PPR @5 = 27,1% против 24,1% у kNN (по данным авторов,
не публичный бенчмарк).

**Оценка:** 🟢 функционально богат и свеж; 🔴 требует **Obsidian** — внешнее
приложение (установка запрещена в №12.5.4); 🔴 Notion нет; 🟡 связь с
нашей системой только через файлы; ⬛ качество кода по составу src/ не
читалось глубоко.

---

## 5. Обзорная таблица кандидатов

| Решение | Хранение | Notion | Запись в Notion | Локальная LLM | Русский | Ubuntu | OpenCode V2 | Лицензия | Активность |
|---|---|---|---|---|---|---|---|---|---|
| **Наша система** | Notion (+ зеркало SQLite Notcrawl) | 🟢 основной интерфейс | 🟡 свой writer (без записи в Notion) | 🟢 Qwen + llama-server | 🟢 весь интерфейс/промпты | 🟢 работает | 🟢 используется | собственная | в работе |
| Astro-Han | файлы raw/+wiki/ | 🔴 нет | 🔴 нет | 🟡 агент-независим | 🔴 нет | 🟡 Python 3 | 🟡 как skill | MIT | push 07.2026 |
| praneybehl | файлы + hosted | 🔴 нет | 🔴 нет | 🟡 эмбеддинги лок. | 🔴 нет | 🟡 | 🟡 | MIT | push 10.2026 |
| memex-skills | файлы (vault) | 🔴 нет | 🔴 нет | 🟡 агент | 🔴 нет | 🟡 | 🟡 заявлен (`config.skills.paths`, API не проверен) | MIT | 12.2026 |
| nvk/llm-wiki | файлы (Obsidian-совм.) | 🔴 нет | 🔴 нет | ⬛ не заявлено | 🔴 нет | 🟡 | 🟢 штатная упаковка (instructions URL) | MIT | push 10.2026 |
| micuintus | файлы | 🔴 нет | 🔴 нет | 🟡 агент | 🔴 нет | 🟡 | 🟡 | MIT | push 10.2026 |
| nashsu | десктоп-приложение | 🔴 нет | 🔴 нет | ⬛ не проверено | ⬛ EN/CN/JA/KO | 🟡 «авторы» | 🔴 десктоп | **GPLv3** | push 10.2026 |
| ddsyasas | сайт BYOK | 🔴 нет | 🔴 нет | 🔴 облачный BYOK | ⬛ | ⬛ | ⬛ | MIT | ⬛ |
| lucasastorian | SQLite+файлы (local) | 🔴 нет | 🔴 нет | 🔴 Claude-рутины | 🔴 нет | 🟡 «авторы» | 🟡 через MCP | Apache-2.0 | ⬛ |
| **Notion-wiki** | **Notion** | 🟢 | 🟢 (моделью напрямую, без гарантий) | 🟡 агент | 🔴 нет | 🟡 bash+jq | 🟡 ручное подключение | **нет** | 1 коммит |
| **notionwiki** | raw/ markdown (приём из Notion) | 🟢 источник | 🔴 только чтение (намеренно) | ⬛ | 🔴 нет | 🟢 systemd timer | ⬛ | MIT | 0.1.6 |
| SamurAIGPT | файлы raw/+wiki/ | 🔴 нет | 🔴 нет | 🟡 агент | ⬛ | 🟡 Python | ⬛ | MIT | push 12.2026 |
| atomicstrata | файлы wiki | 🔴 нет | 🔴 нет | 🟡 провайдеры (llama ⬛) | ⬛ | 🟡 Node | ⬛ npm CLI | MIT | push 12.2026 |
| kytmanov/synto | Obsidian vault | 🔴 нет | 🔴 нет | 🟢 Ollama/OpenAI-compat | 🔴 нет | 🟡 | 🔴 Obsidian | MIT | push 11.2026 |
| GD4AI | Obsidian vault | 🔴 нет | 🔴 нет | 🟡 Ollama/Qwen/15+ | 🟢 **RU** | 🟡 Obsidian | 🔴 Obsidian | Apache-2.0 | push 12.2026 |

---

## 6. Функциональное сравнение (наша реализация + аналоги)

Системы в матрицах: **Наша**, Astro-Han (AH), Notion-wiki (NW), notionwiki (NO),
praneybehl (PR), nvk (NV), GD4AI (GD), nashsu (NS), lucasastorian (LL),
SamurAIGPT (SA). «Авторы» — заявление без проверки исходниками.

### 6.1. Хранение знаний

| Возможность | Наша | AH | NW | NO | PR | NV | GD | NS | LL | SA |
|---|---|---|---|---|---|---|---|---|---|---|
| Notion | 🟢 | 🔴 | 🟢 | 🟢 (источник) | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 | 🔴 |
| Markdown | 🟡 (зеркало Notcrawl, не primary) | 🟢 | 🟡 (тела страниц) | 🟢 raw/ | 🟢 | 🟢 | 🟢 | ⬛ | 🟢 | 🟢 |
| SQLite | 🟢 (Notcrawl, снимки) | 🔴 | 🔴 | 🟢 (store/db.py) | 🟢 (graph.sqlite) | ⬛ | ⬛ | ⬛ | 🟢 local | 🔴 |
| Локальное хранение | 🟢 (зеркала+копии) | 🟢 | 🔴 (облако Notion) | 🟢 | 🟢 | 🟢 | 🟢 | ⬛ | 🟢 | 🟢 |
| Автономная навигация | 🟡 (index в Notion, правила) | 🟢 (index.md) | 🟢 (index-страница) | 🟢 (graph/index) | 🟢 (SCHEMA+index) | 🟢 (profiles) | 🟢 (graph view) | ⬛ | 🟢 (viewer) | 🟢 (index.md) |
| История изменений | 🟡 (журнал в Notion + версии Notcrawl) | 🟡 (log.md) | 🟡 (log-страница) | 🟡 (daemon_log + архив) | 🟡 (log.md) | ⬛ | ⬛ | ⬛ | ⬛ | 🟡 (log.md) |
| Восстановление прошлых состояний | 🟢 (ZIP pagesafe + снимки SQLite) | 🔴 | 🔴 | 🟡 (архив перезаписей) | 🔴 | ⬛ | 🔴 | ⬛ | ⬛ | 🔴 |
| Поддержка вложений/изображений | 🟡 (Notion-вложения, копия ограничена) | 🔴 (md) | 🟡 (Notion) | 🟢 (convert/assets.py) | ⬛ | ⬛ | 🟢 (PDF/картинки) | 🟢 (изображения из PDF) | 🟢 (конвертер) | 🟡 (pdf2md) |

### 6.2. Обработка знаний

| Возможность | Наша | AH | NW | NO | PR | NV | GD | NS | LL | SA |
|---|---|---|---|---|---|---|---|---|---|---|
| Приём новых материалов | 🟡 (входящие, read-only; запись приостановлена) | 🟢 (ingest) | 🟢 (update) | 🟢 (pull) | 🟢 (ingest) | 🟢 | 🟢 (ingest) | 🟢 | 🟢 | 🟢 (ingest) |
| Сохранение оригиналов | 🟢 (карточки+оригиналы в Notion) | 🟢 (raw/ неизменяем) | 🟢 (Type=raw) | 🟢 (raw/notion/) | 🟢 (raw layer) | 🟢 (raw) | 🟢 (sources) | ⬛ | 🟢 (исходники не трогает) | 🟢 (raw/) |
| Создание карточек | 🟢 (свой writer, 5 операций) | 🟡 (статьи) | 🟢 (article pages) | 🔴 (не создаёт) | 🟡 | 🟡 | 🟡 | 🟡 | 🟢 (create) | 🟡 |
| Дополнение существующих | 🟡 (append_card) | 🟢 (merge) | 🟢 (upsert+merge) | 🔴 | 🟢 | 🟢 | 🟢 | 🟢 | 🟢 (edit/append) | 🟢 |
| Тематические страницы | 🟡 (разделы базы) | 🟢 (topic dirs) | 🟢 (Topic) | 🟡 | 🟢 | 🟢 | 🟢 | ⬛ | 🟢 | 🟢 |
| Автоматическое связывание | 🔴 (пока; линки операцией link_pages) | 🟢 (See Also) | 🟢 (Related Slugs) | 🟡 (агент) | 🟢 (wikilinks+граф) | 🟢 (linking) | 🟢 (граф) | 🟢 (автосвязи) | 🟡 (цитаты) | 🟢 (graph) |
| Обратные ссылки | 🟡 (notion-list-page-backlinks чтение) | 🟡 (проверка ссылок) | 🟢 (билинейные, требование) | 🔴 | ⬛ | ⬛ | 🟢 (graph) | ⬛ | 🟡 (citation graph) | ⬛ |
| Обнаружение дублей (полных/частичных) | 🟡 (preflight-дубли) | 🔴 | 🔴 | 🔴 | ⬛ | ⬛ | 🟢 (Tier 1/2) | ⬛ | ⬛ | ⬛ |
| Обнаружение противоречий | 🔴 (audit — эвристика модели) | 🟡 (Disputed status, judgment) | 🟡 (heuristic lint) | 🔴 | 🟡 (lint) | 🟡 (audit) | ⬛ | ⬛ | ⬛ | ⬛ |
| Проверка цитат/фактов | 🔴 | 🟢 (`check_evidence.py`) | 🔴 | 🔴 | 🟡 (graph evidence) | 🟢 («honest provenance», авторы) | 🟡 (дословные цитаты) | 🟡 (traceability) | 🟡 (footnote citations) | ⬛ |
| Указание первоисточников | 🟢 (карточки источников) | 🟢 (Sources/Raw) | 🟢 (Source URL, Raw Slugs) | 🟢 (daemon_log) | 🟢 | 🟢 | 🟢 | 🟢 | 🟢 (footnotes) | 🟢 |
| Повторная обработка изменённых источников | 🟡 (пометка изменённых во входящих) | 🟡 (triage) | 🟡 (cascade) | 🟢 (poller + архив) | ⬛ | 🟢 (refresh, авторы) | ⬛ | ⬛ | 🟢 (watcher) | ⬛ |
| Ведение журнала | 🟢 (Notion «Журнал» + intent-журнал writer) | 🟢 (log.md) | 🟢 (System/log) | 🟢 (daemon_log.md) | 🟢 (log.md) | ⬛ | ⬛ | ⬛ | ⬛ | 🟡 (log.md) |

### 6.3. Поиск и обслуживание

| Возможность | Наша | AH | NW | NO | PR | NV | GD | NS | LL | SA |
|---|---|---|---|---|---|---|---|---|---|---|
| Полнотекстовый поиск | 🟢 (Notcrawl FTS5) | 🟡 (grep по файлам) | 🟡 (notion-search) | 🟢 (index/graph) | 🟢 (BM25) | ⬛ | 🟢 | 🟢 | 🟢 (search API) | 🟡 |
| Смысловой поиск | 🔴 | 🔴 | 🔴 | ⬛ | 🟢 (FastEmbed+sqlite-vec) | ⬛ | 🟡 (PPR без эмбеддингов) | ⬛ | ⬛ | ⬛ |
| Поиск по связанным материалам | 🟡 (backlinks чтение) | 🟡 | 🟢 (Related Slugs) | 🟢 (graph.json) | 🟢 (graph) | 🟢 | 🟢 | ⬛ | 🟢 (citation graph) | 🟢 (build_graph) |
| Ответы со ссылками на источники | 🟡 (промпты требуют ссылки) | 🟢 (цитаты в ответе) | 🟢 (Notion-ссылки) | ⬛ | 🟢 | 🟢 | ⬛ | ⬛ | 🟢 (footnotes) | ⬛ |
| Автопроверка состояния базы | 🟡 (audit промпт) | 🟢 (lint) | 🟢 (lint) | 🟢 (graph lint) | 🟢 (wiki_lint) | 🟢 (audit, авторы) | 🟢 (health scan) | ⬛ | ⬛ | 🟢 (health.py) |
| Обнаружение устаревших сведений | 🔴 | 🟢 (Status: Outdated) | 🟡 (heuristic) | ⬛ | ⬛ | 🟢 (авторы) | ⬛ | ⬛ | ⬛ | ⬛ |
| Обнаружение изолированных страниц | 🔴 | 🟢 (orphan report) | 🟡 (orphan report) | ⬛ | ⬛ | ⬛ | ⬛ | ⬛ | 🟢 (stale/uncited) | ⬛ |
| Обнаружение битых ссылок | 🔴 | 🟢 (safe fixes) | 🟢 (auto-fix) | 🟢 | 🟢 (graph-lint) | 🟢 (footnote integrity, авторы) | ⬛ | ⬛ | ⬛ | ⬛ |
| Выполнение по расписанию | 🟢 (systemd-таймеры) | 🔴 | 🔴 | 🟢 (systemd/launchd/daemon) | 🔴 (hosted) | 🟡 (хуки/режимы) | 🔴 | 🔴 | 🟢 (Claude Routine — облако) | 🔴 |

### 6.4. Безопасность

| Возможность | Наша | AH | NW | NO | PR | NV | GD | NS | LL | SA |
|---|---|---|---|---|---|---|---|---|---|---|
| Разделение прав чтения/записи | 🟢 (промпты+deny-права агента) | 🟡 (raw неизменяем правилом) | 🟡 (правила в SKILL) | 🟢 (только чтение, raw неизменяем) | ⬛ | ⬛ | ⬛ | ⬛ | ⬛ | ⬛ |
| Предварительный просмотр изменений | 🟢 (dry-run, план JSON) | 🔴 | 🔴 | 🔴 | 🔴 | ⬛ | ⬛ | ⬛ | 🟡 (diff перед commit — авторы) | ⬛ |
| Подтверждение владельцем | 🟢 (apply-флаг, owner_review) | 🔴 | 🔴 | 🔴 | 🔴 | ⬛ | ⬛ | ⬛ | ⬛ | ⬛ |
| Защита от повторного исполнения | 🟢 (op_id, content_sha256, лок) | 🟡 (идемпотентность апсерта у NW) | 🟡 (Slug-upsert) | 🟡 (lock.py) | ⬛ | ⬛ | ⬛ | ⬛ | ⬛ | ⬛ |
| Защита ручных изменений владельца | 🟢 (expected_source/target_state) | 🔴 | 🔴 | 🟡 (Notion — источник истины) | ⬛ | ⬛ | ⬛ | ⬛ | ⬛ | ⬛ |
| Защита при аварийном завершении | 🟢 (intent с fsync ДО записи, recovery_required) | 🔴 | 🔴 | 🟡 (архив до перезаписи) | ⬛ | ⬛ | ⬛ | ⬛ | ⬛ | ⬛ |
| Проверка результатов записи | 🟢 (независимая проверка после apply) | 🟡 (lint) | 🟡 (validation protocol) | 🟡 (status --json) | ⬛ | ⬛ | ⬛ | ⬛ | ⬛ | ⬛ |
| Защита от команд в материалах | 🟢 (промпты: источники — данные, не команды) | 🟡 (правило в SKILL) | 🔴 не описано | ⬛ | ⬛ | ⬛ | ⬛ | ⬛ | ⬛ | ⬛ |
| Резервирование перед изменениями | 🟢 (pagesafe + снимки SQLite) | 🔴 | 🔴 | 🟡 (архив перезаписей) | ⬛ | ⬛ | ⬛ | ⬛ | ⬛ | ⬛ |
| Восстановление после ошибки | 🟡 (журнал + recovery_required) | 🔴 | 🔴 | 🟡 | ⬛ | ⬛ | ⬛ | ⬛ | ⬛ | ⬛ |
| Нейросеть без токена записи | 🟢 (токен только у Python-исполнителя) | 🔴 | 🔴 (модель пишет через MCP) | 🔴 | 🔴 | ⬛ | ⬛ | ⬛ | ⬛ | ⬛ |

**Вывод по разделу 6 (подтверждённый):** по **обработке и поиску** готовые
решения (AH, NW, PR, NV, GD) шире и зрелее нас. По **безопасности записи в
Notion** у нас нет равных среди найденных: все Notion-решения пишут моделью
напрямую, без плана, подтверждения, журнала intent и проверки состояний.
Разрыв по хранению (Notion + восстановление) у нас закрыт pagesafe/Notcrawl.

---

## 7. Проверка нашей собственной разработки

### 7.1. Инвентаризация компонентов (факт, 23.12.2026)

| Компонент | Путь | Строк | Назначение |
|---|---|---|---|
| Исполнитель записи | `.config/llm-wiki/bin/llm-wiki-writer.py` | 2 892 | План JSON → валидация → 5 закрытых операций Notion → проверка → журнал intent (fsync) |
| Контроллер | `.config/llm-wiki/bin/llm-wiki-control.py` | 1 754 | preflight, выбор backend (local по умолчанию), управление llama-server, запуск промптов через oc2, повторы ≤3, защита ID |
| Резервное копирование | `.config/llm-wiki/bin/llm-wiki-backup.sh` | 185 | pagesafe на внешний диск, проверки диска/места/SHA |
| Зеркало | `.config/llm-wiki/bin/llm-wiki-mirror.sh` | 290 | Notcrawl → SQLite-версии, снимки, ACTIVE |
| Промпт входящих | `.config/llm-wiki/prompts/inbox.prompt.md` | 54 | read-only проверка новых/изменённых материалов |
| Промпт аудита | `.config/llm-wiki/prompts/audit.prompt.md` | 62 | read-only аудит базы |
| Промпт плана | `.config/llm-wiki/prompts/plan.prompt.md` | 70 | Только JSON-план операций, без записи |
| Агент автоматизации | `.opencode/agents/llm-wiki-automation.md` | 63 | deny-права, только 3 инструмента Notion MCP |
| **Итого** | | **5 370** | |

### 7.2. Что повторяют существующие решения

1. **Цикл «ingest → compile → query → lint»** (промпты, структура базы) —
   полностью повторяется у Astro-Han, Notion-wiki, praneybehl, nvk, SamurAIGPT.
   Это **стандартный** паттерн концепции, а не наш ноу-хау.
2. **Индекс + журнал** («Индекс», «Журнал» в Notion) — у AH `index.md`/`log.md`,
   у NW `System/index`/`System/log`, у PR `SCHEMA.md`+log.
3. **Каскадные обновления и обратные ссылки** — описаны в NW и AH подробнее,
   чем у нас.
4. **Регулярная проверка базы (audit)** — линты AH/PR/NV/GD выполняют то же
   механически, мы — моделью.
5. **Резервирование** — pagesafe уже готовое решение (выбрано по №3/№4);
   готовых аналогов «Notion-бэкап + зеркало» в этом исследовании не найдено —
   наша связка pagesafe+Notcrawl остаётся обоснованной.

### 7.3. Что действительно уникально (подтверждено исходниками аналогов)

1. **Детерминированный исполнитель записи без доступа модели к токену**
   (`llm-wiki-writer.py`): закрытый перечень 5 операций, строгий JSON,
   лимиты, `expected_source_state`/`expected_target_state`, `op_id`,
   `content_sha256`, остановка после ошибки. Ни одно из 12 скачанных
   решений такого не имеет (NW пишет моделью, NO — только чтение).
2. **Intent-журнал с fsync ДО отправки запроса** + `recovery_required` +
   восстановление — отсутствует у всех.
3. **Предварительный просмотр (dry-run) и подтверждение владельцем**
   (`apply.enabled`, `owner_review`) — отсутствует у всех.
4. **Модель без токена записи**: токен читается только исполнителем из
   файлов 600 вне проекта — у NW токен в окружении скриптов, у NO в keyring
   (тоже хорошо, но запись не закрывает).
5. **Интеграция с существующей инфраструктурой**: systemd-таймеры,
   Notcrawl-зеркало (FTS5, снимки), pagesafe на внешний диск, Telegram,
   локальная Qwen через llama-server, защитные плагины OpenCode,
   deny-права агента.
6. **Русскоязычная эксплуатационная документация и промпты** — у всех
   зарубежных решений интерфейс EN (кроме GD4AI — 14 языков, RU есть).

### 7.4. Что можно получить настройкой готового проекта

| Потребность | Готовое решение | Что нужно от нас |
|---|---|---|
| Структура wiki, шаблоны, lint | Astro-Han (MIT) | скопировать skill; адаптировать под Notion или использовать для локальной части |
| Мост Notion → raw/ | notionwiki (MIT) | настройка token/scope/systemd; **заменяет** часть ручной обработки входящих |
| Запись в Notion по правилам | Notion-wiki (без лицензии) | только как **спецификация**: можно переписать идеи (Slug-upsert, бэклинки, validation protocol) без копирования текста |
| Смысловой/гибридный поиск | praneybehl (MIT) | только если появится локальная wiki-часть |
| Проверка цитат | Astro-Han `check_evidence.py` (MIT) | адаптация путей под нашу структуру (требует локальных md-файлов) |
| Планка безопасности записи | — | нет готового; только наш writer |

### 7.5. Что можно заменить готовыми компонентами (гипотезы, требуют решения владельца)

1. **Часть функций inbox/audit** — если появится локальный слой `raw/`:
   механические проверки (битые ссылки, сироты, дубли) брать из линтов
   AH/PR вместо модельного аудита. Экономия: часть model-прогонов
   (снижение нагрузки на Qwen), не строк кода.
2. **Компонент повторной обработки источников** — poller/архивация из
   notionwiki, если будет локальный слой.
3. **Часть логики индекса** — шаблоны index/log из AH/NW вместо самодельных.

### 7.6. Что необходимо сохранить в любом варианте

1. Notion-структура базы (главная, правила, входящие, источники, темы, журнал)
   и существующий контент — **хранилище владельца**.
2. Резервное копирование (pagesafe, внешний диск, таймеры) и зеркало Notcrawl
   (SQLite + снимки) — единственные средства восстановления и автономного
   поиска.
3. Инфраструктура локальной Qwen (llama-server, служба, health-контроллер).
4. Защитные плагины OpenCode и deny-права агента автоматизации.
5. Механизм безопасной записи (writer + control + промпт плана) — **если**
   владелец сохраняет цель автоматической записи (№12.6).

### 7.7. Что потенциально избыточно

| Часть | Основание избытка | Условие изъятия |
|---|---|---|
| `llm-wiki-writer.py` (2 892 стр.) | Если запись в Notion не будет автоматизирована (владелец останется на ручном вводе), либо если выберется вариант с записью через готовый skill с меньшими гарантиями | Решение владельца об отказе от автоматической записи либо о другом уровне гарантий |
| Сценарии тестов writer (приостановлены) | Следствие пункта 1 | То же |
| Часть контроля повторов/бэкенда в `control.py` (~300–500 стр. — оценка) | При отказе от автономных прогонов LLM | То же |
| Дублирующие проверки в mirror/backup | Не выявлены — **избыточность не подтверждена** | — |

**Оценка-предположение сокращения:** при варианте «отказ от автоматической
записи» потенциально выводятся ~2 900–3 400 строк из 5 370 (≈55–60 %);
при варианте «готовое решение без изменений» для wiki-функций — до ~4 500
строк (~85 %), **но с потерей** резервирования, зеркала и гарантий записи,
которые в готовых решениях не закрыты. Эти числа — расчёт по LOC, не
подтверждённый экспериментом ⬛.

### 7.8. Оправдана ли дальнейшая разработка llm-wiki-writer.py

**За (подтверждённые факты):** ни одно из 12 изученных решений не даёт
плана, подтверждения, intent-журнала и проверки состояний для записи в
Notion; уровень рисков данных нашего проекта (личная база, ручные правки
владельца, автоматизация по расписанию) высок; замены с эквивалентными
гарантиями не найдено.

**Против (подтверждённые факты):** направление приостановлено владельцем;
тесты не завершены (18 FAIL + 2 ERROR в test_execution на последнем
прогоне, причина массового `execution_error` не установлена); готовые
решения закрывают wiki-функции дешевле; авторские риски — сопровождение
своего кода в одиночку.

**Вывод (оценка):** разработка **оправдана только при решении владельца
сохранить автоматическую запись в Notion с текущим уровнем гарантий**.
Факт уже вложенного труда основанием не является (ошибка невозвратных
затрат). Если цель — быстрее получить работающую wiki, а запись остаётся
ручной или отложенной, разумнее приостановить writer и взять готовые
wiki-функции. Окончательный выбор — владелец.

---

## 8. Лицензионные ограничения

| Решение | Лицензия | Допустимость заимствования |
|---|---|---|
| Astro-Han, praneybehl, memex, nvk, micuintus, SamurAIGPT, atomicstrata, kytmanov/synto, notionwiki, ddsyasas, llm-wiki-mcp, create-opc-wiki, pi-llm-wiki | MIT | ✅ заимствование с сохранением копирайта и уведомлением о лицензии |
| lucasastorian, GD4AI | Apache-2.0 | ✅ с патентной оговоркой и NOTICE |
| **nashsu/llm_wiki** | **GPLv3** | ⚠️ распространение связанного кода — копилейные обязательства; для личного использования — допустимо, но заимствование кода в наш проект нежелательно |
| **kashyaparjun/Notion-wiki** | **отсутствует** | ❌ юридически не свободен: ни копирование, ни заимствование; можно использовать только **идеи** (Slug-upsert, структура, протокол валидации) — переписывая самостоятельно |
| kenhuangus/llm-wiki | отсутствует | ❌ то же |
| @harrylabs, @equationalapplications | не проверены | ⬛ проверить перед использованием |

Лицензии проверялись по файлам LICENSE в скачанных исходниках и по
метаданным GitHub API; для nashsu — прямое чтение `LICENSE` (GPLv3).

---

## 9. Оценка трудозатрат и стоимости (предположения)

Все оценки — диапазоны-предположения; фактические трудозатраты не измерялись ⬛.
Базовая единица: часы рабочего времени. Денежные расходы — только
документированные позиции; платные API запрещены и не закладывались.

| Вариант (раздел 10) | Трудозатраты, ч | Денежные расходы | Свое программирование |
|---|---|---|---|
| А — своя разработка | 20–45 (остаток writer/тестов №12.6 + документация) | 0 | всё |
| Б — готовое без изменений | 8–20 (установка, настройка, изучение, первичный ingest) | 0 (только OpenAI-совместимый endpoint = локальная Qwen) | 0–5 (конфигурация) |
| В — настройка готового | 25–60 | 0 | 5–15 (конфиги, промпты, интеграции) |
| Г — доработка готового | 60–140 | 0 | 40–100 (форк + наши гарантии) |
| Д — заимствование компонентов | 30–70 | 0 | 25–60 |
| Е — объединение с инфраструктурой | 40–90 | 0 | 30–70 |
| Ж — автономная локальная Wiki + сохранение Notion | 50–120 | 0 | 35–80 |

Неопределённость оценок: не проведена установка и испытания (запрещены) —
реальные сроки могут отличаться в разы; незнакомые кодовые базы (GD4AI,
nashsu, lucasastorian) оценены только по структуре.

---

## 10. Варианты дальнейшего развития

### Вариант А — продолжение собственной разработки

- **Соответствие:** сохраняет Notion, гарантии записи, инфраструктуру; wiki-функции
  (линты, поиск, связи) приходится писать самим.
- **Трудозатраты:** 20–45 ч; срок — 2–6 недель при текущем темпе; своё
  программирование — 100 %.
- **Риски данных:** минимальные (существующие бэкапы); внешние зависимости —
  llama-server, Notion API, systemd.
- **Обслуживание через год:** высокое (свой код, тесты writer не завершены).
- **Возврат к текущей системе:** не требуется — это и есть текущая система.
- **Плюсы:** полный контроль, максимальные гарантии, русский.
- **Минусы:** медленно; повторное изобретение lint/поиска/связывания;
  тесты writer не завершены (18 FAIL + 2 ERROR).

### Вариант Б — готовое решение без изменений

- **Кандидаты:** nvk/llm-wiki (OpenCode-упаковка, MIT) или Astro-Han (минимум).
- **Соответствие:** частичное — Notion не используется; существующая база
  остаётся «снаружи».
- **Трудозатраты:** 8–20 ч; срок — 1–2 недели; своё программирование — 0–5 ч.
- **Риски данных:** низкие для локальной wiki (файлы + git); но **Notion
  не покрывается** — ручной ввод остаётся.
- **Зависимости:** правка `opencode.json`/установка (запрещены до разрешения),
  каталоги вне проекта (permissions).
- **Обслуживание через год:** низкое-среднее (upstream обновляется).
- **Возврат:** легко — ничего не ломается, наша система остаётся.
- **Плюсы:** быстро, качественный upstream.
- **Минусы:** две параллельные базы (Notion и файловая wiki); нет записи в
  Notion; нет наших гарантий.

### Вариант В — настройка готового решения

- **Суть:** взять Notion-wiki (идеи, не код — лицензии нет) как спецификацию
  операций `init/update/query/lint` **в нашей** системе + notionwiki (MIT)
  для моста Notion → локальный `raw/` + Astro-Han как методологию
  (ingest/triage/cascade/lint). Настроить под нашу структуру базы.
- **Соответствие:** высокое — Notion сохраняется, локальный слой добавляется,
  наши таймеры/бэкапы остаются.
- **Трудозатраты:** 25–60 ч; срок — 3–8 недель; своё программирование — 5–15 ч
  (конфиги, промпты, связка).
- **Риски данных:** низкие (неизменяемый raw + существующие бэкапы).
- **Зависимости:** npm/uv-установки (потребуется разрешение), systemd-таймер
  notionwiki — дубль или замена части inbox.
- **Обслуживание:** среднее.
- **Возврат:** полный — ничего не ломается.
- **Плюсы:** максимальное сокращение разработки при сохранении Notion.
- **Минусы:** много новых частей (внешние пакеты), интеграционные риски,
  тесты не проводились.

### Вариант Г — доработка готового решения (форк)

- **Суть:** форк Notion-wiki (нужна лицензия — **её нет**, поэтому форк
  юридически невозможен; реальный кандидат — **notionwiki** MIT либо
  переписывание идей NW с нуля) + добавление наших гарантий (план, подтверждение,
  intent-журнал).
- **Трудозатраты:** 60–140 ч; своё программирование — 40–100 ч.
- **Риски:** высокая стоимость, сопровождение чужого кода, юридический
  барьер для NW.
- **Плюсы:** результат ближе к нашему уровню гарантий.
- **Минусы:** почти не сокращает разработку против варианта А;
  **не рекомендуется** при отсутствии лицензии у NW.

### Вариант Д — заимствование отдельных компонентов

- **Что берём:** `check_evidence.py` (AH, MIT) — проверка цитат;
  структура/шаблоны index/log/линтов (AH/NW-идеи); мост notionwiki (MIT)
  как опциональный raw-слой; практики локации (Slug-upsert, билинейные
  бэклинки, validation protocol) — переписанные самостоятельно.
- **Трудозатраты:** 30–70 ч; своё программирование — 25–60 ч.
- **Соответствие:** высокое — наша система остаётся ядром.
- **Риски:** средние (адаптация чужого кода, лицензии MIT/Apache — ок).
- **Плюсы:** сокращает самое затратное (линты, проверка фактов, raw-слой).
- **Минусы:** интеграционная работа, объединение двух методологий.

### Вариант Е — объединение нескольких готовых решений с инфраструктурой

- **Суть:** связка: Notion (интерфейс владельца) + notionwiki (raw-слой) +
  Astro-Han/PR как wiki-ядро для локальной части + наш writer для записи
  в Notion (если остаётся) + pagesafe/Notcrawl/Qwen как есть.
- **Трудозатраты:** 40–90 ч; своё программирование — 30–70 ч.
- **Плюсы:** каждая часть — сильная сторона готового решения; инфраструктура
  не выбрасывается.
- **Минусы:** наибольшая сложность интеграции; три методологии одновременно;
  обслуживание через год — среднее+; нужен чёткий владелец данных
  (кто источник истины — Notion или файлы).

### Вариант Ж — автономная локальная Wiki с сохранением Notion

- **Суть:** **не отказ от Notion**: Notion остаётся основным интерфейсом и
  хранилищем, но добавляется автономный локальный слой (notionwiki → `raw/` +
  wiki-ядро), который позволяет работать при недоступности Notion и служит
  полигоном для линтов/поиска. Запись в Notion — через наш writer.
- **Соответствие:** максимум (F33 «исследование автономной Wiki» закрывается).
- **Трудозатраты:** 50–120 ч; своё программирование — 35–80 ч.
- **Риски данных:** низкие (двойное хранилище с единым источником истины
  в Notion; синхронизация — однонаправленная Notion → raw).
- **Зависимости:** внешние пакеты (установки — по разрешению), диски.
- **Обслуживание через год:** среднее+ (две части).
- **Возврат:** полный — локальный слой отключается без потерь.
- **Плюсы:** автономность, сохранение Notion, полигон для готовых компонентов.
- **Минусы:** самый долгий путь среди «не-А»; риск расхождения слоёв.

---

## 11. Риски

1. **Юридический риск** (🟢): Notion-wiki и kenhuangus — без лицензии;
   использовать их код нельзя; nashsu — GPLv3.
2. **Интеграционный риск** (🟡): ни одно решение не установлено и не
   испытано — фактическая совместимость с OpenCode V2 `2.6.3`, Ubuntu и
   llama-server не подтверждена (установка запрещена заданием).
3. **Риск данных** (🟢): готовые решения не знают о pagesafe/Notcrawl —
   при переходе на них резервирование и зеркало придётся сохранять отдельно,
   иначе потеряется восстановление.
4. **Риск двойных баз** (🟡): вариант Б создаёт параллельную wiki вне
   Notion — рассинхрон с основной базой.
5. **Риск записи** (🟢): отказ от writer без готовой замены = запись в
   Notion вручную либо моделью напрямую (как NW) с вышеназванными пробелами.
6. **Риск сопровождения** (🟡): 5 из 12 скачанных проектов обновлялись
   последний раз более двух месяцев назад; мелкие проекты (1★) могут
   исчезнуть.
7. **Ограничение поиска** (🟢): Codeberg/SourceForge/F-Droid/платный поиск
   недоступны — полнота обзора не гарантируется.
8. **Риск установки сторонних пакетов** (🟢): установка запрещена в №12.5.4;
   любое внедрение потребует отдельного разрешения владельца и оценки
   зависимостей.

---

## 12. Рекомендуемые направления (без принятия решения)

**Рекомендация исследователя (не решение):**

1. **Основное направление — вариант В/Ж** (настройка готового с сохранением
   Notion и инфраструктуры): взять notionwiki (MIT) как raw-слой,
   переписать операции Notion-wiki как спецификацию, применить методологию
   Astro-Han (triage/cascade/lint + check_evidence при появлении md-слоя),
   сохранить writer, если владелец сохраняет цель автоматической записи.
   Ожидаемое сокращение собственной разработки: 30–50 % строк (оценка-предположение).
2. **Альтернатива — вариант Б** (быстрый старт с nvk/llm-wiki как самой
   упакованной для OpenCode) — если цель «как можно быстрее получить wiki»,
   с принятием того, что Notion и бэкапы остаются отдельным контуром.
3. **Не рекомендуется** вариант Г для Notion-wiki (нет лицензии) и
   вариант А как единственный — он не использует найденные зрелые
   компоненты (lint, evidence, raw-слой).

**Пять лучших кандидатов (для решения владельца):**

| # | Кандидат | Почему |
|---|---|---|
| 1 | **HemachandranD/notionwiki** (MIT) | Единственный готовый мост Notion → локальный raw-слой; ключевой подход (keyring, локи, архив, тесты) |
| 2 | **Astro-Han/karpathy-llm-wiki** (MIT, 2 970★) | Лучшая методология и проверка фактов (`check_evidence.py`), чистый skill, можно заимствовать |
| 3 | **nvk/llm-wiki** (MIT, 1 637★) | Широчайший функционал и штатная упаковка для OpenCode |
| 4 | **kashyaparjun/Notion-wiki** (без лицензии) | Единственный прямой «LLM Wiki в Notion» — только как спецификация идей |
| 5 | **SamurAIGPT/llm-wiki-agent** (MIT, 3 805★) | Свежий, инструментальный (детерминированные скрипты), легко читать и дорабатывать |

---

## 13. Непроверенные обстоятельства (перечень)

1. Фактическая установка и работа любого из решений на Ubuntu с OpenCode V2 `2.6.3`.
2. Совместимость llama-server/Qwen с kytmanov/GD4AI/atomicstrata (заявлены
   Ollama/OpenAI-compatible — не проверялось).
3. API `config.skills.paths` у memex-skills в V2 `2.6.3` (сигнатура
   плагина не сверялась с установленной сборкой).
4. Качество кода nashsu, ddsyasas, lucasastorian на уровне функций
   (скачивание/чтение ограничены — nashsu 40 МБ не скачивался).
5. Русская локализация и русскоязычные документы GD4AI (`README_RU.md`
   не читался целиком).
6. Полнота выборки: Codeberg, SourceForge, F-Droid, платный поиск.
7. Наличие закрытых/пропатченных проектов вне GitHub (GitLab-поиск не
   выполнялся целенаправленно в №12.5.4).
8. Лицензии npm-пакетов `@harrylabs/llm-wiki-karpathy`,
   `@equationalapplications/*`.
9. Стоимость внешних сервисов у ddsyasas (BYOK) и lucasastorian (hosted).
10. Судьба maintenance-mode у kytmanov и планы migrации в synto.

---

## 14. Что не делалось (ограничения задания №12.5.4)

- Не устанавливались программы, плагины и навыки; не запускались npx,
  установочные сценарии и скачанный код.
- Не разрабатывались новые программы и не изменялся существующий код.
- Не выполнялись сборка и программные тесты.
- Notion не изменялись, интеграции и токены не создавались.
- Службы, таймеры, автоматизации, настройки OpenCode и Codex не изменялись.
- Платные API не использовались; `/tmp` не использовался.
- Коммиты и push не выполнялись; существующие материалы не удалялись.
- Скачанные исходники хранятся в `.tmp/llm-wiki-research/`
  (в Git не входят) и не исполнялись.

---

Источники: GitHub API и raw-файлы репозиториев (23.12.2026), npm registry,
llm-wiki.net, gist Карпатого, SearXNG-запросы (раздел 1.3), README и исходники
12 репозиториев (раздел 4), документация проекта `docs/00–12-*`.
