"""令牌泄漏扫描：仓库文件与提交信息里不允许出现访问令牌。

本文件自身不会被误判：模式要求令牌本体（长度 ≥ 20 的随机串），而这里只有模式定义。
"""
from __future__ import annotations

import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

PATTERNS = {
    "GitHub 经典令牌": re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"),
    "GitHub 细粒度令牌": re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    "AWS Access Key ID": re.compile(r"AKIA[0-9A-Z]{16}"),
    "Slack 令牌": re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}"),
    "私钥块": re.compile(r"-----BEGIN (?:RSA |OPENSSH |EC |DSA )?PRIVATE KEY-----"),
}

SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", ".venv", "venv", ".cache", "node_modules"}
SKIP_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".pdf", ".zip", ".gz", ".whl", ".so", ".pyc"}


def iter_text_files():
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file():
            continue
        if any(part in SKIP_DIRS for part in path.relative_to(ROOT).parts):
            continue
        if path.suffix.lower() in SKIP_SUFFIXES:
            continue
        yield path


class NoSecretsTests(unittest.TestCase):
    def test_no_token_like_strings_in_files(self):
        hits = []
        for path in iter_text_files():
            text = path.read_bytes().decode("utf-8", errors="ignore")
            for label, pattern in PATTERNS.items():
                if pattern.search(text):
                    hits.append(f"{path.relative_to(ROOT)}: {label}")
        self.assertEqual(hits, [], "发现疑似令牌：\n" + "\n".join(hits))

    def test_no_token_like_strings_in_commit_messages(self):
        try:
            proc = subprocess.run(
                ["git", "-C", str(ROOT), "log", "--all", "--format=%B"],
                capture_output=True,
                text=True,
                timeout=60,
            )
        except (FileNotFoundError, subprocess.SubprocessError):
            self.skipTest("NOT_VERIFIED: 无法读取 git 提交历史")
        if proc.returncode != 0:
            self.skipTest("NOT_VERIFIED: 当前目录不是 git 仓库或没有提交历史")
        hits = [label for label, pattern in PATTERNS.items() if pattern.search(proc.stdout)]
        self.assertEqual(hits, [], f"提交信息中发现疑似令牌：{hits}")


if __name__ == "__main__":
    unittest.main()
