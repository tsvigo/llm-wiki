#!/usr/bin/python3
# LLM Wiki — исполнитель безопасной записи в Notion (задания №12.5, №12.5.2).
#
# Архитектура (вариант В): модель (Qwen) → черновой план JSON → строгий
# валидатор (контроллер) → исполнитель Python 3 (только закрытый перечень
# операций) → независимая проверка результата → журнал операций (intent
# с fsync ДО отправки). Нейросеть токена записи не получает.
#
# Исправления F111–F131 (задание №12.5.2) индексируются в комментариях.
# Только Python 3, стандартная библиотека. В stdout — одна безопасная
# JSON-строка (без содержимого Wiki и секретов).
from __future__ import annotations

import argparse
import datetime as dt
import fcntl
import hashlib
import json
import os
import re
import sqlite3
import stat
import subprocess
import sys
import time
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[3]
WRITER_DIR = PROJECT / ".config" / "llm-wiki" / "writer"
LOCK_PATH = PROJECT / ".config" / "llm-wiki" / "backup.lock"
APPLY_FLAG = WRITER_DIR / "apply.enabled"
PLAN_PROMPT = PROJECT / ".config" / "llm-wiki" / "prompts" / "plan.prompt.md"
LOCAL_CONFIG = PROJECT / ".config" / "llm-wiki" / "opencode-local.json"
OC2 = "/home/v/.local/bin/oc2"
MIRROR_ACTIVE = PROJECT / ".data" / "notcrawl" / "ACTIVE"

# F117: две независимые конфигурации областей; рабочие файлы — вне Git (F130).
AREA_FILES = {
    "work": WRITER_DIR / "area-work.json",
    "test": WRITER_DIR / "area-test.json",
}
AREA_REQUIRED_FIELDS = {
    "area", "root_page", "sections", "allowed_extra_sections",
    "protected_pages", "journal_db", "plans_dir", "token_file",
    "integration_id", "mirror_allowed", "no_overlap_confirmed",
}
SECTION_REQUIRED = {"sources", "inbox", "journal"}
# F130: реальные конфигурации областей исключены; шаблоны разрешены.
AREA_EXAMPLE_FILES = {
    "work": WRITER_DIR / "area-work.example.json",
    "test": WRITER_DIR / "area-test.example.json",
}

TOKEN_FILES = {  # вне проекта, 600/700; читаются только в apply*
    "work": Path("/home/v/.config/llm-wiki/writer.env"),
    "test": Path("/home/v/.config/llm-wiki/writer-test.env"),
}
# F141: утверждённый каталог файлов авторизации (в имитациях подменяется).
TOKEN_PARENT = Path("/home/v/.config/llm-wiki")
NOTION_BASE = "https://api.notion.com/v1"
# F116: выбранная версия API; методы/заголовки сверены с официальной
# документацией (patch-block-children, post-page, versioning).
NOTION_VERSION = "2022-06-28"
PATCH_CHILDREN_RE = re.compile(
    r"^/blocks/(?:[0-9a-fA-F]{32}|[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}"
    r"-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})/children$"
)

# Закрытый перечень операций (§4 задания №12.5).
ALLOWED_OPS = {
    "create_card", "append_card", "link_pages",
    "add_journal_entry", "mark_processed",
}
# F135: черновик модели НЕ содержит доверенных состояний — они
# назначаются контроллером в блок trusted подтверждённого плана.
REQUIRED_COMMON = {
    "type", "source_id", "target_id",
    "content", "reason", "depends_on",
    "owner_review",  # F118: обязательное поле, строгий bool
}
OP_FIELDS = {
    "create_card": REQUIRED_COMMON | {"title"},
    "append_card": REQUIRED_COMMON,
    "link_pages": REQUIRED_COMMON | {"link_to"},
    # F111: add_journal_entry — операция БЕЗ источника по назначению.
    "add_journal_entry": REQUIRED_COMMON,
    "mark_processed": REQUIRED_COMMON | {"version_marker"},
}
# F118: owner_review обязателен и строгий bool; version_marker
# опционален в черновике — фактическое значение формирует контроллер
# из проверенного состояния источника (F125).
OPTIONAL_FIELDS: set[str] = {"version_marker"}
PLAN_FIELDS = {"version", "plan_id", "operations"}
PLAN_VERSION = "1.0"

# Ограничения (§6 + F124: лимит источников — на ВСЕ типы операций).
MAX_SOURCES = 5
MAX_OPS = 20
MAX_CONTENT = 2000
MAX_REASON = 500
MAX_TITLE = 200
MAX_PLAN_BYTES = 40000
MAX_BLOCKS_TOTAL = 100  # F123: предел одного запроса Notion
MAX_PAGES = 50          # F123: защита от бесконечного обхода
MAX_CANON_BLOCKS = 1000
MAX_CANON_DEPTH = 3

# Состояния журнала (§8/F119/F138).
STATES = {
    "prepared", "validated", "intent_saved", "sent", "confirmed",
    "error", "uncertain", "owner_review",
}
# F138: строгая таблица разрешённых переходов (§7.9 спецификации).
ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "prepared": {"validated", "intent_saved", "error", "uncertain", "owner_review"},
    "validated": {"intent_saved", "error", "uncertain", "owner_review"},
    "intent_saved": {"intent_saved", "sent", "confirmed", "error", "uncertain", "owner_review"},
    "sent": {"sent", "confirmed", "uncertain", "owner_review"},
    "confirmed": {"confirmed"},
    "error": {"confirmed", "error", "owner_review"},
    "uncertain": {"confirmed", "uncertain", "owner_review"},
    "owner_review": {"confirmed", "owner_review"},
}
# Состояния, которые НИКОГДА не перезаписываются при повторном запуске (F119).
TERMINAL_BLOCK_STATES = {"owner_review", "uncertain", "error"}
JOURNAL_SCHEMA = 2  # F139: v2 — expected_text_sha256/expected_block_count

ID_RE = re.compile(
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
    r"|[0-9a-fA-F]{32}"
)
ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|\+00:00)$")

# F114/F121: проверенный внешний диск действующего резервирования (F98).
BACKUP_UUID = "20ef338f-1bbc-49c5-9e2d-1fc5b5a13e01"
BACKUP_REL = Path("Backups/LLM-Wiki-Notion")
COPY_TYPES = ("manual", "daily", "weekly", "monthly", "yearly")
BACKUP_MAX_AGE_SEC = 24 * 3600

EXIT_CODES = {
    "success": 0,
    "invalid": 1,
    "execution_error": 2,
    "owner_review": 3,
    "refused": 4,
    "unconfirmed": 5,
}


class WriterError(Exception):
    def __init__(self, status: str, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.detail = detail


# ---------------------------------------------------------------------------
# Строгий JSON, идентификаторы, время


def strict_json_loads(data: str):
    def hook(pairs):
        keys = [k for k, _ in pairs]
        if len(keys) != len(set(keys)):
            dup = sorted({k for k in keys if keys.count(k) > 1})[0]
            raise ValueError(f"duplicate_key:{dup}")
        return dict(pairs)

    return json.loads(data, object_pairs_hook=hook)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def norm_id(value: str) -> str:
    return value.replace("-", "").lower()


def valid_id(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    match = ID_RE.fullmatch(value.strip())
    if not match:
        return None
    norm = norm_id(value.strip())
    return norm if len(norm) == 32 else None


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(
        timespec="milliseconds"
    ).replace("+00:00", "Z")


def parse_time(value: str) -> dt.datetime:
    """F112: приведение к UTC для корректного сравнения моментов."""
    return dt.datetime.fromisoformat(value.replace("Z", "+00:00"))


def time_eq(expected: str, actual: str | None) -> bool:
    """F112: строгое равенство моментов после приведения форматов.
    Допуск в две секунды устранён; остаточное окно между чтением и
    записью документировано в спецификации (Notion не даёт атомарности)."""
    if actual is None:
        return False
    try:
        return parse_time(expected) == parse_time(actual)
    except ValueError:
        return False


# ---------------------------------------------------------------------------
# Конфигурация области (F117, F120, F128)


def load_area(name: str) -> dict:
    """Явная конфигурация области. Наследования рабочих ID нет:
    при неполной конфигурации запись запрещена."""
    path = AREA_FILES.get(name)
    if path is None:
        raise WriterError("refused", "area_unknown")
    try:
        st = os.lstat(path)
    except OSError:
        raise WriterError("refused", "area_config_missing")
    if not stat.S_ISREG(st.st_mode) or stat.S_ISLNK(st.st_mode):
        raise WriterError("refused", "area_config_not_regular")
    try:
        data = strict_json_loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, json.JSONDecodeError):
        raise WriterError("refused", "area_config_invalid")
    if not isinstance(data, dict):
        raise WriterError("refused", "area_config_invalid")
    missing = AREA_REQUIRED_FIELDS - set(data)
    if missing:
        raise WriterError("refused", "area_config_incomplete:" + ",".join(sorted(missing)))
    if data.get("area") != name:
        raise WriterError("refused", "area_config_mismatch")
    if valid_id(data.get("root_page")) is None:
        raise WriterError("refused", "area_config_invalid")
    sections = data.get("sections")
    if not isinstance(sections, dict) or set(sections) != SECTION_REQUIRED:
        raise WriterError("refused", "area_config_sections_invalid")
    for key in SECTION_REQUIRED:
        if valid_id(sections.get(key)) is None:
            raise WriterError("refused", "area_config_sections_invalid")
    if not isinstance(data.get("protected_pages"), list) or any(
        valid_id(x) is None for x in data["protected_pages"]
    ):
        raise WriterError("refused", "area_config_invalid")
    if not isinstance(data.get("allowed_extra_sections"), list) or any(
        valid_id(x) is None for x in data["allowed_extra_sections"]
    ):
        raise WriterError("refused", "area_config_invalid")
    for key in ("journal_db", "plans_dir"):
        value = data.get(key)
        if not isinstance(value, str) or not value:
            raise WriterError("refused", "area_config_invalid")
        # F141: канонический путь обязан лежать внутри каталога
        # конфигураций писателя; startswith сам по себе — не
        # достаточное доказательство (.., симлинки, абсолютность).
        candidate = (PROJECT / value)
        try:
            resolved = candidate.resolve()
            resolved.relative_to(WRITER_DIR.resolve())
        except (OSError, ValueError):
            raise WriterError("refused", "area_path_escape:" + key)
        if candidate.is_symlink():
            raise WriterError("refused", "area_path_symlink:" + key)
    token = data.get("token_file")
    if not isinstance(token, str) or not token:
        raise WriterError("refused", "area_config_invalid")
    # F141: файл авторизации — только в утверждённом каталоге
    # конфигурации (по каноническому пути родителя, не по префиксу).
    try:
        token_parent = Path(token).resolve().parent
    except OSError:
        raise WriterError("refused", "area_token_path_invalid")
    if token_parent != TOKEN_PARENT.resolve():
        raise WriterError("refused", "area_token_path_invalid")
    if not isinstance(data.get("integration_id"), str):
        raise WriterError("refused", "area_config_invalid")
    if not isinstance(data.get("mirror_allowed"), bool):
        raise WriterError("refused", "area_config_invalid")
    if not isinstance(data.get("no_overlap_confirmed"), bool):
        raise WriterError("refused", "area_config_invalid")
    # №12.7/этап 3: режим записи области. По умолчанию semi-auto
    # (подготовка предложений); auto включается только владельцем
    # в конфигурации области — код режим не включает самостоятельно.
    automation_mode = data.get("automation_mode", "semi-auto")
    if automation_mode not in ("semi-auto", "auto"):
        raise WriterError("refused", "area_automation_mode_invalid")
    data["automation_mode"] = automation_mode
    data["_path"] = str(path)
    data["_protected"] = {norm_id(x) for x in data["protected_pages"]}
    data["_extra"] = {norm_id(x) for x in data["allowed_extra_sections"]}
    data["_root"] = norm_id(data["root_page"])
    data["_sections"] = {k: norm_id(v) for k, v in sections.items()}
    data["_token_path"] = Path(token)
    return data


def area_journal_path(area: dict) -> Path:
    return PROJECT / area["journal_db"]


def area_plans_dir(area: dict) -> Path:
    return PROJECT / area["plans_dir"]


# ---------------------------------------------------------------------------
# Зеркало Notcrawl — только вспомогательный источник (F120)


def load_mirror_ids() -> set[str] | None:
    try:
        raw = MIRROR_ACTIVE.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return None
    if not raw or "\n" in raw:
        return None
    db_path = Path(raw).parent / "notcrawl.db"
    uri = "file:" + urllib.parse.quote(str(db_path), safe="/") + "?mode=ro&immutable=1"
    try:
        con = sqlite3.connect(uri, uri=True, timeout=5)
        con.execute("PRAGMA query_only = ON")
        ids = {norm_id(r[0]) for r in con.execute("SELECT id FROM pages WHERE alive=1")}
        con.close()
    except sqlite3.Error:
        return None
    return ids


# ---------------------------------------------------------------------------
# Журнал операций (F115: инициализация/открытие/повреждение/утрата/восстановление)

STATE_MARKER = "journal-state.json"  # создаётся только явной инициализацией


def journal_marker_path(db_path: Path) -> Path:
    return db_path.parent / STATE_MARKER


def init_journal(area: dict) -> None:
    """Первоначальная инициализация: только явная команда journal-init.
    F115: после начала эксплуатации (маркер создан) утрата БД НЕ
    приводит к молчаливому пересозданию — только восстановление."""
    db_path = area_journal_path(area)
    marker = journal_marker_path(db_path)
    if marker.exists() and not db_path.exists():
        raise WriterError("refused", "journal_lost_restore_required")
    db_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        os.chmod(db_path.parent, 0o700)
    except OSError:
        pass
    if not marker.exists():
        marker.write_text(
            json.dumps({"schema": JOURNAL_SCHEMA, "created_at": now_iso()}),
            encoding="utf-8",
        )
        os.chmod(marker, 0o600)
    _open_journal_db(db_path, create=True)


def _open_journal_db(db_path: Path, create: bool) -> sqlite3.Connection:
    if not db_path.exists():
        if not create:
            raise WriterError("refused", "journal_not_initialized")
        db_path.touch(mode=0o600)
    con = sqlite3.connect(str(db_path), timeout=10)
    con.execute("PRAGMA synchronous = FULL")
    try:
        ok = con.execute("PRAGMA integrity_check").fetchone()[0]
    except sqlite3.Error:
        con.close()
        raise WriterError("refused", "journal_corrupted")
    if ok != "ok":
        con.close()
        raise WriterError("refused", "journal_corrupted")
    con.execute(
        "CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT)"
    )
    con.execute(
        "CREATE TABLE IF NOT EXISTS ops ("
        "op_id TEXT PRIMARY KEY, plan_id TEXT NOT NULL, type TEXT NOT NULL,"
        " source_id TEXT, target_id TEXT, content_sha256 TEXT NOT NULL,"
        " state TEXT NOT NULL, detail TEXT, result_id TEXT, result_type TEXT,"
        " created_at TEXT NOT NULL, updated_at TEXT NOT NULL,"
        # F139: минимальные контрольные данные достоверного восстановления.
        " expected_text_sha256 TEXT NOT NULL DEFAULT '',"
        " expected_block_count INTEGER NOT NULL DEFAULT 0,"
        # F161: подтверждённое состояние карточки после записи
        # (create_card/append_card/link_pages); в существующих журналах
        # колонок нет — запись их пропускает (совместимость без
        # фактической миграции).
        " confirmed_page_id TEXT,"
        " confirmed_page_last_edited_time TEXT,"
        " confirmed_page_content_sha256 TEXT)"
    )
    row = con.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
    if row is None:
        if not create:
            con.close()
            raise WriterError("refused", "journal_schema_missing")
        con.execute(
            "INSERT INTO meta (key, value) VALUES ('schema_version', ?)",
            (str(JOURNAL_SCHEMA),),
        )
        con.commit()
    elif row[0] == "1" and JOURNAL_SCHEMA == 2:
        # F139: миграция v1 → v2 (колонки достоверного восстановления).
        cols = {r[1] for r in con.execute("PRAGMA table_info(ops)")}
        if "expected_text_sha256" not in cols:
            con.execute("ALTER TABLE ops ADD COLUMN expected_text_sha256 TEXT NOT NULL DEFAULT ''")
        if "expected_block_count" not in cols:
            con.execute("ALTER TABLE ops ADD COLUMN expected_block_count INTEGER NOT NULL DEFAULT 0")
        con.execute("UPDATE meta SET value='2' WHERE key='schema_version'")
        con.commit()
    elif row[0] != str(JOURNAL_SCHEMA):
        con.close()
        raise WriterError("refused", "journal_schema_mismatch")
    con.commit()
    try:
        os.chmod(db_path, 0o600)
    except OSError:
        pass
    return con


def open_journal(area: dict, must_exist: bool = True) -> sqlite3.Connection:
    """Нормальное открытие существующего журнала. Потеря обнаруживается
    по маркеру: после инициализации отсутствие БД — утрата, а не повод
    молча создать пустой журнал (F115)."""
    db_path = area_journal_path(area)
    marker = journal_marker_path(db_path)
    if not db_path.exists():
        if marker.exists():
            raise WriterError("refused", "journal_lost_restore_required")
        if must_exist:
            raise WriterError("refused", "journal_not_initialized")
        raise WriterError("refused", "journal_not_initialized")
    return _open_journal_db(db_path, create=False)


def journal_get(con: sqlite3.Connection, op_id: str) -> dict | None:
    # F161: чтение по фактическим колонкам таблицы — совместимость с
    # ранее созданными журналами (без confirmed_page_*) и с новыми.
    cols = [r[1] for r in con.execute("PRAGMA table_info(ops)")]
    if not cols:
        return None
    row = con.execute(
        f"SELECT {','.join(cols)} FROM ops WHERE op_id=?",
        (op_id,),
    ).fetchone()
    if row is None:
        return None
    return dict(zip(cols, row))


def journal_put(con: sqlite3.Connection, op: dict) -> None:
    """Фиксация состояния. intent_saved — ДО отправки запроса (fsync FULL).
    F138: переходы строго по таблице ALLOWED_TRANSITIONS; terminal-
    состояния не перезаписываются устаревшими prepared/validated."""
    state = op["state"]
    if state not in STATES:
        raise WriterError("execution_error", "journal_bad_state")
    prior = journal_get(con, op["op_id"])
    if prior is not None:
        if prior["state"] in TERMINAL_BLOCK_STATES and state in (
            "prepared", "validated", "intent_saved"
        ):
            raise WriterError(
                "owner_review", f"journal_state_locked:{prior['state']}"
            )
        if state == "error" and prior["state"] == "uncertain":
            raise WriterError("owner_review", "journal_state_locked:uncertain")
        # F138: строгая таблица переходов (включая повторные фиксации
        # того же состояния: переход X→X разрешён для sent/intent).
        if state != prior["state"] and state not in ALLOWED_TRANSITIONS.get(
            prior["state"], set()
        ):
            raise WriterError(
                "execution_error",
                f"journal_illegal_transition:{prior['state']}->{state}",
            )
    # F161: подтверждённое состояние карточки пишется в одной
    # транзакции с confirmed; в существующих журналах (без колонок)
    # поля пропускаются — совместимость без фактической миграции.
    base_cols = [
        "op_id", "plan_id", "type", "source_id", "target_id",
        "content_sha256", "state", "detail", "result_id", "result_type",
        "created_at", "updated_at", "expected_text_sha256",
        "expected_block_count",
    ]
    values = {
        "op_id": op["op_id"], "plan_id": op["plan_id"], "type": op["type"],
        "source_id": op.get("source_id"), "target_id": op.get("target_id"),
        "content_sha256": op["content_sha256"], "state": state,
        "detail": op.get("detail"), "result_id": op.get("result_id"),
        "result_type": op.get("result_type"),
        "created_at": op.get("created_at") or now_iso(), "updated_at": now_iso(),
        "expected_text_sha256": op.get("expected_text_sha256") or "",
        "expected_block_count": int(op.get("expected_block_count") or 0),
        "confirmed_page_id": op.get("confirmed_page_id"),
        "confirmed_page_last_edited_time": op.get(
            "confirmed_page_last_edited_time"
        ),
        "confirmed_page_content_sha256": op.get(
            "confirmed_page_content_sha256"
        ),
    }
    table_cols = {r[1] for r in con.execute("PRAGMA table_info(ops)")}
    use_cols = [c for c in base_cols if c in table_cols]
    for extra in (
        "confirmed_page_id",
        "confirmed_page_last_edited_time",
        "confirmed_page_content_sha256",
    ):
        if extra in table_cols:
            use_cols.append(extra)
    conflict_cols = [
        c for c in use_cols
        if c not in (
            "op_id", "plan_id", "type", "source_id", "target_id",
            "content_sha256", "created_at",
        )
    ]
    sql = (
        f"INSERT INTO ops ({','.join(use_cols)})"
        f" VALUES ({','.join('?' for _ in use_cols)})"
        " ON CONFLICT(op_id) DO UPDATE SET "
        + ",".join(f"{c}=excluded.{c}" for c in conflict_cols)
    )
    con.execute(sql, tuple(values[c] for c in use_cols))
    con.commit()  # synchronous=FULL → fsync до возврата


def journal_meta_get(con: sqlite3.Connection, key: str) -> str | None:
    row = con.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return row[0] if row else None


def journal_meta_set(con: sqlite3.Connection, key: str, value: str) -> None:
    con.execute(
        "INSERT INTO meta (key, value) VALUES (?, ?)"
        " ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, value),
    )
    con.commit()


def require_confirmed_columns(con: sqlite3.Connection) -> None:
    """F161: исполнитель требует журнала с колонками confirmed_page_*."""
    required = {
        "confirmed_page_id",
        "confirmed_page_last_edited_time",
        "confirmed_page_content_sha256",
    }

    columns = {
        row[1]
        for row in con.execute("PRAGMA table_info(ops)")
    }

    if not required.issubset(columns):
        raise WriterError(
            "refused",
            "journal_schema_upgrade_required",
        )


def upgrade_journal_schema(con: sqlite3.Connection) -> None:
    """F161: обновление структуры существующей базы (явная команда
    journal-upgrade). Старые записи сохраняются: ALTER TABLE ADD
    COLUMN только добавляет колонки; исторические данные не
    заполняются предположениями. Выполняется в одной транзакции
    (BEGIN IMMEDIATE); откат при любой ошибке."""
    columns = {
        row[1]
        for row in con.execute("PRAGMA table_info(ops)")
    }

    required = (
        "confirmed_page_id",
        "confirmed_page_last_edited_time",
        "confirmed_page_content_sha256",
    )

    con.execute("BEGIN IMMEDIATE")
    try:
        for name in required:
            if name not in columns:
                con.execute(
                    f"ALTER TABLE ops ADD COLUMN {name} TEXT"
                )

        require_confirmed_columns(con)
        con.commit()
    except Exception:
        con.rollback()
        raise


def _is_external_snapshot_path(target: Path) -> bool:
    """№12.7.7/F164: снимок вне проектного каталога — внешний диск."""
    try:
        target.resolve().relative_to(PROJECT.resolve())
    except (OSError, ValueError):
        return True
    return False


def backup_journal(area: dict, target: Path) -> None:
    """F115: резервирование через штатный sqlite3 backup API (не cp).

    №12.7.7/F164: для внешних снимков подключение диска проверяется
    ДО создания каталогов и открытия SQLite (при отсутствии диска
    ничего не создаётся) и повторно ПОСЛЕ записи."""
    external = _is_external_snapshot_path(target)
    if external:
        verify_backup_mount()
    con = open_journal(area)
    try:
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        dst = sqlite3.connect(str(target))
        try:
            con.backup(dst)
            if external:
                journal_meta_set(dst, "snapshot_area", area["area"])
                journal_meta_set(dst, "snapshot_root", area["_root"])
            dst.commit()
            ok = dst.execute("PRAGMA integrity_check").fetchone()[0]
        finally:
            dst.close()
        if ok != "ok":
            raise WriterError("execution_error", "journal_backup_corrupt")
        os.chmod(target, 0o600)
    finally:
        con.close()
    # №12.7.8/F164: контрольная сумма внешнего снимка — обязательный
    # атрибут защиты; создаётся штатно (O_EXCL, 600), затем сверяется
    # записанное содержимое и фактический файл.
    if external:
        try:
            digest = sha256_file(target)
            sums = target.with_suffix(".db.sha256")
            fd = os.open(
                str(sums),
                os.O_WRONLY | os.O_CREAT | os.O_EXCL
                | getattr(os, "O_NOFOLLOW", 0),
                0o600,
            )
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                stream.write(f"{digest}  {target.name}\n")
                stream.flush()
                os.fsync(stream.fileno())
        except OSError as exc:
            raise WriterError(
                "execution_error",
                "journal_checksum_write_failed:" + type(exc).__name__,
            )
        expected = f"{digest}  {target.name}\n"
        try:
            if sums.read_text(encoding="utf-8") != expected:
                raise WriterError(
                    "execution_error",
                    "journal_checksum_file_invalid",
                )
        except OSError as exc:
            raise WriterError(
                "execution_error",
                "journal_checksum_read_failed:" + type(exc).__name__,
            )
        if sha256_file(target) != digest:
            raise WriterError(
                "execution_error",
                "journal_checksum_mismatch",
            )
        # №12.7.7: повторная проверка подключения — после контрольной
        # суммы снимка.
        verify_backup_mount()


def _restore_source(path: Path) -> tuple[Path, bool]:
    """Вне проекта разрешены только файлы в journal на диске с заданным UUID."""
    if ".." in path.parts or path.is_symlink():
        raise WriterError("refused", "journal_restore_path_invalid")
    if not path.is_absolute() or path.is_relative_to(PROJECT):
        return safe_output_path(str(path), PROJECT, must_exist=True), False
    for prefix in BACKUP_MOUNT_ALLOWED:
        if path.parent == Path(prefix) / BACKUP_REL / "journal":
            break
    else:
        raise WriterError("refused", "journal_restore_path_outside")
    if not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*\.db", path.name):
        raise WriterError("refused", "journal_snapshot_name_invalid")
    mount = verify_backup_mount(for_restore=True)
    device = mount.stat().st_dev
    folder = mount
    for name in (*BACKUP_REL.parts, "journal"):
        folder = folder / name
        info = folder.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_dev != device:
            raise WriterError("refused", "journal_restore_dir_invalid")
    if path.parent.resolve(strict=True) != folder.resolve(strict=True):
        raise WriterError("refused", "journal_snapshot_mount_mismatch")
    source = folder / path.name
    for item in (source, source.with_suffix(".db.sha256")):
        info = item.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_dev != device
                or info.st_nlink != 1 or info.st_uid != os.getuid()):
            raise WriterError("refused", "journal_snapshot_file_invalid")
    return source, True


def _stage_snapshot(source: Path, staged: Path, external: bool) -> None:
    # Работаем с проверенными байтами: SQLite никогда не открывает внешний файл.
    for suffix in ("-wal", "-shm", "-journal"):
        if os.path.lexists(str(source) + suffix):
            raise WriterError("refused", "journal_snapshot_not_standalone")
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(source, flags), "rb") as src, staged.open("xb") as dst:
        if not stat.S_ISREG(os.fstat(src.fileno()).st_mode):
            raise WriterError("refused", "journal_snapshot_file_invalid")
        while chunk := src.read(1024 * 1024):
            dst.write(chunk)
    if not staged.stat().st_size:
        raise WriterError("refused", "journal_backup_empty")
    if external:
        checksum = source.with_suffix(".db.sha256")
        with os.fdopen(os.open(checksum, flags), "rb") as stream:
            expected = (sha256_file(staged) + "  " + source.name + "\n").encode()
            if stream.read(len(expected) + 1) != expected:
                raise WriterError("refused", "journal_snapshot_checksum_mismatch")
        verify_backup_mount(for_restore=True)


def _prepare_recovery(con: sqlite3.Connection, area: dict) -> None:
    con.execute("PRAGMA trusted_schema=OFF")
    if con.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise WriterError("refused", "journal_backup_corrupt")
    objects = set(con.execute(
        "SELECT type,name FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'"
    ))
    if objects != {("table", "ops"), ("table", "meta")}:
        raise WriterError("refused", "journal_backup_schema_invalid")
    required = {
        "op_id", "plan_id", "type", "source_id", "target_id", "content_sha256",
        "state", "detail", "result_id", "result_type", "created_at", "updated_at",
    }
    version = journal_meta_get(con, "schema_version")
    if version not in ("1", str(JOURNAL_SCHEMA)):
        raise WriterError("refused", "journal_schema_mismatch")
    if version == "2":
        required.update(("expected_text_sha256", "expected_block_count"))
    if not required.issubset({row[1] for row in con.execute("PRAGMA table_info(ops)")}):
        raise WriterError("refused", "journal_backup_schema_invalid")
    # Старые снимки без привязки остаются заблокированы до внешней сверки.
    for key, expected in (("snapshot_area", area["area"]), ("snapshot_root", area["_root"])):
        value = journal_meta_get(con, key)
        if value is not None and value != expected:
            raise WriterError("refused", "journal_snapshot_area_mismatch")
    # Переносим уже заблокированное состояние одним SQLite backup.
    journal_meta_set(con, "recovery_required", "1")
    journal_meta_set(con, "recovery_started_at", now_iso())


def restore_journal(area: dict, source: Path) -> None:
    """Снимок открывается только для чтения. Временные данные — внутри проекта."""
    db_path = area_journal_path(area)
    try:
        source, external = _restore_source(source)
        if db_path.is_symlink() or (db_path.exists() and source.samefile(db_path)):
            raise WriterError("refused", "journal_restore_target_invalid")
        db_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with tempfile.TemporaryDirectory(prefix=".restore-", dir=db_path.parent) as private:
            staged = Path(private) / "snapshot.db"
            _stage_snapshot(source, staged, external)
            src = sqlite3.connect(staged.as_uri() + "?mode=rw", uri=True)
            try:
                _prepare_recovery(src, area)
                if not db_path.exists():
                    db_path.touch(mode=0o600, exist_ok=False)
                dst = sqlite3.connect(str(db_path))
                try:
                    dst.execute("PRAGMA synchronous=FULL")
                    src.backup(dst)
                finally:
                    dst.close()
            finally:
                src.close()
        marker = journal_marker_path(db_path)
        if not marker.exists():
            with marker.open("x", encoding="utf-8") as handle:
                json.dump({"schema": JOURNAL_SCHEMA, "created_at": now_iso()}, handle)
            os.chmod(marker, 0o600)
        con = open_journal(area)
        try:
            if journal_meta_get(con, "recovery_required") != "1":
                raise WriterError("execution_error", "journal_recovery_flag_missing")
        finally:
            con.close()
    except (OSError, sqlite3.Error) as exc:
        raise WriterError("refused", "journal_restore_failed:" + type(exc).__name__) from exc


# ---------------------------------------------------------------------------
# Notion API (F116: PATCH только для добавления блоков по утверждённому
# адресу; POST /pages; GET-методы; без редиректов на чужие хосты)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: N802
        raise urllib.error.HTTPError(req.full_url, code, msg, headers, fp)


class Notion:
    def __init__(self, token: str) -> None:
        self._token = token
        self._opener = urllib.request.build_opener(_NoRedirect)

    def _guard_request(self, method: str, path: str) -> None:
        """F116: PATCH разрешён исключительно для добавления блоков по
        утверждённому шаблону; универсальный PATCH по путям не создаётся."""
        if method == "PATCH" and not PATCH_CHILDREN_RE.fullmatch(path):
            raise WriterError("execution_error", "patch_path_not_allowed")
        if not path.startswith(("/pages", "/blocks", "/users")):
            raise WriterError("execution_error", "notion_path_not_allowed")

    def _request(
        self, method: str, path: str, body: dict | None = None, timeout: float = 30.0
    ) -> tuple[int, dict]:
        self._guard_request(method, path)
        url = NOTION_BASE + path
        data = None
        headers = {
            "Authorization": f"Bearer {self._token}",
            "Notion-Version": NOTION_VERSION,
            "Content-Type": "application/json; charset=utf-8",
        }
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with self._opener.open(request, timeout=timeout) as response:
                raw = response.read(2 * 1024 * 1024 + 1)
                status = int(getattr(response, "status", 200))
        except urllib.error.HTTPError as exc:
            raw = exc.read(64 * 1024)
            status = int(exc.code)
        except Exception as exc:
            raise WriterError("execution_error", f"notion_transport:{type(exc).__name__}")
        if len(raw) > 2 * 1024 * 1024:
            raise WriterError("execution_error", "notion_response_too_large")
        try:
            payload = json.loads(raw.decode("utf-8")) if raw else {}
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise WriterError("execution_error", "notion_response_not_json")
        if not isinstance(payload, dict):
            raise WriterError("execution_error", "notion_response_bad_shape")
        return status, payload

    def get_user(self) -> tuple[int, dict]:
        """Идентичность интеграции (F117): GET /v1/users/me."""
        return self._request("GET", "/users/me")

    def get_page(self, page_id: str) -> tuple[int, dict]:
        return self._request("GET", "/pages/" + norm_id(page_id))

    def get_block(self, block_id: str) -> tuple[int, dict]:
        return self._request("GET", "/blocks/" + norm_id(block_id))

    def get_children_all(self, block_id: str) -> list[dict]:
        """F123/F144: полное чтение страниц результата. Строгая
        валидация ответа: results — список объектов, has_more обязателен
        и строго bool, при True обязателен next_cursor, повторяющиеся
        курсоры и лимиты — отказ; отсутствующее has_more НЕ считается
        подтверждением окончания; повреждённые элементы не пропускаются
        молча."""
        results: list[dict] = []
        cursor: str | None = None
        seen: set[str] = set()
        for _ in range(MAX_PAGES):
            path = "/blocks/" + urllib.parse.quote(norm_id(block_id), safe="") + "/children"
            params = {"page_size": str(MAX_BLOCKS_TOTAL)}
            if cursor:
                params["start_cursor"] = cursor
            status, payload = self._request(
                "GET", path + "?" + urllib.parse.urlencode(params)
            )
            if status != 200:
                raise WriterError("execution_error", f"notion_children_http_{status}")
            # F144: структура ответа.
            if payload.get("object") not in (None, "list"):
                raise WriterError("execution_error", "notion_children_bad_shape")
            chunk = payload.get("results")
            if not isinstance(chunk, list):
                raise WriterError("execution_error", "notion_children_partial")
            for item in chunk:
                if not isinstance(item, dict):
                    raise WriterError("execution_error", "notion_children_bad_item")
                if not isinstance(item.get("id"), str) or not isinstance(
                    item.get("type"), str
                ):
                    # Повреждённый элемент не пропускаем молча.
                    raise WriterError("execution_error", "notion_children_bad_item")
            has_more = payload.get("has_more")
            if not isinstance(has_more, bool):
                # Отсутствующее/неверное has_more ≠ конец данных.
                raise WriterError("execution_error", "notion_children_no_has_more")
            results.extend(chunk)
            if not has_more:
                return results
            next_cursor = payload.get("next_cursor")
            if not isinstance(next_cursor, str) or not next_cursor:
                raise WriterError("execution_error", "notion_children_partial")
            if next_cursor in seen:
                raise WriterError("execution_error", "notion_cursor_loop")
            seen.add(next_cursor)
            cursor = next_cursor
        raise WriterError("execution_error", "notion_children_too_large")

    def append_children(self, block_id: str, children: list[dict]) -> tuple[int, dict]:
        """F116: PATCH /v1/blocks/{block_id}/children (добавление)."""
        if not 1 <= len(children) <= MAX_BLOCKS_TOTAL:
            raise WriterError("execution_error", "append_children_limit")
        safe = urllib.parse.quote(norm_id(block_id), safe="")
        return self._request(
            "PATCH", f"/blocks/{safe}/children", {"children": children}
        )

    def create_page(self, parent_id: str, title: str, children: list[dict]) -> tuple[int, dict]:
        body = {
            "parent": {"type": "page_id", "page_id": norm_id(parent_id)},
            "properties": {"title": [{"type": "text", "text": {"content": title}}]},
            "children": children,
        }
        return self._request("POST", "/pages", body)


def paragraph_blocks(text: str) -> list[dict]:
    """Только paragraph-блоки с обычным текстом: код/команды не исполняются."""
    blocks = []
    for chunk in text.split("\n\n"):
        if not chunk.strip():
            continue
        blocks.append(
            {
                "type": "paragraph",
                "paragraph": {
                    "rich_text": [
                        {"type": "text", "text": {"content": chunk[:MAX_CONTENT]}}
                    ]
                },
            }
        )
    if not blocks:
        blocks.append(
            {"type": "paragraph",
             "paragraph": {"rich_text": [{"type": "text", "text": {"content": " "}}]}}
        )
    return blocks


def link_blocks(link_to: str, text: str) -> list[dict]:
    """Внутреннее упоминание страницы + текст (только подтверждённые ID)."""
    return [
        {
            "type": "paragraph",
            "paragraph": {
                "rich_text": [
                    {"type": "mention",
                     "mention": {"type": "page", "page": {"id": norm_id(link_to)}}}
                ]
            },
        },
        *paragraph_blocks(text),
    ]


def marker_for(op_id: str) -> str:
    return f"[op:{op_id}]"


def block_plain_text(block: dict) -> str:
    part = None
    for key in (
        "paragraph", "heading_1", "heading_2", "heading_3", "heading_4",
        "bulleted_list_item", "numbered_list_item", "to_do", "quote",
        "callout", "toggle",
    ):
        if isinstance(block.get(key), dict):
            part = block[key]
            break
    if not isinstance(part, dict):
        return ""
    rich = part.get("rich_text")
    if not isinstance(rich, list):
        return ""
    out = []
    for item in rich:
        if not isinstance(item, dict):
            continue
        if item.get("type") == "mention":
            mention = item.get("mention") or {}
            page = mention.get("page") or {}
            if isinstance(page.get("id"), str):
                out.append(f"[page:{norm_id(page['id'])}]")
                continue
        text = item.get("text")
        if isinstance(text, dict) and isinstance(text.get("content"), str):
            out.append(text["content"])
        elif isinstance(item.get("plain_text"), str):
            out.append(item["plain_text"])
    return "".join(out)


# ---------------------------------------------------------------------------
# Каноническое представление содержимого (F112/F131)


def canonical_page_state(notion: Notion, page_id: str) -> tuple[str, str, list[str]]:
    """(last_edited_time, sha256 значимого содержимого, тексты блоков
    верхнего уровня). Исключены нестабильные служебные значения:
    last_edited/created время, пользователи, обложки; учтены: свойства
    (title и др.), текст, порядок блоков, вложенность, связи ([page:id])."""
    status, page = notion.get_page(page_id)
    if status != 200 or not isinstance(page, dict):
        raise WriterError("refused", f"page_read_http_{status}")
    last_edited = page.get("last_edited_time")
    if not isinstance(last_edited, str):
        raise WriterError("refused", "page_last_edited_missing")
    blocks, _ = _collect_blocks(notion, page_id, 0, 0)
    return last_edited, _page_digest(page.get("properties"), blocks), [
        entry["text"] for entry in blocks
    ]


def _page_digest(props: object, blocks: list[dict]) -> str:
    """Один формат сравнения для состояния Notion и снимка Pagesafe."""
    canon_props = {}
    if isinstance(props, dict):
        for key in sorted(props):
            prop = props[key]
            if not isinstance(prop, dict):
                continue
            ptype = prop.get("type")
            if ptype == "title":
                canon_props[key] = "".join(
                    x.get("plain_text", "") for x in prop.get("title", [])
                    if isinstance(x, dict)
                )
            elif ptype == "rich_text":
                canon_props[key] = "".join(
                    x.get("plain_text", "") for x in prop.get("rich_text", [])
                    if isinstance(x, dict)
                )
            elif ptype in ("number", "checkbox", "select", "multi_select", "url", "email", "date"):
                canon_props[key] = json.dumps(
                    {k: prop.get(k) for k in ("number", "checkbox", "select", "multi_select", "url", "email", "date")
                     if k in prop},
                    ensure_ascii=False, sort_keys=True,
                )
    canon = json.dumps(
        {"props": canon_props, "blocks": blocks},
        ensure_ascii=False, sort_keys=True, separators=(",", ":"),
    )
    return sha256_text(canon)


def _collect_blocks(
    notion: Notion, block_id: str, depth: int, acc: int
) -> tuple[list[dict], int]:
    if depth > MAX_CANON_DEPTH:
        return [], acc
    return _canonical_blocks(
        notion.get_children_all(block_id), depth, acc,
        lambda block: notion.get_children_all(str(block["id"])),
    )


def _canonical_blocks(items: list, depth: int, acc: int, children_of) -> tuple[list[dict], int]:
    """Единый порядок, разбор текста, лимиты и вложенность обеих сторон."""
    if not isinstance(items, list):
        raise WriterError("refused", "invalid_block_list")
    out = []
    for block in items:
        if not isinstance(block, dict) or not isinstance(block.get("type"), str):
            raise WriterError("refused", "invalid_page_block")
        acc += 1
        if acc > MAX_CANON_BLOCKS:
            raise WriterError("execution_error", "content_too_large")
        entry = {
            "type": block.get("type"),
            "text": block_plain_text(block),
        }
        if block.get("has_children"):
            if depth >= MAX_CANON_DEPTH:
                raise WriterError("owner_review", "page_depth_unverified")
            children, acc = _canonical_blocks(children_of(block), depth + 1, acc, children_of)
            entry["children"] = children
        out.append(entry)
    return out, acc


# ---------------------------------------------------------------------------
# Загрузка токена и проверка интеграции (F117)


def load_token(area: dict) -> str:
    path = area["_token_path"]
    try:
        st = os.lstat(path)
    except OSError:
        raise WriterError("refused", "token_file_missing")
    if not stat.S_ISREG(st.st_mode) or stat.S_ISLNK(st.st_mode):
        raise WriterError("refused", "token_file_not_regular")
    if st.st_uid != os.geteuid() or stat.S_IMODE(st.st_mode) & 0o077:
        raise WriterError("refused", "token_file_permissions")
    try:
        raw = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        raise WriterError("refused", "token_file_unreadable")
    for line in raw.splitlines():
        if line.startswith("NOTION_TOKEN=") and len(line) > 14:
            token = line.split("=", 1)[1].strip()
            if token.startswith(("ntn_", "secret_")):
                return token
    raise WriterError("refused", "token_value_missing")


def verify_integration(notion: Notion, area: dict) -> None:
    """F117: идентичность интеграции области до записи."""
    expected = area.get("integration_id")
    if not expected:
        raise WriterError("refused", "integration_id_missing")
    status, payload = notion.get_user()
    if status != 200:
        raise WriterError("refused", f"integration_check_http_{status}")
    bot_id = payload.get("id")
    if not isinstance(bot_id, str) or norm_id(bot_id) != norm_id(expected):
        raise WriterError("refused", "integration_identity_mismatch")


# ---------------------------------------------------------------------------
# Проверки страниц (F111, F120): область, защита, роль, источник


def page_parent_id(page: dict) -> str | None:
    parent = page.get("parent") if isinstance(page, dict) else None
    if isinstance(parent, dict):
        pid = parent.get("page_id") or parent.get("database_id")
        if isinstance(pid, str):
            return norm_id(pid)
    return None


def fetch_page(notion: Notion, page_id: str) -> dict:
    status, page = notion.get_page(page_id)
    if status == 404:
        # P14/F108: 404 не доказывает удаление — но подтверждения нет.
        raise WriterError("refused", "page_not_found_unconfirmed")
    if status != 200 or not isinstance(page, dict):
        raise WriterError("refused", f"page_read_http_{status}")
    return page


def verify_page_in_area(
    notion: Notion, area: dict, page_id: str, role: str, mirror: set[str] | None
) -> dict:
    """F120: фактическая проверка каждой затрагиваемой страницы через
    актуальную цепочку родителей (зеркало — только вспомогательный
    источник, не основание для признания)."""
    page = fetch_page(notion, page_id)
    norm = norm_id(page_id)
    if role == "target_write":
        if norm in area["_protected"]:
            raise WriterError("refused", "protected_page_target")
    # F120: строгий список для link_to — карточки Источников или
    # явно разрешённые дополнительные разделы; связи с посторонними
    # страницами запрещены.
    if role == "link_target":
        if norm in area["_protected"]:
            raise WriterError("refused", "protected_page_link")
        if norm not in area["_extra"] and not _is_in_section(
            notion, area, norm, "sources"
        ):
            raise WriterError("refused", "link_target_not_allowed")
    # Подъём по цепочке до корня области.
    seen = set()
    current = page
    current_id = norm
    for _ in range(16):
        if current_id in seen:
            raise WriterError("refused", "parent_cycle")
        seen.add(current_id)
        parent_id = page_parent_id(current)
        if parent_id is None:
            break
        if parent_id == area["_root"]:
            # Родитель корень → страница принадлежит области.
            if role == "source":
                # Источник — оригинал: должен быть в разделе «Входящие»
                # (сам раздел или его потомок).
                if not _is_in_section(notion, area, norm, "inbox"):
                    raise WriterError("refused", "source_outside_inbox")
            elif role == "card":
                if not _is_in_section(notion, area, norm, "sources"):
                    raise WriterError("refused", "target_not_a_card")
            elif role == "link_target":
                if norm in area["_protected"]:
                    raise WriterError("refused", "protected_page_link")
            return page
        current = fetch_page(notion, parent_id)
        current_id = parent_id
    raise WriterError("refused", "page_outside_area")


def _is_in_section(notion: Notion, area: dict, page_id: str, section: str) -> bool:
    """Страница принадлежит разделу: равна разделу или является его
    непосредственным ребёнком (карточки Источников) либо потомком
    (материалы Входящих)."""
    section_id = area["_sections"][section]
    page = fetch_page(notion, page_id)
    norm = norm_id(page_id)
    if norm == section_id:
        # Сам раздел — не материал и не карточка: источник должен быть
        # потомком «Входящих», карточка — потомком «Источников».
        return False
    parent = page_parent_id(page)
    if parent is None:
        return False
    if not norm == section_id and parent == section_id:
        return True
    # Потомок глубже одного уровня (только для «Входящих»).
    if section == "inbox":
        seen = {norm}
        current_id = parent
        for _ in range(12):
            if current_id == section_id:
                return True
            if current_id in seen:
                return False
            seen.add(current_id)
            current = fetch_page(notion, current_id)
            nxt = page_parent_id(current)
            if nxt is None:
                return False
            current_id = nxt
    return False


def confirm_source_state(
    notion: Notion, area: dict, source_id: str, mirror: set[str] | None
) -> tuple[str, str]:
    """F111: контроллер САМ получает фактическое состояние источника:
    существование, доступность, принадлежность, ID, время, контрольная
    сумма значимого содержимого."""
    page = verify_page_in_area(notion, area, source_id, "source", mirror)
    if norm_id(page.get("id", "")) != norm_id(source_id):
        raise WriterError("refused", "source_id_mismatch")
    last_edited, content_sha, _blocks = canonical_page_state(notion, source_id)
    if not isinstance(last_edited, str):
        raise WriterError("refused", "source_state_unconfirmed")
    return last_edited, content_sha


# ---------------------------------------------------------------------------
# F114/F121: проверка резервной копии (по образцу llm-wiki-backup.sh, F98)


def _unescape_mountinfo(value: str) -> str:
    """F137: в mountinfo спецсимволы экранируются восьмеричными
    последовательностями (\\040 — пробел и т.п.)."""
    return re.sub(r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), value)


def parse_mountinfo(
    lines: list[str],
    device_matches,
) -> list[tuple[str, str, str]]:
    """F137: разбор /proc/self/mountinfo (man5 proc_pid_mountinfo):
    поля: ID PARENT MAJOR:MINOR ROOT MOUNTPOINT ... - FSTYPE SOURCE OPTS.
    parts[3] — root, parts[4] — MOUNT POINT (исправлено с parts[3]).
    device_matches(source) → True для утверждённого устройства
    (в имитациях подменяется). Возвращает (fstype, source, mount_point).
    Наличие каталога монтированием не считается (F98)."""
    out = []
    for raw in lines:
        line = raw.rstrip("\n")
        if not line.strip():
            continue
        parts = line.split()
        if len(parts) < 6 or "-" not in parts:
            continue
        dash = parts.index("-")
        if len(parts) < dash + 3:
            continue
        fstype = _unescape_mountinfo(parts[dash + 1])
        source = _unescape_mountinfo(parts[dash + 2])
        mount_point = _unescape_mountinfo(parts[4])  # F137: не parts[3]!
        if not device_matches(source):
            continue
        out.append((fstype, source, mount_point))
    return out


def _uuid_device_matches(source: str) -> bool:
    if not source.startswith("/dev/"):
        return False
    try:
        dev = Path(f"/dev/disk/by-uuid/{BACKUP_UUID}").resolve(strict=True)
        return Path(source).resolve(strict=True) == dev
    except OSError:
        raise WriterError("refused", "backup_uuid_device_missing")


def _mount_points_for_uuid() -> list[tuple[str, str, str]]:
    try:
        lines = Path("/proc/self/mountinfo").read_text(encoding="utf-8").splitlines()
    except OSError:
        raise WriterError("refused", "backup_mountinfo_unreadable")
    return parse_mountinfo(lines, _uuid_device_matches)


# Утверждённая точка монтирования (F137) и её симлинк-совместимость.
BACKUP_MOUNT_ALLOWED = {"/run/media/v/2TB-VNESHNIY", "/media/v/2TB-VNESHNIY"}


# №12.7.7/F164: проектный порог свободного места (F84 — 50 ГиБ).
MIN_FREE_SNAPSHOT = 50 * 1024 * 1024 * 1024


def verify_backup_mount(
    mountinfo_lines: list[str] | None = None,
    device_matches=None,
    *, for_restore: bool = False,
) -> Path:
    """№12.7.7/F164: общая проверка фактического подключения диска.

    Проверяет: монтирование внешнего диска (ext4; одновременное
    присутствие autofs-слоя допустимо — F98, запись только по ровно
    одному ext4), UUID утверждённого устройства, допустимую
    каноническую точку монтирования, наличие каталога BACKUP_REL,
    доступность записи и порог свободного места проекта
    (MIN_FREE_SNAPSHOT, F84). Возвращает утверждённый путь точки
    монтирования. mountinfo_lines/device_matches — для проверяемых
    подстановок (F137), обычный вызов читает фактический mountinfo.
    """
    mounts = (
        parse_mountinfo(
            mountinfo_lines,
            device_matches or _uuid_device_matches,
        )
        if mountinfo_lines is not None
        else _mount_points_for_uuid()
    )
    # F137/F98: autofs-слой и настоящий ext4-слой сосуществуют; запись
    # допустима только при ровно одном ext4 для утверждённого
    # устройства; неоднозначность → отказ.
    ext4 = [m for m in mounts if m[0] == "ext4"]
    autofs = [m for m in mounts if m[0] == "autofs"]
    if len(ext4) != 1:
        if not ext4 and autofs:
            raise WriterError("refused", "backup_disk_not_mounted")
        raise WriterError("refused", "backup_mount_ambiguous")
    _fstype, _source, target = ext4[0]
    # Утверждённый путь (симлинк /media/... допустим).
    target = _unescape_mountinfo(target)
    if target not in BACKUP_MOUNT_ALLOWED:
        raise WriterError("refused", "backup_mount_path_not_allowed")
    # Каноническая точка монтирования: realpath должен совпадать
    # с утверждённым путём (без скрытых симлинков-подмен).
    try:
        canonical = os.path.realpath(target)
    except OSError:
        raise WriterError("refused", "backup_mount_not_canonical")
    if canonical not in BACKUP_MOUNT_ALLOWED:
        raise WriterError("refused", "backup_mount_not_canonical")
    base = Path(target) / BACKUP_REL
    if not base.is_dir():
        raise WriterError("refused", "backup_base_missing")
    if for_restore:
        # Для чтения не требуется право записи или запас 50 ГиБ на USB.
        if os.stat(target).st_dev != os.stat("/dev/disk/by-uuid/" + BACKUP_UUID).st_rdev:
            raise WriterError("refused", "journal_restore_device_mismatch")
        return Path(target)
    if not os.access(base, os.W_OK):
        raise WriterError("refused", "backup_mount_not_writable")
    try:
        st = os.statvfs(base)
    except OSError:
        raise WriterError("refused", "backup_statvfs_failed")
    if st.f_bavail * st.f_frsize < MIN_FREE_SNAPSHOT:
        raise WriterError("refused", "backup_insufficient_space")
    return Path(target)


def select_backup(
    now: dt.datetime | None = None,
    mountinfo_lines: list[str] | None = None,
    base_dir: Path | None = None,
    device_matches=None,
) -> Path:
    """Единый результат выбора копии (F121/F142).

    Кандидаты собираются по именам каталогов manual/daily/weekly/
    monthly/yearly, но ВЫБОР выполняется по фактическому времени
    завершения резервирования (manifest.finished) последней УСПЕШНО
    принятой копии; имя каталога само по себе не решающий признак.
    Будущие даты исключаются. mountinfo_lines/base_dir подменяются в
    имитациях (F137/F142)."""
    now = now or dt.datetime.now(dt.timezone.utc)
    if base_dir is None:
        # №12.7.7/F164: общая проверка подключения диска.
        target = verify_backup_mount(mountinfo_lines, device_matches)
        base = Path(target) / BACKUP_REL
        # Фактически доступная файловая система — ext4 уже подтверждён
        # в verify_backup_mount; каталог обязан существовать.
        if not base.is_dir():
            raise WriterError("refused", "backup_base_missing")
    else:
        base = base_dir
        if not base.is_dir():
            raise WriterError("refused", "backup_base_missing")

    # Кандидаты: только каталоги с именем формата даты.
    date_re = re.compile(r"^(\d{4})-(\d{2})-(\d{2})_(\d{2})(\d{2})$")
    candidates: list[Path] = []
    for copy_type in COPY_TYPES:
        type_dir = base / copy_type
        if not type_dir.is_dir():
            continue
        for entry in sorted(type_dir.iterdir()):
            if not entry.is_dir() or entry.is_symlink():
                continue
            if date_re.match(entry.name):
                candidates.append(entry)
    if not candidates:
        raise WriterError("refused", "backup_no_copy_found")

    # F142: выбор по фактическому manifest.finished среди принятых копий.
    best: tuple[dt.datetime, Path] | None = None
    for entry in candidates:
        manifest_path = entry / "manifest.json"
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue  # нечитаемый манифест не является принятой копией
        if (
            manifest.get("complete") is not True
            or manifest.get("errors") != []
            or manifest.get("skipped") != []
        ):
            continue
        finished = manifest.get("finished")
        if not isinstance(finished, str) or not ISO_RE.match(finished):
            continue
        when = parse_time(finished)
        if when > now:  # F121: будущие даты исключаются
            continue
        if best is None or when > best[0]:
            best = (when, entry)
    if best is None:
        raise WriterError("refused", "backup_no_accepted_copy")
    return best[1]


def _backup_blocks_file(root: Path, oid: str, listed: set[Path]) -> Path:
    """Pagesafe пишет UUID как получен от Notion. Принимаем оба написания."""
    if valid_id(oid) != oid:
        raise WriterError("refused", "backup_page_id_invalid")
    uuid = "-".join((oid[:8], oid[8:12], oid[12:16], oid[16:20], oid[20:]))
    folder = root / ".pagesafe" / "blocks"
    if folder.resolve() != folder:
        raise WriterError("refused", "backup_blocks_path_invalid")
    files = [folder / (key + ".json") for key in (oid, uuid)]
    matches = [path for path in files if os.path.lexists(path)]
    if len(matches) != 1:
        raise WriterError("refused", "backup_blocks_missing_or_ambiguous:" + oid[:8])
    path = matches[0]
    if path.is_symlink() or not path.is_file() or path not in listed:
        raise WriterError("refused", "backup_blocks_unverified:" + oid[:8])
    return path


def _backup_page_digest(root: Path, oid: str, by_id: dict, listed: set[Path]) -> str:
    """Pagesafe b1119342: properties в индексе, _children в дереве блоков."""
    def read_blocks(page_id: str) -> list:
        if page_id not in by_id:
            raise WriterError("owner_review", "backup_child_not_indexed")
        path = _backup_blocks_file(root, page_id, listed)
        return strict_json_loads(path.read_text(encoding="utf-8"))

    def children(block: dict) -> list:
        if block["type"] == "child_page":
            child = valid_id(block.get("id"))
            if not child:
                raise WriterError("owner_review", "backup_child_id_invalid")
            return read_blocks(child)
        if not isinstance(block.get("_children"), list):
            raise WriterError("owner_review", "backup_children_unavailable")
        return block["_children"]

    props = by_id[oid].get("properties")
    if not isinstance(props, dict):
        raise WriterError("owner_review", "backup_properties_missing")
    try:
        blocks, _ = _canonical_blocks(read_blocks(oid), 0, 0, children)
        return _page_digest(props, blocks)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
        raise WriterError("owner_review", "backup_page_unreadable:" + oid[:8])


def check_backup_ready(
    objects: list[dict],
    notion_times: dict[str, str],
    copy_dir: Path | None = None,
    confirmed_targets: dict | None = None,
) -> tuple[Path, str]:
    """objects: [{"kind": "page", "id": ...}] затрагиваемые страницы;
    notion_times: id → last_edited_time (подтверждено чтением).
    copy_dir — заданный каталог копии (для имитаций; по умолчанию —
    выбор через select_backup). confirmed_targets (№12.7.13) —
    подтверждённые карточки текущего цикла с журнал-сверкой
    (journal_verified): исключения object_absent/object_newer
    применяются только к ним и только при полных доказательствах.
    Возвращает (путь копии, время создания)."""
    if confirmed_targets is None:
        confirmed_targets = {}
    if copy_dir is None:
        copy_dir = select_backup()
    # Фактическая дата создания: manifest.finished (ISO UTC).
    manifest_path = copy_dir / "manifest.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        raise WriterError("refused", "backup_manifest_unreadable")
    if (
        manifest.get("complete") is not True
        or manifest.get("errors") != []
        or manifest.get("skipped") != []
    ):
        raise WriterError("refused", "backup_not_accepted")
    finished = manifest.get("finished")
    if not isinstance(finished, str) or not ISO_RE.match(finished):
        raise WriterError("refused", "backup_finished_invalid")
    copy_time = parse_time(finished)
    if copy_time > dt.datetime.now(dt.timezone.utc):
        raise WriterError("refused", "backup_future_date")
    age = (dt.datetime.now(dt.timezone.utc) - copy_time).total_seconds()
    if age > BACKUP_MAX_AGE_SEC:
        raise WriterError("refused", "backup_stale")
    # Обязательные файлы копии.
    required = ["manifest.json", "SHA256SUMS", ".pagesafe/index.json"]
    for name in required:
        if not (copy_dir / name).is_file():
            raise WriterError("refused", "backup_required_file_missing:" + name)
    # Полнота и целостность SHA256SUMS; защита от выхода за пределы копии.
    sums_path = copy_dir / "SHA256SUMS"
    try:
        lines = sums_path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        raise WriterError("refused", "backup_checksums_unreadable")
    listed: set[Path] = set()
    checked = 0
    for line in lines:
        line = line.strip()
        if not line or "  " not in line:
            continue
        digest, name = line.split("  ", 1)
        if name.startswith("/") or ".." in Path(name).parts:
            raise WriterError("refused", "backup_sums_path_escape")
        file_path = (copy_dir / name).resolve()
        try:
            file_path.relative_to(copy_dir.resolve())
        except ValueError:
            raise WriterError("refused", "backup_sums_path_escape")
        if not file_path.is_file():
            raise WriterError("refused", "backup_file_missing")
        if sha256_file(file_path) != digest.lower():
            raise WriterError("refused", "backup_checksum_mismatch")
        listed.add(file_path)
        checked += 1
    if checked == 0:
        raise WriterError("refused", "backup_checksums_empty")
    # Полнота: каждый файл копии (кроме SHA256SUMS) должен быть в перечне.
    for file_path in copy_dir.rglob("*"):
        if not file_path.is_file() or file_path.is_symlink():
            continue
        if file_path.resolve() == sums_path.resolve():
            continue
        if file_path.resolve() not in listed:
            raise WriterError("refused", "backup_incomplete_sums")
    # Наличие фактического содержимого объектов по подтверждённой
    # структуре Pagesafe (F142): index.json предоставляет поле `file`
    # с относительным путём MD — реконструкция по заголовкам НЕ
    # используется; дополнительно проверяется raw-файл блоков
    # .pagesafe/blocks/<id>.json. Простого упоминания недостаточно.
    try:
        index_path = copy_dir.resolve() / ".pagesafe/index.json"
        if index_path.resolve() != index_path or index_path not in listed:
            raise WriterError("refused", "backup_index_unverified")
        index = strict_json_loads(index_path.read_text(encoding="utf-8"))
        if not isinstance(index, dict):
            raise WriterError("refused", "backup_index_invalid")
    except (OSError, ValueError):
        raise WriterError("refused", "backup_index_unreadable")
    objects_list = index.get("objects")
    if not isinstance(objects_list, list):
        raise WriterError("refused", "backup_index_invalid")
    by_id = {}
    for obj in objects_list:
        if isinstance(obj, dict) and isinstance(obj.get("id"), str) and obj.get("kind") == "page":
            key = valid_id(obj["id"])
            if not key or key in by_id:
                raise WriterError("refused", "backup_page_id_ambiguous")
            by_id[key] = obj
    copy_root = copy_dir.resolve()
    for obj in objects:
        oid = norm_id(obj["id"])
        entry = by_id.get(oid)
        # Исключение относится только к карточке, никогда к источнику.
        target_conf = confirmed_targets.get(oid) if obj.get("mark_target") else None
        if entry is None:
            # №12.7.13/F161: новая карточка, созданная подтверждённой
            # операцией create_card текущего цикла, — отсутствия в
            # предварительной копии не требуется. Исключение только при
            # подтверждённом происхождении (journal_verified) и
            # совпадении фактического состояния (сверено до вызова).
            if target_conf is not None:
                if (
                    target_conf.get("op_type") == "create_card"
                    and target_conf.get("journal_verified") is True
                ):
                    continue
                raise WriterError(
                    "owner_review", "confirmed_target_unproven"
                )
            raise WriterError("refused", "object_absent_in_backup:" + oid[:8])
        file_rel = entry.get("file")
        if not isinstance(file_rel, str) or not file_rel:
            raise WriterError("refused", "object_file_field_missing:" + oid[:8])
        if file_rel.startswith("/") or ".." in Path(file_rel).parts:
            raise WriterError("refused", "backup_object_path_escape")
        md_path = copy_dir / file_rel
        try:
            md_path.resolve().relative_to(copy_root)
        except ValueError:
            raise WriterError("refused", "backup_object_path_escape")
        if md_path.is_symlink() or not md_path.is_file() or md_path.stat().st_size == 0:
            raise WriterError("refused", "object_content_absent:" + oid[:8])
        edited = notion_times.get(oid)
        expected_sha = obj.get("expected_sha")
        if target_conf is not None:
            if (target_conf.get("journal_verified") is not True
                    or target_conf.get("op_type") not in ("append_card", "link_pages")):
                raise WriterError("owner_review", "confirmed_target_unproven")
            # Сравниваем копию с состоянием ДО первой записи, а не после неё.
            edited = target_conf.get("before_last_edited_time")
            expected_sha = target_conf.get("before_content_sha256")
            if not edited or not expected_sha:
                raise WriterError("owner_review", "backup_prior_state_missing")
        if edited and parse_time(edited) > copy_time:
            raise WriterError("refused", "object_newer_than_backup:" + oid[:8])
        if expected_sha is not None:
            if _backup_page_digest(copy_root, oid, by_id, listed) != expected_sha:
                raise WriterError("owner_review", "backup_content_mismatch:" + oid[:8])
        else:
            # У родительского раздела create_card нет хеша будущей карточки.
            _backup_blocks_file(copy_root, oid, listed)
    return copy_dir, finished


# ---------------------------------------------------------------------------
# Формирование плана: логический op_id (F122), нормализация


def stable_op_id(op: dict, source_version: str | None) -> str:
    """F122/F143: устойчивый идентификатор логической операции.

    Не зависит от plan_id, времени создания и порядкового номера;
    ВКЛЮЧАЕТ фактическую версию источника (source_version =
    trusted.source_last_edited_time), поэтому повтор того же изменения
    при неизменном источнике даёт тот же op_id, а законное обновление
    изменившегося источника — новый op_id (не дубликат).
    Идентификаторы Notion нормализуются (различное представление)."""
    core = "|".join(
        [
            str(op.get("type", "")),
            norm_id(str(op.get("source_id") or "")),
            norm_id(str(op.get("target_id") or "")),
            str(op.get("title") or ""),
            norm_id(str(op.get("link_to") or "")),
            str(op.get("content_sha256") or ""),
            str(op.get("version_marker") or ""),
            str(source_version or ""),
        ]
    )
    return "op_" + sha256_text(core)[:24]


def controller_plan_id(operations: list[dict]) -> str:
    """F148: plan_id назначает ТОЛЬКО контроллер; plan_id черновика
    нейросети не используется ни для содержимого, ни для имени файла."""
    ts = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d-%H%M%S")
    core = json.dumps(
        {"ops": operations, "ts": ts}, ensure_ascii=False, sort_keys=True
    )
    return f"plan_{ts}_{sha256_text(core)[:8]}"


PLAN_ID_RE = re.compile(r"^plan_\d{8}-\d{6}_[0-9a-f]{8}$")


def finalize_plan(operations: list[dict], trusted: dict | None) -> dict:
    """F135: подтверждённый план = операции + отдельный блок trusted.
    trusted-поле никогда не вкладывается в операции, поэтому повторная
    валидация не отклоняет его как unknown_fields."""
    ops_out = []
    for op in operations:
        op = dict(op)
        op["content_sha256"] = sha256_text(op["content"])
        src_version = None
        if trusted:
            entry = trusted.get(op.get("_raw_op_id")) or trusted.get(
                op.get("op_id")
            )
            if isinstance(entry, dict):
                src_version = entry.get("source_last_edited_time")
        op["op_id"] = stable_op_id(op, src_version if isinstance(src_version, str) else None)
        op.pop("_raw_op_id", None)
        ops_out.append(op)
    seen: set[str] = set()
    for op in ops_out:
        if op["op_id"] in seen:
            raise WriterError("invalid", "duplicate_operation_in_plan")
        seen.add(op["op_id"])
    plan_id = controller_plan_id(ops_out)
    plan: dict = {"version": PLAN_VERSION, "plan_id": plan_id, "operations": ops_out}
    if trusted:
        plan["trusted"] = _remap_trusted(ops_out, trusted)
    return plan


def _remap_trusted(operations: list[dict], trusted: dict) -> dict:
    """Сопоставляет записи trusted операциям по содержательным полям
    (черновые op_id не сохраняются между форматами)."""
    out: dict = {}
    entries = list(trusted.values()) if isinstance(trusted, dict) else []
    used: set[int] = set()
    for op in operations:
        match = None
        for idx, entry in enumerate(entries):
            if idx in used or not isinstance(entry, dict):
                continue
            if norm_id(str(entry.get("source_id") or "")) != norm_id(
                str(op.get("source_id") or "")
            ):
                continue
            if entry.get("type") != op.get("type"):
                continue
            if norm_id(str(entry.get("target_id") or "")) != norm_id(
                str(op.get("target_id") or "")
            ):
                continue
            if entry.get("source_last_edited_time") is not None and op.get(
                "_raw_source_version"
            ) not in (None, entry.get("source_last_edited_time")):
                continue
            match = idx
            break
        if match is None:
            raise WriterError("invalid", "trusted_entry_missing")
        used.add(match)
        out[op["op_id"]] = entries[match]
    if len(out) != len(trusted):
        raise WriterError("invalid", "trusted_cardinality_mismatch")
    return out


def plan_integrity(plan: dict, area: dict | None = None) -> str:
    """№12.7.1/F154: контрольная сумма исполнительного плана.

    Охватывает все существенные для исполнения данные: версию формата,
    идентификатор плана, область назначения, операции в порядке
    следования (тип, source_id, target_id, title, link_to, content,
    reason, depends_on, owner_review, version_marker, op_id) и блок
    trusted целиком (состояния, контрольные суммы, версии источников).

    Нормализация JSON (однозначные правила): ключи сортируются
    (sort_keys), разделители без пробелов, Unicode не экранируется
    (ensure_ascii=False), порядок операций сохраняется, отсутствующие
    поля исключаются, null сохраняется как есть.

    Контрольная сумма подтверждает целостность данных, но сама по себе
    не подтверждает разрешение владельца: запись дополнительно
    требует apply.enabled и automation_mode=auto (решение владельца).
    """
    ops: list[dict] = []
    for op in plan.get("operations", []):
        if not isinstance(op, dict):
            return ""
        op_type = op.get("type")
        allowed = OP_FIELDS.get(op_type) if isinstance(op_type, str) else None
        if allowed is None:
            return ""
        norm = {k: op[k] for k in sorted(op) if k in allowed}
        # Идентификатор операции — существенен для исполнения и журнала.
        if isinstance(op.get("op_id"), str):
            norm["op_id"] = op["op_id"]
        ops.append(norm)
    trusted_raw = plan.get("trusted")
    trusted: dict = {}
    if isinstance(trusted_raw, dict):
        for key in sorted(trusted_raw):
            entry = trusted_raw[key]
            if not isinstance(entry, dict):
                return ""
            trusted[str(key)] = {
                f: entry.get(f) for f in sorted(TRUSTED_FIELDS)
            }
    payload = {
        "version": plan.get("version"),
        "plan_id": plan.get("plan_id"),
        "area": (area or {}).get("area"),
        "operations": ops,
        "trusted": trusted,
    }
    return sha256_text(
        json.dumps(payload, ensure_ascii=False, sort_keys=True,
                   separators=(",", ":"))
    )


TRUSTED_FIELDS = {
    "source_last_edited_time",
    "source_content_sha256",
    "target_last_edited_time",
    "target_content_sha256",
    "version_marker",
}


def validate_trusted(plan_operations: list[dict], trusted: object) -> list[str]:
    """F135/F136: строгая схема подтверждённого блока trusted."""
    if not isinstance(trusted, dict) or not trusted:
        return ["trusted_invalid"]
    errors: list[str] = []
    op_ids = {op.get("op_id") for op in plan_operations}
    if set(trusted) != op_ids:
        return ["trusted_keys_mismatch"]
    for key, entry in trusted.items():
        if not isinstance(entry, dict) or set(entry.keys()) != TRUSTED_FIELDS:
            errors.append(f"trusted_entry_invalid:{str(key)[:12]}")
            continue
        for field in ("source_last_edited_time", "target_last_edited_time"):
            value = entry[field]
            if value is not None and (not isinstance(value, str) or not ISO_RE.match(value)):
                errors.append(f"trusted_time_invalid:{str(key)[:12]}")
        for field in ("source_content_sha256", "target_content_sha256"):
            value = entry[field]
            if value is not None and (
                not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value)
            ):
                errors.append(f"trusted_sha_invalid:{str(key)[:12]}")
        vm = entry["version_marker"]
        if vm is not None and (not isinstance(vm, str) or not ISO_RE.match(vm)):
            errors.append(f"trusted_version_invalid:{str(key)[:12]}")
    # Согласованность trusted с операциями: версия источника в op_id.
    for op in plan_operations:
        entry = trusted.get(op.get("op_id"))
        if not isinstance(entry, dict):
            continue
        recomputed = stable_op_id(op, entry.get("source_last_edited_time"))
        if recomputed != op.get("op_id"):
            errors.append(f"trusted_op_id_mismatch:{str(op.get('op_id'))[:12]}")
    # №12.7.1/F154: обязательность данных trusted по типу операции —
    # null не может скрыть обязательную проверку; лишние данные для
    # типа не принимаются.
    for op in plan_operations:
        entry = trusted.get(op.get("op_id"))
        if not isinstance(entry, dict):
            continue
        tag = str(op.get("op_id"))[:12]
        op_type = op.get("type")
        has_source = bool(op.get("source_id")) and op_type != "add_journal_entry"
        src_time = entry.get("source_last_edited_time")
        src_sha = entry.get("source_content_sha256")
        if has_source:
            if not isinstance(src_time, str) or not ISO_RE.match(src_time):
                errors.append(f"trusted_source_time_missing:{tag}")
            if not isinstance(src_sha, str) or not re.fullmatch(
                r"[0-9a-f]{64}", src_sha
            ):
                errors.append(f"trusted_source_sha_missing:{tag}")
        else:
            if src_time is not None or src_sha is not None:
                errors.append(f"trusted_source_unexpected:{tag}")
        tgt_time = entry.get("target_last_edited_time")
        if not isinstance(tgt_time, str) or not ISO_RE.match(tgt_time):
            errors.append(f"trusted_target_time_missing:{tag}")
        tgt_sha = entry.get("target_content_sha256")
        if op_type == "create_card":
            # Новое назначение: содержимого ещё нет — только None.
            if tgt_sha is not None:
                errors.append(f"trusted_target_sha_unexpected:{tag}")
        elif not isinstance(tgt_sha, str) or not re.fullmatch(
            r"[0-9a-f]{64}", tgt_sha
        ):
            errors.append(f"trusted_target_sha_missing:{tag}")
        if op_type == "mark_processed":
            vm = entry.get("version_marker")
            if not isinstance(vm, str) or not ISO_RE.match(vm):
                errors.append(f"trusted_version_missing:{tag}")
    return errors


def validate_plan(draft: dict) -> tuple[dict | None, list[str]]:
    errors: list[str] = []
    if not isinstance(draft, dict):
        return None, ["plan_not_object"]
    unknown_top = set(draft.keys()) - PLAN_FIELDS - {"trusted", "_integrity"}
    if unknown_top:
        errors.append("unknown_plan_fields:" + ",".join(sorted(unknown_top)))
    trusted_raw = draft.get("trusted")
    has_trusted = trusted_raw is not None
    if draft.get("version") not in (None, PLAN_VERSION):
        errors.append("plan_version_unsupported")
    raw_ops = draft.get("operations")
    if not isinstance(raw_ops, list):
        return None, ["operations_not_list"]
    if not 1 <= len(raw_ops) <= MAX_OPS:
        errors.append(
            "limit_ops_exceeded" if len(raw_ops) > MAX_OPS else "operations_empty"
        )
        return None, errors

    cleaned: list[dict] = []
    sources: set[str] = set()
    for index, op in enumerate(raw_ops):
        prefix = f"op[{index}]"
        if not isinstance(op, dict):
            errors.append(prefix + ":not_object")
            continue
        raw_op_id = op.get("op_id")
        op = {k: v for k, v in op.items()
              if k not in ("op_id", "content_sha256", "index")}
        op_type = op.get("type")
        if not isinstance(op_type, str) or op_type not in ALLOWED_OPS:
            errors.append(prefix + ":op_type_not_allowed")
            continue
        allowed = OP_FIELDS[op_type]
        unknown = set(op.keys()) - allowed
        if unknown:
            errors.append(prefix + ":unknown_fields:" + ",".join(sorted(unknown)))
            continue
        missing = (allowed - OPTIONAL_FIELDS) - set(op.keys())
        if missing:
            errors.append(prefix + ":missing_fields:" + ",".join(sorted(missing)))
            continue

        # F118: owner_review — строго логический тип; отсутствие запрещено.
        owner = op.get("owner_review")
        if type(owner) is not bool:
            errors.append(prefix + ":owner_review_not_bool")
            continue

        # Источник: по назначению только add_journal_entry не имеет источника.
        if op_type == "add_journal_entry":
            if op.get("source_id") not in (None, ""):
                errors.append(prefix + ":journal_source_forbidden")
                continue
            norm_source = None
        else:
            norm_source = valid_id(op.get("source_id"))
            if norm_source is None:
                errors.append(prefix + ":source_id_invalid")
                continue
            sources.add(norm_source)

        target = op.get("target_id")
        norm_target = valid_id(target) if isinstance(target, str) else None
        if norm_target is None:
            errors.append(prefix + ":target_id_invalid")
            continue
        if op_type == "link_pages":
            link = valid_id(op.get("link_to"))
            if link is None or link == norm_target:
                errors.append(prefix + ":link_to_invalid")
                continue
            op["link_to"] = link
        elif "link_to" in op:
            errors.append(prefix + ":unknown_fields:link_to")
            continue

        if op_type == "create_card":
            title = op.get("title")
            if not isinstance(title, str) or not 1 <= len(title.strip()) <= MAX_TITLE:
                errors.append(prefix + ":title_invalid")
                continue
        elif "title" in op:
            errors.append(prefix + ":unknown_fields:title")
            continue

        if op_type == "mark_processed" and "version_marker" in op:
            vm = op.get("version_marker")
            # F125: значение присваивается контроллером по фактическому
            # состоянию источника; черновик может содержать только
            # подсказку формата.
            if not isinstance(vm, str) or not ISO_RE.match(vm):
                errors.append(prefix + ":version_marker_invalid")
                continue
        elif "version_marker" in op:
            errors.append(prefix + ":unknown_fields:version_marker")
            continue

        content = op.get("content")
        if not isinstance(content, str) or not 1 <= len(content) <= MAX_CONTENT:
            errors.append(prefix + ":content_invalid")
            continue
        reason = op.get("reason")
        if not isinstance(reason, str) or not 1 <= len(reason) <= MAX_REASON:
            errors.append(prefix + ":reason_invalid")
            continue

        # F135: состояний в черновике нет (назначает контроллер);
        # для add_journal_entry источник отсутствует по назначению.

        deps = op.get("depends_on")
        if not isinstance(deps, list) or len(deps) > MAX_OPS:
            errors.append(prefix + ":depends_on_invalid")
            continue
        dep_ok = True
        for dep in deps:
            if (
                isinstance(dep, bool) or not isinstance(dep, int)
                or dep < 0 or dep >= index
            ):
                dep_ok = False
                break
        if not dep_ok:
            errors.append(prefix + ":depends_on_invalid_or_cyclic")
            continue

        entry = {
            "type": op_type,
            "source_id": norm_source,
            "target_id": norm_target,
            "content": content,
            "reason": reason,
            "depends_on": list(deps),
            "owner_review": owner,
            "index": index,
        }
        # Опциональные поля включаются только там, где применимы —
        # иначе повторная валидация сохранённого плана дала бы unknown_fields.
        if op_type == "create_card":
            entry["title"] = op["title"]
        if op_type == "link_pages":
            entry["link_to"] = op["link_to"]
        if op_type == "mark_processed" and "version_marker" in op:
            entry["version_marker"] = op["version_marker"]
        # Для подтверждённого плана сохраняем исходный op_id (F135).
        if has_trusted and isinstance(raw_op_id, str):
            entry["op_id"] = raw_op_id
        cleaned.append(entry)

    # F124: лимит пяти уникальных исходных материалов — на весь план,
    # для всех типов операций, имеющих source_id.
    if len(sources) > MAX_SOURCES:
        errors.append("limit_sources_exceeded")
    if errors:
        return None, errors

    if has_trusted:
        # Подтверждённый исполнительный план (F135): строгая сверка
        # trusted и op_id; значения модели в trusted не принимаются —
        # trusted формирует только контроллер, поэтому пересчёт op_id
        # обязан совпасть с сохранённым.
        for op in cleaned:
            if "op_id" not in op:
                return None, ["trusted_plan_missing_op_ids"]
            op["content_sha256"] = sha256_text(op["content"])
        t_errors = validate_trusted(cleaned, trusted_raw)
        if t_errors:
            return None, t_errors
        plan_id = draft.get("plan_id")
        if not isinstance(plan_id, str) or not PLAN_ID_RE.fullmatch(plan_id):
            return None, ["plan_id_invalid"]
        trusted_by_id = trusted_raw
        for op in cleaned:
            entry = trusted_by_id[op["op_id"]]
            recomputed = stable_op_id(op, entry.get("source_last_edited_time"))
            if recomputed != op["op_id"]:
                return None, ["trusted_op_id_mismatch:" + op["op_id"][:12]]
        # №12.7.1/F154: подтверждённый план обязан содержать валидную
        # контрольную сумму; trusted без _integrity (например,
        # сформированный нейросетью) не принимается.
        integrity = draft.get("_integrity")
        if not isinstance(integrity, str) or not re.fullmatch(
            r"[0-9a-f]{64}", integrity
        ):
            return None, ["trusted_requires_integrity"]
        out_plan = {
            "version": PLAN_VERSION,
            "plan_id": plan_id,
            "operations": cleaned,
            "trusted": trusted_by_id,
            "_integrity": integrity,
        }
        return out_plan, []

    # Недоверенный черновик: plan_id нейросети не используется (F148).
    try:
        normalized = finalize_plan(cleaned, None)
    except WriterError as exc:
        return None, [exc.detail]
    return normalized, []


# ---------------------------------------------------------------------------
# Подтверждение состояний источника и назначения перед планом (F111)


def confirm_plan_states(notion: Notion, area: dict, plan: dict, mirror: set[str] | None) -> dict:
    """F111/F135/F136: контроллер САМ подтверждает фактические
    состояния источников и назначений и формирует отдельный блок
    `trusted` подтверждённого плана. Доверенные значения в операции не
    вкладываются; значения модели не используются. op_id пересчитывается
    с учётом фактической версии источника (F143)."""
    trusted: dict[str, dict] = {}
    for op in plan["operations"]:
        content_sha = sha256_text(op["content"])
        op["content_sha256"] = content_sha
        src_time: str | None = None
        src_sha: str | None = None
        if op["source_id"]:
            src_time, src_sha = confirm_source_state(
                notion, area, op["source_id"], mirror
            )
        version_marker = op.get("version_marker")
        if op["type"] == "mark_processed":
            # F125/F143: отметка версии — из проверенного состояния.
            if not isinstance(src_time, str):
                raise WriterError("invalid", "version_marker_source_unconfirmed")
            version_marker = src_time
            op["version_marker"] = src_time
        # Состояние назначения: для create_card — родительский раздел.
        target_for_state = (
            area["_sections"]["sources"] if op["type"] == "create_card"
            else op["target_id"]
        )
        status, page = notion.get_page(target_for_state)
        if status != 200 or not isinstance(page, dict):
            raise WriterError("invalid", "target_state_unconfirmed")
        edited = page.get("last_edited_time")
        if not isinstance(edited, str):
            raise WriterError("invalid", "target_state_unconfirmed")
        target_sha = None
        if op["type"] != "create_card":
            _t_last, target_sha, _texts = canonical_page_state(notion, target_for_state)
        op_id = stable_op_id(op, src_time)
        op["op_id"] = op_id
        trusted[op_id] = {
            "source_last_edited_time": src_time,
            "source_content_sha256": src_sha,
            "target_last_edited_time": edited,
            "target_content_sha256": target_sha,
            "version_marker": version_marker,
        }
    # Дедупликация после пересчёта.
    if len({op["op_id"] for op in plan["operations"]}) != len(plan["operations"]):
        raise WriterError("invalid", "duplicate_operation_in_plan")
    plan["trusted"] = trusted
    plan["plan_id"] = controller_plan_id(plan["operations"])
    plan.pop("_state_times", None)
    # №12.7.1/F154: контрольная сумма подтверждённого плана (включает
    # trusted и область) — сверяется исполнителем перед выполнением.
    plan["_integrity"] = plan_integrity(plan, area)
    return plan


# ---------------------------------------------------------------------------
# Загрузка черновика и режим plan


def load_draft(path_str: str) -> dict:
    path = Path(path_str)
    try:
        st = os.lstat(path)
    except OSError:
        raise WriterError("invalid", "plan_file_missing")
    if not stat.S_ISREG(st.st_mode) or stat.S_ISLNK(st.st_mode):
        raise WriterError("invalid", "plan_file_not_regular")
    if st.st_size > MAX_PLAN_BYTES:
        raise WriterError("invalid", "plan_file_too_large")
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError:
        raise WriterError("invalid", "plan_file_unreadable")
    try:
        return strict_json_loads(raw)
    except ValueError as exc:
        raise WriterError("invalid", "plan_json_invalid:" + str(exc)[:80])
    except json.JSONDecodeError:
        raise WriterError("invalid", "plan_json_invalid")


def extract_json_block(text: str) -> str:
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        raise WriterError("invalid", "plan_json_not_found")
    return text[start : end + 1]


def plan_from_model() -> dict:
    import urllib.request as ur

    try:
        with ur.urlopen("http://127.0.0.1:8081/health", timeout=5) as response:
            if int(getattr(response, "status", 200)) != 200:
                raise ValueError
    except Exception:
        raise WriterError("refused", "local_model_unavailable_start_qwen")
    try:
        config = json.loads(LOCAL_CONFIG.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        raise WriterError("invalid", "local_config_unreadable")
    env = os.environ.copy()
    env["OPENCODE_CONFIG_CONTENT"] = json.dumps(config, ensure_ascii=False)
    env["OPENCODE_LOG_LEVEL"] = "WARN"
    command = [
        OC2, "run", "--standalone", "--archived", "--format", "json",
        "--model", "llamacpp/qwen-local", "--agent", "llm-wiki-automation",
        "--auto", "--title", "LLM Wiki — план изменений", "--file",
        str(PLAN_PROMPT),
        "Выполни инструкции из приложенного файла, верни только JSON плана "
        "и заверши работу. Не выполняй действий вне этих инструкций.",
    ]
    try:
        result = subprocess.run(
            command, cwd=str(PROJECT), env=env, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=1800,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise WriterError("execution_error", "plan_run_failed")
    if result.returncode != 0:
        raise WriterError("execution_error", f"plan_run_exit_{result.returncode}")
    texts = []
    for line in result.stdout.decode("utf-8", errors="replace").splitlines():
        try:
            event = json.loads(line)
        except (json.JSONDecodeError, ValueError):
            continue
        if event.get("type") == "text":
            part = event.get("part") or {}
            if isinstance(part.get("text"), str):
                texts.append(part["text"])
    if not texts:
        raise WriterError("execution_error", "plan_model_output_empty")
    return strict_json_loads(extract_json_block("\n".join(texts)))


# ---------------------------------------------------------------------------
# Исполнение плана (F118/F119/F120/F122/F126/F131)


def body_text_for(op: dict) -> str:
    """Содержимое формируется исполнителем: привязка к источнику (F122),
    отметка версии (F125) и маркер операции — только наши."""
    parts: list[str] = []
    if op["type"] == "mark_processed":
        # F125: формат совместим с preflight llm-wiki-control.py
        # («Обработано полностью… версия оригинала <ISO>»).
        parts.append("Обработано полностью; версия оригинала: " + op["version_marker"])
    elif op["type"] == "create_card":
        parts.append(f"Источник: {op['source_id']}")
        parts.append(op["content"])
    else:
        parts.append(op["content"])
    # Отдельный абзац сохраняет маркер даже при предельной длине текста.
    return "\n\n".join(parts).rstrip() + "\n\n" + marker_for(op["op_id"])


def _op_report(con: sqlite3.Connection | None, plan: dict) -> tuple[list[dict], list[str]]:
    """№12.7.1/F152: per-op состояние из журнала + материалы, у которых
    ВСЕ операции подтверждены (без mark_processed в исходных операциях).

    Отсутствие записи в журнале не считается подтверждением: операция
    попадает в отчёт как not_in_journal, материал — не обработан.
    """
    ops_out: list[dict] = []
    by_source: dict[str, list[bool]] = {}
    for op in plan.get("operations", []):
        state = "not_in_journal"
        row = None
        if con is not None and isinstance(op.get("op_id"), str):
            try:
                row = journal_get(con, op["op_id"])
            except sqlite3.Error:
                row = None
            if row:
                state = str(row.get("state") or "unknown")
        ops_out.append({
            "index": op.get("index"),
            "op_id": op.get("op_id"),
            "type": op.get("type"),
            "source_id": op.get("source_id"),
            "target_id": op.get("target_id"),
            "result_id": (row or {}).get("result_id") if con is not None else None,
            "state": state,
        })
        source_id = op.get("source_id")
        if (
            source_id
            and op.get("type") != "mark_processed"
        ):
            by_source.setdefault(str(source_id), []).append(state == "confirmed")
    materials_ready = sorted(
        src for src, flags in by_source.items() if flags and all(flags)
    )
    return ops_out, materials_ready


def execute_plan(
    plan: dict,
    mode: str,
    dry_run: bool,
    area: dict,
    mirror: set[str] | None,
    con: sqlite3.Connection | None,
    notion: Notion | None,
) -> dict:
    stats = {
        "total": len(plan["operations"]), "ok": 0, "failed": 0,
        "review": 0, "simulated": 0, "skipped_confirmed": 0,
        "not_executed": 0,  # F126
    }
    # F135: реальное исполнение — только подтверждённый план (trusted).
    if not dry_run and (not isinstance(plan.get("trusted"), dict) or not plan["trusted"]):
        raise WriterError("refused", "plan_not_confirmed")
    # №12.7/3.4: целостность плана сверяется НЕПОСРЕДСТВЕННО перед
    # исполнением; отсутствие или расхождение — обязательная остановка.
    if not dry_run:
        integrity = plan.get("_integrity")
        if not isinstance(integrity, str) or not re.fullmatch(
            r"[0-9a-f]{64}", integrity
        ):
            raise WriterError("refused", "plan_integrity_missing")
        if plan_integrity(plan, area) != integrity:
            raise WriterError("refused", "plan_integrity_mismatch")
    executed: set[int] = set()
    first_by_status: dict[str, str] = {}

    # F138: незавершённые операции проверяются при КАЖДОМ реальном
    # запуске, не только после восстановления базы.
    if not dry_run and con is not None and notion is not None:
        if journal_meta_get(con, "recovery_required") == "1":
            # F139: флаг не снимается «по пустому журналу» — требуется
            # внешняя сверка journal-complete-recovery; запись блокирована.
            return {
                "status": "owner_review",
                "detail": "recovery_verification_required", **stats,
            }
        pending_review = recover_pending(con, notion, area)
        if pending_review:
            return {
                "status": "owner_review",
                "detail": "pending_ops_need_review", **stats,
            }

    applied_states: dict = plan.setdefault("_applied_states", {})
    foreign_targets: set = plan.setdefault("_foreign_targets", set())

    for op in plan["operations"]:
        index = op["index"]
        op["_plan_id"] = plan["plan_id"]
        if index in executed:
            continue
        # F143/F122: дедупликация непосредственно перед исполнением.
        prior = journal_get(con, op["op_id"]) if con is not None else None
        if prior is not None:
            if prior["state"] == "confirmed":
                # F119: подтверждённая операция повторно не записывается.
                executed.add(index)
                stats["skipped_confirmed"] += 1
                stats["ok"] += 1
                continue
            if prior["state"] in TERMINAL_BLOCK_STATES:
                status = {
                    "owner_review": "owner_review",
                    "uncertain": "unconfirmed",
                    "error": "execution_error",
                }[prior["state"]]
                stats["not_executed"] = max(stats["total"] - len(executed) - 1, 0)
                return {
                    "status": status,
                    "detail": f"journal_state_locked:{prior['state']}",
                    **stats,
                }
        if any(dep not in executed for dep in op["depends_on"]):
            stats["failed"] += 1
            stats["not_executed"] += 1
            continue

        try:
            if dry_run:
                _simulate_one(op, plan, area, mirror)
                stats["simulated"] += 1
            else:
                _execute_one(
                    op, plan, mode, area, mirror, con, notion,
                    applied_states, foreign_targets,
                )
                stats["ok"] += 1
        except WriterError as exc:
            first_by_status.setdefault(exc.status, exc.detail)
            if exc.status == "owner_review":
                stats["review"] += 1
            else:
                stats["failed"] += 1
            if not dry_run and con is not None:
                # Не перезаписываем уже зафиксированный исход и данные сверки.
                try:
                    row = journal_get(con, op["op_id"])
                    if row is None or row["state"] not in TERMINAL_BLOCK_STATES | {"confirmed"}:
                        _journal_state(
                            con, op,
                            "owner_review" if exc.status == "owner_review" else "error",
                            exc.detail,
                        )
                except WriterError:
                    pass
            if not dry_run:
                # F126: после первой существенной ошибки реального
                # исполнения дальнейшая запись прекращается.
                stats["not_executed"] = max(stats["total"] - len(executed) - 1, 0)
                status = {
                    "refused": "refused", "invalid": "invalid",
                    "owner_review": "owner_review",
                }.get(exc.status, "execution_error")
                _ops_rep, _mat_ready = _op_report(con, plan)
                return {
                    "status": status, "detail": exc.detail,
                    "operations": _ops_rep, "materials_ready": _mat_ready,
                    **stats,
                }
            continue
        executed.add(index)

    status, detail = "success", (
        "dry_run_completed" if dry_run else "plan_completed"
    )
    if stats["review"] or stats["failed"]:
        if "refused" in first_by_status:
            status, detail = "refused", first_by_status["refused"]
        elif "invalid" in first_by_status:
            status, detail = "invalid", first_by_status["invalid"]
        elif stats["review"]:
            status, detail = "owner_review", first_by_status.get(
                "owner_review", "operations_need_owner_review"
            )
        else:
            status, detail = "execution_error", first_by_status.get(
                "execution_error", "operations_failed"
            )
    _ops_rep, _mat_ready = _op_report(con, plan)
    return {
        "status": status, "detail": detail,
        "operations": _ops_rep, "materials_ready": _mat_ready,
        **stats,
    }


def _simulate_one(op: dict, plan: dict, area: dict, mirror: set[str] | None) -> None:
    """F127: dry-run БЕЗ токенов и сетевых клиентов — только
    искусственные/локальные данные."""
    if op["owner_review"]:
        raise WriterError("owner_review", "owner_review_flagged_in_plan")
    target = op["target_id"]
    if target in area["_protected"] and op["type"] != "create_card":
        raise WriterError("refused", "protected_page_target")
    if op["type"] in ("append_card", "mark_processed", "link_pages"):
        if mirror is None:
            raise WriterError("unconfirmed", "mirror_unavailable_network_required")
        if target not in mirror:
            raise WriterError("unconfirmed", "target_not_in_mirror_network_required")
    if op["type"] == "create_card" and norm_id(op["target_id"]) != area["_sections"]["sources"]:
        raise WriterError("refused", "create_parent_not_allowed")
    if op["type"] == "add_journal_entry" and norm_id(op["target_id"]) != area["_sections"]["journal"]:
        raise WriterError("refused", "journal_parent_not_allowed")


def body_texts(blocks: list[dict]) -> list[str]:
    return [block_plain_text(b) for b in blocks]


def _execute_one(
    op: dict,
    plan: dict,
    mode: str,
    area: dict,
    mirror: set[str] | None,
    con: sqlite3.Connection | None,
    notion: Notion,
    applied_states: dict,
    foreign_targets: set,
) -> None:
    op_id = op["op_id"]
    marker = marker_for(op_id)

    # F118: owner_review блокирует настоящую запись во всех режимах
    # исполнения — строго до первого изменяющего запроса.
    if type(op.get("owner_review")) is not bool:
        raise WriterError("invalid", "owner_review_not_bool")
    if op["owner_review"] is True:
        raise WriterError("owner_review", "owner_review_required")

    # F135/F136: исполнение только по подтверждённым trusted-состояниям.
    trusted = plan.get("trusted", {}).get(op_id)
    if not isinstance(trusted, dict):
        raise WriterError("invalid", "trusted_entry_missing")

    prior = journal_get(con, op_id) if con else None
    if prior is not None and prior["state"] in TERMINAL_BLOCK_STATES:
        raise WriterError("owner_review", f"journal_state_locked:{prior['state']}")

    # Содержимое формируется исполнителем (F122/F125) и фиксируется
    # в журнале как ожидаемое (F139) ДО отправки.
    text = body_text_for(op)
    blocks = (
        link_blocks(op["link_to"], text)
        if op["type"] == "link_pages"
        else paragraph_blocks(text)
    )
    expected_text_sha = sha256_text("\n\n".join(body_texts(blocks)))
    expected_count = len(blocks)

    if con is not None:
        row = prior or {}
        row.update(
            {
                "op_id": op_id, "plan_id": plan["plan_id"], "type": op["type"],
                "source_id": op.get("source_id"), "target_id": op.get("target_id"),
                "content_sha256": op["content_sha256"], "state": "prepared",
                "created_at": now_iso(),
            }
        )
        journal_put(con, row)
        row["state"] = "validated"
        journal_put(con, row)

    # F111/F136: состояние источника СВЕРЯЕТСЯ с первоначальным
    # trusted; первоначальные значения не заменяются текущими.
    if op["source_id"]:
        src_page = verify_page_in_area(notion, area, op["source_id"], "source", mirror)
        if norm_id(src_page.get("id", "")) != norm_id(op["source_id"]):
            raise WriterError("refused", "source_id_mismatch")
        src_time, src_sha, _src_texts = canonical_page_state(notion, op["source_id"])
        if trusted.get("source_last_edited_time") is None or not time_eq(
            trusted["source_last_edited_time"], src_time
        ):
            raise WriterError("owner_review", "source_changed_since_plan")
        if trusted.get("source_content_sha256") and trusted["source_content_sha256"] != src_sha:
            raise WriterError("owner_review", "source_content_changed")
        if op["type"] == "mark_processed":
            # F125/F143: отметка версии из проверенного состояния.
            if op.get("version_marker") != trusted.get("source_last_edited_time"):
                raise WriterError("owner_review", "source_version_mismatch")
    elif op["type"] != "add_journal_entry":
        raise WriterError("invalid", "source_required")

    # F120/F141: фактическая проверка всех затрагиваемых страниц.
    target = op["target_id"]
    old_texts: list[str] | None = None
    if op["type"] == "create_card":
        if norm_id(target) != area["_sections"]["sources"]:
            raise WriterError("refused", "create_parent_not_allowed")
        if norm_id(target) in area["_protected"]:
            raise WriterError("refused", "protected_page_target")
        status, parent_page = notion.get_page(target)
        if status != 200:
            raise WriterError("refused", "parent_read_failed")
        parent_edited = parent_page.get("last_edited_time")
        # F136: сверка родительского раздела с первоначальным состоянием.
        if not time_eq(trusted.get("target_last_edited_time"), parent_edited):
            raise WriterError("owner_review", "parent_section_changed")
        _p_last, _p_sha, old_texts = canonical_page_state(notion, target)
        dup = find_card_by_binding(notion, area, op["source_id"])
        if dup:
            raise WriterError("invalid", "duplicate_source")
    elif op["type"] == "add_journal_entry":
        if norm_id(target) != area["_sections"]["journal"]:
            raise WriterError("refused", "journal_parent_not_allowed")
        verify_page_in_area(notion, area, target, "target_write", mirror)
        _t_last, _t_sha, old_texts = canonical_page_state(notion, target)
    elif op["type"] == "link_pages":
        verify_page_in_area(notion, area, target, "card", mirror)
        verify_page_in_area(notion, area, op["link_to"], "link_target", mirror)
        if norm_id(op["link_to"]) in area["_protected"]:
            raise WriterError("refused", "protected_page_link")
        if norm_id(op["link_to"]) == norm_id(target):
            raise WriterError("invalid", "link_self")
        _t_last, _t_sha, old_texts = canonical_page_state(notion, target)
    else:  # append_card, mark_processed
        verify_page_in_area(notion, area, target, "card", mirror)
        _t_last, _t_sha, old_texts = canonical_page_state(notion, target)

    if op["type"] != "create_card":
        # F136/F140: сверка с первоначальным trusted или уже
        # подтверждённым состоянием ПОСЛЕ нашей предыдущей операции.
        status, page = notion.get_page(target)
        if status != 200:
            raise WriterError("refused", f"target_read_http_{status}")
        if norm_id(str(page.get("id", ""))) != norm_id(target):
            raise WriterError("refused", "target_id_mismatch")
        actual_edited = page.get("last_edited_time")
        if norm_id(target) in foreign_targets:
            # Посторонняя правка обнаружена ранее — не продолжаем.
            raise WriterError("owner_review", "foreign_edit_detected")
        reference_time = applied_states.get(target, {}).get("last_edited_time") or trusted.get(
            "target_last_edited_time"
        )
        if reference_time and not time_eq(reference_time, actual_edited):
            raise WriterError("owner_review", "target_changed_since_plan")
        reference_sha = applied_states.get(target, {}).get("content_sha256") or trusted.get(
            "target_content_sha256"
        )
        if reference_sha:
            _, cur_sha, _texts = canonical_page_state(notion, target)
            if reference_sha != cur_sha:
                raise WriterError("owner_review", "target_content_changed")

    # Ограничение количества блоков одного запроса (F116/T20) —
    # ДО сохранения намерения и до отправки.
    if len(blocks) > 100:
        raise WriterError("execution_error", "append_children_limit")

    # F119: намерение записи — на диск ДО отправки (fsync FULL),
    # с контрольными данными достоверного восстановления (F139).
    if con is not None:
        row = journal_get(con, op_id) or {}
        row.update(
            {
                "op_id": op_id, "plan_id": plan["plan_id"], "type": op["type"],
                "source_id": op.get("source_id"), "target_id": op.get("target_id"),
                "content_sha256": op["content_sha256"], "state": "intent_saved",
                "detail": f"mode={mode}", "created_at": now_iso(),
                "expected_text_sha256": expected_text_sha,
                "expected_block_count": expected_count,
            }
        )
        journal_put(con, row)

    # Отправка изменяющего запроса (PATCH добавления / POST страницы).
    payload: dict = {}
    http_status: int | None = None
    send_error: Exception | None = None
    try:
        if op["type"] == "create_card":
            http_status, payload = notion.create_page(target, op["title"], blocks)
        else:
            http_status, payload = notion.append_children(target, blocks)
    except Exception as exc:  # транспортный сбой — результат неизвестен
        send_error = exc

    result_id = None
    if isinstance(payload, dict):
        if op["type"] == "create_card" and isinstance(payload.get("id"), str):
            result_id = payload["id"]
        elif isinstance(payload.get("results"), list) and payload["results"]:
            first = payload["results"][0]
            if isinstance(first, dict) and isinstance(first.get("id"), str):
                result_id = first["id"]
    sent_ok = send_error is None and http_status is not None and 200 <= http_status < 300
    if not sent_ok:
        result_id = None

    # F146: ЕДИНЫЙ механизм проверки результата — после успеха и после
    # ошибки; отсутствие при первом чтении не считается доказательством
    # неисполнения (verify_applied выполняет повторное чтение).
    verdict = verify_applied(notion, op, area, text, blocks, result_id, marker)
    if verdict == "applied":
        # F161: подтверждённое состояние карточки после записи.
        # Данные — из уже выполненной проверки (_record_applied, без
        # повторного обращения к Notion); для create_card — отдельное
        # чтение созданной страницы (result_id).
        recorded = _record_applied(
            notion, plan, op, old_texts, applied_states, foreign_targets
        )
        confirmed_page_id = None
        confirmed_page_last = None
        confirmed_page_sha = None
        if op["type"] in ("create_card", "append_card", "link_pages"):
            if op["type"] == "create_card":
                page_id = result_id
                if not isinstance(page_id, str) or not page_id:
                    _journal_state(
                        con, op, "owner_review", "confirmed_page_id_missing",
                        result_id=result_id, result_type="page",
                        expected_text_sha256=expected_text_sha,
                        expected_block_count=expected_count,
                    )
                    raise WriterError("owner_review", "confirmed_page_id_missing")
                try:
                    page_last, page_sha, page_texts = canonical_page_state(
                        notion, page_id
                    )
                except WriterError:
                    page_last, page_sha, page_texts = None, None, None
            else:
                page_id = op["target_id"]
                if recorded is not None:
                    page_last, page_sha, page_texts = recorded
                else:
                    page_last, page_sha, page_texts = None, None, None
            # Только состояние, соответствующее ожидаемому результату
            # собственной операции: наш маркер на месте, посторонних
            # изменений нет; иначе — остановка owner_review.
            if (
                page_last is None
                or page_sha is None
                or not isinstance(page_id, str)
                or not page_id
                or norm_id(page_id) in foreign_targets
                or not page_texts
                or page_texts[-1] != marker
            ):
                _journal_state(
                    con, op, "owner_review", "confirmed_state_unverified",
                    result_id=result_id,
                    result_type="page" if op["type"] == "create_card" else "block",
                    expected_text_sha256=expected_text_sha,
                    expected_block_count=expected_count,
                )
                raise WriterError("owner_review", "confirmed_state_unverified")
            confirmed_page_id = page_id
            confirmed_page_last = page_last
            confirmed_page_sha = page_sha
        _journal_state(
            con, op, "confirmed",
            "confirmed_by_readback" if sent_ok else "confirmed_after_send_error",
            result_id=result_id,
            result_type="page" if op["type"] == "create_card" else "block",
            expected_text_sha256=expected_text_sha,
            expected_block_count=expected_count,
            # F161: состояние карточки — в одной транзакции с confirmed.
            confirmed_page_id=confirmed_page_id,
            confirmed_page_last_edited_time=confirmed_page_last,
            confirmed_page_content_sha256=confirmed_page_sha,
        )
        return
    # Не доказано применение → uncertain (F146: не error, без
    # автоматического повтора; F119: состояние не перезаписывается).
    _journal_state(
        con, op, "uncertain",
        "send_result_unknown" if not sent_ok else "verification_inconclusive",
        expected_text_sha256=expected_text_sha,
        expected_block_count=expected_count,
    )
    raise WriterError("unconfirmed", "send_result_unknown")


def verify_applied(
    notion: Notion,
    op: dict,
    area: dict,
    text: str,
    blocks: list[dict],
    result_id: str | None,
    marker: str,
) -> str:
    """F131/F139/F146: единая достоверная проверка результата.

    Проверяет: тип результата, идентификатор, родителя, принадлежность
    области, содержимое (контрольная сумма), количество и порядок
    блоков, привязку источника, маркер. Отсутствие при ПЕРВОМ чтении
    не считается доказательством неисполнения — выполняется повторное
    чтение; при неопределённости возвращается 'unknown' (без слепого
    повтора со стороны вызывающего кода)."""
    want_texts = body_texts(blocks)
    want_sha = sha256_text("\n\n".join(want_texts))

    def read_tail() -> tuple[str, list[str]] | None:
        try:
            if op["type"] == "create_card" and result_id:
                page = fetch_page(notion, result_id)
                if page_parent_id(page) != norm_id(op["target_id"]):
                    return "mismatch", []
                children = notion.get_children_all(result_id)
            else:
                children = notion.get_children_all(op["target_id"])
            texts = [block_plain_text(b) for b in children]
            if len(texts) < len(want_texts):
                return "ok", texts
            return "ok", texts[-len(want_texts):]
        except WriterError:
            return None

    def matches(tail: list[str]) -> bool:
        if tail != want_texts:
            return False
        joined = "\n".join(tail)
        if marker not in joined:
            return False
        # Точное содержимое: контрольная сумма склейки блоков.
        if sha256_text("\n\n".join(tail)) != want_sha:
            return False
        if op["type"] == "create_card":
            binding = f"Источник: {op['source_id']}"
            if binding not in tail[0]:
                return False
        if op["type"] == "mark_processed":
            if "Обработано полностью" not in joined:
                return False
            if op.get("version_marker") and op["version_marker"] not in joined:
                return False
        return True

    first = read_tail()
    if first is None or first[0] == "mismatch":
        return "unknown"
    if matches(first[1]):
        return "applied"
    # F146: первое отсутствие — не доказательство; повторное чтение.
    time.sleep(0.2)
    second = read_tail()
    if second is None or second[0] == "mismatch":
        return "unknown"
    if matches(second[1]):
        return "applied"
    return "not_applied"


def _journal_state(
    con: sqlite3.Connection | None, op: dict, state: str, detail: str,
    result_id: str | None = None, result_type: str | None = None,
    expected_text_sha256: str | None = None,
    expected_block_count: int | None = None,
    confirmed_page_id: str | None = None,
    confirmed_page_last_edited_time: str | None = None,
    confirmed_page_content_sha256: str | None = None,
) -> None:
    if con is None:
        return
    row = journal_get(con, op["op_id"]) or {}
    row.update(
        {
            "op_id": op["op_id"],
            "plan_id": op.get("_plan_id") or row.get("plan_id") or "",
            "type": op["type"], "source_id": op.get("source_id"),
            "target_id": op.get("target_id"),
            "content_sha256": op["content_sha256"], "state": state,
            "detail": detail,
            "result_id": result_id if result_id is not None else row.get("result_id"),
            "result_type": result_type if result_type is not None else row.get("result_type"),
            "created_at": row.get("created_at") or now_iso(),
            "expected_text_sha256": expected_text_sha256
            or row.get("expected_text_sha256") or "",
            "expected_block_count": expected_block_count
            if expected_block_count is not None else (row.get("expected_block_count") or 0),
            # F161: подтверждённое состояние карточки — в одной
            # транзакции с состоянием confirmed (journal_put).
            "confirmed_page_id": confirmed_page_id
            if confirmed_page_id is not None else row.get("confirmed_page_id"),
            "confirmed_page_last_edited_time": confirmed_page_last_edited_time
            if confirmed_page_last_edited_time is not None
            else row.get("confirmed_page_last_edited_time"),
            "confirmed_page_content_sha256": confirmed_page_content_sha256
            if confirmed_page_content_sha256 is not None
            else row.get("confirmed_page_content_sha256"),
        }
    )
    journal_put(con, row)


def _record_applied(
    notion: Notion,
    plan: dict,
    op: dict,
    old_texts: list[str] | None,
    applied_states: dict,
    foreign_targets: set,
) -> None:
    """F140: после подтверждённой операции — повторное получение
    ФАКТИЧЕСКОГО состояния изменённой страницы (не now_iso); проверка,
    что изменения соответствуют собственной операции: старые блоки не
    тронуты. Посторонние правки не принимаются за результат собственной
    записи — цель помечается, следующая операция остановится."""
    target = op["target_id"]
    try:
        last_edited, content_sha, new_texts = canonical_page_state(notion, target)
    except WriterError:
        return None  # страница стала недоступной — сверка невозможна
    if old_texts is not None:
        head = new_texts[: len(old_texts)]
        if head != old_texts:
            # Старые блоки изменены посторонними → база «грязная».
            foreign_targets.add(norm_id(target))
    # Сохраняем новое подтверждённое время и сумму как базу следующих
    # операций этого плана.
    applied_states[target] = {
        "last_edited_time": last_edited,
        "content_sha256": content_sha,
    }
    # F161: данные уже выполненной проверки — без повторного обращения
    # к Notion передаются вызывающему коду для журнала confirmed.
    return last_edited, content_sha, new_texts


def find_card_by_binding(notion: Notion, area: dict, source_id: str) -> str | None:
    """F122: поиск карточки по НАШЕЙ обязательной привязке (исполнитель
    добавляет её сам; на тексте нейросети не полагаемся)."""
    binding = f"Источник: {norm_id(source_id)}"
    binding_alt = f"Источник: {source_id}"
    sources_id = area["_sections"]["sources"]
    children = notion.get_children_all(sources_id)
    for block in children:
        if not (isinstance(block, dict) and block.get("type") == "child_page"):
            continue
        page_id = block.get("id")
        if not isinstance(page_id, str):
            continue
        try:
            items = notion.get_children_all(page_id)
        except WriterError:
            raise WriterError("refused", "duplicate_check_read_failed")
        for item in items:
            text = block_plain_text(item)
            if binding in text or binding_alt in text:
                return page_id
    return None


# ---------------------------------------------------------------------------
# Восстановление журнала (F119/F129)


def _verify_journal_row(notion: Notion, area: dict, row: dict) -> str:
    """F139: достоверное восстановление по данным журнала.

    Проверяются: тип результата, идентификатор, родитель, принадлежность
    области, содержимое и контрольная сумма (expected_text_sha256),
    количество и порядок блоков (expected_block_count), привязка
    источника и маркер — соответствие первоначальному намерению.
    Возвращает 'applied' | 'not_applied' | 'unknown'."""
    expected_sha = row.get("expected_text_sha256") or ""
    count = int(row.get("expected_block_count") or 0)
    if not expected_sha or count <= 0:
        # Недостаточно данных для достоверного подтверждения (строка
        # старой схемы) — восстановление невозможно → неопределённость.
        return "unknown"
    marker = marker_for(row["op_id"])
    target = row.get("target_id")
    result_id = row.get("result_id")
    result_type = row.get("result_type")
    try:
        if row.get("type") == "create_card":
            # F129: страница получается методом pages; тип обязан
            # соответствовать ожидаемой операции.
            if result_type != "page" or not result_id:
                return "unknown"
            page = fetch_page(notion, result_id)
            if page_parent_id(page) != norm_id(target):
                return "unknown"
            children = notion.get_children_all(result_id)
        else:
            if result_type == "block" and result_id:
                status, _blk = notion.get_block(result_id)
                if status != 200:
                    return "unknown"
            verify_page_in_area(
                notion, area, target,
                "card" if row.get("type") in ("append_card", "mark_processed", "link_pages")
                else "target_write",
                None,
            )
            children = notion.get_children_all(target)
    except WriterError:
        return "unknown"
    texts = [block_plain_text(b) for b in children]
    if len(texts) < count:
        return "not_applied"
    tail = texts[-count:]
    if sha256_text("\n\n".join(tail)) != expected_sha:
        return "not_applied"
    joined = "\n".join(tail)
    if marker not in joined:
        return "not_applied"
    if row.get("type") == "create_card" and row.get("source_id"):
        if f"Источник: {row['source_id']}" not in tail[0]:
            return "not_applied"
    if row.get("type") == "mark_processed":
        if "Обработано полностью" not in joined:
            return "not_applied"
    return "applied"


def recover_pending(
    con: sqlite3.Connection, notion: Notion, area: dict
) -> int:
    """F119/F139: повтор после неопределённого результата — всегда
    предварительное достоверное чтение Notion; подтверждённое повторно
    не записывается; неоднозначное → owner_review (слепой повтор
    запрещён). Возвращает число операций, требующих проверки владельцем."""
    rows = con.execute(
        "SELECT op_id FROM ops WHERE state IN ('intent_saved','sent','uncertain')"
    ).fetchall()
    review = 0
    for (op_id,) in rows:
        row = journal_get(con, op_id)
        if row is None:
            continue
        verdict = _verify_journal_row(notion, area, row)
        if verdict == "applied":
            row["state"] = "confirmed"
            row["detail"] = "recovered_result_found"
            journal_put(con, row)
        else:
            # not_applied/unknown: достоверно не восстановлено —
            # остановка обработки до решения владельца (F139).
            row["state"] = "owner_review"
            row["detail"] = (
                "recovery_result_ambiguous" if verdict == "unknown"
                else "recovery_not_applied_requires_review"
            )
            journal_put(con, row)
            review += 1
    return review


# ---------------------------------------------------------------------------
# Блокировка


_LOCK_HOLDER = {"pid": None, "depth": 0, "fd": None}


def acquire_lock() -> int:
    """F145: общая flock-блокировка критических действий; реентерабельна
    для того же процесса (вложенные вызовы не вызывают самоблокировку)."""
    if (
        _LOCK_HOLDER["depth"] > 0
        and _LOCK_HOLDER["pid"] == os.getpid()
        and _LOCK_HOLDER["fd"] is not None
    ):
        _LOCK_HOLDER["depth"] += 1
        return int(_LOCK_HOLDER["fd"])
    try:
        st = os.lstat(LOCK_PATH)
    except OSError:
        raise WriterError("execution_error", "lock_file_missing")
    if not stat.S_ISREG(st.st_mode) or stat.S_ISLNK(st.st_mode):
        raise WriterError("execution_error", "lock_file_not_regular")
    try:
        fd = os.open(str(LOCK_PATH), os.O_RDWR | getattr(os, "O_NOFOLLOW", 0))
    except OSError:
        raise WriterError("execution_error", "lock_open_failed")
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(fd)
        raise WriterError("execution_error", "lock_busy")
    _LOCK_HOLDER.update(pid=os.getpid(), depth=1, fd=fd)
    return fd


def release_lock(fd: int) -> None:
    if _LOCK_HOLDER["depth"] > 1 and _LOCK_HOLDER["fd"] == fd:
        _LOCK_HOLDER["depth"] -= 1
        return
    try:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)
    except OSError:
        pass
    _LOCK_HOLDER.update(pid=None, depth=0, fd=None)


# ---------------------------------------------------------------------------
# CLI


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="LLM Wiki safe writer (F102/№12.5)")
    parser.add_argument(
        "--mode",
        choices=["plan", "validate", "dry-run", "apply-test", "apply",
                 "journal-init", "journal-backup", "journal-restore",
                 "journal-complete-recovery", "journal-upgrade"],
        required=True,
    )
    parser.add_argument("--plan", help="путь к JSON плана")
    parser.add_argument(
        "--prior-plan",
        help="Подтверждённый первоначальный план обработки",
    )
    parser.add_argument("--from-file", help="черновик плана от модели (plan)")
    parser.add_argument("--out", help="куда сохранить нормализованный план")
    parser.add_argument(
        "--area", choices=["work", "test"], default=None,
        help="область; apply-test принудительно test (F117)",
    )
    parser.add_argument("--backup-to", help="файл назначения journal-backup")
    parser.add_argument("--restore-from", help="снимок проекта или внешний journal/*.db с .db.sha256")
    args = parser.parse_args(argv)
    needs_plan = {"validate", "dry-run", "apply-test", "apply"}
    if args.mode in needs_plan and not args.plan:
        parser.error("--plan обязателен для режима " + args.mode)
    if args.prior_plan and args.mode != "apply":
        parser.error("--prior-plan допустим только в режиме apply")
    if args.mode == "plan" and args.from_file and not args.out:
        parser.error("--out обязателен при --from-file")
    if args.mode == "journal-backup" and not args.backup_to:
        parser.error("--backup-to обязателен")
    if args.mode == "journal-restore" and not args.restore_from:
        parser.error("--restore-from обязателен")
    return args


def resolve_area_for_mode(args: argparse.Namespace) -> str:
    """F117/F141: жёсткое разделение режимов и областей —
    apply только work, apply-test только test; несовместимые
    сочетания запрещены."""
    if args.mode == "apply-test":
        if args.area not in (None, "test"):
            raise WriterError("refused", "apply_test_requires_test_area")
        return "test"
    if args.mode == "apply":
        if args.area not in (None, "work"):
            raise WriterError("refused", "apply_requires_work_area")
        return "work"
    return args.area or "work"


def safe_output_path(path_str: str, allowed_dir: Path, must_exist: bool = False) -> Path:
    """F148: безопасное имя/путь файловой операции.

    Канонический путь обязан лежать внутри allowed_dir; абсолютные
    пути вне allowed_dir, '..', выход за пределы, существующий файл
    (перезапись) и записи через символическую ссылку запрещены."""
    path = Path(path_str)
    allowed = allowed_dir.resolve()
    target = (PROJECT / path).resolve() if not path.is_absolute() else path.resolve()
    try:
        target.relative_to(allowed)
    except ValueError:
        raise WriterError("refused", "path_outside_allowed_dir")
    if must_exist:
        if not target.is_file() or target.is_symlink():
            raise WriterError("refused", "path_not_regular_file")
        return target
    if os.path.lexists(target):
        # Перезапись без разрешения и запись через симлинк запрещены.
        raise WriterError("refused", "path_exists_overwrite_forbidden")
    return target


def safe_journal_snapshot_path(path_str: str) -> Path:
    """№12.7.1/F153: путь снимка журнала операций.

    Снимки автоматической записи хранятся ТОЛЬКО на утверждённом
    внешнем диске (Backups/LLM-Wiki-Notion/journal/): иной абсолютный
    путь отклоняется — запись на системный диск по этому адресу
    невозможна; при отсутствии диска каталог недоступен и операция
    завершается отказом. Существующий снимок не перезаписывается.
    Относительные пути — прежний режим внутри проекта (F148).
    """
    path = Path(path_str)
    if not path.is_absolute():
        return safe_output_path(path_str, PROJECT)
    resolved = path.resolve()
    allowed_root: Path | None = None
    for mount in BACKUP_MOUNT_ALLOWED:
        root = Path(mount) / BACKUP_REL
        try:
            resolved.relative_to(root.resolve())
        except (OSError, ValueError):
            continue
        allowed_root = root
        break
    if allowed_root is None:
        raise WriterError("refused", "journal_snapshot_path_not_allowed")
    if resolved.parent != (allowed_root / "journal").resolve():
        raise WriterError("refused", "journal_snapshot_dir_not_allowed")
    if resolved.exists() or resolved.is_symlink():
        raise WriterError("refused", "journal_snapshot_exists")
    # №12.7.7/F164: фактическое подключение диска — до создания
    # каталогов и открытия файла SQLite; при отсутствии диска ничего
    # не создаётся.
    mount = verify_backup_mount()
    expected = (mount / BACKUP_REL / "journal").resolve()

    if resolved.parent != expected:
        raise WriterError(
            "refused",
            "journal_snapshot_mount_mismatch",
        )
    # Символические ссылки каталогов внутри диска (journal и его
    # родители) на другую файловую систему запрещены.
    cursor = Path(mount) / BACKUP_REL
    if cursor.is_symlink():
        raise WriterError("refused", "journal_path_symlink")
    for part in ("journal",):
        cursor = cursor / part
        if cursor.is_symlink():
            raise WriterError("refused", "journal_path_symlink")
    return resolved


def _assert_area_physical_separation(work_area: dict, test_area: dict) -> None:
    """F141: физическое различие рабочей и испытательной областей."""
    pairs = [
        ("token_file", work_area.get("_token_path"), test_area.get("_token_path")),
        ("journal_db", work_area.get("journal_db"), test_area.get("journal_db")),
        ("plans_dir", work_area.get("plans_dir"), test_area.get("plans_dir")),
        ("root_page", work_area.get("_root"), test_area.get("_root")),
    ]
    for key, w, t in pairs:
        if w == t:
            raise WriterError("refused", "area_config_overlap:" + key)
    for sec in SECTION_REQUIRED:
        if work_area["_sections"].get(sec) == test_area["_sections"].get(sec):
            raise WriterError("refused", "area_config_overlap:section_" + sec)
    # Корни и разделы областей не должны пересекаться идентификаторами.
    work_ids = {work_area["_root"], *work_area["_sections"].values()}
    test_ids = {test_area["_root"], *test_area["_sections"].values()}
    if work_ids & test_ids:
        raise WriterError("refused", "area_config_overlap:ids")


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    summary = {
        "event": "llm_wiki_writer",
        "mode": None,
        "area": None,
        "status": None,
        "detail": None,
        "plan_id": None,
        "ops_total": 0,
        "ops_ok": 0,
        "ops_failed": 0,
        "ops_simulated": 0,
        "ops_skipped_confirmed": 0,
        "ops_not_executed": 0,
        "owner_review": 0,
        "exit_code": None,
        "started_at": now_iso(),
    }
    lock_fd: int | None = None
    con = None
    status, detail = "execution_error", "internal"
    try:
        summary["mode"] = args.mode
        area_name = resolve_area_for_mode(args)
        summary["area"] = area_name

        if args.mode in (
            "journal-init", "journal-backup", "journal-restore",
            "journal-complete-recovery", "journal-upgrade",
        ):
            area = load_area(area_name)
            # F145: общая блокировка покрывает инициализацию,
            # резервирование, восстановление и проверку незавершённого.
            lock_fd = acquire_lock()
            if args.mode == "journal-init":
                init_journal(area)
                status, detail = "success", "journal_initialized"
            elif args.mode == "journal-backup":
                target = safe_journal_snapshot_path(args.backup_to)
                backup_journal(area, target)
                status, detail = "success", "journal_backup_created"
            elif args.mode == "journal-restore":
                restore_journal(area, Path(args.restore_from))
                status, detail = "success", "journal_restored_recovery_required"
            elif args.mode == "journal-upgrade":
                # F161: явная команда обновления структуры — только под
                # общей блокировкой и ПОСЛЕ успешного резервирования
                # журнала; старые записи сохраняются.
                mount = verify_backup_mount()
                stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
                snap_target = safe_journal_snapshot_path(
                    str(
                        mount / BACKUP_REL / "journal"
                        / f"operations-upgrade-{stamp}.db"
                    )
                )
                backup_journal(area, snap_target)
                con_up = open_journal(area)
                try:
                    upgrade_journal_schema(con_up)
                finally:
                    con_up.close()
                summary["journal_snapshot"] = str(snap_target)
                status, detail = "success", "journal_schema_upgraded"
            else:
                status, detail = _complete_recovery(area)
        else:
            area = load_area(area_name)
            mirror = load_mirror_ids() if area["mirror_allowed"] else None
            # F117: для испытательной области рабочее зеркало — только
            # deny-list (позитивным подтверждением быть не может).
            work_mirror = load_mirror_ids()

            if args.mode == "plan":
                # №12.7.1/F158: критическая операция (чтение Notion
                # и запись файла плана) — под общей блокировкой.
                lock_fd = acquire_lock()
                draft = load_draft(args.from_file) if args.from_file else plan_from_model()
                # F135: черновик нейросети не может содержать trusted.
                if isinstance(draft, dict) and "trusted" in draft:
                    raise WriterError("invalid", "trusted_in_draft")
                normalized, errors = validate_plan(draft)
                if errors:
                    raise WriterError("invalid", "plan_invalid:" + errors[0][:80])
                # F111: состояния источников — от контроллера, при
                # доступности подключения; без него план — недоверенный.
                state_confirmed = _try_with_notion(area, normalized, mirror)
                # F148: имя файла — только от контроллера; безопасный путь.
                if args.out:
                    out_path = safe_output_path(args.out, area_plans_dir(area).resolve())
                else:
                    out_path = area_plans_dir(area) / (normalized["plan_id"] + ".plan.json")
                area_plans_dir(area).mkdir(parents=True, exist_ok=True, mode=0o700)
                try:
                    os.chmod(area_plans_dir(area), 0o700)
                except OSError:
                    pass
                out_path.write_text(
                    json.dumps(normalized, ensure_ascii=False, indent=1),
                    encoding="utf-8",
                )
                os.chmod(out_path, 0o600)
                summary["plan_id"] = normalized["plan_id"]
                summary["ops_total"] = len(normalized["operations"])
                if state_confirmed:
                    status, detail = "success", "plan_created"
                else:
                    status, detail = "unconfirmed", "plan_source_state_unconfirmed"

            elif args.mode == "validate":
                draft = load_draft(args.plan)
                normalized, errors = validate_plan(draft)
                if errors:
                    raise WriterError("invalid", "plan_invalid:" + errors[0][:80])
                summary["plan_id"] = normalized["plan_id"]
                summary["ops_total"] = len(normalized["operations"])
                if isinstance(normalized.get("trusted"), dict) and normalized["trusted"]:
                    # F135/F136: подтверждённый план — целостность trusted
                    # уже проверена валидатором; первоначальные состояния
                    # НЕ подменяются текущими.
                    status, detail = "success", "plan_valid"
                else:
                    # Черновик: подтверждение состояний — от контроллера.
                    state_confirmed = _try_with_notion(area, normalized, mirror)
                    if state_confirmed:
                        status, detail = "success", "plan_valid"
                    else:
                        status, detail = "unconfirmed", "plan_source_state_unconfirmed"

            elif args.mode == "dry-run":
                # F127: без токенов и сетевых клиентов.
                draft = load_draft(args.plan)
                normalized, errors = validate_plan(draft)
                if errors:
                    raise WriterError("invalid", "plan_invalid:" + errors[0][:80])
                summary["plan_id"] = normalized["plan_id"]
                try:
                    con = open_journal(area)
                except WriterError:
                    con = None
                result = execute_plan(
                    normalized, "dry-run", True, area, mirror, con, None
                )
                summary.update(
                    {
                        "ops_total": result["total"],
                        "ops_simulated": result["simulated"],
                        "ops_failed": result["failed"],
                        "owner_review": result["review"],
                        "ops_skipped_confirmed": result.get("skipped_confirmed", 0),
                    }
                )
                if result["status"] == "success":
                    # F127: успешная имитация без сети не является
                    # доказательством работоспособности реальной записи.
                    status, detail = "unconfirmed", "dry_run_insufficient_data"
                else:
                    status, detail = result["status"], result["detail"]

            elif args.mode == "apply-test":
                # F117/F141: тестовая конфигурация обязательна и
                # физически независима от рабочей.
                if area.get("no_overlap_confirmed") is not True:
                    raise WriterError("refused", "test_overlap_not_confirmed")
                if area.get("mirror_allowed"):
                    raise WriterError("refused", "test_area_must_not_use_mirror")
                work_area = load_area("work")
                _assert_area_physical_separation(work_area, area)
                token = load_token(area)
                notion = Notion(token)
                verify_integration(notion, area)
                _assert_no_work_overlap(notion, area, work_mirror)
                result = _run_apply(args, area, notion, mirror=None)
                _merge_result(summary, result)
                status, detail = result["status"], result["detail"]

            else:  # apply
                if not APPLY_FLAG.is_file():
                    raise WriterError("refused", "apply_disabled_pending_12_6")
                token = load_token(area)
                notion = Notion(token)
                verify_integration(notion, area)
                result = _run_apply(args, area, notion, mirror=mirror)
                _merge_result(summary, result)
                status, detail = result["status"], result["detail"]

    except WriterError as exc:
        status, detail = exc.status, exc.detail
    except SystemExit:
        raise
    except BaseException as exc:  # noqa: BLE001
        status, detail = "execution_error", "internal_" + type(exc).__name__
    finally:
        if lock_fd is not None:
            release_lock(lock_fd)
        if con is not None:
            try:
                con.close()
            except sqlite3.Error:
                pass
        summary["status"] = status
        summary["detail"] = detail
        summary["exit_code"] = EXIT_CODES.get(status, 2)
        print(json.dumps(summary, ensure_ascii=False, separators=(",", ":")))
    return EXIT_CODES.get(status, 2)


def _try_with_notion(area: dict, plan: dict, mirror: set[str] | None) -> bool:
    """F111: попытка подтвердить состояния через подключение записи.
    Токен читается только здесь; при его отсутствии — False (unconfirmed)."""
    try:
        token = load_token(area)
    except WriterError:
        return False
    notion = Notion(token)
    try:
        confirm_plan_states(notion, area, plan, mirror)
        return True
    except WriterError:
        return False


def _assert_no_work_overlap(notion: Notion, area: dict, work_mirror: set[str] | None) -> None:
    """F117: явное подтверждение отсутствия пересечения областей."""
    if work_mirror is None:
        raise WriterError("refused", "work_mirror_unavailable_for_overlap_check")
    test_root = area["_root"]
    if norm_id(test_root) in work_mirror:
        raise WriterError("refused", "test_root_in_work_area")
    # Корень испытательной области не должен иметь рабочих предков.
    page = fetch_page(notion, test_root)
    seen = set()
    current_id = norm_id(test_root)
    for _ in range(16):
        if current_id in seen:
            break
        seen.add(current_id)
        if current_id in work_mirror and current_id != norm_id(test_root):
            raise WriterError("refused", "test_area_overlaps_work")
        parent = page_parent_id(page)
        if parent is None:
            break
        if parent in work_mirror:
            raise WriterError("refused", "test_area_overlaps_work")
        page = fetch_page(notion, parent)
        current_id = parent


def _merge_result(summary: dict, result: dict) -> None:
    summary["plan_id"] = summary.get("plan_id") or result.get("plan_id")
    summary["ops_total"] = result.get("total", 0)
    summary["ops_ok"] = result.get("ok", 0)
    summary["ops_failed"] = result.get("failed", 0)
    summary["ops_simulated"] = result.get("simulated", 0)
    summary["ops_skipped_confirmed"] = result.get("skipped_confirmed", 0)
    summary["ops_not_executed"] = result.get("not_executed", 0)
    summary["owner_review"] = result.get("review", 0)
    if "operations" in result:
        summary["operations"] = result["operations"]

    if "materials_ready" in result:
        summary["materials_ready"] = result["materials_ready"]


def _run_apply(
    args: argparse.Namespace, area: dict, notion: Notion,
    mirror: set[str] | None,
) -> dict:
    # №12.7/этап 3: любая запись — только в режиме auto, который
    # включает исключительно владелец в конфигурации области.
    # Semi-auto (по умолчанию) — запись запрещена, готовятся предложения.
    if area.get("automation_mode", "semi-auto") != "auto":
        raise WriterError("refused", "automation_mode_semi_auto")
    draft = load_draft(args.plan)
    normalized, errors = validate_plan(draft)
    if errors:
        raise WriterError("invalid", "plan_invalid:" + errors[0][:80])
    # F136: первоначальные trusted-состояния НЕ заменяются текущими —
    # исполнение идёт строго по сохранённому подтверждённому плану.
    if not isinstance(normalized.get("trusted"), dict) or not normalized["trusted"]:
        raise WriterError("refused", "plan_not_confirmed")
    summary_plan = normalized

    lock_fd = acquire_lock()
    con = open_journal(area)
    try:
        # F161: журнал обязан содержать колонки confirmed_page_* —
        # иначе запись останавливается до явного journal-upgrade.
        require_confirmed_columns(con)
        # №12.7.12: связь отметки обработки с первоначальным планом.
        # Результат проверки — подтверждённые карточки для последующих
        # проверок (check_backup_ready) до добавления отметки.
        confirmed_targets: dict[str, dict] = {}
        if args.prior_plan:
            prior = load_draft(args.prior_plan)
            prior_norm, prior_errors = validate_plan(prior)
            if prior_errors or prior_norm is None:
                raise WriterError("owner_review", "prior_plan_invalid")
            # Контрольная сумма первоначального плана совпадает; area
            # включена в расчёт — оба плана одной рабочей области.
            if plan_integrity(prior_norm, area) != prior_norm.get("_integrity"):
                raise WriterError("owner_review", "prior_plan_integrity_mismatch")
            if plan_integrity(summary_plan, area) != summary_plan.get("_integrity"):
                raise WriterError("owner_review", "current_plan_integrity_mismatch")
            # Второй план — исключительно mark_processed; первоначальный —
            # без mark_processed.
            for op in summary_plan["operations"]:
                if op.get("type") != "mark_processed":
                    raise WriterError("owner_review", "current_plan_not_mark_only")
            for op in prior_norm["operations"]:
                if op.get("type") == "mark_processed":
                    raise WriterError("owner_review", "prior_plan_contains_mark")
            prior_by_source: dict[str, list[dict]] = {}
            for pop in prior_norm["operations"]:
                src = pop.get("source_id")
                if src:
                    prior_by_source.setdefault(str(src), []).append(pop)
            mark_trusted = summary_plan.get("trusted") or {}
            prior_trusted = prior_norm.get("trusted") or {}
            for mark_op in summary_plan["operations"]:
                src = str(mark_op.get("source_id") or "")
                if not src:
                    raise WriterError("owner_review", "mark_source_missing")
                ops_src = prior_by_source.get(src)
                if not ops_src:
                    raise WriterError("owner_review", "mark_source_not_in_prior")
                card = norm_id(str(mark_op.get("target_id") or ""))
                if not card:
                    raise WriterError("owner_review", "mark_card_missing")
                mark_entry = mark_trusted.get(mark_op.get("op_id")) or {}
                mark_src_time = mark_entry.get("source_last_edited_time")
                mark_src_sha = mark_entry.get("source_content_sha256")
                if not isinstance(mark_src_time, str) or not isinstance(
                    mark_src_sha, str
                ):
                    raise WriterError("owner_review", "mark_source_state_missing")
                matched_row = None
                matched_pop = None
                for pop in ops_src:
                    row = journal_get(con, str(pop.get("op_id") or ""))
                    # Все операции материала подтверждены журналом.
                    if row is None or row.get("state") != "confirmed":
                        raise WriterError(
                            "owner_review", "mark_source_ops_unconfirmed"
                        )
                    # Идентификатор источника журнала совпадает.
                    if norm_id(str(row.get("source_id") or "")) != norm_id(src):
                        raise WriterError(
                            "owner_review", "mark_source_journal_mismatch"
                        )
                    # Версия и контрольная сумма источника совпадают
                    # в обоих планах для каждой операции материала.
                    pop_entry = prior_trusted.get(pop.get("op_id")) or {}
                    if (
                        pop_entry.get("source_last_edited_time") != mark_src_time
                        or pop_entry.get("source_content_sha256") != mark_src_sha
                    ):
                        raise WriterError(
                            "owner_review", "mark_source_state_mismatch"
                        )
                    if pop.get("type") not in (
                        "create_card", "append_card", "link_pages"
                    ):
                        continue
                    # Идентификатор карточки — подтверждённые данные журнала.
                    confirmed_id = norm_id(str(row.get("confirmed_page_id") or ""))
                    if confirmed_id and confirmed_id == card:
                        matched_row = row
                        matched_pop = pop
                if matched_row is None or matched_pop is None:
                    raise WriterError("owner_review", "mark_card_not_confirmed")
                page_time = matched_row.get("confirmed_page_last_edited_time")
                page_sha = matched_row.get("confirmed_page_content_sha256")
                if not isinstance(page_time, str) or not isinstance(
                    page_sha, str
                ):
                    raise WriterError(
                        "owner_review", "mark_card_state_unconfirmed"
                    )
                # №12.7.13: тип операции, первоначальный план и состояние
                # до записи — для исключений проверки резервной копии.
                pop_entry = prior_trusted.get(matched_pop.get("op_id")) or {}
                if card in confirmed_targets:
                    raise WriterError("owner_review", "duplicate_mark_target")
                confirmed_targets[card] = {
                    "source_id": src,
                    "last_edited_time": page_time,
                    "content_sha256": page_sha,
                    "op_type": matched_pop.get("type"),
                    "prior_plan_id": prior_norm.get("plan_id"),
                    "prior_op_id": matched_pop.get("op_id"),
                    "before_last_edited_time": pop_entry.get(
                        "target_last_edited_time"
                    ),
                    "before_content_sha256": pop_entry.get(
                        "target_content_sha256"
                    ),
                }
        # F114/F121: проверка резервной копии — только для рабочей области.
        if area["area"] == "work":
            objects: list[dict] = []
            times: dict[str, str] = {}
            for op in summary_plan["operations"]:
                entry = summary_plan["trusted"].get(op["op_id"], {})
                if op["source_id"]:
                    objects.append({
                        "kind": "page", "id": op["source_id"],
                        "expected_sha": entry.get("source_content_sha256"),
                    })
                    if entry.get("source_last_edited_time"):
                        times[norm_id(op["source_id"])] = entry["source_last_edited_time"]
                objects.append({
                    "kind": "page", "id": op["target_id"],
                    "mark_target": op["type"] == "mark_processed",
                    "expected_sha": entry.get("target_content_sha256"),
                })
                if entry.get("target_last_edited_time"):
                    times[norm_id(op["target_id"])] = entry["target_last_edited_time"]
            # №12.7.13: фактическое состояние подтверждённых карточек и
            # принадлежность источнику/первому циклу обработки — через
            # журнал; при недостаточности доказательств — owner_review.
            for card, saved in confirmed_targets.items():
                try:
                    actual_time, actual_sha, _texts = canonical_page_state(
                        notion, card
                    )
                except WriterError:
                    raise WriterError(
                        "owner_review", "confirmed_target_unreadable"
                    )
                if (
                    not time_eq(actual_time, saved["last_edited_time"])
                    or actual_sha != saved["content_sha256"]
                ):
                    raise WriterError(
                        "owner_review", "confirmed_target_changed"
                    )
                row = journal_get(con, str(saved.get("prior_op_id") or ""))
                if (
                    row is None
                    or row.get("state") != "confirmed"
                    or norm_id(str(row.get("confirmed_page_id") or "")) != card
                    or norm_id(str(row.get("source_id") or ""))
                    != norm_id(str(saved.get("source_id") or ""))
                    or row.get("plan_id") != saved.get("prior_plan_id")
                ):
                    raise WriterError(
                        "owner_review",
                        "confirmed_target_origin_unconfirmed",
                    )
                saved["journal_verified"] = True
            check_backup_ready(
                objects,
                times,
                confirmed_targets=confirmed_targets,
            )
        result = execute_plan(
            summary_plan, args.mode, False, area, mirror, con, notion
        )
        result["plan_id"] = summary_plan["plan_id"]
    finally:
        con.close()
        release_lock(lock_fd)
    return result


def _collect_area_markers(notion: Notion, area: dict) -> tuple[set[str], int]:
    """№12.7.1/F155: полный обход разрешённой области записи.

    Корень, разделы и все вложенные страницы (child_page), а также
    вложенные блоки с has_children — с пагинацией (get_children_all).
    Возвращает все найденные маркеры [op:…] и число просмотренных
    страниц. Лимиты глубины и числа объектов: превышение — отказ
    (неполная сверка не считается успешной).
    """
    found: set[str] = set()
    pages_seen: set[str] = set()
    blocks_seen: set[str] = set()
    page_queue: list[tuple[str, int]] = [(area["_root"], 0)]
    block_queue: list[tuple[str, int]] = []
    max_pages, max_blocks, max_depth = 3000, 20000, 24

    def scan(blocks: list[dict], depth: int) -> None:
        for block in blocks:
            if not isinstance(block, dict):
                raise WriterError("refused", "recovery_bad_block")
            for token_m in re.findall(
                r"\[op:(op_[0-9a-f]+)\]", block_plain_text(block)
            ):
                found.add(token_m)
            if block.get("type") == "child_page" and isinstance(
                block.get("id"), str
            ):
                page_queue.append((block["id"], depth + 1))
            elif block.get("has_children") is True and isinstance(
                block.get("id"), str
            ):
                block_queue.append((block["id"], depth + 1))

    while page_queue or block_queue:
        while page_queue:
            page_id, depth = page_queue.pop(0)
            norm = norm_id(page_id)
            if norm in pages_seen:
                continue
            if depth > max_depth:
                raise WriterError("refused", "recovery_area_depth_exceeded")
            if len(pages_seen) >= max_pages:
                raise WriterError("refused", "recovery_area_too_large")
            pages_seen.add(norm)
            try:
                children = notion.get_children_all(norm)
            except WriterError as exc:
                raise WriterError(
                    "refused", "recovery_external_check_failed:" + exc.detail
                )
            scan(children, depth)

        while block_queue:
            block_id, depth = block_queue.pop(0)
            norm = norm_id(block_id)
            if norm in blocks_seen or norm in pages_seen:
                continue
            if depth > max_depth:
                raise WriterError("refused", "recovery_area_depth_exceeded")
            if len(blocks_seen) >= max_blocks:
                raise WriterError("refused", "recovery_area_too_large")
            blocks_seen.add(norm)
            try:
                children = notion.get_children_all(norm)
            except WriterError as exc:
                raise WriterError(
                    "refused", "recovery_external_check_failed:" + exc.detail
                )
            scan(children, depth)

    return found, len(pages_seen)


def _complete_recovery(area: dict) -> tuple[str, str]:
    """F139/F155: завершение восстановления журнала.

    Снятие recovery_required возможно только после ПОЛНОЙ внешней сверки:
    (1) отсутствия незавершённых операций в журнале; (2) полного обхода
    разрешённой области — не только страниц, известных журналу: после
    восстановления старого снимка в Notion могут быть страницы и
    карточки, созданные после снимка; (3) сопоставления маркеров
    [op:…] с журналом в обе стороны: неизвестный маркер — потеря
    записей; подтверждённая операция без маркера — неоднозначность,
    автоматическое продолжение запрещено. Отсутствие маркера само по
    себе не доказывает отсутствие записи — требуется полнота обхода.
    Пустого журнала недостаточно."""
    con = open_journal(area)
    try:
        pending = con.execute(
            "SELECT count(*) FROM ops WHERE state IN"
            " ('intent_saved','sent','uncertain')"
        ).fetchone()[0]
        if pending:
            raise WriterError("refused", "recovery_pending_exists")
        # Внешняя сверка требует подключения записи (токен области).
        token = load_token(area)
        notion = Notion(token)
        known_ids = {row[0] for row in con.execute("SELECT op_id FROM ops")}
        confirmed_ids = {
            row[0] for row in con.execute(
                "SELECT op_id FROM ops WHERE state='confirmed'"
            )
        }
        found, pages_checked = _collect_area_markers(notion, area)
        if pages_checked < 1:
            raise WriterError("refused", "recovery_area_unreadable")
        # (а) Маркер записи, которой нет в восстановленном журнале.
        unknown = sorted(found - known_ids)
        if unknown:
            raise WriterError("refused", "recovery_loss_detected:" + unknown[0][:12])
        # (б) Подтверждённые операции должны существовать фактически;
        # не найденный маркер — неоднозначность, флаг не снимается.
        missing = sorted(confirmed_ids - found)
        if missing:
            raise WriterError(
                "refused", "recovery_unverified_missing:" + missing[0][:12]
            )
        journal_meta_set(con, "recovery_required", "0")
        journal_meta_set(con, "recovery_verified_at", now_iso())
        journal_meta_set(con, "recovery_pages_checked", str(pages_checked))
    finally:
        con.close()
    return "success", "recovery_verified"


if __name__ == "__main__":
    sys.exit(main())