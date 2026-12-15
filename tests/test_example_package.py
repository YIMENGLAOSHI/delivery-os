"""样例交付包测试：必须通过校验、必须自洽、证据必须真的能重跑复现。"""
from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import ACCEPTANCE, EXAMPLE, ROOT, check, copy_example, dc, load, statuses

ALLOWED_COST_UNITS = {"person_day", "week", "compute_hour", "storage_gb_month", "unitless"}
FORBIDDEN_KEYS = {"amount", "price", "currency", "total_price", "contract_value", "revenue"}


def walk_keys(node):
    if isinstance(node, dict):
        for key, value in node.items():
            yield key
            yield from walk_keys(value)
    elif isinstance(node, list):
        for value in node:
            yield from walk_keys(value)


class ExamplePackageTests(unittest.TestCase):
    def test_check_cli_passes_without_fail(self):
        proc = subprocess.run(
            [sys.executable, "tools/delivery_check.py", "check", "--package", "templates/example-pilot"],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("FAIL=0", proc.stdout)
        self.assertIn("verdict=PASS", proc.stdout)

    def test_report_has_no_fail_and_lists_not_verified(self):
        report = check(EXAMPLE)
        self.assertEqual(report["summary"]["FAIL"], 0)
        self.assertEqual(report["summary"]["verdict"], "PASS")
        self.assertGreaterEqual(report["summary"]["NOT_VERIFIED"], 1)
        ids = {c["id"] for c in report["checks"] if c["status"] == "NOT_VERIFIED"}
        self.assertIn("NV:AI-04", ids)
        self.assertIn("NV:NV-01", ids)

    def test_five_stage_documents_present(self):
        kinds = {dc._kind_of(load(p)) for p in EXAMPLE.rglob("*.json") if "evidence" not in p.parts}
        for kind in dc.STAGE_KINDS:
            self.assertIn(kind, kinds)

    def test_everything_is_marked_example_without_client_or_contract(self):
        for path in EXAMPLE.rglob("*.json"):
            if "evidence" in path.parts or path.name == "package.json" or "receipts" in path.parts:
                continue
            doc = load(path)
            self.assertIs(doc.get("example"), True, path.name)
            self.assertTrue(doc.get("example_note"), path.name)
        charter = load(EXAMPLE / "00-需求确认" / "pilot-charter.json")
        self.assertIsNone(charter["scenario"]["client"])
        self.assertIsNone(charter["scenario"]["contract_ref"])

    def test_no_amount_or_contract_fields_anywhere(self):
        for path in EXAMPLE.rglob("*.json"):
            doc = load(path)
            for key in walk_keys(doc):
                self.assertNotIn(key, FORBIDDEN_KEYS, f"{path.name} 出现金额字段 {key}")
        charter = load(EXAMPLE / "00-需求确认" / "pilot-charter.json")
        for entry in charter["cost_assumptions"]:
            self.assertIn(entry["unit"], ALLOWED_COST_UNITS)
            self.assertTrue(entry["assumptions"])

    def test_package_status_is_pilot_not_delivered(self):
        record = load(ACCEPTANCE)
        handover = load(EXAMPLE / "04-交接" / "handover.json")
        self.assertEqual(record["status"], "pilot")
        self.assertEqual(handover["status"], "pilot")
        self.assertIsNone(record["claimed_level"])

    def test_repro_scripts_reproduce_registered_hashes(self):
        """证据里的「可复算」不是口头声明：重跑包内脚本必须得到登记的输出哈希。"""
        with tempfile.TemporaryDirectory() as tmp:
            pkg = copy_example(Path(tmp))
            record = load(pkg / "02-验收" / "acceptance-record.json")
            out_dir = Path(tmp) / "out"
            out_dir.mkdir()
            for item_id, evidence_id in (("AI-02", "E-004"), ("AI-03", "E-005")):
                entry = next(
                    ev
                    for it in record["items"]
                    if it["id"] == item_id
                    for ev in it["evidence"]
                    if ev["id"] == evidence_id
                )
                rep = entry["reproduction"]
                script = pkg / rep["script_path"]
                out_path = out_dir / Path(rep.get("output_path") or entry["path"]).name
                cmd = [
                    sys.executable,
                    str(script),
                    "--in",
                    rep["input_path"],
                    "--out",
                    str(out_path),
                ]
                if rep.get("seed") is not None:
                    cmd += ["--seed", str(rep["seed"])]
                proc = subprocess.run(cmd, cwd=pkg, capture_output=True, text=True)
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertEqual(dc.sha256_file(out_path), rep["output_sha256"], f"{evidence_id} 重跑哈希不一致")

    def test_strict_mode_rejects_package_with_not_verified(self):
        proc = subprocess.run(
            [sys.executable, "tools/delivery_check.py", "check", "--package", "templates/example-pilot", "--strict", "--quiet"],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)

    def test_committed_artifacts_are_in_sync(self):
        proc = subprocess.run(
            [sys.executable, "tools/delivery_check.py", "seal", "--package", "templates/example-pilot", "--check"],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_committed_report_matches_fresh_check(self):
        report = check(EXAMPLE)
        committed = (ROOT / "reports" / "example-pilot.report.json").read_text(encoding="utf-8")
        self.assertEqual(dc.dumps(report), committed)

    def test_evidence_receipt_is_recomputable(self):
        receipt = load(EXAMPLE / "evidence" / "E-002-selftest.receipt.json")
        self.assertEqual(dc.sha_obj(dc.core_of(receipt)), receipt["core_sha256"])

    def test_handover_does_not_upgrade_levels(self):
        record = load(ACCEPTANCE)
        handover = load(EXAMPLE / "04-交接" / "handover.json")
        claimed = {i["id"]: i["claimed_level"] for i in record["items"]}
        carried = {e["acceptance_item_ref"]: e["level"] for e in handover["carried_levels"]}
        self.assertEqual(claimed, carried)
        report = check(EXAMPLE)
        self.assertEqual(statuses(report)["LVL-HANDOVER-CARRIED"], "PASS")


if __name__ == "__main__":
    unittest.main()
