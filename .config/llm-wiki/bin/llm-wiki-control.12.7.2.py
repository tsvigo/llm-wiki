#!/usr/bin/python3
# LLM Wiki — контроллер автоматизаций 02:00 и вс 03:00 (задание №12.2).
# Только Python 3 и стандартная библиотека. Не печатает текст модели,
# содержимое Wiki и секреты; в stdout выводится одна безопасная JSON-строка.
from __future__ import annotations

import argparse
import datetime as dt
import fcntl
import hashlib
import json
import os
import re
import signal
import sqlite3
import stat
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from pathlib import Path
from zoneinfo import ZoneInfo

PROJECT = Path(__file__).resolve().parents[3]
LOCK_PATH = PROJECT / ".config" / "llm-wiki" / "backup.lock"
PROMPTS_DIR = PROJECT / ".config" / "llm-wiki" / "prompts"
NOTCRAWL_DIR = PROJECT / ".data" / "notcrawl"
ACTIVE_PATH = NOTCRAWL_DIR / "ACTIVE"
VERSIONS_DIR = NOTCRAWL_DIR / "versions"
OC2 = "/home/v/.local/bin/oc2"

# №12.7.1/F150: исполнитель записи — отдельный процесс.
WRITER_PATH = PROJECT / ".config" / "llm-wiki" / "bin" / "llm-wiki-writer.py"
AREA_WORK_CONFIG = PROJECT / ".config" / "llm-wiki" / "writer" / "area-work.json"
PLANS_DIR = PROJECT / ".config" / "llm-wiki" / "writer" / "plans" / "work"
# №12.7.1/F153: снимки журнала — только внешний диск Pagesafe.
JOURNAL_SNAPSHOT_DIR = Path(
    "/media/v/2TB-VNESHNIY/Backups/LLM-Wiki-Notion/journal"
)
WRITER_TIMEOUT_SEC = 600.0

INBOX_ID = "43d758d9fc1481aa9bceefdbd12be7b8"
SOURCES_ID = "43d758d9fc14812eb76bf94ec40e88b3"

AGENT_ID = "llm-wiki-automation"
MODELS_DEV_URL = "https://models.dev/api.json"
LOCAL_CONFIG_PATH = PROJECT / ".config" / "llm-wiki" / "opencode-local.json"
LOCAL_SERVER_MODEL_ID = "/home/v/models/Qwen3.6-35B-A3B-Q5_K_M.gguf"
LOCAL_HEALTH_URL = "http://127.0.0.1:8081/health"
LOCAL_MODELS_URL = "http://127.0.0.1:8081/v1/models"
LOCAL_CONFIG_MAX_BYTES = 65536
LOCAL_MIN_MEM_MB_DEFAULT = 1024
# F107: по умолчанию — локальная Qwen; DeepSeek Free только по явному
# выбору владельца (--backend deepseek-free или LLM_WIKI_BACKEND).
DEFAULT_BACKEND = "local"

# F105: управление экземпляром llama-server штатной user-службой.
QWEN_UNIT = "llm-wiki-qwen.service"
# Замерено в №12.3: загрузка 151 с; запас ~2,4 раза.
QWEN_LOAD_BUDGET_SEC = 360.0
QWEN_STOP_BUDGET_SEC = 60.0
QWEN_READY_POLL_SEC = 3.0
# Пороги запуска при недоступном сервере (§2 п.6–8 задания №12.4).
QWEN_MIN_VRAM_FREE_MB = 14000
QWEN_MAX_GPU_UTIL_PCT = 95
# F103: максимум попыток на задание, включая первоначальную.
MAX_ATTEMPTS = 3
RETRY_STATUSES = {
    "model_unavailable",
    "notion_unavailable",
    "timeout",
    "lock_busy",
    "partial",
    "limit_exhausted",
}
RETRY_BASE_BACKOFF_SEC = 30.0

MODEL_PROFILES = {
    "deepseek-free": {
        "provider": "opencode",
        "id": "deepseek-v4.1-flash-free",
        "ref": "opencode/deepseek-v4.1-flash-free",
        "local": False,
    },
    "local": {
        "provider": "llamacpp",
        "id": "qwen-local",
        "ref": "llamacpp/qwen-local",
        "local": True,
        "server_model_id": LOCAL_SERVER_MODEL_ID,
        "health_url": LOCAL_HEALTH_URL,
        "models_url": LOCAL_MODELS_URL,
    },
}
PROFILE_MODEL_FIELDS = {
    name: (profile["provider"], profile["id"]) for name, profile in MODEL_PROFILES.items()
}

ALLOWED_TOOLS = {
    "notion_notion-search",
    "notion_notion-fetch",
    "notion_notion-list-page-backlinks",
}
POLICIES = [
    {"action": "provider.use", "resource": "*", "effect": "deny"},
    {"action": "provider.use", "resource": "opencode", "effect": "allow"},
    {"action": "mcp.use", "resource": "*", "effect": "deny"},
    {"action": "mcp.use", "resource": "notion", "effect": "allow"},
]
LOCAL_POLICIES = [
    {"action": "provider.use", "resource": "*", "effect": "deny"},
    {"action": "provider.use", "resource": "llamacpp", "effect": "allow"},
    {"action": "mcp.use", "resource": "*", "effect": "deny"},
    {"action": "mcp.use", "resource": "notion", "effect": "allow"},
]

EXIT_CODES = {
    "success": 0,
    "no_new_materials": 0,
    "error": 1,
    "mirror_unavailable": 3,
    "mirror_stale": 3,
    "notion_unavailable": 4,
    "model_unavailable": 5,
    "limit_exhausted": 6,
    "auth_error": 7,
    "permission_denied": 8,
    "timeout": 9,
    "partial": 10,
    "unconfirmed": 11,
    "lock_busy": 75,
}

ISO_Z_RE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z")
ID_RE = re.compile(
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
    r"|[0-9a-fA-F]{32}"
)
TS_DIR_RE = re.compile(r"^\d{8}-\d{6}$")
MARKER_PATTERNS = [
    re.compile(
        r"Обработано\s+полностью[^\n]{0,200}?версия\s+оригинала\s+"
        r"(" + ISO_Z_RE.pattern + r")",
        re.IGNORECASE,
    ),
    re.compile(
        r"Время\s+изменения\s+прочитанной\s+версии:\s*(" + ISO_Z_RE.pattern + r")",
        re.IGNORECASE,
    ),
]

try:
    MSK = ZoneInfo("Europe/Moscow")
except Exception:  # pragma: no cover - защита от отсутствия tzdata
    MSK = dt.timezone(dt.timedelta(hours=3), name="MSK")


class ControlError(Exception):
    def __init__(self, status: str, detail: str = "") -> None:
        super().__init__(detail)
        self.status = status
        self.detail = detail


def now_utc() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def iso_utc(value: dt.datetime) -> str:
    return value.astimezone(dt.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def iso_from_ms(ms: int) -> str:
    return iso_utc(dt.datetime.fromtimestamp(ms / 1000, dt.timezone.utc))


def parse_iso_z(value: str) -> dt.datetime:
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    parsed = dt.datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return parsed.astimezone(dt.timezone.utc)


def parse_cursor(value: str) -> dt.datetime:
    text = value.strip()
    if text.startswith("rev:"):
        text = text[4:]
    return parse_iso_z(text)


def normalize_id(value: str | None) -> str:
    return (value or "").replace("-", "").lower()


def parse_int(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


# ---------------------------------------------------------------------------
# Общая блокировка


def acquire_lock(wait_sec: float) -> int:
    try:
        st = os.lstat(LOCK_PATH)
    except OSError:
        raise ControlError("error", "lock_file_missing")
    if not stat.S_ISREG(st.st_mode) or stat.S_ISLNK(st.st_mode):
        raise ControlError("error", "lock_file_not_regular")
    if st.st_uid != os.geteuid():
        raise ControlError("error", "lock_file_owner_mismatch")
    flags = os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(LOCK_PATH, flags)
    except OSError:
        raise ControlError("error", "lock_open_failed")
    deadline = time.monotonic() + max(0.0, wait_sec)
    while True:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return fd
        except BlockingIOError:
            if time.monotonic() >= deadline:
                try:
                    os.close(fd)
                except OSError:
                    pass
                raise ControlError("lock_busy", f"lock_wait_exceeded_{int(wait_sec)}s")
            time.sleep(0.2)
        except OSError:
            try:
                os.close(fd)
            except OSError:
                pass
            raise ControlError("error", "lock_failed")


def release_lock(fd: int) -> None:
    try:
        fcntl.flock(fd, fcntl.LOCK_UN)
    except OSError:
        pass
    try:
        os.close(fd)
    except OSError:
        pass


# ---------------------------------------------------------------------------
# Preflight локального зеркала Notcrawl


def parse_version_info(path: Path) -> dict[str, str]:
    if not path.exists() or path.is_symlink() or not path.is_file():
        raise ControlError("mirror_unavailable", "version_info_missing")
    try:
        raw = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        raise ControlError("mirror_unavailable", "version_info_unreadable")
    if len(raw) > 16384:
        raise ControlError("mirror_unavailable", "version_info_too_large")
    data: dict[str, str] = {}
    for line in raw.splitlines():
        if not line.strip():
            continue
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        data[key.strip()] = value.strip()
    return data


def resolve_active_version() -> tuple[Path, str, dict[str, str], dt.datetime]:
    if not ACTIVE_PATH.exists() or ACTIVE_PATH.is_symlink() or not ACTIVE_PATH.is_file():
        raise ControlError("mirror_unavailable", "active_missing")
    try:
        raw = ACTIVE_PATH.read_text(encoding="utf-8", errors="replace")
    except OSError:
        raise ControlError("mirror_unavailable", "active_unreadable")
    if len(raw) > 8192:
        raise ControlError("mirror_unavailable", "active_too_large")
    value = raw.strip()
    if not value or "\n" in value:
        raise ControlError("mirror_unavailable", "active_invalid")
    raw_path = Path(value)
    if not raw_path.is_absolute():
        raise ControlError("mirror_unavailable", "active_not_absolute")
    try:
        resolved = raw_path.resolve(strict=True)
        versions_root = VERSIONS_DIR.resolve(strict=True)
    except OSError:
        raise ControlError("mirror_unavailable", "active_target_missing")
    try:
        rel = resolved.relative_to(versions_root)
    except ValueError:
        raise ControlError("mirror_unavailable", "active_outside_project")
    if len(rel.parts) != 2 or rel.parts[1] != "notcrawl.db":
        raise ControlError("mirror_unavailable", "active_layout_invalid")
    ts = rel.parts[0]
    if not TS_DIR_RE.match(ts):
        raise ControlError("mirror_unavailable", "active_ts_invalid")
    if raw_path != resolved:
        # зеркало пишет абсолютный нормализованный путь; ссылки и .. не допускаем
        raise ControlError("mirror_unavailable", "active_not_canonical")
    db_path = resolved
    try:
        db_stat = os.lstat(db_path)
    except OSError:
        raise ControlError("mirror_unavailable", "active_db_missing")
    if not stat.S_ISREG(db_stat.st_mode) or stat.S_ISLNK(db_stat.st_mode):
        raise ControlError("mirror_unavailable", "active_db_not_regular")
    info_path = db_path.parent / "VERSION.info"
    info = parse_version_info(info_path)
    if info.get("status") != "accepted":
        raise ControlError("mirror_unavailable", "active_version_not_accepted")
    if info.get("ts") != ts:
        raise ControlError("mirror_unavailable", "active_ts_mismatch")
    try:
        active_ts = dt.datetime.strptime(ts, "%Y%m%d-%H%M%S").replace(tzinfo=MSK)
    except ValueError:
        raise ControlError("mirror_unavailable", "active_ts_parse_failed")
    for key in ("pages", "blocks"):
        val = info.get(key, "")
        if not val.isdigit() or int(val) <= 0:
            raise ControlError("mirror_unavailable", f"active_{key}_invalid")
    wal_path = db_path.with_name("notcrawl.db-wal")
    if wal_path.exists():
        try:
            wal_st = os.lstat(wal_path)
        except OSError:
            raise ControlError("mirror_unavailable", "wal_unreadable")
        if not stat.S_ISREG(wal_st.st_mode) or stat.S_ISLNK(wal_st.st_mode):
            raise ControlError("mirror_unavailable", "wal_not_regular")
        if wal_st.st_size != 0:
            raise ControlError("mirror_unavailable", "wal_not_empty")
    return db_path, ts, info, active_ts.astimezone(dt.timezone.utc)


def check_newer_versions(active_ts: str) -> None:
    try:
        entries = list(VERSIONS_DIR.iterdir())
    except OSError:
        raise ControlError("mirror_unavailable", "versions_unreadable")
    for entry in entries:
        if not entry.is_dir() or entry.is_symlink():
            continue
        name = entry.name
        if not TS_DIR_RE.match(name) or name <= active_ts:
            continue
        info = parse_version_info(entry / "VERSION.info") if (entry / "VERSION.info").exists() else {}
        status = info.get("status", "missing")
        if status != "accepted":
            raise ControlError("mirror_unavailable", f"newer_update_failed_{name}_{status}")
        raise ControlError("mirror_unavailable", f"newer_accepted_not_active_{name}")


def read_material_ids(blocks_rows: list[tuple[str, str, str]]) -> set[str]:
    ids: set[str] = set()
    for text, props, content in blocks_rows:
        blob = "\n".join((text or "", props or "", content or ""))
        for match in ID_RE.findall(blob):
            norm = normalize_id(match)
            if len(norm) == 32:
                ids.add(norm)
    return ids


def extract_markers(texts: list[str]) -> tuple[bool, set[int]]:
    joined = "\n".join(t or "" for t in texts)
    has_done = "Обработано полностью" in joined
    stamps: set[int] = set()
    for pattern in MARKER_PATTERNS:
        for match in pattern.findall(joined):
            try:
                stamps.add(int(parse_iso_z(match).timestamp() * 1000))
            except ValueError:
                raise ControlError("unconfirmed", "version_marker_unparseable")
    return has_done, stamps


def preflight_inbox(max_age_sec: float) -> dict:
    db_path, active_ts, info, active_dt = resolve_active_version()
    check_newer_versions(active_ts)

    if active_dt.timestamp() > time.time() + 300:
        raise ControlError("mirror_unavailable", "active_ts_in_future")

    uri = "file:" + urllib.parse.quote(str(db_path), safe="/") + "?mode=ro&immutable=1"
    try:
        con = sqlite3.connect(uri, uri=True, timeout=5)
    except sqlite3.Error:
        raise ControlError("mirror_unavailable", "sqlite_open_failed")
    try:
        try:
            con.execute("PRAGMA query_only = ON")
            integrity = [row[0] for row in con.execute("PRAGMA integrity_check").fetchall()]
            if integrity != ["ok"]:
                raise ControlError("mirror_unavailable", "integrity_check_failed")
            schema_row = con.execute(
                "SELECT value FROM meta WHERE key='schema_version'"
            ).fetchone()
            if not schema_row or str(schema_row[0]) != "4":
                raise ControlError("mirror_unavailable", "schema_version_mismatch")
            total_pages = con.execute("SELECT count(*) FROM pages").fetchone()[0]
            total_blocks = con.execute("SELECT count(*) FROM blocks").fetchone()[0]
            if total_pages != int(info["pages"]) or total_blocks != int(info["blocks"]):
                raise ControlError("mirror_unavailable", "version_counts_mismatch")
            alive_pages, alive_blocks = con.execute(
                "SELECT (SELECT count(*) FROM pages WHERE alive=1), "
                "(SELECT count(*) FROM blocks WHERE alive=1)"
            ).fetchone()
            if not alive_pages or not alive_blocks:
                raise ControlError("mirror_unavailable", "mirror_empty")

            def page_exists(page_id: str) -> bool:
                row = con.execute(
                    "SELECT 1 FROM pages WHERE alive=1 AND replace(lower(id),'-','')=?",
                    (page_id,),
                ).fetchone()
                return row is not None

            if not page_exists(INBOX_ID):
                raise ControlError("mirror_unavailable", "inbox_page_missing")
            if not page_exists(SOURCES_ID):
                raise ControlError("mirror_unavailable", "sources_page_missing")

            # Полнота и согласованность sync_state.
            sync_rows = con.execute(
                "SELECT source, entity_type, entity_id, cursor, synced_at FROM sync_state"
            ).fetchall()
            if not sync_rows:
                raise ControlError("mirror_unavailable", "sync_state_empty")
            for row in sync_rows:
                _, etype, _, cursor, synced_at = row
                if not isinstance(cursor, str) or not cursor.strip():
                    raise ControlError("mirror_unavailable", "sync_cursor_empty")
                if parse_int(synced_at) is None or synced_at <= 0:
                    raise ControlError("mirror_unavailable", "sync_time_invalid")
                try:
                    parse_cursor(cursor)
                except ValueError:
                    raise ControlError("mirror_unavailable", "sync_cursor_invalid")
            workspace = con.execute(
                "SELECT source, entity_id, cursor, synced_at FROM sync_state "
                "WHERE entity_type='workspace'"
            ).fetchall()
            if len(workspace) != 1 or workspace[0][1] != "default":
                raise ControlError("mirror_unavailable", "workspace_sync_invalid")
            ws_cursor = workspace[0][2]
            ws_synced = workspace[0][3]

            page_blocks: dict[str, int] = {}
            for etype, eid, synced_at in con.execute(
                "SELECT entity_type, entity_id, synced_at FROM sync_state "
                "WHERE entity_type='page_blocks'"
            ):
                key = normalize_id(eid)
                if key in page_blocks:
                    raise ControlError("mirror_unavailable", "sync_duplicate_entry")
                page_blocks[key] = synced_at
            raw_page_ids = [
                row[0]
                for row in con.execute("SELECT id FROM pages WHERE alive=1")
            ]
            live_ids = [normalize_id(x) for x in raw_page_ids]
            for pid in live_ids:
                if pid not in page_blocks:
                    raise ControlError("mirror_unavailable", "page_blocks_sync_missing")

            sync_end_ms = max(int(row[4]) for row in sync_rows)
            sync_min_ms = min(int(row[4]) for row in sync_rows)
            if sync_end_ms - sync_min_ms > 3_600_000:
                raise ControlError("mirror_unavailable", "sync_window_too_wide")
            if abs(sync_end_ms - int(ws_synced)) > 60_000:
                raise ControlError("mirror_unavailable", "sync_workspace_inconsistent")
            try:
                cursor_ms = int(parse_cursor(ws_cursor).timestamp() * 1000)
            except ValueError:
                raise ControlError("mirror_unavailable", "workspace_cursor_invalid")
            if abs(cursor_ms - sync_end_ms) > 3_600_000:
                raise ControlError("mirror_unavailable", "workspace_cursor_inconsistent")

            active_ms = int(active_dt.timestamp() * 1000)
            if active_ms > sync_end_ms + 5_000 or sync_end_ms - active_ms > 3_600_000:
                raise ControlError("mirror_unavailable", "version_sync_time_mismatch")

            max_page_edit = con.execute(
                "SELECT COALESCE(max(last_edited_time),0) FROM pages WHERE alive=1"
            ).fetchone()[0]
            max_block_edit = con.execute(
                "SELECT COALESCE(max(last_edited_time),0) FROM blocks WHERE alive=1"
            ).fetchone()[0]
            max_edit = max(int(max_page_edit or 0), int(max_block_edit or 0))
            now_ms = int(time.time() * 1000)
            if max_edit > sync_end_ms + 5_000:
                raise ControlError("mirror_unavailable", "changes_after_sync")
            if max_edit > now_ms + 300_000:
                raise ControlError("mirror_unavailable", "edit_time_in_future")
            max_synced_row = con.execute(
                "SELECT COALESCE(max(synced_at),0) FROM pages WHERE alive=1"
            ).fetchone()[0]
            if int(max_synced_row or 0) > sync_end_ms + 5_000:
                raise ControlError("mirror_unavailable", "page_synced_after_sync")

            age_sec = (now_ms - sync_end_ms) / 1000.0
            if age_sec > max_age_sec:
                raise ControlError("mirror_stale", f"mirror_age_{int(age_sec)}s")

            # Материалы: живые дочерние страницы «Входящих».
            child_pages = con.execute(
                "SELECT id, last_edited_time FROM pages WHERE alive=1 "
                "AND replace(lower(parent_id),'-','')=?",
                (INBOX_ID,),
            ).fetchall()
            child_page_ids = {normalize_id(row[0]) for row in child_pages}
            inbox_block_children = {
                normalize_id(row[0])
                for row in con.execute(
                    "SELECT id FROM blocks WHERE alive=1 AND type='child_page' "
                    "AND replace(lower(page_id),'-','')=?",
                    (INBOX_ID,),
                )
            }
            if inbox_block_children != child_page_ids:
                raise ControlError("mirror_unavailable", "inbox_structure_incomplete")

            # Карточки: живые дочерние страницы «Источников».
            cards = []
            for card_id, title, props in con.execute(
                "SELECT id, COALESCE(title,''), COALESCE(properties_json,'') "
                "FROM pages WHERE alive=1 AND replace(lower(parent_id),'-','')=?",
                (SOURCES_ID,),
            ):
                blocks = con.execute(
                    "SELECT COALESCE(text,''), COALESCE(properties_json,''), "
                    "COALESCE(content_json,'') FROM blocks WHERE alive=1 "
                    "AND replace(lower(page_id),'-','')=?",
                    (normalize_id(card_id),),
                ).fetchall()
                texts = [row[0] for row in blocks]
                ids = read_material_ids(blocks)
                ids.update(normalize_id(x) for x in ID_RE.findall(title + "\n" + props))
                cards.append((normalize_id(card_id), ids, texts))

            processed = 0
            unprocessed = 0
            for original_id, original_edited in child_pages:
                norm_original = normalize_id(original_id)
                max_block = con.execute(
                    "SELECT COALESCE(max(last_edited_time),0) FROM blocks "
                    "WHERE alive=1 AND replace(lower(page_id),'-','')=?",
                    (norm_original,),
                ).fetchone()[0]
                orig_ms = max(int(original_edited or 0), int(max_block or 0))
                if orig_ms <= 0:
                    raise ControlError("mirror_unavailable", "material_time_missing")
                refs = [card for card in cards if norm_original in card[1]]
                if len(refs) > 1:
                    raise ControlError("unconfirmed", "duplicate_cards_for_material")
                if not refs:
                    unprocessed += 1
                    continue
                _, _, texts = refs[0]
                has_done, stamps = extract_markers(texts)
                if not has_done or not stamps:
                    unprocessed += 1
                    continue
                # F125 (№12.5.2): несколько исторических версий одного
                # материала допустимы — обработанной считается последняя
                # (максимальная) отметка; прежний отказ при >1 стампов
                # блокировал повторную обработку изменившегося материала.
                marker_ms = max(stamps)
                if marker_ms >= orig_ms and marker_ms - orig_ms <= 120_000:
                    processed += 1
                else:
                    unprocessed += 1

            return {
                "active_version": active_ts,
                "mirror_synced_at": iso_from_ms(int(ws_synced)),
                "mirror_age_sec": int(age_sec),
                "materials_total": len(child_pages),
                "processed": processed,
                "new_or_changed": unprocessed,
                # F106: перечень живых страниц для проверки ID модели.
                "alive_ids": sorted(set(live_ids)),
                "alive_ids_raw": sorted(set(raw_page_ids)),
            }
        except ControlError:
            raise
        except (sqlite3.Error, ValueError, TypeError, KeyError, OSError):
            raise ControlError("mirror_unavailable", "sqlite_read_failed")
    finally:
        try:
            con.close()
        except sqlite3.Error:
            pass


# ---------------------------------------------------------------------------
# Проверка модели и процесс-локальные политики


def check_model_free(profile: dict) -> None:
    provider_name = profile["provider"]
    model_id = profile["id"]
    request = urllib.request.Request(
        MODELS_DEV_URL,
        headers={"User-Agent": "llm-wiki-control/1.0", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            if getattr(response, "status", 200) != 200:
                raise ValueError("http_status")
            raw = response.read(16 * 1024 * 1024 + 1)
        if len(raw) > 16 * 1024 * 1024:
            raise ValueError("too_large")
        data = json.loads(raw.decode("utf-8"))
    except Exception:
        raise ControlError("model_unavailable", "free_catalog_unavailable")
    provider = data.get(provider_name) if isinstance(data, dict) else None
    models = provider.get("models") if isinstance(provider, dict) else None
    model = models.get(model_id) if isinstance(models, dict) else None
    if not isinstance(model, dict):
        raise ControlError("model_unavailable", "model_not_in_free_catalog")
    cost = model.get("cost")
    if not isinstance(cost, dict):
        raise ControlError("model_unavailable", "model_cost_missing")
    for key in ("input", "output", "cache_read"):
        if key not in cost:
            raise ControlError("model_unavailable", "model_cost_incomplete")
    for value in cost.values():
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ControlError("model_unavailable", "model_cost_invalid")
        if value != 0:
            raise ControlError("model_unavailable", "model_not_free")


def load_local_config() -> str:
    try:
        st = os.lstat(LOCAL_CONFIG_PATH)
    except OSError:
        raise ControlError("error", "local_config_missing")
    if not stat.S_ISREG(st.st_mode) or stat.S_ISLNK(st.st_mode):
        raise ControlError("error", "local_config_not_regular")
    if st.st_size > LOCAL_CONFIG_MAX_BYTES:
        raise ControlError("error", "local_config_too_large")
    try:
        raw = LOCAL_CONFIG_PATH.read_text(encoding="utf-8")
        cfg = json.loads(raw)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        raise ControlError("error", "local_config_invalid")
    if not isinstance(cfg, dict):
        raise ControlError("error", "local_config_invalid")
    if cfg.get("model") != MODEL_PROFILES["local"]["ref"]:
        raise ControlError("error", "local_config_model_mismatch")
    providers = cfg.get("providers")
    if not isinstance(providers, dict) or set(providers.keys()) != {"llamacpp"}:
        raise ControlError("error", "local_config_providers_invalid")
    provider = providers.get("llamacpp")
    if not isinstance(provider, dict):
        raise ControlError("error", "local_config_providers_invalid")
    if provider.get("package") != "@opencode/ai/providers/openai-compatible":
        raise ControlError("error", "local_config_package_invalid")
    settings = provider.get("settings")
    if (
        not isinstance(settings, dict)
        or settings.get("baseURL") != "http://127.0.0.1:8081/v1"
    ):
        raise ControlError("error", "local_config_base_url_invalid")
    models = provider.get("models")
    if not isinstance(models, dict) or set(models.keys()) != {"qwen-local"}:
        raise ControlError("error", "local_config_models_invalid")
    local_model = models.get("qwen-local")
    limit = local_model.get("limit") if isinstance(local_model, dict) else None
    if not isinstance(limit, dict):
        raise ControlError("error", "local_config_limits_invalid")
    for key in ("context", "input", "output"):
        value = limit.get(key)
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise ControlError("error", "local_config_limits_invalid")
    if limit["context"] < 32768 or limit["input"] < 32768 or limit["output"] < 4096:
        raise ControlError("error", "local_config_limits_too_small")
    body = local_model.get("body")
    if not isinstance(body, dict) or body.get("temperature") != 0:
        raise ControlError("error", "local_config_body_invalid")
    if cfg.get("policies") != LOCAL_POLICIES:
        raise ControlError("error", "local_config_policies_invalid")
    return json.dumps(cfg, ensure_ascii=False, separators=(",", ":"))


def read_local_json(url: str, timeout: float = 5.0) -> tuple[int, object]:
    request = urllib.request.Request(
        url, headers={"Accept": "application/json", "User-Agent": "llm-wiki-control/1.0"}
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            status = int(getattr(response, "status", 200))
            raw = response.read(1024 * 1024 + 1)
        if len(raw) > 1024 * 1024:
            raise ValueError("too_large")
        return status, json.loads(raw.decode("utf-8"))
    except urllib.error.HTTPError as exc:
        try:
            body = exc.read(65536).decode("utf-8", errors="replace")
            payload = json.loads(body)
        except Exception:
            payload = None
        return int(exc.code), payload
    except Exception:
        raise ControlError("model_unavailable", "local_server_unreachable")


def read_mem_available_mb() -> int:
    try:
        raw = Path("/proc/meminfo").read_text(encoding="utf-8", errors="replace")
    except OSError:
        raise ControlError("model_unavailable", "local_memory_unreadable")
    for line in raw.splitlines():
        if line.startswith("MemAvailable:"):
            parts = line.split()
            if len(parts) >= 2 and parts[1].isdigit():
                return int(parts[1]) // 1024
    raise ControlError("model_unavailable", "local_memory_unreadable")


def verify_running_model(profile: dict, summary: dict) -> None:
    """Проверка работающего сервера: /v1/models, ID модели, совместимость."""
    status, payload = read_local_json(profile["models_url"])
    if status != 200:
        raise ControlError("model_unavailable", f"local_models_http_{status}")
    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, list) or not data:
        raise ControlError("model_unavailable", "local_models_empty")
    expected = profile["server_model_id"]
    matched = None
    for item in data:
        if isinstance(item, dict) and item.get("id") == expected:
            matched = item
            break
    if matched is None:
        raise ControlError("model_unavailable", "local_model_id_mismatch")
    meta = matched.get("meta")
    if isinstance(meta, dict):
        n_ctx = meta.get("n_ctx")
        if isinstance(n_ctx, int) and not isinstance(n_ctx, bool):
            summary["local_model_context"] = n_ctx
            if n_ctx < 32768:
                raise ControlError("model_unavailable", "local_context_too_small")
    summary["local_model_id"] = expected


def probe_health(url: str, timeout: float = 5.0) -> int | None:
    """HTTP-статус /health; None — сервер недоступен."""
    request = urllib.request.Request(url, headers={"User-Agent": "llm-wiki-control/1.0"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return int(getattr(response, "status", 200))
    except urllib.error.HTTPError as exc:
        return int(exc.code)
    except Exception:
        return None


def systemctl_user(args_: list[str], timeout: float = 60.0) -> tuple[int, str]:
    try:
        result = subprocess.run(
            ["systemctl", "--user", *args_],
            cwd=str(PROJECT),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return 1, ""
    out = (result.stdout + result.stderr).decode("utf-8", errors="replace").strip()
    return result.returncode, out


def qwen_unit_state() -> str:
    rc, out = systemctl_user(["is-active", QWEN_UNIT], timeout=15)
    if rc != 0 and not out:
        return "unknown"
    return out.splitlines()[0].strip() or "unknown"


def check_start_resources(profile: dict, min_mem_mb: int, summary: dict) -> None:
    """§2 п.6–8: ресурсы только перед запуском отсутствующего сервера."""
    available_mb = read_mem_available_mb()
    summary["mem_available_mb"] = available_mb
    summary["mem_min_mb"] = min_mem_mb
    if available_mb < min_mem_mb:
        raise ControlError("model_unavailable", "local_memory_insufficient")
    try:
        result = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.total,memory.free,utilization.gpu",
             "--format=csv,noheader,nounits"],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            timeout=10, check=False,
        )
        fields = [f.strip() for f in result.stdout.decode("utf-8", errors="replace").splitlines()[0].split(",")]
        vram_total, vram_free, gpu_util = int(fields[0]), int(fields[1]), int(fields[2])
    except (OSError, subprocess.TimeoutExpired, IndexError, ValueError):
        raise ControlError("model_unavailable", "gpu_status_unreadable")
    summary["gpu_vram_total_mb"] = vram_total
    summary["gpu_vram_free_mb"] = vram_free
    summary["gpu_util_pct"] = gpu_util
    if vram_free < QWEN_MIN_VRAM_FREE_MB:
        raise ControlError("model_unavailable", "vram_insufficient")
    if gpu_util > QWEN_MAX_GPU_UTIL_PCT:
        raise ControlError("model_unavailable", "gpu_busy")
    # Одновременно работающие CUDA-приложения (Blender, ComfyUI и др.) —
    # фиксируем для диагностики; отказ выносится только по памяти/утилизации.
    try:
        result = subprocess.run(
            ["nvidia-smi", "--query-compute-apps=pid,process_name,used_memory",
             "--format=csv,noheader"],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            timeout=10, check=False,
        )
        rows = [line.strip() for line in
                result.stdout.decode("utf-8", errors="replace").splitlines() if line.strip()]
        summary["cuda_processes"] = rows[:10]
    except (OSError, subprocess.TimeoutExpired):
        summary["cuda_processes"] = None


def wait_qwen_ready(profile: dict, budget_sec: float, summary: dict) -> None:
    """§2 п.10–12: ожидание фактической готовности через /health и /v1/models."""
    started = time.monotonic()
    deadline = started + budget_sec
    unreachable = 0
    while time.monotonic() < deadline:
        health = probe_health(profile["health_url"])
        if health == 200:
            verify_running_model(profile, summary)
            summary["qwen_ready_sec"] = round(time.monotonic() - started, 1)
            return
        if health is not None and health != 503:
            raise ControlError("model_unavailable", f"local_server_health_http_{health}")
        if health is None:
            unreachable += 1
            if unreachable >= 10:
                raise ControlError("model_unavailable", "qwen_disappeared_during_start")
        else:
            unreachable = 0
        if qwen_unit_state() in ("failed",):
            raise ControlError("model_unavailable", "qwen_unit_failed")
        time.sleep(QWEN_READY_POLL_SEC)
    raise ControlError("model_unavailable", "qwen_start_timeout")


def ensure_local_server(profile: dict, min_mem_mb: int, summary: dict) -> bool:
    """§2 алгоритм запуска. True — сервер запущен этой попыткой (наш)."""
    health = probe_health(profile["health_url"])
    if health == 200:
        verify_running_model(profile, summary)
        summary["qwen_source"] = "existing"
        return False
    if health == 503:
        # Сервер уже запущен кем-то и загружает модель — права на остановку нет.
        summary["qwen_source"] = "existing_loading"
        wait_qwen_ready(profile, QWEN_LOAD_BUDGET_SEC, summary)
        return False
    if qwen_unit_state() == "active":
        # Служба активна, но health ещё недоступен — ждём готовности.
        summary["qwen_source"] = "unit_active"
        wait_qwen_ready(profile, QWEN_LOAD_BUDGET_SEC, summary)
        return False
    # Сервера нет — проверяем ресурсы и запускаем штатной user-службой.
    check_start_resources(profile, min_mem_mb, summary)
    rc, _out = systemctl_user(["start", QWEN_UNIT], timeout=90)
    if rc != 0:
        raise ControlError("model_unavailable", "qwen_unit_start_failed")
    summary["qwen_start_count"] = summary.get("qwen_start_count", 0) + 1
    summary["qwen_owned"] = True
    summary["qwen_source"] = "started_by_controller"
    wait_qwen_ready(profile, QWEN_LOAD_BUDGET_SEC, summary)
    return True


def release_qwen(summary: dict) -> None:
    """§2 алгоритм остановки: только собственный экземпляр, только если
    нет других клиентов; иначе — фиксируем причину и оставляем работать."""
    if not summary.get("qwen_owned"):
        return
    if summary.get("qwen_stop_skipped"):
        summary["qwen_owned"] = False
        return
    # Другие активные клиенты на 8081 — остановка запрещена (§2 п.9).
    # Два замера с интервалом: транзиентный сокет только что завершившегося
    # собственного клиента не должен блокировать остановку.
    def count_clients() -> int:
        try:
            result = subprocess.run(
                ["ss", "-tn", "state", "established", "( sport = :8081 )"],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                timeout=10, check=False,
            )
            rows = []
            for line in result.stdout.decode("utf-8", errors="replace").splitlines():
                line = line.strip()
                # Заголовок ss не содержит адресов; реальные строки — с ":".
                if not line or "Local Address:Port" in line or ":" not in line:
                    continue
                rows.append(line)
            return len(rows)
        except (OSError, subprocess.TimeoutExpired):
            return -1

    first_count = count_clients()
    second_count = -1
    if first_count != 0:
        time.sleep(3)
        second_count = count_clients()
    if first_count > 0 and second_count > 0:
        summary["qwen_stop_skipped"] = "active_clients_detected"
        summary["qwen_stop_skipped_clients"] = second_count
        summary["qwen_owned"] = False
        return
    if first_count < 0 and second_count < 0:
        summary["qwen_stop_skipped"] = "client_check_unavailable"
        summary["qwen_owned"] = False
        return
    rc, _out = systemctl_user(["stop", QWEN_UNIT], timeout=QWEN_STOP_BUDGET_SEC + 30)
    deadline = time.monotonic() + QWEN_STOP_BUDGET_SEC
    while time.monotonic() < deadline:
        if qwen_unit_state() != "active":
            break
        time.sleep(2)
    stopped = qwen_unit_state() != "active"
    summary["qwen_stop_count"] = summary.get("qwen_stop_count", 0) + (1 if stopped else 0)
    if stopped:
        summary["qwen_owned"] = False
        summary["qwen_stopped"] = True
    else:
        summary["qwen_stop_skipped"] = "stop_not_confirmed"
        summary["qwen_owned"] = False


def load_alive_page_ids(summary: dict) -> tuple[set[str], list[str]]:
    """F106: перечень живых страниц из проверенного зеркала (только чтение).
    Возвращает (нормализованные ID, ID с дефисами для сообщения модели).
    При недоступности зеркала — (None, []) и флаг ids_mirror=false."""
    try:
        db_path, _ts, _info, _active = resolve_active_version()
    except ControlError:
        summary["ids_mirror"] = False
        return set(), []
    uri = "file:" + urllib.parse.quote(str(db_path), safe="/") + "?mode=ro&immutable=1"
    try:
        con = sqlite3.connect(uri, uri=True, timeout=5)
        con.execute("PRAGMA query_only = ON")
        raw_ids = [row[0] for row in con.execute("SELECT id FROM pages WHERE alive=1")]
        con.close()
    except (sqlite3.Error, OSError):
        summary["ids_mirror"] = False
        return set(), []
    summary["ids_mirror"] = True
    return {normalize_id(x) for x in raw_ids}, sorted(set(raw_ids))


def process_env(profile: dict) -> dict[str, str]:
    env = os.environ.copy()
    if profile["local"]:
        env["OPENCODE_CONFIG_CONTENT"] = load_local_config()
    else:
        env["OPENCODE_CONFIG_CONTENT"] = json.dumps(
            {"policies": POLICIES}, ensure_ascii=False, separators=(",", ":")
        )
    env["OPENCODE_LOG_LEVEL"] = "WARN"
    return env


def inspect_command(args: list[str], env: dict[str, str], timeout: float = 60.0) -> bytes:
    try:
        result = subprocess.run(
            args,
            cwd=str(PROJECT),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise ControlError("error", "inspection_command_failed")
    if result.returncode != 0:
        raise ControlError("error", "inspection_command_nonzero")
    return result.stdout


def verify_agent_and_providers(env: dict[str, str], profile: dict) -> None:
    raw = inspect_command([OC2, "debug", "agents", "--standalone"], env)
    try:
        agents = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ControlError("error", "agent_inspection_invalid")
    if not isinstance(agents, list):
        raise ControlError("error", "agent_inspection_invalid")
    target = [a for a in agents if isinstance(a, dict) and a.get("id") == AGENT_ID]
    if len(target) != 1:
        raise ControlError("error", "agent_missing")
    agent = target[0]
    model = agent.get("model")
    if not isinstance(model, dict):
        raise ControlError("error", "agent_model_mismatch")
    actual_agent_model = (model.get("providerID"), model.get("id"))
    allowed_agent_models = {PROFILE_MODEL_FIELDS["deepseek-free"]}
    if profile["local"]:
        allowed_agent_models.add(PROFILE_MODEL_FIELDS["local"])
    if actual_agent_model not in allowed_agent_models:
        raise ControlError("error", "agent_model_mismatch")
    rules = agent.get("permissions")
    if not isinstance(rules, list):
        raise ControlError("error", "agent_permissions_invalid")
    deny_indexes = [
        i
        for i, rule in enumerate(rules)
        if isinstance(rule, dict)
        and rule.get("action") == "*"
        and rule.get("resource") == "*"
        and rule.get("effect") == "deny"
    ]
    if not deny_indexes:
        raise ControlError("error", "agent_permissions_not_restricted")
    last_deny = max(deny_indexes)
    allowed_after: set[str] = set()
    for rule in rules[last_deny + 1 :]:
        if not isinstance(rule, dict):
            raise ControlError("error", "agent_permissions_invalid")
        if rule.get("effect") != "allow":
            continue
        action = rule.get("action")
        if action not in ALLOWED_TOOLS or rule.get("resource") != "*":
            raise ControlError("error", "agent_permissions_not_restricted")
        allowed_after.add(action)
    if allowed_after != ALLOWED_TOOLS:
        raise ControlError("error", "agent_permissions_incomplete")

    raw_models = inspect_command([OC2, "models", "--standalone"], env)
    try:
        lines = [line.strip() for line in raw_models.decode("utf-8").splitlines() if line.strip()]
    except UnicodeDecodeError:
        raise ControlError("error", "model_list_invalid")
    if not lines:
        raise ControlError("model_unavailable", "model_list_empty")
    expected_prefix = profile["provider"] + "/"
    if any(not line.startswith(expected_prefix) for line in lines):
        raise ControlError("error", "provider_policy_not_enforced")
    if profile["ref"] not in lines:
        raise ControlError("model_unavailable", "model_not_listed")


# ---------------------------------------------------------------------------
# Запуск oc2 и разбор структурированных событий


def verify_session(
    session_id: str,
    env: dict[str, str],
    profile: dict,
    summary: dict,
) -> tuple[bool, str]:
    if not re.fullmatch(r"ses_[A-Za-z0-9]+", session_id):
        summary["model_confirmed"] = False
        return False, "session_id_invalid"
    try:
        result = subprocess.run(
            [OC2, "session", "export", session_id, "--sanitize", "--standalone"],
            cwd=str(PROJECT),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        summary["model_confirmed"] = False
        return False, "session_export_failed"
    if result.returncode != 0:
        summary["model_confirmed"] = False
        return False, f"session_export_exit_{result.returncode}"
    if len(result.stdout) > 16 * 1024 * 1024:
        summary["model_confirmed"] = False
        return False, "session_export_too_large"
    try:
        data = json.loads(result.stdout.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        summary["model_confirmed"] = False
        return False, "session_export_invalid"
    info = data.get("info") if isinstance(data, dict) else None
    if not isinstance(info, dict):
        summary["model_confirmed"] = False
        return False, "session_export_invalid"
    model = info.get("model")
    provider_id = model.get("providerID") if isinstance(model, dict) else None
    model_id = model.get("id") if isinstance(model, dict) else None
    session_agent = info.get("agent")
    outcome = info.get("outcome")
    cost = info.get("cost")
    tokens = info.get("tokens")
    summary["session_model_provider"] = provider_id if isinstance(provider_id, str) else None
    summary["session_model_id"] = model_id if isinstance(model_id, str) else None
    summary["session_agent"] = session_agent if isinstance(session_agent, str) else None
    summary["session_outcome"] = outcome if isinstance(outcome, str) else None
    if isinstance(cost, (int, float)) and not isinstance(cost, bool):
        summary["session_cost_usd"] = round(float(cost), 6)
    if isinstance(tokens, dict):
        summary["session_tokens"] = tokens
    if session_agent != AGENT_ID:
        summary["model_confirmed"] = False
        return False, "session_agent_mismatch"
    if provider_id != profile["provider"] or model_id != profile["id"]:
        summary["model_confirmed"] = False
        return False, "actual_model_mismatch"
    if isinstance(cost, (int, float)) and not isinstance(cost, bool) and cost > 0:
        summary["model_confirmed"] = False
        return False, "unexpected_nonzero_cost"
    summary["model_confirmed"] = True
    return True, "session_model_confirmed"


def classify_error_object(error: dict, returncode: int) -> tuple[str, str]:
    etype = str(error.get("type") or "unknown").lower()
    status = error.get("status")
    if isinstance(status, bool) or not isinstance(status, int):
        status = None
    message = str(error.get("message") or "").lower()

    if etype in ("provider.auth", "provider.go-access"):
        return "auth_error", f"provider_{etype.split('.', 1)[1]}"
    if etype in (
        "provider.rate-limit",
        "provider.quota",
        "provider.free-limit",
        "provider.budget-limit",
        "provider.model-budget-limit",
        "provider.go-limit",
    ):
        return "limit_exhausted", f"provider_{etype.split('.', 1)[1]}"
    if etype == "provider.timeout":
        return "timeout", "provider_timeout"
    if etype in ("provider.no-route", "provider.transport"):
        return "model_unavailable", f"provider_{etype.split('.', 1)[1]}"
    if etype == "provider.invalid-request":
        if status == 401:
            return "auth_error", "http_401"
        if status == 403:
            return "permission_denied", "http_403"
        if status == 429:
            return "limit_exhausted", "http_429"
        if status in (408, 504):
            return "timeout", "http_timeout"
        if status == 404:
            return "model_unavailable", "model_not_found"
        return "model_unavailable", "invalid_request"
    if etype == "provider.invalid-output":
        return "unconfirmed", "invalid_model_output"
    if etype == "permission.rejected":
        return "permission_denied", "permission_rejected"
    if etype == "aborted":
        return "unconfirmed", "run_aborted"

    if status == 401:
        return "auth_error", "http_401"
    if status == 403:
        return "permission_denied", "http_403"
    if status == 429:
        return "limit_exhausted", "http_429"
    if status in (408, 504):
        return "timeout", "http_timeout"
    if status == 404:
        return "model_unavailable", "model_not_found"
    if isinstance(status, int) and 500 <= status <= 599:
        return "model_unavailable", f"http_{status}"

    if any(word in message for word in ("unauthorized", "authentication", "invalid api key", "invalid token")):
        return "auth_error", "error_message_auth"
    if any(word in message for word in ("permission", "forbidden", "access denied")):
        return "permission_denied", "error_message_permission"
    if any(word in message for word in ("rate limit", "rate-limit", "quota", "usage limit", "too many requests", "budget")):
        return "limit_exhausted", "error_message_limit"
    if any(word in message for word in ("timeout", "timed out", "deadline")):
        return "timeout", "error_message_timeout"
    if any(word in message for word in ("notion", "mcp")):
        return "notion_unavailable", "error_message_notion"
    if any(
        word in message
        for word in (
            "model not found",
            "no route",
            "no available model",
            "provider",
            "connection refused",
            "econnrefused",
            "enotfound",
            "transport",
        )
    ):
        return "model_unavailable", "error_message_model"
    if etype == "unknown":
        return "unconfirmed", f"run_error_unknown_exit_{returncode}"
    return "unconfirmed", f"run_error_{etype}"


def classify_tool_failure(
    failed_errors: list[str],
    notion_ok: int,
    alive_ids: set[str] | None = None,
) -> tuple[str, str]:
    combined = "\n".join(failed_errors).lower()
    if any(word in combined for word in ("401", "unauthorized", "authentication", "invalid token", "invalid api key")):
        return "auth_error", "notion_auth_error"
    if any(word in combined for word in ("403", "forbidden", "permission", "access denied", "not authorized")):
        return "permission_denied", "notion_permission_denied"
    if any(word in combined for word in ("429", "rate limit", "rate-limit", "quota", "too many requests")):
        return "limit_exhausted", "notion_rate_limit"
    if any(word in combined for word in ("timeout", "timed out", "deadline")):
        return "timeout", "notion_timeout"
    connection_error = any(
        word in combined
        for word in (
            "notion",
            "mcp",
            "econnrefused",
            "econnreset",
            "enotfound",
            "connection",
            "network",
            "fetch failed",
            "not connected",
            "server",
        )
    )
    if notion_ok == 0:
        if connection_error:
            return "notion_unavailable", "notion_tool_connection_failed"
        return "notion_unavailable", "notion_tool_failed"
    if connection_error:
        return "partial", "tool_connection_error_after_notion_read"
    if "tool.input-incomplete" in combined or "output token limit" in combined:
        return "partial", "tool_input_incomplete_after_notion_read"
    if "object_not_found" in combined:
        # F106: различаем вымышленный ID и ID, известный зеркалу.
        # Неизвестный ID — вероятная галлюцинация модели; известный —
        # страница была в зеркале (удалена/нет доступа/зеркало устарело).
        # Не считается доказательством удаления (§4 задания №12.4).
        found_ids = [normalize_id(m) for m in ID_RE.findall("\n".join(failed_errors))]
        found_ids = [i for i in found_ids if len(i) == 32]
        if found_ids and alive_ids is not None:
            unknown = [i for i in found_ids if i not in alive_ids]
            if unknown:
                return "partial", "tool_object_not_found_unknown_id"
            return "partial", "tool_object_not_found_known_id"
        return "partial", "tool_object_not_found_after_notion_read"
    return "partial", "tool_error_after_notion_read"


def analyze_events(
    stdout_bytes: bytes,
    returncode: int,
    timed_out: bool,
    summary: dict,
    alive_ids: set[str] | None = None,
) -> tuple[str, str]:
    if timed_out:
        raise ControlError("timeout", "model_run_timeout")

    text = stdout_bytes.decode("utf-8", errors="replace")
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    parse_bad = 0
    error_events: list[dict] = []
    retry_errors: list[dict] = []
    finish_reasons: list[str] = []
    retries = 0
    tokens_seen = False
    tokens_total = {
        "input": 0,
        "output": 0,
        "reasoning": 0,
        "cache_read": 0,
        "cache_write": 0,
    }
    cost_seen = False
    cost_total = 0.0
    cost_problem = False
    ok_counts: dict[str, int] = defaultdict(int)
    failed_tools: list[str] = []
    disallowed_tools: list[str] = []
    unexpected_tool_status = False
    background_wait = False
    step_finish_seen = False
    session_ids: set[str] = set()
    page_ids_in_tools: set[str] = set()
    tool_input_seen = False

    for line in lines:
        try:
            event = json.loads(line)
            if not isinstance(event, dict) or not isinstance(event.get("type"), str):
                raise ValueError("shape")
        except (json.JSONDecodeError, ValueError):
            parse_bad += 1
            continue
        event_sid = event.get("sessionID")
        if isinstance(event_sid, str) and event_sid:
            session_ids.add(event_sid)
        etype = event["type"]
        if etype == "error":
            err = event.get("error")
            if isinstance(err, dict):
                error_events.append(err)
                retry_after = err.get("retryAfterMs")
                if isinstance(retry_after, int) and not isinstance(retry_after, bool) and retry_after > 0:
                    summary["retry_after_ms"] = retry_after
            else:
                error_events.append({"type": "unknown", "message": ""})
        elif etype == "retry":
            retries += 1
            err = event.get("error")
            if isinstance(err, dict):
                retry_errors.append(err)
        elif etype == "background_wait":
            jobs = event.get("jobs")
            if isinstance(jobs, list) and jobs:
                background_wait = True
        elif etype == "step_finish":
            step_finish_seen = True
            part = event.get("part")
            if not isinstance(part, dict):
                part = {}
            reason = part.get("reason")
            if isinstance(reason, str):
                finish_reasons.append(reason)
            tokens = part.get("tokens")
            if isinstance(tokens, dict):
                tokens_seen = True
                for key in ("input", "output", "reasoning"):
                    val = tokens.get(key)
                    if isinstance(val, (int, float)) and not isinstance(val, bool):
                        tokens_total[key] += val
                cache = tokens.get("cache")
                if isinstance(cache, dict):
                    for key, dest in (("read", "cache_read"), ("write", "cache_write")):
                        val = cache.get(key)
                        if isinstance(val, (int, float)) and not isinstance(val, bool):
                            tokens_total[dest] += val
            cost = part.get("cost")
            if isinstance(cost, (int, float)) and not isinstance(cost, bool):
                cost_seen = True
                cost_total += float(cost)
                if cost > 0:
                    cost_problem = True
            elif cost is not None:
                cost_problem = True
        elif etype == "tool_use":
            part = event.get("part")
            if not isinstance(part, dict):
                unexpected_tool_status = True
                continue
            tool = str(part.get("tool") or "")
            state = part.get("state") if isinstance(part.get("state"), dict) else {}
            status = state.get("status")
            # F106: собираем ID из аргументов инструмента и текста ошибки.
            tool_input = state.get("input")
            if isinstance(tool_input, dict):
                tool_input_seen = True
                for key in ("id", "page_id", "block_id", "database_id", "parent_id"):
                    value = tool_input.get(key)
                    if isinstance(value, str):
                        for match in ID_RE.findall(value):
                            norm = normalize_id(match)
                            if len(norm) == 32:
                                page_ids_in_tools.add(norm)
            err_value = state.get("error")
            if err_value:
                for match in ID_RE.findall(str(err_value)):
                    norm = normalize_id(match)
                    if len(norm) == 32:
                        page_ids_in_tools.add(norm)
            if tool not in ALLOWED_TOOLS:
                disallowed_tools.append(tool or "<unknown>")
            if status == "completed":
                if tool in ALLOWED_TOOLS:
                    ok_counts[tool] += 1
            elif status == "error":
                failed_tools.append(str(state.get("error") or ""))
            else:
                unexpected_tool_status = True

    if len(session_ids) == 1:
        summary["_session_id"] = next(iter(session_ids))
    summary["tool_input_seen"] = tool_input_seen
    summary["page_ids_in_tools"] = len(page_ids_in_tools)
    if alive_ids is not None:
        unknown = sorted(i for i in page_ids_in_tools if i not in alive_ids)
        if unknown:
            summary["unknown_page_ids"] = unknown[:20]
    notion_ok = sum(ok_counts.values())
    summary["retries"] = retries
    summary["tools_ok"] = notion_ok
    summary["tools_failed"] = len(failed_tools)
    summary["notion_connected"] = notion_ok > 0
    if tokens_seen:
        summary["tokens"] = {
            key: int(val) if float(val).is_integer() else val
            for key, val in tokens_total.items()
        }
    if cost_seen:
        summary["cost_usd"] = round(cost_total, 6)

    if parse_bad:
        return "unconfirmed", "non_json_output"
    if error_events:
        return classify_error_object(error_events[-1], returncode)
    if returncode != 0:
        if retry_errors:
            return classify_error_object(retry_errors[-1], returncode)
        return "unconfirmed", f"nonzero_exit_without_error_event_{returncode}"
    if disallowed_tools:
        return "permission_denied", "disallowed_tool_attempt"
    if unexpected_tool_status:
        return "partial", "unexpected_tool_status"
    if failed_tools:
        return classify_tool_failure(failed_tools, notion_ok, alive_ids)
    if background_wait:
        return "partial", "background_jobs_wait"
    if not step_finish_seen:
        return "unconfirmed", "no_step_finish"
    if not finish_reasons or finish_reasons[-1] != "stop":
        reason = finish_reasons[-1] if finish_reasons else "missing"
        if reason in ("length", "content-filter"):
            return "partial", f"finish_{reason}"
        if reason in ("error", "unknown", "tool-calls"):
            return "unconfirmed", f"finish_{reason}"
        return "unconfirmed", f"finish_unknown_{reason}"
    if cost_problem or (cost_seen and cost_total > 0):
        return "unconfirmed", "unexpected_nonzero_cost"
    if notion_ok == 0:
        return "unconfirmed", "no_successful_notion_read"
    return "success", "read_only_check_completed"


def extract_model_text(stdout_bytes: bytes) -> str:
    """Текстовые части ответа модели из событий oc2 (только чтение)."""
    parts: list[str] = []
    for line in stdout_bytes.decode("utf-8", errors="replace").splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict):
            continue
        part = event.get("part")
        if not isinstance(part, dict):
            continue
        if part.get("type") == "text" and isinstance(part.get("text"), str):
            text = part["text"].strip()
            if text:
                parts.append(text)
    return "\n\n".join(parts)


def save_model_output(mode: str, stdout_bytes: bytes, summary: dict) -> tuple[str, str]:
    """№12.7.1/F156: локальное сохранение предложений/отчёта.

    Возвращает (статус, текст): "saved" | "duplicate" | "failed" |
    "none" и извлечённый текст ответа. Текст модели НЕ попадает в
    stdout контроллера. Каталог proposals (700), файлы 600.
    Дедупликация: идентичный ответ (sha256) уже сохранён — повторно
    не создаётся (это не ошибка). Отсутствие текста — "none" (ошибкой
    не считается). "failed" — обязательное предложение сохранить не
    удалось: вызывающий код обязан сменить статус на ошибку.
    """
    text = extract_model_text(stdout_bytes)
    if not text:
        return "none", ""
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    out_dir = PROJECT / ".config" / "llm-wiki" / "proposals"
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        os.chmod(out_dir, 0o700)
    except OSError:
        return "failed", text
    for existing in sorted(out_dir.glob("*.md")):
        try:
            head = existing.read_text(encoding="utf-8", errors="replace")[:200]
        except OSError:
            continue
        if f"sha256:{digest}" in head:
            return "duplicate", text
    stamp = dt.datetime.now().strftime("%Y-%m-%d_%H%M%S")
    path = out_dir / f"{mode}-{stamp}.md"
    if mode == "inbox" and read_automation_mode() == "auto":
        mode_notice = (
            "Автоматический режим. Предложения сформированы. "
            "Фактическое выполнение записи на момент "
            "создания этого файла ещё не подтверждено."
        )
    elif mode == "audit":
        mode_notice = (
            "Проверка базы знаний. "
            "Изменения в Notion не вносились."
        )
    else:
        mode_notice = (
            "Полуавтоматический режим. "
            "Решение принимает владелец. "
            "Автоматическая запись не выполняется."
        )
    body = (
        f"<!-- sha256:{digest} -->\n"
        f"# Предложения LLM Wiki ({mode})\n\n"
        f"Сформировано: {stamp} (Europe/Moscow). Режим: {mode}.\n"
        f"{mode_notice}\n\n"
        f"---\n\n{text}\n"
    )
    tmp = path.with_suffix(".md.tmp")
    try:
        tmp.write_text(body, encoding="utf-8")
        os.chmod(tmp, 0o600)
        tmp.replace(path)
    except OSError:
        try:
            if os.path.lexists(tmp):
                os.unlink(tmp)
        except OSError:
            pass
        return "failed", text
    summary["proposal_file"] = path.name
    return "saved", text


def run_model(
    mode: str,
    env: dict[str, str],
    timeout_sec: float,
    summary: dict,
    profile: dict,
    alive_ids: set[str] | None = None,
    allowed_ids_raw: list[str] | None = None,
    scratch: dict | None = None,
) -> tuple[str, str]:
    prompt_path = PROMPTS_DIR / f"{mode}.prompt.md"
    try:
        st = os.lstat(prompt_path)
    except OSError:
        raise ControlError("error", "prompt_missing")
    if not stat.S_ISREG(st.st_mode) or stat.S_ISLNK(st.st_mode):
        raise ControlError("error", "prompt_not_regular")
    titles = {
        "inbox": "LLM Wiki — контролируемая проверка входящих",
        "audit": "LLM Wiki — контролируемая проверка целостности",
    }
    # F106: заранее предоставляем модели проверенный перечень ID страниц
    # из зеркала — не доверяем самостоятельно сформированным идентификаторам.
    id_hint = ""
    if allowed_ids_raw:
        id_hint = (
            " Используй только эти идентификаторы страниц LLM Wiki из зеркала "
            "(другие не придумывай, несуществующие не запрашивай): "
            + ", ".join(allowed_ids_raw)
            + "."
        )
    command = [
        OC2,
        "run",
        "--standalone",
        "--archived",
        "--format",
        "json",
        "--model",
        profile["ref"],
        "--agent",
        AGENT_ID,
        "--auto",
        "--title",
        titles[mode],
        "--file",
        str(prompt_path),
        "Выполни инструкции из приложенного файла и заверши работу. "
        "Не выполняй действий вне этих инструкций." + id_hint,
    ]
    summary["llm_called"] = True
    try:
        proc = subprocess.Popen(
            command,
            cwd=str(PROJECT),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            start_new_session=True,
            close_fds=True,
        )
    except OSError:
        raise ControlError("model_unavailable", "oc2_start_failed")

    timed_out = False
    try:
        try:
            stdout_bytes, _stderr_bytes = proc.communicate(timeout=timeout_sec)
        except subprocess.TimeoutExpired:
            timed_out = True
            try:
                os.killpg(proc.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                stdout_bytes, _stderr_bytes = proc.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                stdout_bytes, _stderr_bytes = proc.communicate()
    except BaseException:
        if proc.poll() is None:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            try:
                proc.communicate(timeout=2)
            except subprocess.TimeoutExpired:
                pass
        raise
    summary["run_exit_code"] = proc.returncode
    status, detail = analyze_events(
        stdout_bytes, int(proc.returncode or 0), timed_out, summary, alive_ids
    )
    session_id = summary.pop("_session_id", None)
    if isinstance(session_id, str) and session_id:
        confirmed, confirm_detail = verify_session(session_id, env, profile, summary)
        if not confirmed and status == "success":
            status, detail = "unconfirmed", confirm_detail
    elif status == "success":
        summary["model_confirmed"] = False
        status, detail = "unconfirmed", "session_id_missing"
    # №12.7.1/F156: предложение сохраняется только после подтверждения
    # сессии и только при успешном статусе — неподтверждённый ответ
    # не выдаётся за готовое предложение.
    if status == "success":
        try:
            save_status, model_text = save_model_output(mode, stdout_bytes, summary)
        except Exception:
            save_status, model_text = "failed", ""
        summary["proposal_saved"] = save_status
        if scratch is not None:
            scratch["model_text"] = model_text
        if save_status == "failed":
            # Обязательное предложение не сохранено: ненулевой код
            # завершения (уведомление OnFailure срабатывает), материал
            # не объявляется обработанным, повторный запуск безопасен.
            return "error", "proposal_save_failed"
    else:
        summary["proposal_saved"] = "skipped_not_success"
    return status, detail


# ---------------------------------------------------------------------------
# Точка входа


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="LLM Wiki control (F100)")
    parser.add_argument("--mode", choices=["inbox", "audit"], required=True)
    parser.add_argument("--backend", choices=sorted(MODEL_PROFILES.keys()), default=None)
    parser.add_argument("--lock-wait", type=float, default=600.0)
    parser.add_argument("--timeout", type=float, default=2700.0)
    parser.add_argument("--max-age", type=float, default=21600.0)
    parser.add_argument("--local-min-mem-mb", type=int, default=LOCAL_MIN_MEM_MB_DEFAULT)
    parser.add_argument(
        "--retry-backoff",
        type=float,
        default=RETRY_BASE_BACKOFF_SEC,
        help="базовая пауза между попытками F103 (сек); растёт ×2^n",
    )
    args = parser.parse_args(argv)
    if (
        args.lock_wait < 0
        or args.timeout <= 0
        or args.max_age < 0
        or args.local_min_mem_mb <= 0
        or args.retry_backoff < 0
    ):
        parser.error("invalid numeric option")
    return args


def prepare_model_env(profile: dict, min_mem_mb: int, summary: dict) -> dict[str, str]:
    env = process_env(profile)
    if profile["local"]:
        # F105: работающий экземпляр используется без остановки; отсутствующий
        # запускается штатной user-службой после проверки ресурсов.
        ensure_local_server(profile, min_mem_mb, summary)
    else:
        check_model_free(profile)
    verify_agent_and_providers(env, profile)
    return env


def backup_freshness() -> dict:
    """№12.7/этап 2: состояние резервирования для последовательности
    обработки. Только чтение манифестов Pagesafe (без изменения копий);
    результат информационный — не блокирует работу. Свежесть — не
    старше 30 ч (ноктной прогон 01:30 MSK с запасом)."""
    roots = (
        Path("/media/v/2TB-VNESHNIY/Backups/LLM-Wiki-Notion"),
        Path("/run/media/v/2TB-VNESHNIY/Backups/LLM-Wiki-Notion"),
    )
    latest: dt.datetime | None = None
    latest_raw: str | None = None
    seen_root = False
    for root in roots:
        if not root.is_dir():
            continue
        seen_root = True
        for sub in ("manual", "daily", "weekly", "monthly", "yearly"):
            base = root / sub
            if not base.is_dir():
                continue
            try:
                copies = list(base.iterdir())
            except OSError:
                continue
            for copy in copies:
                manifest = copy / "manifest.json"
                if not manifest.is_file():
                    continue
                try:
                    data = json.loads(manifest.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError, UnicodeDecodeError):
                    continue
                finished = data.get("finished")
                if not isinstance(finished, str):
                    continue
                try:
                    moment = dt.datetime.fromisoformat(finished.replace("Z", "+00:00"))
                except ValueError:
                    continue
                if moment.tzinfo is None:
                    moment = moment.replace(tzinfo=dt.timezone.utc)
                if latest is None or moment > latest:
                    latest, latest_raw = moment, finished
    if latest is None:
        return {"state": "missing" if seen_root else "unavailable", "latest": None}
    age = dt.datetime.now(dt.timezone.utc) - latest
    return {
        "state": "ok" if age <= dt.timedelta(hours=30) else "stale",
        "latest": latest_raw,
        "age_hours": round(age.total_seconds() / 3600.0, 1),
    }


def read_automation_mode() -> str:
    """№12.7.1/F150: режим записи области work.

    По умолчанию semi-auto. Значение `auto` вносит только владелец в
    конфигурации области; код режим не включает самостоятельно.
    """
    try:
        data = json.loads(AREA_WORK_CONFIG.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return "semi-auto"
    if not isinstance(data, dict):
        return "semi-auto"
    mode = data.get("automation_mode", "semi-auto")
    return mode if mode in ("semi-auto", "auto") else "semi-auto"


def extract_plan_draft(text: str) -> dict | None:
    """№12.7.1/F151: извлечение машиночитаемого JSON-плана из ответа.

    План передаётся отдельно от Markdown-отчёта владельцу — блок
    ```json. Команды из ответа нейросети не исполняются; неполный,
    множественный или неоднозначный ответ → None — запись блокируется.
    Служебные поля (trusted, _integrity) модель формировать не может —
    их назначает только программа.
    """
    if not isinstance(text, str) or not text.strip():
        return None
    blocks = re.findall(r"```json\s*\n(.*?)\n```", text, flags=re.S)
    if len(blocks) != 1:
        return None
    def reject_duplicates(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate_json_key")
            result[key] = value
        return result

    def reject_constant(value):
        raise ValueError("invalid_json_constant")

    try:
        draft = json.loads(
            blocks[0],
            object_pairs_hook=reject_duplicates,
            parse_constant=reject_constant,
        )
    except (ValueError, RecursionError):
        return None
    if not isinstance(draft, dict):
        return None
    if not isinstance(draft.get("operations"), list) or not draft["operations"]:
        return None
    if "trusted" in draft or "_integrity" in draft:
        return None
    for op in draft["operations"]:
        if not isinstance(op, dict):
            return None
        if op.get("type") == "mark_processed":
            return None
        if any(
            key in op
            for key in (
                "op_id",
                "content_sha256",
                "index",
                "trusted",
                "_integrity",
            )
        ):
            return None
    return draft


def run_writer(mode: str, tail: list[str], summary: dict) -> dict:
    """№12.7.1/F150/F151: вызов исполнителя записи отдельным процессом.

    Связь — только файловый ввод/вывод и одна JSON-строка результата.
    Окружение процесса формируется заново (PATH/HOME/LANG): токен
    записи и переменные модели дочернему процессу не передаются.
    Результат возвращает вызывающему коду; в summary — только статусы.
    """
    env = {
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "HOME": os.environ.get("HOME", "/home/v"),
        "LANG": os.environ.get("LANG", "C.UTF-8"),
    }
    cmd = [sys.executable, "-B", str(WRITER_PATH), "--mode", mode, *tail]
    key = "writer_" + mode
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(PROJECT),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=WRITER_TIMEOUT_SEC,
            close_fds=True,
        )
    except subprocess.TimeoutExpired:
        summary[key] = {"status": "error", "detail": "writer_timeout"}
        return {"status": "error", "detail": "writer_timeout"}
    except OSError:
        summary[key] = {"status": "error", "detail": "writer_start_failed"}
        return {"status": "error", "detail": "writer_start_failed"}
    out = proc.stdout.decode("utf-8", errors="replace").strip()
    result: dict = {}
    for line in reversed(out.splitlines()):
        try:
            parsed = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict) and "status" in parsed:
            result = parsed
            break
    if not result:
        result = {
            "status": "error",
            "detail": "writer_output_unreadable",
            "exit": int(proc.returncode or 0),
        }
    summary[key] = {
        "status": result.get("status"),
        "detail": result.get("detail"),
        "exit": int(proc.returncode or 0),
        "plan_id": result.get("plan_id"),
    }
    return result


def _write_private_json(path: Path, payload: dict) -> None:
    """№12.7.1/F151: файл плана — 600, без перезаписи, без симлинков."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if os.path.lexists(path):
        raise ControlError("error", "plan_file_exists")
    data = json.dumps(payload, ensure_ascii=False, indent=1)
    fd = os.open(
        str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL
        | getattr(os, "O_NOFOLLOW", 0), 0o600
    )
    try:
        os.write(fd, data.encode("utf-8"))
        os.fsync(fd)
    finally:
        os.close(fd)


def auto_pipeline(preflight: dict, model_text: str, summary: dict) -> tuple[str, str]:
    """№12.7.1/F150: полная последовательность автоматического режима.

    Режим semi-auto (по умолчанию) — не выполняется. В auto:
    режим → свежесть зеркала → новые материалы → резервная копия и
    предварительный снимок журнала (F153) → JSON-план из ответа модели
    (F151) → программная проверка и подтверждение состояний
    (исполнитель) → выполнение разрешённых операций (исполнитель) →
    независимая проверка результата (внутри исполнителя) →
    mark_processed формирует контроллер (F152) → пост-снимок журнала.
    Qwen запускается вызывающим кодом до получения плана. Никакие
    команды из ответа модели не исполняются — только JSON-файлы.
    """
    # 1. Проверка режима работы (только владелец включает auto).
    mode_cfg = read_automation_mode()
    if mode_cfg != "auto":
        return "refused", "automation_mode_semi_auto"
    # 2. Свежесть зеркала (preflight уже выполнен вызывающим кодом).
    if not preflight.get("alive_ids"):
        return "unconfirmed", "mirror_not_fresh"
    # 3. Обнаружение новых материалов.
    if int(preflight.get("new_or_changed") or 0) < 1:
        return "no_new_materials", "all_materials_processed"

    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")

    # 4. Проверка резервной копии + обязательный предварительный
    #    снимок журнала (F153); не создался — автоматическая запись
    #    запрещена.
    snapshot = JOURNAL_SNAPSHOT_DIR / f"operations-pre-{stamp}.db"
    snap = run_writer("journal-backup", ["--backup-to", str(snapshot)], summary)
    if snap.get("status") != "success":
        return "error", "journal_backup_pre_required"
    # №12.7.8/F164: контрольную сумму создаёт исполнитель; контроллер
    # только читает её для итоговой сводки (дублирование исключено).
    snap_info: dict = {"path": str(snapshot)}
    try:
        sums = snapshot.with_suffix(".db.sha256")
        recorded = sums.read_text(encoding="utf-8").split()
        if len(recorded) != 2 or not re.fullmatch(r"[0-9a-f]{64}", recorded[0]):
            return "error", "journal_snapshot_checksum_invalid"
        if recorded[1] != snapshot.name:
            return "error", "journal_snapshot_checksum_name_mismatch"
        snap_info["sha256"] = recorded[0]
    except OSError:
        return "error", "journal_snapshot_checksum_missing"
    summary["journal_snapshot"] = snap_info

    # 5. Запуск локальной Qwen при необходимости — вызывающий код
    #    (prepare_model_env) до run_model.

    # 6. Получение структурированного плана (JSON отдельно от отчёта).
    draft = extract_plan_draft(model_text)
    if draft is None:
        # Неполный или неоднозначный ответ блокирует запись.
        return "unconfirmed", "plan_draft_missing_or_ambiguous"
    try:
        draft_path = PLANS_DIR / f"auto-{stamp}.draft.json"
        _write_private_json(draft_path, draft)
    except (ControlError, OSError):
        return "error", "plan_draft_write_failed"

    # 7-8. Программная проверка плана и подтверждение состояний
    #    источников/назначений исполнителем (строгий валидатор).
    plan_path = PLANS_DIR / f"auto-{stamp}.plan.json"
    planned = run_writer(
        "plan",
        ["--from-file", str(draft_path), "--out", str(plan_path),
         "--area", "work"],
        summary,
    )
    if planned.get("status") != "success":
        return (
            str(planned.get("status") or "error"),
            str(planned.get("detail") or "plan_failed"),
        )

    def execute_operations() -> tuple[str, str]:
        # 9-11. Передача плана исполнителю: выполнение разрешённых
        #    операций + независимая проверка результата (verify_applied).
        applied = run_writer("apply", ["--plan", str(plan_path), "--area", "work"], summary)
        if applied.get("status") != "success":
            return (
                str(applied.get("status") or "error"),
                str(applied.get("detail") or "apply_failed"),
            )

        if not isinstance(applied.get("operations"), list):
            return "unconfirmed", "writer_operations_missing"

        if not isinstance(applied.get("materials_ready"), list):
            return "unconfirmed", "writer_materials_ready_missing"

        # 12. Подтверждение обработки материала (F152): отметку формирует
        #    контроллер только для материалов, у которых ВСЕ операции
        #    подтверждены (частичное выполнение не считается обработкой).
        materials_ready = [
            str(s) for s in (applied.get("materials_ready") or [])
            if isinstance(s, str)
        ]
        if materials_ready:
            mark_ops: list[dict] = []
            cards_by_source = {}
            for op_info in applied.get("operations") or []:
                if not isinstance(op_info, dict):
                    continue
                src = op_info.get("source_id")
                if (
                    not isinstance(src, str)
                    or src not in materials_ready
                    or op_info.get("type") == "mark_processed"
                ):
                    continue
                # F162: цель отметки определяется по типу операции —
                # идентификатор блока вместо страницы не используется.
                op_type = op_info.get("type")

                if op_type == "create_card":
                    card = op_info.get("result_id")
                elif op_type == "append_card":
                    card = op_info.get("target_id")
                elif op_type in ("link_pages", "add_journal_entry"):
                    continue
                else:
                    return "owner_review", "unexpected_operation_type"

                if not isinstance(card, str) or not card:
                    return "owner_review", "card_id_missing"

                previous = cards_by_source.get(src)

                if previous is not None:
                    if previous != card:
                        return "owner_review", "multiple_cards_for_source"
                    continue

                cards_by_source[src] = card
                mark_ops.append({
                    "type": "mark_processed",
                    "source_id": src,
                    "target_id": card,
                    "content": "Обработка подтверждена контроллером.",
                    "reason": "F152: подтверждённые операции материала",
                    "depends_on": [],
                    "owner_review": False,
                })
            if set(cards_by_source) != set(materials_ready):
                return "owner_review", "material_card_unconfirmed"
            if mark_ops:
                # Источник не изменился после плана: версии источников
                # первого плана сохраняются для сверки со вторым.
                try:
                    plan1 = json.loads(plan_path.read_text(encoding="utf-8"))
                    src_before = {
                        k: (v or {}).get("source_last_edited_time")
                        for k, v in (plan1.get("trusted") or {}).items()
                    }
                except (OSError, json.JSONDecodeError, AttributeError):
                    src_before = {}
                mark_draft = {"version": "1.0", "operations": mark_ops}
                try:
                    mark_draft_path = PLANS_DIR / f"auto-{stamp}.mark.draft.json"
                    _write_private_json(mark_draft_path, mark_draft)
                except (ControlError, OSError):
                    return "error", "mark_draft_write_failed"
                mark_plan_path = PLANS_DIR / f"auto-{stamp}.mark.plan.json"
                mark_planned = run_writer(
                    "plan",
                    ["--from-file", str(mark_draft_path), "--out",
                     str(mark_plan_path), "--area", "work"],
                    summary,
                )
                if mark_planned.get("status") != "success":
                    # Отметка не создана — материал не обработан.
                    return (
                        str(mark_planned.get("status") or "error"),
                        str(mark_planned.get("detail") or "mark_plan_failed"),
                    )
                # Источник не изменился: версии второго плана обязаны
                # совпасть с первым (иначе — неоднозначность, не пишем).
                try:
                    plan2 = json.loads(mark_plan_path.read_text(encoding="utf-8"))
                    src_after = {
                        k: (v or {}).get("source_last_edited_time")
                        for k, v in (plan2.get("trusted") or {}).items()
                    }
                except (OSError, json.JSONDecodeError, AttributeError):
                    src_after = {}
                for op2 in plan2.get("operations", []):
                    entry = (plan2.get("trusted") or {}).get(
                        op2.get("op_id"), {}
                    )
                    before = src_before.get(op2.get("op_id"))
                    # Для mark_processed версия берётся из trusted первого
                    # плана по ИСХОДНОЙ операции материала: сверяем по
                    # source_id через содержимое trusted.
                    marker_version = entry.get("source_last_edited_time")
                    if before is None:
                        # Сопоставление по source_id первого плана.
                        for op1 in plan1.get("operations", []):
                            if op1.get("source_id") == op2.get("source_id"):
                                e1 = (plan1.get("trusted") or {}).get(
                                    op1.get("op_id"), {}
                                )
                                before = e1.get("source_last_edited_time")
                                break
                    if before is not None and marker_version != before:
                        return "owner_review", "source_changed_before_mark"
                    if before is None:
                        # Неоднозначность: версия источника первого плана
                        # не сопоставлена — отметка не выполняется.
                        return "owner_review", "mark_version_unconfirmed"
                mark_applied = run_writer(
                    "apply",
                    [
                        "--plan", str(mark_plan_path),
                        "--prior-plan", str(plan_path),
                        "--area", "work",
                    ],
                    summary,
                )
                if mark_applied.get("status") != "success":
                    return (
                        str(mark_applied.get("status") or "error"),
                        str(mark_applied.get("detail") or "mark_apply_failed"),
                    )

        # 13. Запись результатов в журнал: итог сохраняется в summary и
        #    в локальные предложения вызывающим кодом.
        # 14. Уведомление о проблемах — существующие OnFailure/notify.
        return "success", "auto_pipeline_completed"

    try:
        result = execute_operations()
    finally:
        # №12.7.9/F164: завершающий снимок выполняется ВСЕГДА — и при
        # частичном исполнении, и при исключении из execute_operations
        # (исходное исключение при этом не теряется). Ошибка снимка
        # не приводит к повторной записи: дальнейших вызовов apply нет.
        stamp2 = dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        snapshot2 = (
            JOURNAL_SNAPSHOT_DIR
            / f"operations-post-{stamp2}.db"
        )

        try:
            snap2 = run_writer(
                "journal-backup",
                ["--backup-to", str(snapshot2)],
                summary,
            )
            post_ok = snap2.get("status") == "success"
        except (OSError, ControlError):
            post_ok = False

        summary["journal_snapshot_post_ok"] = post_ok

    if not post_ok:
        summary["operation_status"] = result[0]
        summary["operation_detail"] = result[1]
        return "owner_review", "journal_backup_post_failed"
    return result


def main(argv: list[str] | None = None) -> int:
    started = now_utc()
    started_mono = time.monotonic()
    summary: dict = {
        "event": "llm_wiki_control",
        "mode": None,
        "status": None,
        "exit_code": None,
        "detail": None,
        "started_at": iso_utc(started),
        "finished_at": None,
        "duration_sec": None,
        "model_profile": None,
        "model": None,
        "model_confirmed": None,
        "agent": AGENT_ID,
        "llm_called": False,
        "tokens": None,
        "cost_usd": None,
        "notion_connected": None,
        "tools_ok": 0,
        "tools_failed": 0,
        "retries": 0,
        "run_exit_code": None,
        "preflight": None,
        "backup": None,
        "local_model_id": None,
        "local_model_context": None,
        "mem_available_mb": None,
        "mem_min_mb": None,
        # F103/F105/F106
        "attempts": 0,
        "retry_delays_sec": [],
        "qwen_start_count": 0,
        "qwen_stop_count": 0,
        "qwen_owned": False,
        "qwen_source": None,
        "qwen_ready_sec": None,
        "ids_mirror": False,
        "tool_input_seen": None,
        "page_ids_in_tools": 0,
    }
    lock_fd: int | None = None
    scratch: dict = {}
    profile: dict | None = None
    status = "error"
    detail = ""
    try:
        try:
            args = parse_args(sys.argv[1:] if argv is None else argv)
        except SystemExit:
            raise
        backend = args.backend or os.environ.get("LLM_WIKI_BACKEND", DEFAULT_BACKEND)
        if backend not in MODEL_PROFILES:
            raise ControlError("error", "backend_invalid")
        profile = MODEL_PROFILES[backend]
        summary["model_profile"] = backend
        summary["model"] = profile["ref"]
        summary["mode"] = args.mode
        # №12.7/этап 2: состояние резервирования в последовательности
        # обработки (информационно; отказ не останавливает полуавто).
        try:
            summary["backup"] = backup_freshness()
        except Exception:
            summary["backup"] = {"state": "check_failed", "latest": None}
        # Общий дедлайн на все попытки (вписывается в TimeoutStartSec=60min).
        deadline = started_mono + args.timeout
        attempts = 0
        alive_ids: set[str] | None = None
        allowed_ids_raw: list[str] | None = None
        while True:
            attempts += 1
            summary["attempts"] = attempts
            if attempts > 1 and deadline - time.monotonic() < 5:
                status = "timeout"
                detail = "retry_budget_exhausted"
                break
            # F103: flock берётся на каждую попытку; между попытками не удерживается.
            lock_fd = acquire_lock(args.lock_wait)
            try:
                if args.mode == "inbox":
                    preflight = preflight_inbox(args.max_age)
                    summary["preflight"] = preflight
                    summary["ids_mirror"] = True
                    alive_ids = set(preflight.get("alive_ids") or [])
                    allowed_ids_raw = list(preflight.get("alive_ids_raw") or [])
                    if preflight["new_or_changed"] == 0:
                        status = "no_new_materials"
                        detail = "all_materials_processed"
                    else:
                        env = prepare_model_env(profile, args.local_min_mem_mb, summary)
                        status, detail = run_model(
                            args.mode, env, deadline - time.monotonic(), summary,
                            profile, alive_ids, allowed_ids_raw, scratch,
                        )
                        # №12.7.1/F150: полная цепочка записи — только в
                        # auto-режиме (решение владельца + apply.enabled).
                        # В semi-auto (действующий режим) не выполняется.
                        if status == "success" and read_automation_mode() == "auto":
                            # F158: фаза записи — отдельный владелец общей
                            # блокировки: исполнитель захватит её сам;
                            # взаимная блокировка исключена (flock NB).
                            if lock_fd is not None:
                                release_lock(lock_fd)
                                lock_fd = None
                            status, detail = auto_pipeline(
                                preflight,
                                str(scratch.get("model_text") or ""),
                                summary,
                            )
                else:
                    if alive_ids is None:
                        alive_ids, allowed_ids_raw = load_alive_page_ids(summary)
                        if not summary.get("ids_mirror"):
                            alive_ids = None
                            allowed_ids_raw = None
                    env = prepare_model_env(profile, args.local_min_mem_mb, summary)
                    status, detail = run_model(
                        args.mode, env, deadline - time.monotonic(), summary,
                        profile, alive_ids, allowed_ids_raw,
                    )
                if profile["local"] and status == "timeout":
                    # Стабильный таймаут при живом сервере — иначе недоступность.
                    if probe_health(profile["health_url"]) != 200:
                        status = "model_unavailable"
                        detail = "local_server_lost_after_timeout"
            except ControlError as exc:
                status = exc.status
                detail = exc.detail
            finally:
                if lock_fd is not None:
                    release_lock(lock_fd)
                    lock_fd = None

            if status in ("success", "no_new_materials"):
                break
            if status not in RETRY_STATUSES:
                break
            if attempts >= MAX_ATTEMPTS:
                break
            # F103: учёт retryAfterMs либо экспоненциальный backoff; пауза —
            # без удержания flock; бюджет ограничен общим дедлайном.
            retry_ms = summary.pop("retry_after_ms", None)
            if isinstance(retry_ms, (int, float)) and not isinstance(retry_ms, bool) and retry_ms > 0:
                delay = float(retry_ms) / 1000.0
            else:
                delay = args.retry_backoff * (2 ** (attempts - 1))
            if time.monotonic() + delay >= deadline:
                break
            summary["retry_delays_sec"].append(round(delay, 1))
            # Модель не удерживаем загруженной во время паузы (§5 F103).
            if profile["local"]:
                release_qwen(summary)
            time.sleep(delay)
        # Остановка только собственного экземпляра при завершении (§2 F105).
        if profile is not None and profile["local"]:
            release_qwen(summary)
    except ControlError as exc:
        status = exc.status
        detail = exc.detail
    except SystemExit:
        raise
    except BaseException as exc:
        status = "error"
        detail = "internal_" + type(exc).__name__
    finally:
        if lock_fd is not None:
            release_lock(lock_fd)
        if profile is not None and profile.get("local"):
            release_qwen(summary)
        finished = now_utc()
        summary["status"] = status
        summary["exit_code"] = EXIT_CODES.get(status, 1)
        summary["detail"] = detail
        summary["finished_at"] = iso_utc(finished)
        summary["duration_sec"] = round(time.monotonic() - started_mono, 3)
        print(json.dumps(summary, ensure_ascii=False, separators=(",", ":")))
    return EXIT_CODES.get(status, 1)


if __name__ == "__main__":
    sys.exit(main())
