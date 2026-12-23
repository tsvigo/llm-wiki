"""Имитация Notion API для испытаний №12.5.3.

FakeNotion НАСЛЕДУЕТ реальный класс исполнителя и переопределяет только
низкоуровневый `_request` (маршрутизатор по памяти). Это значит, что
вся бизнес-логика исполнителя (пагинация F144, guard F116, проверки
F131/F139, канонические суммы F140) исполняется НАСТОЯЩИМ кодом поверх
искусственных ответов. Настоящая сеть заблокирована support.NetworkBlocker.
"""
from __future__ import annotations

import copy
import json
import urllib.parse

from support import load_writer

w = load_writer()


def iso(ts_ms: int = 1_700_000_000_000) -> str:
    """Стабильное ISO-время (фиксированные значения, не now())."""
    import datetime as dt

    return dt.datetime.fromtimestamp(
        ts_ms / 1000, dt.timezone.utc
    ).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class Store:
    """Искусственная база страниц/блоков + счётчики и инъекции."""

    def __init__(self, bot_id: str = "bot" + "0" * 32):
        self.pages: dict[str, dict] = {}
        self.children: dict[str, list[dict]] = {}
        self.write_count = 0          # изменяющие запросы (PATCH/POST)
        self.fail: dict = {}          # инъекции: {op: режим}
        self.bot_id = bot_id
        self._seq = 0

    def resolve(self, key: str) -> str | None:
        """Notion принимает ID с дефисами и без — приводим к хранимому."""
        if key in self.pages or key in self.children:
            return key
        target = key.replace("-", "").lower()
        for coll in (self.pages, self.children):
            for stored in coll:
                if stored.replace("-", "").lower() == target:
                    return stored
        return None

    # -- наполнение ------------------------------------------------------
    def add_page(self, page_id: str, parent_id: str | None, title: str,
                 edited: str | None = None) -> dict:
        page = {
            "object": "page",
            "id": page_id,
            "type": "page",
            "parent": ({"type": "page_id", "page_id": parent_id}
                       if parent_id else {"type": "workspace", "workspace": True}),
            "last_edited_time": edited or iso(1_700_000_000_000),
            "properties": {
                "title": {
                    "type": "title",
                    "title": [{"plain_text": title, "text": {"content": title}}],
                }
            },
            "archived": False,
        }
        self.pages[page_id] = page
        self.children.setdefault(page_id, [])
        return page

    def add_block(self, parent_id: str, text: str, block_type: str = "paragraph") -> dict:
        self._seq += 1
        block = {
            "object": "block",
            "id": f"blk{self._seq:031d}",
            "type": block_type,
            "parent": {"type": "page_id", "page_id": parent_id},
            "has_children": False,
        }
        if block_type == "paragraph":
            block["paragraph"] = {
                "rich_text": [{"type": "text", "text": {"content": text},
                               "plain_text": text}]
            }
        elif block_type == "child_page":
            block["child_page"] = {"title": text}
        self.children.setdefault(parent_id, []).append(block)
        return block

    def edit_page(self, page_id: str, edited: str) -> None:
        self.pages[page_id]["last_edited_time"] = edited

    def edit_block_text(self, parent_id: str, index: int, text: str) -> None:
        block = self.children[parent_id][index]
        block[block["type"]]["rich_text"][0]["text"]["content"] = text
        block[block["type"]]["rich_text"][0]["plain_text"] = text


class FakeNotion(w.Notion):
    """Наследует реальный Notion; заменяет только transport-слой."""

    store: Store = None  # назначается тестом на время прогонов

    def __init__(self, token: str) -> None:
        # Реальный __init__ не выполняется: сеть не нужна.
        self._token = token
        self._opener = None

    # -- маршрутизатор --------------------------------------------------
    def _request(self, method, path, body=None, timeout=30.0):
        # guard F116 исполняется настоящим кодом
        self._guard_request(method, path)
        s = FakeNotion.store
        if path.startswith("/users/me") and method == "GET":
            if s.fail.pop("users_me", None):
                raise w.WriterError("execution_error", "notion_transport:Injected")
            return 200, {"id": s.bot_id, "name": "Fake Integration"}
        if method == "GET" and path.startswith("/pages/"):
            pid_raw = urllib.parse.unquote(path[len("/pages/"):])
            pid = s.resolve(pid_raw) or pid_raw
            if s.fail.pop(f"get_page:{pid}", None) == "transport":
                raise w.WriterError("execution_error", "notion_transport:Injected")
            page = s.pages.get(pid)
            if page is None:
                return 404, {"object": "error", "code": "object_not_found"}
            return 200, copy.deepcopy(page)
        if method == "GET" and path.startswith("/blocks/") and "/children" not in path:
            bid_raw = urllib.parse.unquote(path[len("/blocks/"):])
            block = self._find_block(bid_raw)
            if block is None:
                return 404, {"object": "error", "code": "object_not_found"}
            return 200, copy.deepcopy(block)
        if method == "GET" and path.startswith("/blocks/") and path.endswith("/children") or (
            method == "GET" and "/children?" in path
        ):
            return self._children_response(path)
        if method == "PATCH" and "/children" in path:
            bid = urllib.parse.unquote(path.split("/blocks/")[1].split("/children")[0])
            return self._do_append(bid, body)
        if method == "POST" and path == "/pages":
            return self._do_create(body)
        raise w.WriterError("execution_error", "notion_path_not_allowed")

    def _find_block(self, block_id: str):
        for blocks in self.store.children.values():
            for block in blocks:
                if block["id"] == block_id:
                    return block
        return None

    def _children_response(self, path: str):
        s = FakeNotion.store
        base, _, query = path.partition("?")
        bid_raw = urllib.parse.unquote(base.split("/blocks/")[1].split("/children")[0])
        bid = s.resolve(bid_raw) or bid_raw
        params = urllib.parse.parse_qs(query)
        inject = s.fail.pop(f"children:{bid}", None)
        if inject == "transport":
            raise w.WriterError("execution_error", "notion_transport:Injected")
        items = s.children.get(bid, [])
        # Пагинация как у настоящего API.
        start = 0
        if "start_cursor" in params:
            cursor = params["start_cursor"][0]
            if inject == "loop_cursor" or cursor.startswith("loop"):
                start = 0
            else:
                try:
                    start = int(cursor)
                except ValueError:
                    return 400, {"object": "error", "code": "validation_error"}
        try:
            size = int(params.get("page_size", ["100"])[0])
        except ValueError:
            size = 100
        page = items[start:start + size]
        has_more = start + size < len(items)
        payload = {
            "object": "list",
            "results": copy.deepcopy(page),
            "has_more": has_more,
            "next_cursor": str(start + size) if has_more else None,
        }
        if inject == "no_has_more":
            payload.pop("has_more", None)
        elif inject == "bad_item":
            payload["results"] = payload["results"] + [{"object": "block"}]
            payload["has_more"] = False
            payload.pop("next_cursor", None)
        elif inject == "true_no_cursor":
            payload["has_more"] = True
            payload["next_cursor"] = None
        elif inject == "loop_cursor":
            payload["has_more"] = True
            payload["next_cursor"] = "loop0"
        return 200, payload

    def _do_append(self, block_id: str, body: dict):
        s = FakeNotion.store
        # Настоящий API принимает ID с дефисами и без — приводим к
        # хранимому ключу, как в GET-маршрутах (иначе ложный 404).
        bid = s.resolve(block_id)
        if bid is None:
            return 404, {"object": "error", "code": "object_not_found"}
        block_id = bid
        mode = s.fail.pop(f"patch:{block_id}", None)
        if mode == "transport":
            raise w.WriterError("execution_error", "notion_transport:Injected")
        if mode == "http500":
            return 500, {"object": "error", "code": "internal_server_error"}
        if mode == "http400":
            return 400, {"object": "error", "code": "validation_error"}
        if mode == "silent":
            # T27: ответ 200 с «результатами», но изменения не применены.
            n = len((body or {}).get("children", []))
            fake = []
            for _ in range(n):
                s._seq += 1
                fake.append({"object": "block", "id": f"blk{s._seq:031d}"})
            return 200, {"object": "list", "results": fake,
                         "has_more": False, "next_cursor": None}
        if block_id not in s.pages:
            return 404, {"object": "error", "code": "object_not_found"}
        if not isinstance(body, dict) or not isinstance(body.get("children"), list):
            return 400, {"object": "error", "code": "validation_error"}
        if len(body["children"]) > 100:
            return 400, {"object": "error", "code": "validation_error"}
        created = []
        for child in body["children"]:
            ctype = child.get("type", "paragraph")
            s._seq += 1
            block = {"object": "block", "id": f"blk{s._seq:031d}",
                     "type": ctype, "parent": {"type": "page_id", "page_id": block_id},
                     "has_children": False}
            if ctype == "paragraph":
                rich = child.get("paragraph", {}).get("rich_text", [])
                block["paragraph"] = {"rich_text": copy.deepcopy(rich)}
            else:
                block[ctype] = copy.deepcopy(child.get(ctype, {}))
            s.children.setdefault(block_id, []).append(block)
            created.append({"object": "block", "id": block["id"]})
        s.write_count += 1
        # Время страницы реально изменяется нашей операцией (F140).
        if block_id in s.pages:
            import datetime as dt
            s.pages[block_id]["last_edited_time"] = dt.datetime.now(
                dt.timezone.utc
            ).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        if s.fail.pop(f"also_edit:{block_id}", None):
            # Посторонняя правка СТАРОГО содержимого при нашей записи (F140).
            if s.children.get(block_id):
                s.edit_block_text(block_id, 0, "Посторонняя правка владельца.")
        return 200, {"object": "list", "results": created,
                     "has_more": False, "next_cursor": None}

    def _do_create(self, body: dict):
        s = FakeNotion.store
        mode = s.fail.pop("post_pages", None)
        if mode == "transport":
            raise w.WriterError("execution_error", "notion_transport:Injected")
        if mode == "http500":
            return 500, {"object": "error", "code": "internal_server_error"}
        if not isinstance(body, dict):
            return 400, {"object": "error", "code": "validation_error"}
        parent_raw = (body.get("parent") or {}).get("page_id")
        parent = s.resolve(parent_raw) if parent_raw else None
        if not parent or parent not in s.pages:
            return 404, {"object": "error", "code": "object_not_found"}
        props = body.get("properties") or {}
        title_items = props.get("title") or []
        title = "".join(x.get("text", {}).get("content", "") for x in title_items)
        s._seq += 1
        new_id = f"page{s._seq:030d}"
        import datetime as dt
        now = dt.datetime.now(dt.timezone.utc).isoformat(
            timespec="milliseconds"
        ).replace("+00:00", "Z")
        page = {"object": "page", "id": new_id, "type": "page",
                "parent": {"type": "page_id", "page_id": parent},
                "last_edited_time": now,
                "properties": {"title": {"type": "title", "title": [
                    {"plain_text": title, "text": {"content": title}}]}}}
        s.pages[new_id] = page
        s.children[new_id] = []
        for child in body.get("children", []):
            ctype = child.get("type", "paragraph")
            s._seq += 1
            block = {"object": "block", "id": f"blk{s._seq:031d}", "type": ctype,
                     "parent": {"type": "page_id", "page_id": new_id},
                     "has_children": False}
            if ctype == "paragraph":
                block["paragraph"] = copy.deepcopy(child.get("paragraph", {}))
            else:
                block[ctype] = copy.deepcopy(child.get(ctype, {}))
            s.children[new_id].append(block)
        s.write_count += 1
        return 200, {"object": "page", "id": new_id, "parent": page["parent"],
                     "last_edited_time": now}


def install_fake(w, store: Store):
    """Подменяет класс Notion в исполнителе на имитацию."""
    FakeNotion.store = store
    w.Notion = FakeNotion
    return FakeNotion


# -- типовые искусственные области --------------------------------------

def standard_ids() -> dict:
    """Синтетические ID (никогда не совпадают с рабочими страницами)."""
    return {
        "root": "aaaa0000-0000-4000-8000-000000000001",
        "sources": "aaaa0000-0000-4000-8000-000000000002",
        "inbox": "aaaa0000-0000-4000-8000-000000000003",
        "journal": "aaaa0000-0000-4000-8000-000000000004",
        "rules": "aaaa0000-0000-4000-8000-000000000005",
        "material": "aaaa0000-0000-4000-8000-000000000006",
        "card": "aaaa0000-0000-4000-8000-000000000007",
        "link_target": "aaaa0000-0000-4000-8000-000000000008",
        "foreign": "bbbb0000-0000-4000-8000-000000000009",
        "extra": "aaaa0000-0000-4000-8000-000000000010",
    }


def build_store(ids: dict, bot_id: str = "bot" + "0" * 32) -> Store:
    store = Store(bot_id)
    t0 = iso(1_700_000_000_000)
    store.add_page(ids["root"], None, "Test Wiki", t0)
    store.add_page(ids["sources"], ids["root"], "Sources", t0)
    store.add_page(ids["inbox"], ids["root"], "Inbox", t0)
    store.add_page(ids["journal"], ids["root"], "Journal", t0)
    store.add_page(ids["rules"], ids["root"], "Rules", t0)
    store.add_page(ids["material"], ids["inbox"], "Material", t0)
    store.add_page(ids["card"], ids["sources"], "Card A", t0)
    store.add_page(ids["link_target"], ids["sources"], "Card B", t0)
    store.add_page(ids["foreign"], ids["root"], "Foreign", t0)
    store.add_page(ids["extra"], ids["root"], "Extra", t0)
    store.add_block(ids["material"], "Оригинал материала: версия v1.")
    store.add_block(ids["card"], "Исходное содержимое карточки A.")
    store.add_block(ids["link_target"], "Исходное содержимое карточки B.")
    store.add_block(ids["journal"], "2026-01-01: первая запись журнала.")
    return store


def draft_op(**kw) -> dict:
    base = {
        "type": "append_card",
        "source_id": "aaaa0000-0000-4000-8000-000000000006",
        "target_id": "aaaa0000-0000-4000-8000-000000000007",
        "content": "Искусственное содержимое операции.",
        "reason": "испытательный сценарий",
        "owner_review": False,
        "depends_on": [],
    }
    base.update(kw)
    return base


def draft_plan(*ops) -> dict:
    return {"version": "1.0", "operations": [copy.deepcopy(o) for o in ops]}


def confirm(w, notion, area, plan: dict) -> dict:
    """Подтверждение плана через настоящий confirm_plan_states."""
    normalized, errors = w.validate_plan(plan)
    assert not errors, errors
    return w.confirm_plan_states(notion, area, normalized, None)
