"""Инфраструктура локальных испытаний №12.5.3.

Изоляция (§3 задания):
- все временные файлы/SQLite/планы/журналы — в
  .tmp/writer-tests-12.5.3/<сценарий>/;
- настоящая сеть блокируется на уровне socket;
- настоящих токенов нет (фиктивные файлы в изоляции);
- рабочая Notion, испытательная Notion, рабочий журнал, Notcrawl,
  внешний диск, OpenCode, Qwen, systemd недоступны;
- все внешние зависимости заменяются имитациями.
"""
from __future__ import annotations

import importlib.util
import json
import os
import shutil
import socket
import sqlite3
import unittest
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
WRITER_PATH = TESTS_DIR.parents[1] / "bin" / "llm-wiki-writer.py"
CONTROL_PATH = TESTS_DIR.parents[1] / "bin" / "llm-wiki-control.py"
PROJECT = TESTS_DIR.parents[3]  # корень LLM Wiki
TMP_ROOT = PROJECT / ".tmp" / "writer-tests-12.5.3"

_WRITER_MODULE = None


def load_writer():
    """Загружает исполнитель как модуль (имя с дефисом — через spec)."""
    global _WRITER_MODULE
    if _WRITER_MODULE is None:
        spec = importlib.util.spec_from_file_location(
            "llm_wiki_writer_under_test", WRITER_PATH
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _WRITER_MODULE = module
    return _WRITER_MODULE


def fresh_root(name: str) -> Path:
    root = TMP_ROOT / name
    if root.exists():
        shutil.rmtree(root)
    (root / "tokens").mkdir(parents=True, mode=0o700)
    (root / ".config" / "llm-wiki").mkdir(parents=True, mode=0o700)
    (root / ".config" / "llm-wiki" / "writer").mkdir(parents=True, mode=0o700)
    # Общая блокировка: файл должен существовать (как в проекте).
    lock = root / ".config" / "llm-wiki" / "backup.lock"
    lock.write_text("", encoding="utf-8")
    os.chmod(lock, 0o600)
    return root


def fake_mirror(root: Path, ids: list[str], parents: dict[str, str] | None = None) -> None:
    """Искусственное зеркало Notcrawl (только чтение, свои ID)."""
    data_dir = root / "mirror"
    data_dir.mkdir(parents=True, mode=0o700)
    db = data_dir / "notcrawl.db"
    con = sqlite3.connect(str(db))
    con.execute(
        "CREATE TABLE IF NOT EXISTS pages (id TEXT PRIMARY KEY,"
        " parent_id TEXT, alive INTEGER NOT NULL)"
    )
    for pid in ids:
        con.execute(
            "INSERT OR REPLACE INTO pages VALUES (?,?,1)",
            (pid, (parents or {}).get(pid, "")),
        )
    con.commit()
    con.close()
    os.chmod(db, 0o600)
    active = data_dir / "ACTIVE"
    active.write_text(str(db.resolve()) + "\n", encoding="utf-8")
    os.chmod(active, 0o600)


def isolate_writer(root: Path) -> object:
    """Перенаправляет все файловые константы исполнителя в изоляцию."""
    w = load_writer()
    w.PROJECT = root
    w.WRITER_DIR = root / ".config" / "llm-wiki" / "writer"
    w.AREA_FILES = {
        "work": w.WRITER_DIR / "area-work.json",
        "test": w.WRITER_DIR / "area-test.json",
    }
    w.LOCK_PATH = root / ".config" / "llm-wiki" / "backup.lock"
    w.APPLY_FLAG = w.WRITER_DIR / "apply.enabled"
    w.MIRROR_ACTIVE = root / "mirror" / "ACTIVE"
    w.TOKEN_PARENT = root / "tokens"
    # Сброс реентерабельного замка между тестами.
    w._LOCK_HOLDER.update(pid=None, depth=0, fd=None)
    return w


def write_token(root: Path, name: str, value: str = "ntn_faketoken_0123456789abcdef") -> Path:
    path = root / "tokens" / name
    path.write_text(f"NOTION_TOKEN={value}\n", encoding="utf-8")
    os.chmod(path, 0o600)
    return path


def write_area(
    w, root: Path, name: str, *, token_name: str, ids: dict[str, str],
    mirror_allowed: bool, no_overlap: bool, integration_id: str,
) -> dict:
    """Создаёт конфигурацию области в изоляции и возвращает её."""
    data = {
        "area": name,
        "root_page": ids["root"],
        "sections": {"sources": ids["sources"], "inbox": ids["inbox"],
                     "journal": ids["journal"]},
        "allowed_extra_sections": [ids["extra"]] if ids.get("extra") else [],
        "protected_pages": ids.get("protected", [ids["root"]]),
        "journal_db": f".config/llm-wiki/writer/data/{name}/operations.db",
        "plans_dir": f".config/llm-wiki/writer/plans/{name}",
        "token_file": str((root / "tokens" / token_name).resolve()),
        "integration_id": integration_id,
        "mirror_allowed": mirror_allowed,
        "no_overlap_confirmed": no_overlap,
    }
    path = w.AREA_FILES[name]
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.chmod(path, 0o600)
    (w.WRITER_DIR / "data" / name).mkdir(parents=True, exist_ok=True, mode=0o700)
    (w.WRITER_DIR / "plans" / name).mkdir(parents=True, exist_ok=True, mode=0o700)
    return data


class NetworkBlockedError(AssertionError):
    pass


class NetworkBlocker:
    """Запрет настоящих сетевых запросов: любая попытка — ошибка теста."""

    def __enter__(self):
        self._orig_connect = socket.socket.connect
        self._orig_create = socket.create_connection

        def blocked(*_a, **_k):
            raise NetworkBlockedError("real network access is forbidden in tests")

        socket.socket.connect = blocked
        socket.create_connection = blocked
        return self

    def __exit__(self, *exc):
        socket.socket.connect = self._orig_connect
        socket.create_connection = self._orig_create
        return False


class IsolatedTestCase(unittest.TestCase):
    """Базовый класс: изоляция + запрет сети для каждого теста."""

    scenario = "case"

    def setUp(self):
        self.root = fresh_root(self.scenario)
        self.net = NetworkBlocker()
        self.net.__enter__()
        self.addCleanup(self.net.__exit__, None, None, None)
        self.w = isolate_writer(self.root)

    def load_json(self, path: Path):
        return json.loads(Path(path).read_text(encoding="utf-8"))

    def write_json(self, path: Path, data) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        return path
