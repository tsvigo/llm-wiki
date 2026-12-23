"""Группы A–C: формирование/повторное чтение плана, строгий JSON,
разрешённые операции, F135, F143, F148 (тесты T04/T06/T11/T12/T31)."""
from __future__ import annotations

import contextlib
import io
import json
import re

from support import IsolatedTestCase, write_area, write_token
import fakes
from fakes import FakeNotion, build_store, draft_op, draft_plan, install_fake, standard_ids


def run_main(w, argv) -> tuple[int, dict]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = w.main(argv)
    line = buf.getvalue().strip().splitlines()[-1]
    return code, json.loads(line)


class PlanDraftTests(IsolatedTestCase):
    scenario = "plan-draft"

    def setUp(self):
        super().setUp()
        self.ids = standard_ids()
        self.store = build_store(self.ids)
        install_fake(self.w, self.store)
        write_token(self.root, "writer.env")
        self.area = write_area(
            self.w, self.root, "work", token_name="writer.env", ids=self.ids,
            mirror_allowed=True, no_overlap=True, integration_id=self.store.bot_id,
        )

    def test_draft_validation_and_controller_plan_id(self):
        """A: черновик → валидация; plan_id назначает контроллер (F148)."""
        draft = draft_plan(draft_op())
        normalized, errors = self.w.validate_plan(draft)
        self.assertEqual(errors, [])
        self.assertRegex(normalized["plan_id"], r"^plan_\d{8}-\d{6}_[0-9a-f]{8}$")
        self.assertNotIn("trusted", normalized)

    def test_model_plan_id_ignored(self):
        """F148: plan_id нейросети не используется (даже враждебный)."""
        draft = draft_plan(draft_op())
        draft["plan_id"] = "../../etc/passwd"
        normalized, errors = self.w.validate_plan(draft)
        self.assertEqual(errors, [])
        self.assertNotEqual(normalized["plan_id"], "../../etc/passwd")
        self.assertRegex(normalized["plan_id"], r"^plan_\d{8}-\d{6}_[0-9a-f]{8}$")

    def test_confirm_creates_trusted_block(self):
        """F135: подтверждённый план получает отдельный блок trusted."""
        area = self.w.load_area("work")
        notion = FakeNotion("ntn_faketoken_0123456789abcdef")
        plan = self.w.validate_plan(draft_plan(draft_op()))[0]
        confirmed = self.w.confirm_plan_states(notion, area, plan, None)
        self.assertIn("trusted", confirmed)
        entry = list(confirmed["trusted"].values())[0]
        self.assertEqual(
            set(entry.keys()),
            {"source_last_edited_time", "source_content_sha256",
             "target_last_edited_time", "target_content_sha256", "version_marker"},
        )
        # Доверенные поля не вложены в операции.
        self.assertNotIn("source_content_sha256", confirmed["operations"][0])
        self.assertNotIn("expected_source_state", confirmed["operations"][0])

    def test_confirmed_plan_roundtrip(self):
        """A: формирование → сохранение → загрузка → проверка (F135)."""
        root = self.root
        area = self.w.load_area("work")
        notion = FakeNotion("ntn_faketoken_0123456789abcdef")
        plan = self.w.validate_plan(draft_plan(draft_op()))[0]
        confirmed = self.w.confirm_plan_states(notion, area, plan, None)
        out = root / ".config/llm-wiki/writer/plans/work/roundtrip.plan.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(confirmed, ensure_ascii=False), encoding="utf-8")
        reloaded = self.w.validate_plan(json.loads(out.read_text(encoding="utf-8")))
        self.assertEqual(reloaded[1], [])
        self.assertEqual(reloaded[0]["plan_id"], confirmed["plan_id"])
        self.assertEqual(
            [o["op_id"] for o in reloaded[0]["operations"]],
            [o["op_id"] for o in confirmed["operations"]],
        )

    def test_unknown_field_still_rejected(self):
        """B: проверка неизвестных полей не ослаблена."""
        draft = draft_plan(draft_op())
        draft["operations"][0]["evil_field"] = 1
        _, errors = self.w.validate_plan(draft)
        self.assertTrue(any("unknown_fields" in e for e in errors), errors)

    def test_trusted_in_draft_rejected_by_plan_mode(self):
        """F135: модель не может назначить доверенные значения."""
        draft = draft_plan(draft_op())
        plan = self.w.validate_plan(draft)[0]
        area = self.w.load_area("work")
        confirmed = self.w.confirm_plan_states(
            FakeNotion("ntn_faketoken_0123456789abcdef"), area, plan, None
        )
        path = self.root / "draft_with_trusted.json"
        self.write_json(path, confirmed)  # «подделка» плана моделью
        code, summary = run_main(
            self.w, ["--mode", "plan", "--from-file", str(path),
                     "--out", str(self.root / ".config/llm-wiki/writer/plans/work/p.plan.json")]
        )
        self.assertEqual(summary["status"], "invalid")
        self.assertEqual(summary["detail"], "trusted_in_draft")
        self.assertEqual(code, 1)

    def test_plan_creates_file_without_network(self):
        """A: формирование черновика без сети (токен не нужен)."""
        import os
        os.unlink(self.root / "tokens" / "writer.env")  # токен отсутствует
        path = self.root / "draft.json"
        self.write_json(path, draft_plan(draft_op()))
        code, summary = run_main(
            self.w, ["--mode", "plan", "--from-file", str(path),
                     "--out", str(self.root / ".config/llm-wiki/writer/plans/work/q.plan.json")]
        )
        self.assertEqual(summary["status"], "unconfirmed")
        self.assertEqual(summary["detail"], "plan_source_state_unconfirmed")
        out = self.root / ".config/llm-wiki/writer/plans/work/q.plan.json"
        self.assertTrue(out.is_file())
        saved = json.loads(out.read_text(encoding="utf-8"))
        self.assertNotIn("trusted", saved)

    def test_t04_two_cards_same_title(self):
        """T04: одинаковые заголовки разных источников — допустимо."""
        d = draft_plan(
            draft_op(type="create_card", title="Одинаковый",
                     target_id=self.ids["sources"]),
            draft_op(type="create_card", title="Одинаковый",
                     target_id=self.ids["sources"],
                     source_id="aaaa0000-0000-4000-8000-000000000011"),
        )
        normalized, errors = self.w.validate_plan(d)
        self.assertEqual(errors, [])

    def test_t06_missing_source(self):
        """T06: create_card без источника — отказ."""
        d = draft_plan(draft_op(type="create_card", title="X",
                                target_id=self.ids["sources"], source_id=""))
        _, errors = self.w.validate_plan(d)
        self.assertTrue(any("source_id_invalid" in e for e in errors), errors)

    def test_t11_duplicate_json_key(self):
        """T11: повторяющийся ключ JSON — отказ."""
        raw = '{"version":"1.0","version":"1.0","operations":[]}'
        with self.assertRaises(self.w.WriterError) as ctx:
            p = self.root / "dup.json"
            p.write_text(raw, encoding="utf-8")
            self.w.load_draft(str(p))
        self.assertIn("plan_json_invalid", ctx.exception.detail)

    def test_t12_too_many_ops(self):
        """T12: 21 операция — отказ."""
        d = draft_plan(*[draft_op(content=f"c{i}") for i in range(21)])
        _, errors = self.w.validate_plan(d)
        self.assertIn("limit_ops_exceeded", errors)

    def test_t31_six_sources_all_types(self):
        """F124/T31: 6 источников среди append — отказ (лимит на план)."""
        d = draft_plan(*[
            draft_op(source_id=f"aaaa0000-0000-4000-8000-0000000001{i:02d}")
            for i in range(6)
        ])
        _, errors = self.w.validate_plan(d)
        self.assertIn("limit_sources_exceeded", errors)

    def test_owner_review_must_be_bool(self):
        """F118/T-негатив: строка вместо bool — отказ."""
        d = draft_plan(draft_op(owner_review="true"))
        _, errors = self.w.validate_plan(d)
        self.assertIn("op[0]:owner_review_not_bool", errors)

    def test_journal_entry_without_source(self):
        """F111: add_journal_entry — операция без источника (правило)."""
        d = draft_plan(draft_op(type="add_journal_entry",
                                target_id=self.ids["journal"],
                                source_id=None))
        normalized, errors = self.w.validate_plan(d)
        self.assertEqual(errors, [])

    def test_op_id_stability_f143(self):
        """F143: op_id устойчив к порядку, пересчёту и формату ID."""
        d1 = draft_plan(draft_op(), draft_op(content="вторая"))
        n1 = self.w.validate_plan(d1)[0]
        # Изменение порядка независимых операций.
        d2 = draft_plan(draft_op(content="вторая"), draft_op())
        n2 = self.w.validate_plan(d2)[0]
        by_content1 = {o["content"]: o["op_id"] for o in n1["operations"]}
        by_content2 = {o["content"]: o["op_id"] for o in n2["operations"]}
        self.assertEqual(by_content1, by_content2)
        # Разное представление одного ID Notion → тот же op_id.
        dashed = "aaaa0000-0000-4000-8000-000000000006"
        plain = dashed.replace("-", "")
        self.assertEqual(
            self.w.validate_plan(draft_plan(draft_op(source_id=dashed)))[0]["operations"][0]["op_id"],
            self.w.validate_plan(draft_plan(draft_op(source_id=plain)))[0]["operations"][0]["op_id"],
        )

    def test_op_id_depends_on_source_version_f143(self):
        """F143: законное обновление источника → новый op_id (не дубликат)."""
        op = draft_op()
        v1 = self.w.stable_op_id({**op, "content_sha256": self.w.sha256_text(op["content"])}, "2026-01-01T00:00:00.000Z")
        v2 = self.w.stable_op_id({**op, "content_sha256": self.w.sha256_text(op["content"])}, "2026-02-01T00:00:00.000Z")
        v1_again = self.w.stable_op_id({**op, "content_sha256": self.w.sha256_text(op["content"])}, "2026-01-01T00:00:00.000Z")
        self.assertNotEqual(v1, v2)
        self.assertEqual(v1, v1_again)

    def test_plan_file_name_safe(self):
        """F148: --out вне разрешённого каталога — отказ."""
        path = self.root / ".config/llm-wiki/writer/plans/work/x.plan.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        self.write_json(path, draft_plan(draft_op()))
        code, summary = run_main(
            self.w, ["--mode", "plan", "--from-file", str(path),
                     "--out", str(self.root / "../../escape.plan.json")]
        )
        self.assertEqual(summary["status"], "refused")
        self.assertEqual(summary["detail"], "path_outside_allowed_dir")

    def test_plan_file_overwrite_forbidden(self):
        """F148: перезапись существующего плана запрещена."""
        out = self.root / ".config/llm-wiki/writer/plans/work/exists.plan.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text("{}", encoding="utf-8")
        src = self.root / "draft.json"
        self.write_json(src, draft_plan(draft_op()))
        code, summary = run_main(
            self.w, ["--mode", "plan", "--from-file", str(src), "--out", str(out)]
        )
        self.assertEqual(summary["status"], "refused")
        self.assertEqual(summary["detail"], "path_exists_overwrite_forbidden")
