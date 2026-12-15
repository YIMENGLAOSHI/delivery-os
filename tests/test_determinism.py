"""确定性测试：生成物与报告不含时间戳，重算逐字节一致。"""
from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import EXAMPLE, ROOT, check, copy_example, dc, registry


class DeterminismTests(unittest.TestCase):
    def test_seal_twice_is_byte_identical(self):
        with tempfile.TemporaryDirectory() as tmp:
            pkg = copy_example(Path(tmp))
            generated = [
                pkg / "package.json",
                pkg / "receipts" / "acceptance.receipt.json",
                pkg / "receipts" / "package.receipt.json",
            ]
            first = {p: p.read_bytes() for p in generated}
            proc = subprocess.run(
                [sys.executable, str(ROOT / "tools" / "delivery_check.py"), "seal", "--package", str(pkg),
                 "--report-dir", str(Path(tmp) / "reports")],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            for path in generated:
                self.assertEqual(path.read_bytes(), first[path], f"{path.name} 两次封存不一致")

    def test_check_report_is_stable(self):
        first = dc.dumps(check(EXAMPLE))
        second = dc.dumps(check(EXAMPLE))
        self.assertEqual(first, second)

    def test_generated_artifacts_have_no_timestamp(self):
        for rel in ("package.json", "receipts/acceptance.receipt.json", "receipts/package.receipt.json"):
            text = (EXAMPLE / rel).read_text(encoding="utf-8")
            for needle in ("generated_at", "created_at", "sealed_at", "timestamp"):
                self.assertNotIn(needle, text, f"{rel} 含时间戳字段 {needle}")

    def test_canonical_hash_known_vectors(self):
        self.assertEqual(
            dc.sha_obj({}),
            "44136fa355b3678a1146ad16f7e8649e94fb4fc21fe77e8310c060f61caaff8a",
        )
        self.assertEqual(
            dc.sha_obj({"b": 1, "a": "示例", "c": [1, 2, {"z": None, "y": True}]}),
            "a49c00978a51776e8d491722452f2d8db0f719cd60db95f53be7bc724d4431e7",
        )

    def test_hash_is_independent_of_key_order(self):
        self.assertEqual(dc.sha_obj({"a": 1, "b": [1, 2]}), dc.sha_obj({"b": [1, 2], "a": 1}))

    def test_hash_rejects_floats(self):
        with self.assertRaises(ValueError):
            dc.sha_obj({"value": 1.5})

    def test_receipt_core_hash_is_reproducible(self):
        receipt = dc.json.loads((EXAMPLE / "receipts" / "acceptance.receipt.json").read_text(encoding="utf-8"))
        self.assertEqual(dc.sha_obj(dc.core_of(receipt)), receipt["core_sha256"])

    def test_schema_hash_provenance_is_recorded(self):
        receipt = dc.json.loads((EXAMPLE / "receipts" / "acceptance.receipt.json").read_text(encoding="utf-8"))
        self.assertEqual(receipt["schema_sha256"], registry().schema_sha256())


if __name__ == "__main__":
    unittest.main()
