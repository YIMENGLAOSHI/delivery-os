#!/usr/bin/env python3
"""样例夹具：零模型（均值 / 中位数）+ 固定种子朴素基线，输出指标表（确定性、零依赖）。

用法：
    python3 evidence/repro/make_metrics.py --in evidence/E-003-raw-input.csv \
        --out evidence/E-005-metrics.csv --seed 42

确定性来源：固定划分（前 70% 训练、后 30% 测试）、整数运算的线性同余发生器、
固定 6 位小数格式、LF 换行、UTF-8 编码。
这里的「朴素模型」只是均值加固定种子扰动，用于演示「固定种子可复算」，不代表任何真实模型效果。
"""
from __future__ import annotations

import argparse
import csv
import io
import statistics
from pathlib import Path


def lcg(seed: int):
    state = seed
    while True:
        state = (state * 1103515245 + 12345) % (1 << 31)
        yield state / (1 << 31)


def mae(actual: list[float], predicted: list[float]) -> float:
    return sum(abs(a - p) for a, p in zip(actual, predicted)) / len(actual)


def rmse(actual: list[float], predicted: list[float]) -> float:
    return (sum((a - p) ** 2 for a, p in zip(actual, predicted)) / len(actual)) ** 0.5


def main() -> int:
    parser = argparse.ArgumentParser(description="样例夹具：生成确定性指标表")
    parser.add_argument("--in", dest="src", required=True)
    parser.add_argument("--out", dest="dst", required=True)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    rows = list(csv.DictReader(Path(args.src).read_text(encoding="utf-8").splitlines()))
    rows.sort(key=lambda row: row["sample_id"])
    values = [float(row["value"]) for row in rows]
    split = len(values) * 7 // 10
    train, test = values[:split], values[split:]

    mean_value = statistics.fmean(train)
    median_value = statistics.median(train)
    rng = lcg(args.seed)
    naive = [mean_value + (next(rng) - 0.5) * 0.2 for _ in test]

    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["model", "n_test", "mae", "rmse", "seed"])
    for name, predicted in (
        ("zero_mean", [mean_value] * len(test)),
        ("zero_median", [median_value] * len(test)),
        ("naive_seeded", naive),
    ):
        writer.writerow(
            [
                name,
                len(test),
                f"{mae(test, predicted):.6f}",
                f"{rmse(test, predicted):.6f}",
                args.seed,
            ]
        )

    Path(args.dst).write_text(buffer.getvalue(), encoding="utf-8")
    print(f"metrics rows=3 n_test={len(test)} seed={args.seed}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
