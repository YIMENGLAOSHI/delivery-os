"""schema 层测试：可解析、$ref 可解析、必填概念齐全、校验器正负控。"""
from __future__ import annotations

import json
import subprocess
import sys
import unittest

from helpers import ROOT, dc, load, registry

STAGE_FILES = [
    "pilot-charter.schema.json",
    "milestone.schema.json",
    "acceptance-record.schema.json",
    "change-log.schema.json",
    "handover.schema.json",
]


class SchemaFileTests(unittest.TestCase):
    def test_all_schema_files_exist(self):
        for name in STAGE_FILES + ["common.defs.json", "package-manifest.schema.json"]:
            self.assertTrue((dc.DEFAULT_SCHEMA_DIR / name).is_file(), name)

    def test_selftest_passes(self):
        proc = subprocess.run(
            [sys.executable, "tools/delivery_check.py", "selftest"],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("SELFTEST OK", proc.stdout)

    def test_stage_schemas_carry_mandated_concepts(self):
        """每份阶段 schema 都必须带：验收标准、证据等级、NOT_VERIFIED、责任人、回滚条件。"""
        for name in STAGE_FILES:
            text = json.dumps(registry().load(name), ensure_ascii=False)
            for needle in ("owner", "rollback_condition", "evidence_level"):
                self.assertIn(needle, text, f"{name} 缺少 {needle}")
            self.assertTrue(
                any(word in text for word in ("not_verified", "acceptance_criteria", "acceptance_refs", "criterion")),
                f"{name} 缺少验收标准 / 未验证项概念",
            )

    def test_evidence_level_enum_matches_tool_order(self):
        enum = registry().load("common.defs.json")["$defs"]["evidence_level"]["enum"]
        self.assertEqual(tuple(enum), dc.LEVELS)

    def test_no_currency_fields_in_schemas(self):
        """成本只登记投入口径：schema 里不允许出现金额字段。"""
        forbidden = {"amount", "price", "currency", "total_price", "contract_value", "revenue"}
        for name in STAGE_FILES + ["common.defs.json", "package-manifest.schema.json"]:
            text = json.dumps(registry().load(name), ensure_ascii=False)
            for key in forbidden:
                self.assertNotIn(f'"{key}"', text, f"{name} 出现金额字段 {key}")


class ValidatorTests(unittest.TestCase):
    def setUp(self):
        self.reg = registry()

    def test_example_charter_validates(self):
        charter = load(ROOT / "templates" / "example-pilot" / "00-需求确认" / "pilot-charter.json")
        errors = dc.validate(charter, self.reg.load("pilot-charter.schema.json"), self.reg, "pilot-charter.schema.json")
        self.assertEqual(errors, [])

    def test_missing_required_field_is_rejected(self):
        charter = load(ROOT / "templates" / "example-pilot" / "00-需求确认" / "pilot-charter.json")
        del charter["change_rule"]
        errors = dc.validate(charter, self.reg.load("pilot-charter.schema.json"), self.reg, "pilot-charter.schema.json")
        self.assertTrue(any(e["keyword"] == "required" and "change_rule" in e["message"] for e in errors), errors)

    def test_additional_property_is_rejected(self):
        charter = load(ROOT / "templates" / "example-pilot" / "00-需求确认" / "pilot-charter.json")
        charter["amount"] = 100
        errors = dc.validate(charter, self.reg.load("pilot-charter.schema.json"), self.reg, "pilot-charter.schema.json")
        self.assertTrue(any(e["keyword"] == "additionalProperties" for e in errors), errors)

    def test_example_package_must_not_carry_client(self):
        charter = load(ROOT / "templates" / "example-pilot" / "00-需求确认" / "pilot-charter.json")
        charter["scenario"]["client"] = {"name": "（虚构）某公司", "kind": "external"}
        errors = dc.validate(charter, self.reg.load("pilot-charter.schema.json"), self.reg, "pilot-charter.schema.json")
        self.assertTrue(any("client" in e["path"] for e in errors), errors)

    def test_bad_enum_and_format_are_rejected(self):
        charter = load(ROOT / "templates" / "example-pilot" / "00-需求确认" / "pilot-charter.json")
        charter["acceptance_criteria"][0]["required_level"] = "proven"
        charter["schedule"]["planned_start"] = "2026-13-45"
        errors = dc.validate(charter, self.reg.load("pilot-charter.schema.json"), self.reg, "pilot-charter.schema.json")
        keywords = {e["keyword"] for e in errors}
        self.assertIn("enum", keywords)
        self.assertIn("format", keywords)

    def test_not_verified_item_requires_reason_block(self):
        record = load(ROOT / "templates" / "example-pilot" / "02-验收" / "acceptance-record.json")
        target = next(i for i in record["items"] if i["id"] == "AI-04")
        del target["not_verified"]
        errors = dc.validate(record, self.reg.load("acceptance-record.schema.json"), self.reg, "acceptance-record.schema.json")
        self.assertTrue(any("not_verified" in e["message"] for e in errors), errors)

    def test_pass_item_must_not_carry_not_verified_block(self):
        record = load(ROOT / "templates" / "example-pilot" / "02-验收" / "acceptance-record.json")
        target = next(i for i in record["items"] if i["id"] == "AI-01")
        target["not_verified"] = {
            "reason": "测试用",
            "needed_to_verify": "测试用",
            "owner": {"role": "验收负责人", "name": "（示例角色）验收负责人"},
        }
        errors = dc.validate(record, self.reg.load("acceptance-record.schema.json"), self.reg, "acceptance-record.schema.json")
        self.assertTrue(any(e["keyword"] == "not" for e in errors), errors)


if __name__ == "__main__":
    unittest.main()
