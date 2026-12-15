"""负控：缺证据、越级、篡改、漂移、未验证项丢失必须失败。

每个用例都在样例包的临时副本上改一处，再重跑校验，断言目标校验项为 FAIL。
需要隔离「漂移」噪声的用例会先重新封存（reseal），让失败只落在目标校验项上。
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from helpers import check, copy_example, dc, details, dump, evidence, item, load, reseal, statuses


class NegativeControlTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def fresh(self) -> Path:
        return copy_example(self.tmp)

    def assert_fail(self, report: dict, check_id: str, needle: str | None = None) -> None:
        self.assertEqual(report["summary"]["verdict"], "FAIL", report["summary"])
        self.assertEqual(statuses(report)[check_id], "FAIL", f"{check_id} 应为 FAIL")
        if needle is not None:
            self.assertIn(needle, details(report)[check_id])

    # ---- 缺证据 -----------------------------------------------------------

    def test_pass_item_without_evidence_fails(self):
        pkg = self.fresh()
        path = pkg / "02-验收" / "acceptance-record.json"
        doc = load(path)
        item(doc, "AI-01")["evidence"] = []
        dump(path, doc)
        reseal(pkg)
        self.assert_fail(check(pkg), "ACC:AI-01:EVIDENCE", "缺证据")

    def test_missing_evidence_file_fails(self):
        pkg = self.fresh()
        (pkg / "evidence" / "E-001-validator-selftest.log").unlink()
        reseal(pkg)
        self.assert_fail(check(pkg), "ACC:AI-01:EVIDENCE", "文件不存在")

    def test_tampered_evidence_hash_fails(self):
        pkg = self.fresh()
        path = pkg / "02-验收" / "acceptance-record.json"
        doc = load(path)
        evidence(doc, "AI-01", "E-001")["sha256"] = "0" * 64
        dump(path, doc)
        reseal(pkg)
        self.assert_fail(check(pkg), "ACC:AI-01:EVIDENCE", "sha256 不符")

    def test_evidence_outside_evidence_dir_fails(self):
        pkg = self.fresh()
        path = pkg / "02-验收" / "acceptance-record.json"
        doc = load(path)
        entry = evidence(doc, "AI-01", "E-001")
        readme = pkg / "README.md"
        entry["path"] = "README.md"
        entry["sha256"] = dc.sha256_file(readme)
        entry["bytes"] = readme.stat().st_size
        dump(path, doc)
        reseal(pkg)
        self.assert_fail(check(pkg), "ACC:AI-01:EVIDENCE", "evidence/")

    # ---- 越级 -------------------------------------------------------------

    def test_overclaimed_level_fails(self):
        pkg = self.fresh()
        path = pkg / "02-验收" / "acceptance-record.json"
        doc = load(path)
        item(doc, "AI-02")["claimed_level"] = "externally_validated"
        dump(path, doc)
        reseal(pkg)
        self.assert_fail(check(pkg), "ACC:AI-02:LEVEL", "越级")

    def test_mock_evidence_cannot_claim_machine_checked(self):
        pkg = self.fresh()
        path = pkg / "02-验收" / "acceptance-record.json"
        doc = load(path)
        evidence(doc, "AI-01", "E-001")["mock"] = True
        dump(path, doc)
        reseal(pkg)
        self.assert_fail(check(pkg), "ACC:AI-01:LEVEL", "mock=true")

    def test_level_gate_missing_fields_fails(self):
        pkg = self.fresh()
        path = pkg / "02-验收" / "acceptance-record.json"
        doc = load(path)
        del evidence(doc, "AI-03", "E-005")["reproduction"]
        dump(path, doc)
        reseal(pkg)
        self.assert_fail(check(pkg), "ACC:AI-03:LEVEL", "reproduction")

    def test_required_level_must_match_charter(self):
        pkg = self.fresh()
        path = pkg / "02-验收" / "acceptance-record.json"
        doc = load(path)
        item(doc, "AI-02")["required_level"] = "machine_checked"
        dump(path, doc)
        reseal(pkg)
        self.assert_fail(check(pkg), "ACC:AI-02:LEVEL", "与 charter 判据不一致")

    def test_not_verified_item_must_not_claim_level(self):
        pkg = self.fresh()
        path = pkg / "02-验收" / "acceptance-record.json"
        doc = load(path)
        item(doc, "AI-04")["claimed_level"] = "generated"
        dump(path, doc)
        reseal(pkg)
        self.assert_fail(check(pkg), "ACC:AI-04:LEVEL", "不得声称")

    def test_delivered_with_not_verified_item_fails(self):
        pkg = self.fresh()
        acc_path = pkg / "02-验收" / "acceptance-record.json"
        handover_path = pkg / "04-交接" / "handover.json"
        acc = load(acc_path)
        acc["status"] = "delivered"
        acc["claimed_level"] = "machine_checked"
        dump(acc_path, acc)
        handover = load(handover_path)
        handover["status"] = "delivered"
        dump(handover_path, handover)
        reseal(pkg)
        report = check(pkg)
        self.assert_fail(report, "LVL-DELIVERED-GATE", "AI-04")
        self.assertEqual(statuses(report)["BND-EXAMPLE"], "FAIL")

    def test_package_level_overclaim_fails(self):
        pkg = self.fresh()
        acc_path = pkg / "02-验收" / "acceptance-record.json"
        acc = load(acc_path)
        acc["status"] = "delivered"
        acc["claimed_level"] = "externally_validated"
        dump(acc_path, acc)
        reseal(pkg)
        self.assert_fail(check(pkg), "LVL-PACKAGE-CLAIM", "最弱验收项")

    def test_non_delivered_package_must_not_claim_level(self):
        pkg = self.fresh()
        acc_path = pkg / "02-验收" / "acceptance-record.json"
        acc = load(acc_path)
        acc["claimed_level"] = "machine_checked"
        dump(acc_path, acc)
        reseal(pkg)
        self.assert_fail(check(pkg), "LVL-PACKAGE-CLAIM", "必须为 null")

    # ---- 回执 -------------------------------------------------------------

    def test_tampered_receipt_fails(self):
        pkg = self.fresh()
        path = pkg / "receipts" / "acceptance.receipt.json"
        receipt = load(path)
        receipt["core_sha256"] = "0" * 64
        dump(path, receipt)
        self.assert_fail(check(pkg), "RCPT-ACCEPTANCE-HASH", "不可复算")

    def test_receipt_drift_fails(self):
        """改了验收记录却不重新封存：回执与包内现状不一致。"""
        pkg = self.fresh()
        path = pkg / "02-验收" / "acceptance-record.json"
        doc = load(path)
        item(doc, "AI-01")["claimed_level"] = "executed"
        dump(path, doc)
        self.assert_fail(check(pkg), "RCPT-ACCEPTANCE-DRIFT", "漂移")

    def test_tampered_machine_receipt_fails(self):
        pkg = self.fresh()
        path = pkg / "evidence" / "E-002-selftest.receipt.json"
        receipt = load(path)
        receipt["passed"] = 6
        dump(path, receipt)
        reseal(pkg)
        self.assert_fail(check(pkg), "RCPT-EVIDENCE", "不可复算")

    def test_hand_edited_manifest_fails(self):
        pkg = self.fresh()
        path = pkg / "package.json"
        manifest = load(path)
        manifest["total_files"] = manifest["total_files"] + 1
        dump(path, manifest)
        report = check(pkg)
        self.assertEqual(report["summary"]["verdict"], "FAIL")
        self.assertEqual(statuses(report)["PKG-MANIFEST"], "FAIL")

    def test_unlisted_file_fails(self):
        pkg = self.fresh()
        (pkg / "evidence" / "E-999-stray.txt").write_text("未登记文件\n", encoding="utf-8")
        self.assert_fail(check(pkg), "PKG-UNLISTED", "未登记")

    # ---- 结构与引用 -------------------------------------------------------

    def test_missing_handover_fails(self):
        pkg = self.fresh()
        (pkg / "04-交接" / "handover.json").unlink()
        reseal(pkg)
        self.assert_fail(check(pkg), "PKG-STAGES", "handover")

    def test_criterion_without_acceptance_item_fails(self):
        pkg = self.fresh()
        path = pkg / "02-验收" / "acceptance-record.json"
        doc = load(path)
        doc["items"] = [i for i in doc["items"] if i["id"] != "AI-03"]
        dump(path, doc)
        reseal(pkg)
        self.assert_fail(check(pkg), "XREF-CRITERIA", "AC-03")

    def test_change_log_must_be_append_only(self):
        pkg = self.fresh()
        path = pkg / "03-变更" / "change-log.json"
        doc = load(path)
        doc["entries"][0]["seq"], doc["entries"][1]["seq"] = 2, 1
        dump(path, doc)
        reseal(pkg)
        self.assert_fail(check(pkg), "XREF-CHANGELOG", "seq")

    def test_criteria_change_must_be_referenced_by_charter(self):
        pkg = self.fresh()
        path = pkg / "00-需求确认" / "pilot-charter.json"
        doc = load(path)
        doc["change_refs"] = []
        dump(path, doc)
        reseal(pkg)
        self.assert_fail(check(pkg), "XREF-CHANGELOG", "change_refs")

    def test_downgrade_change_must_name_not_verified_items(self):
        pkg = self.fresh()
        path = pkg / "03-变更" / "change-log.json"
        doc = load(path)
        entry = next(e for e in doc["entries"] if e["id"] == "CL-002")
        del entry["not_verified_refs"]
        dump(path, doc)
        reseal(pkg)
        self.assert_fail(check(pkg), "XREF-CHANGELOG", "not_verified_refs")

    def test_milestone_level_must_match_charter(self):
        pkg = self.fresh()
        path = pkg / "01-里程碑" / "M2.json"
        doc = load(path)
        doc["acceptance_refs"][0]["required_level"] = "machine_checked"
        dump(path, doc)
        reseal(pkg)
        self.assert_fail(check(pkg), "XREF-MILESTONES", "不一致")

    def test_handover_must_not_upgrade_level(self):
        pkg = self.fresh()
        path = pkg / "04-交接" / "handover.json"
        doc = load(path)
        entry = next(e for e in doc["carried_levels"] if e["acceptance_item_ref"] == "AI-02")
        entry["level"] = "externally_validated"
        dump(path, doc)
        reseal(pkg)
        self.assert_fail(check(pkg), "LVL-HANDOVER-CARRIED", "不一致")

    # ---- 未验证项 ---------------------------------------------------------

    def test_not_verified_item_dropped_at_handover_fails(self):
        pkg = self.fresh()
        path = pkg / "04-交接" / "handover.json"
        doc = load(path)
        doc["not_verified_handover"] = [e for e in doc["not_verified_handover"] if e["ref"] != "AI-04"]
        dump(path, doc)
        reseal(pkg)
        self.assert_fail(check(pkg), "BND-NOT-VERIFIED", "AI-04")

    def test_orphan_evidence_is_reported_as_not_verified(self):
        pkg = self.fresh()
        (pkg / "evidence" / "E-999-orphan.txt").write_text("未被任何验收项引用\n", encoding="utf-8")
        reseal(pkg)
        report = check(pkg)
        self.assertEqual(statuses(report)["PKG-ORPHAN-EVIDENCE"], "NOT_VERIFIED")
        self.assertEqual(report["summary"]["verdict"], "PASS")


if __name__ == "__main__":
    unittest.main()
