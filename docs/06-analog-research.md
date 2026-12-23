# Результаты исследования готовых решений

Дата исследования: 2026-12-22. Источники: задания №3 и №4.
Повторный поиск выполняется только при появлении потребности
в новой программе, скрипте, плагине, скиле или средстве автоматизации
(правило — проектный AGENTS.md).

## 1. Перечень источников поиска

| Источник | Результат |
|---|---|
| SearXNG (локальный; русский и английский) | 🟢 8+ запросов, 30+ упоминаний |
| GitHub API (`search/repositories`, чтение исходников) | 🟢 228+844+21+70 выборок, отобрано ~15, прочитано 12 файлов pagesafe и файлы 5 других решений |
| GitLab API | 🟢 3 проекта (notion-tidy, wekan/notionBackup, journey.cloud-to-notion) |
| Codeberg API | 🔴 HTTP 429 — rate-limit Codeberg, результат не получен |
| SourceForge | 🔴 HTTP 403 — автоматические запросы блокируются |
| F-Droid API | 🔴 HTTP 502 — Bad Gateway на стороне F-Droid |
| Официальная документация Notion | 🟢 `notion.com/help/back-up-your-data` и др. |
| npm registry | 🟢 пакеты pagesafe и др. |
| OSV API (уязвимости npm) | 🟢 31 пакет проверен, 0 находок |

Недоступные источники не оценивались и не выдаются за результаты поиска.

## 2. Исследованные решения (ссылки и вердикты)

### Через официальный API Notion

| Решение | Лицензия | Обновлено | Вердикт |
|---|---|---|---|
| https://github.com/sopika2/pagesafe | MIT | 10.12.2026 | ✅ выбрано владельцем |
| https://github.com/Balneario-de-Cofrentes/notion-cli-agent | MIT | 16.12.2026 | запасной вариант: backup/export, restore отсутствует |
| https://github.com/cphoskins/notion-full-mcp | MIT | 11.11.2026 | не выбран: MCP-сервер, дублирует подключение |

### Через неофициальный API (кука `token_v2`)

| Решение | Лицензия | Вердикт |
|---|---|---|
| https://github.com/nikhilbadyal/notion-backup | **не указана** | ❌ отклонено: нет лицензии, неофициальный API |
| https://github.com/AsierZunzu/NotionKeeper | **не указана** | ❌ отклонено: та же причина |
| https://github.com/upleveled/notion-backup | **не указана** | ❌ отклонено: та же причина |
| https://github.com/OlegWock/notion-backup | NOASSERTION | ❌ отклонено |

### Зеркала и прочее

| Решение | Лицензия | Вердикт |
|---|---|---|
| https://github.com/HermanSchoenfeld/LocalNotion | GPL-3.0 | не выбран: restore «coming soon», C#/.NET |
| https://github.com/VegaStack/oss-notion-markdown-sync | MIT | не выбран: не обновлялся с 03.2026 |
| GitLab: py88ztvq/notion-tidy, wekan/notionBackup | — | просмотрены, не приняты |

### Платные SaaS (все ❌ — деньги и передача данных третьим лицам)

Restora, ProBackup, SimpleBackups, backups.so, backupnotion.to,
notionbackups.com, Coupler.io, ClawTab.

## 3. Сравнение подходов (задание №3, вариант А–З)

| Подход | Автоматизм | Полнота | Восстановление | Расходы | Вердикт |
|---|---|---|---|---|---|
| А. Официальный экспорт Notion | ручной | максимальная | импорт вручную | 0 ₽ | ✅ принят (ежемесячно) |
| Б. Механизм Codex 21.12.2026 | разовый | слабая (нет баз/вложений) | ручная процедура | 0 ₽ | 📌 исторический, не воссоздавать |
| В. Готовые открытые программы | настраиваемый | хорошая | pagesafe частично | 0 ₽ | ✅ pagesafe выбран |
| Г. Настройка готовой программы | — | — | — | 0 ₽ | ✅ это и есть внедрение pagesafe |
| Д. Модификация готовой программы | — | — | — | 0 ₽ | ❌ не требуется: исходники не меняются; риск уменьшается настройками и обёрткой (см. §4) |
| Е. Заимствование компонентов | — | — | — | 0 ₽ | ❌ не требуется |
| Ж. Собственная разработка | — | — | — | 0 ₽ | ❌ отклонена: не нужна |
| З. OpenCode с языковой моделью | ✅ | — | — | ⬛ возможна плата | ❌ не для резервирования: требование независимости |

## 4. Результаты аудита pagesafe (задание №4)

- Исследован коммит: `b11193424ead1ec9164456ccea6b2be827695929`
  (тег `v0.1.1`); npm-пакет соответствует репозиторию по `package.json`.
- Все 12 файлов исходников прочитаны статически; исполнение не запускалось.
- Сетевые обращения: только `https://api.notion.com/v1` и подписанные URL
  файлов Notion; телеметрии нет; токен не пишется в журнал.
- Зависимости закреплены lock-файлом; OSV — 0 находок (31 пакет).
- Ограничения P01–P09 подтверждены с указанием строк — см.
  [11-risks.md](11-risks.md).

## 4. Характер работы с ограничениями P01–P09

Ограничения различаются по характеру решения, и их не следует сводить
к «устраняется настройками»:

- **Устранение недостатка** — только P02 (параметр `--keep` исключён
  из запуска) и частично P01 (внешняя обёртка трактует `skipped`
  как неуспех — но сам pagesafe остаётся с прежним поведением);
- **Уменьшение риска** — P03 (права на комментарии), P10–P11
  (обязательная сверка ID и количества), P14 (независимая проверка
  удаления перед restore);
- **Обнаружение ошибки** — сверки `manifest`, сравнение с эталоном,
  коды возврата pagesafe;
- **Принятие остаточного риска** — P04–P09 (ручные процедуры
  восстановления), P12 (без распаковки тарбола идентичность не
  доказана), P13 (автозапуск монтирования не подтверждён).

Изменение исходников pagesafe не требуется ни для одного пункта
(это отдельный факт, не означающий, что риск устранён).

## 5. Ограничения проведённого исследования

1. Codeberg, SourceForge, F-Droid недоступны (429/403/502) — выборка
   по ним отсутствует.
2. Тесты pagesafe не запускались (запрещены) — качество проверено
   только чтением кода.
3. Полнота базы OSV не гарантируется.
4. Практическое восстановление не проверялось (требуется отдельное
   разрешение).
5. Лицензии трёх инструментов не указаны владельцами репозиториев —
   они юридически не свободны к использованию.

## 6. Поиск Notion → локальная база данных (задание №10.1.1, часть Б, 22.12.2026)

### 6.1. Площадки и фактические запросы

| Площадка | Фактические запросы / вызовы | Результат 22.12.2026 |
|---|---|---|
| GitHub Search API | 21 английский запрос из §4 задания (см. список ниже), sort=stars | 🟢 работал до rate-limit (403 после 12 запросов/мин); остаток закрыт после паузы; далее core API — 60/час исчерпан, проверки через raw.githubusercontent.com |
| GitLab API | `search=notion sqlite`, `search=notion backup` | 🟢 HTTP 200: «notion sqlite» → 0; «notion backup» → 10 проектов (wekan/notionBackup, remram44/notion-backup-script, ab5v/notion-backup-script (11★) и др.) |
| Codeberg API | `repos/search?q=notion…` — 4 попытки | 🔴 HTTP 429 все попытки (rate-limit сохраняется; старая ошибка подтверждена повторно, не единична) |
| SourceForge | `directory/?q=notion+sqlite` — 2 попытки (API и браузерный UA) | 🔴 HTTP 403, Cloudflare «Just a moment…» — автоматические запросы блокируются |
| F-Droid | `api/v1/packages/` (403), `en/search/?q=notion` (404), **`repo/index-v1.json`** | 🟢 рабочий endpoint: 5 150 пакетов, **0 совпадений «notion»** — приложений Notion в F-Droid нет |
| SearXNG (локальный) | 10 русскоязычных запросов (§4) | 🟡 нестабилен: 2 из 10 успешны (после паузы), остальные пустые выдачи при живом инстансе; suggestions работают; ограничение зафиксировано (см. 11-risks.md §2.3) |
| websearch (встроенный) | 2 попытки | 🔴 HTTP 402 — платный; платные операции запрещены заданием, не использовался |
| Официальная документация Notion | post-page, retrieve-a-page, working-with-markdown-content, changelog, transfer-content | 🟢 доступна, прочитана (F36, F37, F42) |
| Официальная документация SQLite | backup.html, lang_vacuum.html, wal.html, howtocorrupt.html, fts5.html | 🟢 доступна, прочитана (части Г, §9, §10, §21) |
| Лицензии (первоисточники) | GitHub API `/license`, raw LICENSE, postgresql.org/about/licence | 🟢 проверены для 25+ репозиториев и 4 СУБД |

Фактические английские запросы GitHub Search (все выполнены):
`notion sqlite`, `notion sqlite backup`, `notion sync`, `notion local database mirror`,
`notion offline`, `notion incremental backup`, `notion full workspace backup`,
`notion backup restore`, `notion bidirectional`, `notion export sqlite`,
`notion data replication`, `notion version history`, `notion markdown import`,
`notion migrate workspace links`, `notion offline wiki`, `notion backup postgres`,
`notion local first knowledge base`, `notion self hosted backup`,
`notion backup deduplication`, `notion block history database`, `notion json restore`,
дополнительно: `notion restore re-link`, `notion link rewrite migration`,
`notion versioning tool`, `notion viewer offline local`, `notion blocks api backup export tool`.

Русскоязычные запросы (SearXNG): «резервное копирование Notion в SQLite» (8 результатов,
получены), «выгрузка Notion в локальную базу данных», «локальное зеркало Notion»,
«автономная копия Notion», «синхронизация Notion с базой данных», «восстановление Notion
из резервной копии», «сохранение истории изменений Notion», «перенос Notion между
аккаунтами», «автономная база знаний с открытым исходным кодом», «резервирование Notion
с сохранением связей» — пустые выдачи (см. ограничение).

### 6.2. Найденные решения: Notion → SQLite / зеркало

| Решение | Лицензия (первоисточник) | Обновлено | Назначение | Вердикт |
|---|---|---|---|---|
| https://github.com/openclaw/notcrawl | MIT (LICENSE) | 22.12.2026, 143★, 338 коммитов, 24 форка, 1 open issue | **Зеркало workspace Notion → SQLite + Markdown**: источники `api` (официальный токен), `desktop` (только чтение кэша Notion Desktop), `notion-mcp`; FTS5-поиск, `sql`-запросы, `tui`, `export-md`, CSV/TSV, `publish`/`subscribe` — неизменяемые git-снимки архива (история чекпоинтов), mirror-retention (защита от распространения удалений), raw-записи сохраняются | 🟢 **лучший кандидат варианта Б**: официальный API + история через снимки + FTS5 + автономное чтение; ограничения: V1 без записи в Notion, вложения по умолчанию не зеркалируются полностью, Go-сборка, экспорт не атомарен; лицензия crawlkit (зависимость) — MIT |
| https://github.com/lue-di/notion-backup | Apache-2.0 (LICENSE) | 19.10.2026, 0★, 3 коммита | Бэкап Notion → SQLite по модели записей Notion (`block`/`collection`/…), **неофициальный API `/api/v3` + кука `token_v2`**, инкрементальный синк, soft-delete (`alive=0`), BLOB-вложения с дедупликацией sha256, рендер Markdown из БД | 🟡 полная модель и история удалений, но **неофициальный API** (проект ранее отклонял такие решения); молодой проект (3 коммита), риск блокировки/ изменений |
| https://github.com/julienfr112/notion_exporter | Apache-2.0 (LICENSE) | 20.05.2026, 0★, 4 коммита | **Конвертация официального Notion .zip-экспорта в SQLite** (+ вложения отдельными файлами по sha256 или BLOB), схема `kv` (parent, pos, text, json), FTS-дружественный текст, `target_page_uuid` для внутренних ссылок; без API и токенов | 🟢 хороший прямой кандидат для «Notion → SQLite без API»: работает с уже принятым ежемесячным официальным экспортом; alpha-статус, 1 потребитель, Python/uv |
| https://github.com/c-h-/saas-mirror | MIT (api) | 23.02.2026, 0★ | Локальная репликация Slack/Notion/Linear/Gmail → Markdown + YAML frontmatter для RAG/эмбеддингов | 🟡 назначение — подпитка ИИ-пайплайнов, не полноценное зеркало с историей |
| https://github.com/razgraf/notion-mirror | лицензия не получена (core rate-limit) ⬛ | 03.02.2026, 0★ | «Preview your backed up Notion workspace in a self-hosted app» — просмотрщик бэкапа | ⬛ требует досмотра; по описанию — просмотрщик, не получение данных |
| https://github.com/Trysac/u253-notion-db-sync | MIT (api) | 02.12.2026, 0★ | Инкрементальный мirror **одной базы Notion** → Markdown, состояние с sha256, атомарная запись, конфликты | 🟡 полезные идеи (инкрементальность, sha256, атомарность), но только database-страницы и Markdown, без SQLite |
| https://github.com/shivaji17/notionbackup | MIT (README badge) | 12.01.2026, 3★ | CLI backup **и restore** Notion workspace (Go), WIP | 🟡 README почти пуст (только badges) — исходники не изучены, статус WIP |
| https://github.com/tomasvotava/notion | MIT (api) | 2022, 1★ | Unofficial CLI: create and restore from backups | 🔴 брошен (2022), минимальное описание |
| https://github.com/julien040/anyquery | AGPL (LICENSE.md: cmd/controller/module/namespace) + отдельные LICENSE по каталогам | 08.10.2026, 1 795★ | SQL-интерфейс к 60+ сервисам, включая Notion (запросы к Notion через SQL на лету) | 🟡 мощный инструмент запросов, но **не резервирование**: данные остаются в облаке; AGPL |
| GitLab: wekan/notionBackup, ab5v/notion-backup-script (11★), remram44/notion-backup-script | лицензии не проверены ⬛ | 2023–2026 | Скрипты резервирования Notion | ⬛ старые/малые, по описанию — выгрузка в файлы, не в SQLite |
| https://github.com/KanadeK/exitlint | NOASSERTION (api) | 21.12.2026, 0★ | «Offline restore-readiness checks for Notion and Google Photos data exports» — проверка готовности экспорта к восстановлению | 🟡 интересна идея проверки готовности копии; назначение — проверка zip-экспортов |
| https://github.com/weichaohuang1220/notoob | MIT (api) | 11.04.2026, 1★ | Миграция всего workspace Notion → Obsidian **с переносом ссылок, баз, вложений** | 🟡 единственный найденный проект про перенос связей; направление — Obsidian, не SQLite |
| https://github.com/Cobertos/md2notion | MIT (api) | 2023 | Импорт Markdown → Notion | 🔴 README: «no longer maintained» — не поддерживается |
| https://github.com/ObsidianMD/obsidian-importer | MIT (api) | 29.11.2026, 1 971★ | Импорт разных источников → Markdown для Obsidian (в т.ч. Notion zip) | 🟡 экосистема Obsidian, конвертация, не база |

Проверенные «не является тем, что нужно» (согласно §4 задания, не приравнивать):
- **Литерал-программы резервирования файлов** (restic, Borg, Kopia, Litestream) — резервируют
  уже локальные файлы/SQLite, но **не получают данные из Notion**; применимы только как
  второй слой поверх зеркала.
- **Средства просмотра SQLite** (DB Browser for SQLite, DBeaver, sqlite-utils, Datasette) —
  просмотр/анализ/публикация, но не резервирование Notion.
- **Самостоятельно размещаемые аналоги и локальные базы знаний** (AppFlowy, AFFiNE, SiYuan,
  Joplin, Logseq, colanode, thought-desk, vasta, Alexandrie, folio и др. найденные) —
  отдельные системы, а не зеркало существующей Notion-вики; миграция в них = проект замены.
- **ELT/синхронизация** (dlt, Airbyte, Meltano, Singer, n8n, Node-RED) — конвейеры данных;
  готового коннектора Notion→SQLite как «резервного зеркала с историей» не подтверждено ⬛
  (для n8n есть community-ноды Notion — требует отдельной проверки; Airbyte — ELv2,
  n8n — Sustainable Use License, не чистый open source).

### 6.3. Изучение исходников перспективных кандидатов (не только README)

- **notcrawl**: прочитаны README (полностью) и `SPEC.md` (модель данных). Подтверждено:
  архив SQLite canonical + raw-записи; инкрементальный API-синк с ревизиями (`rev:<time>`
  маркеры `page_blocks`); retirement только после успешного полного discovery (защита от
  пустого ответа); tombstones сохраняются; `publish --tag` — неизменяемые чекпоинты;
  `sql` — только SELECT/PRAGMA (read-only); ограничения V1: нет write-back, нет полного
  зеркалирования вложений по умолчанию; зависимость `openclaw/crawlkit` — MIT; сборка Go 1.27.1+.
- **lue-di/notion-backup**: прочитан `notion_backup/schema.sql` — полная модель Notion
  (`block`, `collection`, `collection_view`, …), колонки `raw` (полный JSON), `alive`
  (soft-delete), `content` (упорядоченные ID детей), `version`, `synced_at`; индексы по
  parent/page/type. Подтверждено: неофициальный API (README), дедупликация вложений sha256.
- **julienfr112/notion_exporter**: README со схемой — `kv` (uuid, parent, kind, pos, title,
  text, page_uuid, json), вложения по sha256, `target_page_uuid` для внутренних ссылок,
  `notion_database` + `data_*` таблицы. Вход — zip официального экспорта, не API.
- **pagesafe (эталон)**: перечитаны `restore.js`, `notion.js`, `bin/pagesafe.js`,
  `backup.js` (см. 11-risks.md §2.2 — F38–F41, F49).
- Лицензии проверены по первоисточникам для всех таблиц §6.2 и §4.1 задания
  (GitHub `/license`, raw LICENSE, postgresql.org) — см. 11-risks.md F45.

### 6.4. Сравнение шести подходов (по §2 задания)

| Подход | Применительно к Notion → локальной базе | Вердикт |
|---|---|---|
| 1. Использование готового решения | notcrawl (API-зеркало + FTS5 + снимки) «из коробки»; notion_exporter для zip-экспорта | 🟢 основной кандидат — но требует настройки под задачу |
| 2. Настройка готового решения | расписание синка, пути архива, включение `desktop`-источника, теги publish | 🟢 достаточен для вариантов А/Б |
| 3. Комбинация готовых программ | pagesafe (JSON/MD) + notcrawl или notion_exporter (SQLite) + restic/Borg (сжатые копии) + DB Browser/Datasette (просмотр) | 🟢 наиболее реалистичный путь |
| 4. Модификация существующей программы | доработка pagesafe (контрольные суммы, порядок, exit-коды) или notcrawl | 🟡 только по отдельному согласованию (изменение эталонного pagesafe запрещено) |
| 5. Заимствование отдельных компонентов | схема `kv` notion_exporter, инкрементальность/retention notcrawl, sha256-стейт u253 | 🟡 полезно как ориентир при собственной разработке |
| 6. Собственная разработка с нуля | своя программа Notion→SQLite | 🔴 преждевременна: готовые решения не отвергнуты; до решения владельца не проектируется |

### 6.5. Ограничения проведённого поиска

1. SearXNG нестабилен (2/10 русских запросов), встроенный websearch платный — русскоязычные
   площадки исследованы неполно; ограничение техническое, не доказательство отсутствия решений.
2. Codeberg (429) и SourceForge (403) — повторные попытки выполнены, автоматический поиск
   недоступен; ручная проверка возможна позже.
3. GitHub core API — исчерпание лимита 60/час; часть лицензий (`razgraf/notion-mirror`,
   `kopia`, `AppFlowy`, `siyuan`, `joplin`, `logseq`, `dolt` и др.) проверена по raw-файлам
   либо осталась ⬛ — в таблицах отмечена.
4. Исходники изучены у 3 из 12 найденных кандидатов полностью (notcrawl, lue-di,
   notion_exporter) + pagesafe; остальные — README + лицензии.
5. Функциональность не запускалась (запрет задания): пригодность подтверждена чтением кода
   и документации, не испытаниями.

## 7. Углублённое исследование Notcrawl (задание №10.1.2, часть Б, 22.12.2026)

Режим: только чтение публичных исходников через raw.githubusercontent.com и
GitHub API; клонирование, установка и запуск — запрещены. Исследована
**стабильная версия v0.7.0** (тег релиза); ветка `main` содержит те же
коммиты (релиз опубликован 22.12.2026 06:19 UTC, `pushed` — 18:30 UTC;
расхождение в пределах одного дня — мелкие коммиты после тега не
исследовались отдельно 🟡).

### 7.1. Происхождение и выпуск (задание §7, пп. 1–18)

| Параметр | Факт | Источник |
|---|---|---|
| Репозиторий | `github.com/openclaw/notcrawl` | GitHub API `/repos` |
| Владелец | организация `openclaw` | то же |
| Лицензия | **MIT** (LICENSE, «Copyright (c) 2026 Vincent Koc» у crawlkit; notcrawl — LICENSE файл) | raw LICENSE, API `/license` |
| Создан | 2026-04-22 | GitHub API |
| Последние изменения | 2026-12-22 (в день исследования) | GitHub API `pushed_at` |
| Последний стабильный выпуск | **v0.7.0**, опубликован 2026-12-22 (notes от 21.12.2026), не prerelease | `/releases/latest` |
| Исследованный коммит/тег | **`v0.7.0`** (все чтения кода — по тегу `v0.7.0`) | raw по тегу |
| Пакеты Linux x86_64 | `notcrawl_0.7.0_amd64.deb` (6,7 МБ), `notcrawl-0.7.0-1.x86_64.rpm`, `notcrawl_0.7.0_linux_amd64.tar.gz` — **без самостоятельной сборки** | assets релиза |
| Проверка подлинности | `sha256sums.txt` (SHA-256 всех ассетов); `SIGNING-MANIFEST.json` (macOS: Developer ID «OpenClaw Foundation», notarized, hardened runtime; для Linux — только sha256, detached GPG не обнаружен 🟡); `ASSET-INVENTORY.json`; верификация в `scripts/verify-notcrawl-release.sh` | assets релиза |
| ОС | Linux, macOS (в ассетах; README: macOS/Linux) | assets, README |
| Системные зависимости | **нет**: Go-бинарь, SQLite встроен (`modernc.org/sqlite` — чистый Go, без CGO), из внешнего — только `git` для publish/subscribe | `go.mod` |
| Зависимости сборки | Go 1.27.1+ (toolchain 1.27.5), kong, crawlkit v0.19.1 (MIT) | `go.mod`, `CHANGELOG` |
| Готовая программа без сборки | 🟢 да: .deb / .rpm / tar.gz | assets |
| Активность | 143★, 2 open issues, CI (ci.yml, codeql, secret-scan), Dependabot, ~338 коммитов | GitHub API |
| Известные неисправленные issues | 2 open (#256/#258 закрыты в 0.7.0/0.6.15) — содержимое не читалось ⬛ | API |
| Изменения форматов хранения | `schemaVersion=4` в v0.7.0; миграции аддитивные (`ensureColumn`, backfill `legacy-tombstone`); **более новая БД старой программе не отдаётся** (ошибка «schema version … newer») | `internal/store/schema.go:5,96-145` |
| Риски обновлений | автообновления нет (только уведомление); откат на старую версию на новой БД невозможен; с 0.7.0 API-синк инкрементальный по умолчанию (первый запуск после обновления — полный) | `CHANGELOG 0.7.0`, `schema.go:96` |

### 7.2. Сетевые обращения и безопасность при работе только через источник `api` (§8)

Подтверждено по исходникам v0.7.0:

1. **Соединения при `sync --source api`:** только `https://api.notion.com/v1`
   (`internal/notionapi/api.go:44-47`, BaseURL по умолчанию) + стандартные
   подписанные URL файлов Notion для чтения вложений (не использовались —
   вложения не скачиваются). 🟢
2. **Официальный API:** да — `GET /users`, `POST /search`, `GET /blocks/{id}/children`,
   `POST /databases|data_sources/query`, `GET /comments`
   (`notionapi/trace.go:35-47` — перечень операций). 🟢
3. **OpenClaw/OpenAI/ChatGPT/Codex:** при `source=api` — 🟢 **не обращается**.
   `chatgpt.com/backend-api/wham/apps` фигурирует только в MCP-клиенте
   (`config.go:14 defaultMCPBaseURL`), который включается только
   `[notion.mcp] enabled=true` (**по умолчанию false**, `config.go:74-81`);
   `~/.codex/auth.json` читается только там же (`defaultMCPAuthPath`).
   Синк `api` не читает `~/.codex` (конфиг MCP не загружается в путь api). 🟢
   (Ограничение: утверждение по коду v0.7.0; практическая проверка — план §20.)
4. **Проверки обновлений:** 🟢 **есть** — `cmd/notcrawl/releasecheck.go`:
   `maybeNotifyRelease` вызывается для всех команд (кроме help/init/metadata/
   check-update/version, `main.go:73`), один раз в сутки (кэш 24 ч),
   обращение — **только GitHub API** `api.github.com/repos/openclaw/notcrawl/
   releases/latest` (`crawlkit/releasecheck/releasecheck.go:25`), только
   уведомление в stderr, ничего не скачивает.
   **Отключение:** `NOTCRAWL_NO_UPDATE_CHECK=1` или `CRAWLKIT_NO_UPDATE_CHECK=1`,
   `CI=1`, не-терминал, `--json` (`releasecheck.go: ShouldNotify`). 🟢
5. **Телеметрия/отчёт об ошибках:** 🟢 не обнаружено: внешних сервисов, кроме
   api.notion.com (и GitHub при проверке обновлений), в `go.mod` нет SDK;
   трассировка по принципу «Never pass request/response data or errors to the
   logger» (`notionapi/trace.go:13-15`); в 0.7.0 исправлена утечка токена в
   debug-артефактах (CodeQL, `CHANGELOG 0.7.0`). 🟢
6. **Загрузка компонентов / внешние программы:** 🟢 нет загрузок; внешняя
   программа — только `git` через `os/exec` в `crawlkit/mirror/mirror.go`
   (clone/init/checkout/commit/push/fetch) для publish/subscribe.
7. **Переменные окружения:** `NOTION_TOKEN` (имя настраивается `token_env`),
   `NOTCRAWL_NO_UPDATE_CHECK`, `CRAWLKIT_NO_UPDATE_CHECK`, `CI`,
   `XDG_CONFIG_HOME`, `APPDATA` (`config.go`, `releasecheck.go`).
8. **Читаемые каталоги/конфиги:** по умолчанию `~/.notcrawl/`
   (`notcrawl.db`, `cache/`, `share/`, `pages/`, `config.toml` — создаётся
   `0600`, `config.go: WriteStarter`); кэш Desktop —
   `$XDG_CONFIG_HOME/Notion/notion.db` (Linux); `~/.codex/auth.json` — только
   MCP. **Desktop включён по умолчанию** (`config.go:68 Desktop.Enabled=true`) —
   для работы только через `api` требуется `[notion.desktop] enabled=false`. 🟢
9. **Токен:** 🟢 не хранится в конфиге (только имя переменной), не в БД, не
   в журнале (trace без данных, редакция в verbose — `sync_trace.go`);
   отправляется только как `Authorization: Bearer` в api.notion.com
   (`http.go:47`). Неофициальных cookies нет. **При отсутствии токена
   авто-переключения нет:** `--source api` → ошибка «missing Notion API token»
   (`api.go:40-42`); в `all` источник api просто пропускается
   (`cmd/sync.go: sources — только если Token != ""`). 🟢
10. **Запись в Notion:** 🟢 отсутствует — все операции чтения
    (traceOperation: users.list/search/comments.list/blocks.children/
    collections.query); write-эндпоинтов API в коде нет. Плюс формальная
    защита: README позиционирует write-back как вне V1 scope.
11. **Подписанные URL:** хранятся в raw_json как есть (истекают);
    MCP-вход санируется (`sanitizeSignedURLs`); в Markdown вложения —
    плейсхолдеры `[image: …]` (`render.go`), не файлы.
12. **Полнота диагностики:** stdout/stderr — счётчики, фазы, коды HTTP,
    предупреждения (`Summary.Warnings`); без тел и токенов.
13. **Права каталогов:** `MkdirAll 0755`, репозиторий share `0750` при push
    (`mirror DirMode`), конфиг `0600`, `.gitkeep` `0644`.
14. **/tmp:** 🟡 в прочитанных файлах не обнаружено (`temp_store=memory`,
    кэш в `~/.notcrawl/cache`); полный аудит всех строк не выполнялся —
    подтвердить при испытании. Изоляция всех данных в каталог — возможна:
    глобальные флаги `--config/--db` + пути `db_path/cache_dir/markdown_dir/
    share.repo_path` в конфиге (`main.go`, `config.go`). 🟢
15. **Обновление:** ручное (brew/dpkg/замена бинаря); `check-update` только
    сообщает → **схема SQLite автоматически не меняется**; при старте версия
    БД > версии программы → отказ, версия БД < → аддитивная миграция. 🟢

### 7.3. Каталог команд: сеть / запись (§8, пп. 9–11)

| Команда | Локально читает | Локально пишет | Сеть | Git | Замечание |
|---|---|---|---|---|---|
| `sync` | БД, кэш desktop (если вкл.) | БД (upsert/retirement) | 🟢 api.notion.com (и chatgpt.com при MCP) | нет | единственная запись «свежих» данных; `--source api` изолируем |
| `search` | БД, FTS | нет | нет | нет | только чтение |
| `export-md` | БД | MD-файлы `markdown_dir` | нет | нет | запись только в каталог проекта/настройки |
| `sql` | БД (mode=ro) | нет | нет | нет | только SELECT/WITH/PRAGMA, один оператор (`sql.go: isSQLInspectionQuery`) |
| `doctor`/`status`/`report`/`metadata` | БД/конфиг/файлы | нет | нет (кроме уведомления об обновлении) | нет | read-only |
| `maintain` | БД | БД (FTS rebuild, optimize) | нет | нет | локальная оптимизация |
| `publish` | БД | MD + `share/` (data/*.jsonl.gz, manifest) | **только при `--push`** | 🟢 `git init/commit` локально | без `--push` и без `remote` — **строго локально, без регистрации сервисов**; сначала всегда `export-md` |
| `subscribe` | БД + локальный share-репо | БД (импорт) | 🟢 при наличии remote-репо | git checkout/merge | локальный `repo_path` — без сети |
| `update` | БД + git-репо | БД (откат к `--ref`) | как subscribe | git | `--retain-revisions` → `record_revisions` |
| `check-update` | кэш | кэш | 🟢 GitHub API | нет | отключаемо env |
| `tui`, `databases`, `export-db`, `tap`, `init` | БД/конфиг | MD/CSV/конфиг | нет | нет | `tap` = `sync --source desktop` (выключен у нас) |

**Вывод (§8 п. «publish»):** `publish --tag` сам по себе не отправляет ничего
наружу без `--push`; push в `mirror.Push` — только при `--push`. Строго локальный
архив: `remote=""` + без `--push` → `git init` в `~/.notcrawl/share` — регистрация
сервисов не нужна. 🟢 (Ограничение: поведение проверено по коду, не запуском.)

### 7.4. Совместимость с интеграцией «LLM Wiki Backup» (§9)

Права интеграции: Read content ✅, Read comments ✅, Update/Insert ❌.

1. **Достаточны ли права:** 🟢 для sync api — да: чтение страниц/блоков
   (`read content`), поиск, комментарии (`read comments` — включены);
   пользователи опциональны: при 403 `restricted_resource` — предупреждение
   «continuing without user labels» (`api.go: listUsers`), синк продолжается.
   Запись не требуется (write-back вне V1).
2. **Сведения о пользователях:** не обязательны (см. п. 1) — но `No user
   information` может влиять на `GET /users` — получим 403 → мягкая
   деградация. 🟡
3. **При отсутствии разрешений:** `read comments` отсутствовал бы → комментарии
   недоступны (soft-fail через denied-состояние в sync_state); `read content`
   отсутствовал бы → общий отказ чтения (403 → падение синка).
4. **Права записи:** не требуются. 🟢
5. **`NOTION_TOKEN`:** 🟢 поддерживается — `[notion.api] token_env="NOTION_TOKEN"`
   (`config.go:72`), т.е. имя переменной совпадает с принятым в проекте
   (`node --env-file` / `NOTION_TOKEN` в `pagesafe.env`).
6. **Без записи токена в конфиг:** 🟢 да — конфиг хранит только имя переменной;
   токен передаётся через окружение запуска (`cfg.APIToken()` читает env).
   Файл `pagesafe.env` открывать не требуется — передача возможна тем же
   механизмом env-файла при запуске (решение о механизме — владелец).
7. **Параллельно с pagesafe:** 🟢 да — обе программы только читают Notion;
   конфликты: общий rate-limit интеграции; кэши независимы (`~/.notcrawl` vs
   папка копий). Разделение времени не обязательно, но смягчает 429.
8. **Rate limits Notion API:** общий пул на интеграцию; notcrawl: до 4 попыток,
   `Retry-After`, timeout 60 с, тело ≤8 МиБ (`http.go:7-24`), page_size 100.
   Одновременный запуск с pagesafe-бэкапом увеличивает пик — при 12 страницах
   пренебрежимо, при росте — рассмотреть расписание. 🟡
9. **Разделение времени:** желательно, но не обязательно (см. п. 8).
10. **Отдельная интеграция «LLM Wiki Mirror»:** целесообразна при росте —
    независимые права/лимиты/отзыв; для 12 страниц избыточно. 🟡 — решение
    владельца.

**Сравнение вариантов (§9):**

| Критерий | А. Одна интеграция на обе | Б. Две интеграции (только чтение) |
|---|---|---|
| Безопасность | токен один — меньше точек утечки | две точки; утечка одной не даёт второй |
| Удобство | один env-файл | два файла/переменных |
| Независимость | общий лимит/отзыв блокирует обе | независимые лимиты и отзыв |
| Риски блокировки | пик запросов суммируется | разнесение по времени/лимитам |
| Обслуживание | проще | +1 интеграция на проверку |
| Восстановление доступа | один раз | повтор процедуры |
| Рекомендация | ✅ на текущем объёме (12 страниц) | при росте/разделении режимов |

Практических запросов не выполнялось, интеграции не создавались, права не
менялись. ⬛ (по заданию)

### 7.5. Фактическая структура SQLite v0.7.0 (§10)

Источник: `internal/store/schema.go` (тег v0.7.0), `schemaVersion = 4`,
PRAGMA: `foreign_keys=on`, `journal_mode=wal`, `synchronous=normal`,
`temp_store=memory`, `mmap_size=256МиБ`, `busy_timeout=5000`.

| Таблица | Назначение | Ключи / важные поля |
|---|---|---|
| `meta` | параметры (schema_version) | PK key |
| `spaces`, `users`, `teams` | рабочие пространства, пользователи, команды | PK id; `raw_json` |
| `pages` | страницы (вкл. строки баз как отдельные сущности — через `collection_id`) | PK id; `parent_id/parent_table`, `collection_id`, `title`, `url/icon/cover`, `properties_json`, `created/last_edited_time`, **`alive`**, `source`, **`raw_json`**, `synced_at`; индексы: collection_id, parent_id, last_edited_time desc, (source,synced_at) |
| `blocks` | блоки страниц | PK id; `page_id`, `parent_id/parent_table`, `type`, `text`, `properties_json`, `content_json`, `format_json`, **`display_order`**, **`alive`**, `source`, **`raw_json`**, `synced_at`; индексы + `blocks_page_alive_order (page_id, alive, parent_id, display_order, created_time, id)` |
| `collections` | базы данных Notion | PK id; `schema_json`, `format_json`, `raw_json` |
| `comments` | комментарии | PK id; `page_id`, `text`, `created_by_id`, `alive`, `raw_json` |
| `raw_records` | сырые записи источников (в т.ч. desktop) | PK (source, record_table, record_id) |
| `record_sources` | состояние записи в каждом источнике: **tombstones** | PK (record_table, record_id, source); `alive`, `payload_json` (fallback-копия), **`deleted_at`, `deletion_source`, `deletion_reason`** |
| `record_revisions` | журнал ревизий | id autoincrement; `record_table`, `record_key`, `payload_json`, `recorded_at`, `event_source` (`share-import`), `reason` |
| `sync_state` | курсоры/маркеры синхронизации (`rev:<time>`, `;unsettled`, `;nested`) | PK (source, entity_type, entity_id) |
| `page_fts` | FTS5: `page_id unindexed, title, body` | **без tokenize → по умолчанию unicode61** |
| `comment_fts` | FTS5: `comment_id unindexed, page_id unindexed, body` | то же |

Связи (логические, FK-объявлений в DDL нет — контролируются кодом):
`pages.parent_id → pages/collections/blocks`; `blocks.page_id → pages`,
`blocks.parent_id → blocks/pages`; `comments.page_id → pages`;
`collections.parent_id → …`; `record_sources.record_id → pages|blocks|comments.id`
(canonical-таблица держит `source` и `alive = EXISTS(alive-источника)` —
`sources.go: refreshRecordAlive`); `record_revisions` — независимый журнал;
FTS-проекции синхронизируются триггерами-вызовами кода (`markPageFTS`,
`refreshCommentFTS`) — только `alive=1`.

Порядок блоков: `display_order` (+ `created_time`, `id` в индексе) через
`BlockChildren` (`store/content.go:24-40`) — общий для поиска, Markdown и
share-чтения. Вложенные блоки — дерево `parent_id` с рекурсивным обходом.
Полнота синхронизации страницы: маркер `sync_state(page_blocks) =
rev:<RFC3339Nano>[;unsettled][;nested]` (`blocks.go:20-44`); завершённость
пространства: `sync_state(workspace)` + флаг `complete` в памяти синка;
предупреждения в `Summary.Warnings`.

**Чтение готовой SQLite (без Notcrawl):** 🟢 `sqlite3` (штатный Ubuntu),
DB Browser for SQLite (GUI, Debian/Ubuntu-пакет), DBeaver, Datasette,
Python `sqlite3`, C++ Qt (QSqlDatabase), OpenCode через Bash sqlite3 —
все читают обычный файл БД; FTS5-таблицы — обычные виртуальные таблицы
(для поиска можно `SELECT … WHERE page_fts MATCH …` напрямую). Восстановление
архива при прекращении поддержки Notcrawl: 🟢 независимо — снимки publish
(сжатые JSONL+MD в git) читаются штатными средствами; raw_json в канонических
таблицах содержит полные объекты Notion API → извлечение данных своим
инструментом не требует формата Notcrawl (только SQL-схему, задокументированную
в `schema.go`). Ограничение: markdown-рендер — код Notcrawl; при его утрате
— пересборка из raw_json.

### 7.6. Полнота сохранения данных LLM Wiki — матрица F54 (§11)

В эталонной Wiki: 12 страниц, 182 блока, тексты/заголовки/списки/цитаты,
кириллица, форматирование, 9 значков-эмодзи, 19 внутренних ссылок, 2 внешние,
0 баз, 0 вложений, 0 комментариев (открытых), пустые страницы возможны.

| Вид данных | В Wiki | Получение api | Исходный JSON | В SQLite | В Markdown | Поиск FTS | Пред. версии | Чтение офлайн | Восстановление в Notion | Что теряется / требует испытания |
|---|---|---|---|---|---|---|---|---|---|---|
| Страницы (12) | 🟢 | 🟢 search+ingest | 🟢 `pages.raw_json` | 🟢 | 🟢 | 🟢 | 🔴 при обычном sync | 🟢 | ❌ notcrawl (нет write-back) | история — только снимками |
| Блоки (182), абзацы | 🟢 | 🟢 walkBlocks | 🟢 `blocks.raw_json` | 🟢 | 🟢 | 🟢 | 🔴 | 🟢 | ❌ | порядок: display_order 🟢 |
| Заголовки/списки/цитаты | 🟢 | 🟢 | 🟢 | 🟢 | 🟢 render.go | 🟢 | 🔴 | 🟢 | ❌ | — |
| Кириллица | 🟢 | 🟢 | 🟢 | 🟢 | 🟢 | 🟢 unicode61; «ё»≠«е» ⬛ | — | 🟢 | ❌ | морфология не встроена |
| Форматирование (bold/italic/цвета) | 🟢 | 🟢 | 🟢 annotations в raw_json | 🟢 | 🟡 текст без разметки акцентов* | — | 🔴 | 🟢 | ❌ | *MD-рендер: наивный текст; детали — испытание |
| Значки-эмодзи (9) | 🟢 | 🟢 `icon` | 🟢 | 🟢 `pages.icon` | 🟢 (front matter) | — | 🔴 | 🟢 | ❌ | — |
| 19 внутренних ссылок (absolute URL) | 🟢 | 🟢 | 🟢 | 🟢 в raw_json/text | 🟡 инлайн-link в text не восстанавливается как href (notiontext.Plain) | — | 🔴 | 🟡 | ❌ | восстановление ссылок при смене ID — нет инструмента (F41/R38) |
| 2 внешние ссылки | 🟢 | 🟢 | 🟢 | 🟢 | 🟢 autolink (links.go) | — | 🔴 | 🟢 | ❌ | — |
| Пустые страницы | возможно | 🟢 | 🟢 | 🟢 | 🟡 пустой MD | — | — | 🟢 | ❌ | проверить на испытании |
| Одинаковые названия | возможно | 🟢 различие по ID | 🟢 | 🟢 PK id | 🟡 имена файлов — слаги (Slug) | — | — | 🟢 | ❌ | коллизии имён — испытание |
| Базы данных Notion | 0 | 🟢 collections+query | 🟢 | 🟢 | 🟡 export-db CSV/TSV | 🟡 строки в FTS не включаются | 🔴 | 🟢 | ❌ | при появлении баз — проверить |
| Изображения/аудио/видео/документы | 0 | 🟡 **не скачиваются** (scope V1) | 🟢 URL в raw_json | 🟡 URL, истекающие | 🟡 `[image: name]` | ❌ | — | 🟡 (только ссылки) | ❌ | **вложения требуют отдельного механизма** (pagesafe files/ как дополнение) |
| Комментарии | 0 открытых | 🟢 comments.list (read comments) | 🟢 | 🟢 | ❌ не в MD | 🟢 comment_fts | 🔴 | 🟢 | ❌ | resolution-статус в raw |
| Упоминания (mention) | проверить | 🟢 в raw_json | 🟢 | 🟢 | 🟡 plain text (ссылка теряется) | — | 🔴 | 🟡 | ❌ | испытание |
| Облачные вложения (signed URL) | 0 | 🟡 URL в raw_json (истекают) | 🟡 | 🟡 | ❌ | — | — | ❌ | ❌ | только через pagesafe-файлы |
| Неподдерживаемые объекты | нет | 🟡 `unsupported` → raw_records | 🟢 | 🟢 | 🟡 `[type]` | ❌ | — | 🟡 | ❌ | — |

\* Форматирование в MD: `block.Text` — plain text (notiontext), жирный/курсив
в рендере не воспроизводятся — акценты сохраняются только в raw_json. 🟡
Требует практической проверки при испытании (не проводилась).

**Итог F54:** структурно Notcrawl покрывает текстовую базу LLM Wiki (страницы,
блоки, порядок, кириллица, FTS, комментарии, базы как collections), **но**:
(1) предыдущие версии при обычной синхронизации не сохраняются; (2) вложения не
скачиваются; (3) восстановление в Notion отсутствует; (4) инлайн-ссылки/упоминания
и форматирование в Markdown частично теряются (полный JSON — сохраняется);
(5) совместимость с Wiki **не доказана до испытания**. Комбинация с pagesafe
(вариант P4) закрывает пункты (2) и частично (4). 🟡

### 7.7. История изменений и защита от удалений (§12–13, F55/F58)

- **Обычная синхронизация:** `UpsertPage/Block/Comment` — `on conflict do
  update` (`records.go`) — **прошлая редакция перезаписывается**;
  `record_revisions` не пополняется (пишется только в `share/revisions.go`,
  `event_source='share-import'`, при `subscribe/update --retain-revisions` или
  `--restore`). 🟢 Ответ на сценарии 1–2 задания: утро А → обед Б → вечер В,
  синк ночью → **в БД остаётся только В**; «синк после каждого изменения» →
  теряются все промежуточные. История = внешние снимки (сценарии 3–4).
- **Снимки SQLite (VACUUM INTO/Backup API) перед каждым синком** — дают
  восстановление состояния на момент снимка (сценарий 3) — это штатные
  средства SQLite, не функция Notcrawl.
- **`publish --tag`** — неизменяемый git-чекпоинт (JSONL.gz таблиц + MD);
  `update --ref` откатывает БД к тегу; история зависит только от локального
  git-репозитория (push не обязателен) — сценарий 4: версии сохраняются
  независимо от внешних сервисов, если push не используется. 🟢
- **Абзац (сценарий 5):** восстановить один абзац без отмены остального —
  🟡 вручную: diff снимков → текст вставляется в действующий документ.
  Автомата нет.
- **Страница создана и удалена между синками (сценарий 6):** 🔴 **не
  обнаруживается** — не была получена никогда; обещать восстановление нельзя.
  Если была в одном из снимков — восстановима из снимка. 🟢

**Retirement/tombstones (F55):** условия — только `complete` (полный непустой
обход: неполная пагинация, нулевой результат, базы без страниц → `complete=false`,
страницы **сохраняются**, `api.go: switch` + `writePageBatch`). Причины:
`complete-authoritative-enumeration`, `parent-delete-event`,
`explicit-source-delete`, `legacy-tombstone` (`sources.go`). Что происходит:
`record_sources.alive=0`, `deleted_at`, причина; **`payload_json` обнуляется**;
канонические строки `pages/blocks/comments` — **не удаляются**, только
`alive=0` (`refreshRecordAlive`: `update … set alive = exists(…)`); FTS —
запись удаляется (`refreshPageFTS` убирает не-alive) → **исключён из обычного
поиска, но доступен прямым SQL** (`select … where alive=0`).

По 9 вопросам F55: полный текст удалённой страницы **сохраняется** в
`pages/blocks.raw_json/text` (alive=0) 🟢; блоки — да; комментарии — да;
прежние ссылки — в raw_json — да; **срок хранения — бессрочно, автоочистки
не обнаружено** 🟢 (нет DELETE из этих таблиц в прочитанном коде; prune
затрагивает только сгенерированные файлы share); штатной командой «случайно
удалить» — `maintain` не читает эти строки, `--restore` без retain замещает
состояние БД снимком (**риск**: `subscribe/update --restore` может вытеснить
строки — удерживается в `record_revisions` только с `--retain-revisions`) 🟡;
чтение без знания схемы — 🟡 обычным SQL (схема открыта в `schema.go`);
при повторном появлении страницы — `UpsertPage` живого источника воскрешает
каноническую запись из fallback `payload_json`/canonical (`promoteFallbackRecord`),
но **предыдущая редакция (до исчезновения) не возвращается, если была
перезаписана до удаления** 🟡. F32 применим: неполный обход → нет retirement →
защита от массового «исчезновения» есть; **дополнительно к правилам проекта
(сверка состава ID/количества с эталоном) остаётся обязательной**. 🟢

### 7.8. Восстановление и совместимость с pagesafe (§15)

Notcrawl **не умеет**: восстанавливать страницы в Notion, создавать страницы,
восстанавливать иерархию/форматирование/JSON-блоки в Notion, вложения,
комментарии, переназначать ID, восстанавливать 19 ссылок, работать в другом
workspace. Он умеет: читать, индексировать, экспортировать MD/CSV, публиковать
снимки, откатывать **локальную** БД.

Разделение уровней: локальная БД SQLite — восстановление из копии/снимка БД;
`update --ref` — откат к историческому снимку; `subscribe` — импорт из git;
`export-md` — экспорт текста; **запись в Notion — только pagesafe
(частично) и официальный импорт/Markdown API** (§7 задания №10.1.1).

Совместимость: pagesafe (MD+JSON, restore-частичный) + notcrawl (SQLite+FTS+
история снимков) + официальный Import Notion (MD/CSV) + Markdown API
(программный импорт, F36) закрывают разные уровни без конфликтов (обе —
только чтение). **Готовый инструмент «экспорт Notcrawl → восстановление в
Notion» не найден** 🟡 (поиск §17: прямых решений нет; ближе — notion4ever
и notion-exporter в обратную сторону; не объявлять окончательным — ограничение
площадок Codeberg/SourceForge).

### 7.9. Дополнительный поиск готовых решений (§17, часть Г)

Площадки 22.12.2026 (повторно в этом задании): GitHub Search — работал,
12 запросов (список ниже), далее rate-limit; GitLab — проверялся ранее (200);
**Codeberg — HTTP 429 (повторно)**; **SourceForge — 403 Cloudflare (две
попытки, вторая с браузерным UA)**; **F-Droid — рабочий index-v1.json: 5 150
пакетов, 0 «notion»**; **SearXNG — 3 попытки, все 0 результатов** (неисправен);
встроенный websearch — платный, не использовался.

Фактические запросы GitHub: `notion version history pages`,
`notion restore deleted pages tool`, `sqlite online backup snapshot scheduler`,
`markdown wiki internal link checker`, `import sqlite to notion`,
`fts5 russian stemming`, `notion api markdown export`,
`self hosted notion backup open source`, `sqlite vec embedding`,
`markdown link rewrite tool`, `notion json export import`.

Найдено по темам «нерешённых вопросов»:

| Тема | Результат |
|---|---|
| Постоянная история версий Notion | 🔴 готового решения не найдено; closest — снимки (notcrawl publish, VACUUM INTO), Dolt (Git для SQL — другая задача) |
| Полное сохранение исчезнувших страниц | 🟡 не найдено отдельного средства; в notcrawl — retention (7.7), в pagesafe — MD копии |
| Резервирование SQLite | 🟢 ранее подтверждено: Litestream (Apache-2.0, репликация WAL), restic/Borg(BSD-3)/Kopia, штатные Backup API/VACUUM INTO; дополнительно `sqlite-vector` (Apache-2.0) — векторный слой при росте |
| Автономная навигация по Markdown | 🔴 специализированных «навигаторов Notion-MD» не найдено; стандарт — Obsidian-подобные редакторы/`grep`; внутренние ссылки в копии — абсолютные URL (требует конвертации — вне поиска «готовых решений для этого формата») |
| Восстановление внутренних ссылок | 🔴 отдельного инструмента не найдено (0 результатов на «notion restore re-link», «markdown link rewrite tool»); ближе — `notoob` (Notion→Obsidian с переносом, MIT) |
| Импорт SQLite/JSON/MD в Notion | 🟡 официальный Markdown API (F36) + штатный Import; `MerkulovDaniil/notion4ever` (MIT, 180★) — экспорт через API; импорт из SQLite — не найден |
| Локальные git-снимки без удалённого сервера | 🟢 штатные git + необязательный push (notcrawl publish без --push); готовые «git-backup» — узкие, не нужны |
| Проверка полноты данных | 🟢 `KanadeK/exitlint` (проверка экспортов, NOASSERTION); встроенные проверки notcrawl (warnings, complete) |
| Автономное хранение вложений | 🟡 pagesafe `files/` (≤20 МиБ при restore); дедупликация — restic/Borg/Kopia |

Сравнение 6 подходов — без изменений к §6.4: остаётся **комбинация готового**
(подход 3) как основной; модификация (4) и своя разработка (6) — не требуются
до решения владельца; заимствование (5) — идеи retention/снимков.

## 7.10. Дополнительный поиск по нерешённым вопросам (задание №10.1.3, §12)

Площадки 22.12.2026 (повтор в этом задании): **GitHub Search** — работал,
7 фактических запросов: `sqlite snapshot before update`,
`sqlite consistent backup scheduler`, `git tag protect immutable`,
`sqlite migration safety snapshot`, `sqlite backup tool local`,
`database schema migration safety`, `versioned backup deduplication local`.
**GitLab** — 200 (`sqlite snapshot` → `z3cka/sqlite_backup_manager`,
`lakshmirajsawant/rdb` ⬛ не изучены). **Codeberg — 429** (повтор).
**SourceForge — 403** (повтор). **F-Droid — таймаут** (в тот же день
ранее: рабочий index-v1.json, 5 150 пакетов, 0 «notion»). **SearXNG** —
1 русский запрос («снимок базы данных SQLite перед обновлением»), 0
результатов (неисправен — ограничение). Официальная документация SQLite
(Backup API, VACUUM INTO, WAL, howtocorrupt) и Git — прочитаны ранее
(№10.1.1) и использованы как первоисточники.

По темам §12:

| Тема | Результат |
|---|---|
| Защита от частично выполненной синхронизации SQLite | 🔴 отдельного готового инструмента не найдено; остаются штатные средства: снимок **ДО** обновления (`VACUUM INTO`/Online Backup API), транзакции самого приложения, Litestream (непрерывная репликация WAL, Apache-2.0) |
| Согласованные снимки перед обновлением | 🟢 штатные средства SQLite (см. выше); `sqlite3_rsync` (3.47+); задача решается настройкой расписания, не новым ПО |
| Сохранение предыдущего проверенного состояния | 🟢 ротация копий pagesafe + снимки notcrawl (`publish --tag` локально) + независимые датированные снимки БД; из найденного: `rekalnx/rewind` (MIT, локальное версионирование файлов), `nilperit/nilperit` (MIT, версионированный бэкап) — узкие, не нужны |
| Локальная история без облачных сервисов | 🟢 локальный git (publish без `--push`) + `VACUUM INTO` + restic/Borg/Kopia локально; внешние сервисы не требуются |
| Проверка полноты синхронизации | 🟢 встроенные механизмы notcrawl (`complete`, `Summary.Warnings`, сверка `rows == table.Rows` при импорте `import.go:60-62`) + внешняя сверка ID/количества с контрольным перечнем (правила F32/D23) |
| Готовые средства восстановления отдельных редакций | 🔴 не найдено; ближайшее — `--retain-revisions` (share-import) и внешние снимки; diff снимков вручную |
| Безопасная работа с историческими Git-снимками | 🟡 локальный git без push + отдельная копия `notcrawl.db` перед `update --restore`; готовых «защитников ref-ов» не найдено (Git-тег — обычный ref; защита — внешняя копия и отсутствие прав на перезапись) |

Сравнение 6 подходов: без изменений — основной **комбинация готового (3)**;
модификация (4) и своя разработка (6) — не требуются (подтверждено: готовых
решений достаточно для снимков и истории); заимствование (5) — идея
«снимок перед обновлением» как обязательный шаг регламента.

## 7.11. Целевой поиск по вопросам защиты SQLite (задание №10.1.3.1, §10, F74)

Площадки 22.12.2026 (повтор в этом задании): **GitHub Search** — 5 фактических
запросов: `sqlite promote backup switch`, `sqlite atomic replace database file`,
`sqlite backup verify tool`, `blue green deployment sqlite file`,
`sqlite vacuum into backup schedule`. **GitLab API — 200** (2 запроса:
`sqlite snapshot`, `sqlite backup`). **Codeberg — 429** (повтор). **SourceForge —
403** (повтор). **F-Droid — 200**: index-v1.json, 5 150 пакетов, **0 совпадений**
«sqlite backup/snapshot». **SearXNG (RU)** — 1 запрос («безопасное обновление
базы SQLite с переключением копии»), 0 результатов (сервис неисправен —
альтернатива websearch платная, не использовалась). Официальные источники:
документация SQLite (backup.html, lang_vacuum.html, wal.html, howtocorrupt.html)
и README/SPEC/исходники notcrawl v0.7.0 — уже прочитаны ранее и использованы.

Ранее обнаруженные — проверены точно:

| Репозиторий | Факт | Вердикт |
|---|---|---|
| `gitlab.com/z3cka/sqlite_backup_manager` | **уточнён репозиторий и автор**: GitLab, Casey Grzecka; «Standalone **Drupal module** to download or store a consistent snapshot of a SQLite database»; 0★, 02.12.2026; README по master не найден (404) ⬛ | 🟡 идея согласованного снимка; **Drupal-модуль — не применим** в нашей среде |
| `github.com/rekalnx/rewind` | MIT, Python, 2★, 23.09.2026; «Local time travel for your files» — версионирование **файловых папок** (`init/save/status/restore`), без обещания согласованности БД | 🟡 можно версионировать файловые каталоги (например, share/), **но не заменяет** согласованный снимок SQLite |
| `github.com/nilperit/nilperit` | MIT, Rust, 1★; README: «**Pre-alpha. Nothing works yet**. … Do not use for real data» | 🔴 непригодно сейчас |

Результат по темам §10 (10 пунктов):

1. **Согласованный снимок SQLite** — 🟢 штатные средства: Online Backup API,
   `VACUUM INTO`, `sqlite3_rsync` (sqlite.org); готового «программного
   снимка по расписанию под наш случай» не найдено.
2. **Обновление временной копии** — 🟡 готового решения не найдено;
   реализуемо штатными средствами: отдельный файл через `--db`/`db_path`
   (notcrawl) + снимок (§12 отчёта).
3. **Проверка временной копии** — 🟢 `PRAGMA integrity_check/quick_check`
   + сверка перечня + тест FTS5 (стандарт SQLite, критерии —
   `10-acceptance.md` §4.4).
4. **Безопасное переключение на проверенную копию** — 🔴 **в проверенных
   источниках решение не найдено** (0 результатов по запросам
   promote/atomic/blue-green; мелкие инструменты в `sqlite backup verify`
   — Docker/.NET/логи, не подходят): остаётся штатный механизм ОС —
   атомарное переименование каталога/файла + обязательное переоткрытие
   читателей (ограничения SQLite — §13 отчёта). **Не «решение не
   существует» — «в проверенных источниках не найдено»**.
5. **Сохранение предыдущего рабочего состояния** — 🟢 снимок ДО обновления
   (VACUUM INTO/Backup API) + независимые датированные копии pagesafe.
6. **Возврат к предыдущей версии** — 🟢 снимок-файл в отдельном каталоге;
   из notcrawl: `update --ref` (merge, не точный) либо `--restore` в
   отдельной копии БД.
7. **Защита от частичной синхронизации** — 🔴 готовых средств нет;
   остаются: снимок до обновления, внешняя сверка перечня, retention
   notcrawl (F55/F69).
8. **Локальная история** — 🟢 локальный git (publish без push) + датированные
   снимки + `rewind` (только файловые папки, MIT).
9. **Проверка полноты** — 🟢 встроенные сверки notcrawl (row count,
   warnings) + внешний контрольный перечень (F32/D23).
10. **Восстановление отдельных редакций** — 🔴 не найдено; ближайшее —
    `--retain-revisions` (журнал share-import) и diff снимков вручную.

Для подходящих решений (штатные средства SQLite, rewind, Litestream из
ранее): репозитории/лицензии/актуальность проверены (rewind MIT 2026,
Litestream Apache-2.0 ранее); зависимость от сторонних сервисов — нет
(всё локальное); затраты 0 ₽; сопровождение — низкое (штатные средства).

**Сравнение 6 подходов:** А (готовое) — применимо только к штатным
средствам SQLite; Б (настройка) — основной путь: расписание снимков и
путей; В (комбинация) — рекомендуется (pagesafe + notcrawl + снимки);
Г (модификация) и Д (заимствование) — не требуются; Е (своя разработка) —
не начинать до решения владельца (обёртка «синхронизация→проверка→
переключение» — единственное, что не покрыто готовым, и именно её
исследует вариант Б+Д как концепцию).

**Ограничения поиска:** Codeberg — только HTTP 429 (4+ попытки за день),
SourceForge — только 403 (3 попытки), SearXNG — 0 результатов (сервис
неисправен), встроенный websearch — платный (402, не использовался);
GitHub core-лимит 60/час учитывался. Формулировки: «в проверенных
источниках не найдено» — по вопросам 4, 7, 10; «поиск не удалось завершить»
— Codeberg/SourceForge/SearXNG; «решение не существует» — **не применялся**.

## 8. Правило на будущее

Если потребуется разработка нового средства (программа, скрипт, плагин,
скил), сначала выполняется обязательный поиск готовых решений на русском
и английском языках (GitHub, GitLab, Codeberg, SourceForge, F-Droid,
официальная документация и др.) со сравнением функциональности, лицензий,
исходников, актуальности, качества, трудозатрат, расходов и сопровождения.
До выбора владельцем направления ТЗ не составляется.