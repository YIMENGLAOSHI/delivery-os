#!/usr/bin/env python3
"""样例夹具：把原始输入规范化成快照（确定性、零依赖、仅标准库）。

用法：
    python3 evidence/repro/make_snapshot.py --in evidence/E-003-raw-input.csv \
        --out evidence/E-004-snapshot.csv

确定性来源：按 sample_id 排序、逐行 value 的 SHA-256、LF 换行、UTF-8 编码。
本脚本只服务样例交付包，不属于任何真实系统的产物链。
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description="样例夹具：生成确定性快照")
    parser.add_argument("--in", dest="src", required=True)
    parser.add_argument("--out", dest="dst", required=True)
    args = parser.parse_args()

    text = Path(args.src).read_text(encoding="utf-8")
    rows = list(csv.DictReader(text.splitlines()))
    rows.sort(key=lambda row: row["sample_id"])

    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["sample_id", "value", "value_sha256"])
    for row in rows:
        digest = hashlib.sha256(row["value"].encode("utf-8")).hexdigest()
        writer.writerow([row["sample_id"], row["value"], digest])

    Path(args.dst).write_text(buffer.getvalue(), encoding="utf-8")
    print(f"snapshot rows={len(rows)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
