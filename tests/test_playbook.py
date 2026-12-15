"""交付手册测试：五条线各一个最小试点，结构齐全、状态口径合法、不出现金额。"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLAYBOOK = ROOT / "docs" / "DELIVERY-PLAYBOOK.md"

LINES = [
    "drug-line",
    "ai-revit-refactored",
    "score-universal-ir",
    "ria-lint",
    "evidence-schema",
]
REQUIRED_SUBSECTIONS = [
    "### 场景",
    "### 输入 / 输出",
    "### 验收标准",
    "### 周期",
    "### 成本假设",
    "### 风险",
    "### 退出条件",
    "### 未验证项",
]
STATUS_WORDS = ("已交付", "试点中", "设想")
MONEY = re.compile(r"(\d[\d,.]*\s*(?:万元|元|美元|USD|CNY))|([$¥]\s*\d)")


def sections(text: str) -> dict[str, str]:
    result: dict[str, str] = {}
    current = None
    for line in text.splitlines():
        if line.startswith("## "):
            current = line[3:].strip()
            result[current] = ""
        elif current is not None:
            result[current] += line + "\n"
    return result


class PlaybookTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = PLAYBOOK.read_text(encoding="utf-8")
        cls.sections = sections(cls.text)

    def test_five_pilot_sections_exist(self):
        for repo in LINES:
            matches = [title for title in self.sections if repo in title]
            self.assertEqual(len(matches), 1, f"{repo} 应恰好有一个试点小节，实际 {matches}")

    def test_each_pilot_has_required_subsections(self):
        for repo in LINES:
            title = next(t for t in self.sections if repo in t)
            body = self.sections[title]
            for heading in REQUIRED_SUBSECTIONS:
                self.assertIn(heading, body, f"{repo} 缺少 {heading}")

    def test_each_pilot_declares_status_in_three_state_vocabulary(self):
        for repo in LINES:
            title = next(t for t in self.sections if repo in t)
            body = self.sections[title]
            self.assertIn("- **试点状态**：", body, repo)
            self.assertIn("- **仓库现状**：", body, repo)
            status_line = next(line for line in body.splitlines() if line.startswith("- **试点状态**："))
            self.assertTrue(any(word in status_line for word in STATUS_WORDS), status_line)

    def test_all_pilots_are_concept_stage(self):
        """没有跑过试点就不能写「试点中 / 已交付」。"""
        for repo in LINES:
            title = next(t for t in self.sections if repo in t)
            body = self.sections[title]
            status_line = next(line for line in body.splitlines() if line.startswith("- **试点状态**："))
            self.assertIn("设想", status_line, repo)

    def test_cost_assumptions_are_labelled_and_unit_based(self):
        for repo in LINES:
            title = next(t for t in self.sections if repo in t)
            body = self.sections[title]
            cost = body.split("### 成本假设", 1)[1].split("###", 1)[0]
            self.assertIn("假设", cost, repo)
            self.assertTrue(
                any(unit in cost for unit in ("人日", "计算小时", "person_day", "compute_hour")),
                f"{repo} 成本假设缺少投入口径",
            )

    def test_no_money_amounts_anywhere(self):
        hit = MONEY.search(self.text)
        self.assertIsNone(hit, f"手册出现金额：{hit.group(0) if hit else ''}")

    def test_summary_table_lists_all_lines(self):
        summary = next(body for title, body in self.sections.items() if title.startswith("6."))
        for repo in LINES:
            self.assertIn(repo, summary)

    def test_unverified_section_exists(self):
        self.assertTrue(any(title.startswith("7.") for title in self.sections))


if __name__ == "__main__":
    unittest.main()
