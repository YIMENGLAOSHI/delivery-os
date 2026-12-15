# 样例交付包 · EXAMPLE-PILOT-0001（虚构）

> **本包是格式夹具，不是真实交付。** 项目、角色、日期、签字与证据内容均为演示用途；
> 不含真实客户、合同或金额，也不代表任何真实系统的运行结果。

## 目录

| 目录 | 内容 |
| --- | --- |
| `00-需求确认/pilot-charter.json` | 试点章程：场景、范围、输入输出、验收标准（含要求的证据等级）、周期、成本假设、风险、退出条件、回滚条件、未验证项 |
| `01-里程碑/M1.json ~ M3.json` | 里程碑：交付物、负责的判据、责任人、状态、回滚条件 |
| `02-验收/acceptance-record.json` | 验收记录：逐条结论、证据、声称等级、签字 |
| `03-变更/change-log.json` | 追加式变更记录：原因、影响对象、回滚条件、对证据等级的影响 |
| `04-交接/handover.json` | 交接：范围、运维任务、带走的等级、未验证项移交、回滚与退回政策、签字 |
| `evidence/` | 证据文件（可定位、可哈希）；`evidence/repro/` 是可重跑脚本 |
| `receipts/` | 脚本生成的两份回执（验收回执、交付包回执） |
| `package.json` | 脚本生成的交付包清单（逐文件 SHA-256 与字节数） |

## 状态怎么读

| 状态 | 含义 |
| --- | --- |
| `pass` | 该验收项有证据、证据等级达到判据要求、声称等级不高于证据支持的水平 |
| `fail` | 判据未达成，必须写失败说明 |
| `not_verified` | 没有验证：必须写原因与解除条件，不得声称等级，必须移交到交接记录 |

包级状态三态：`concept`（设想）/ `pilot`（试点中）/ `delivered`（已交付）。
本包为 `pilot`：AC-04（独立第三方复算）未验证，因此不得声称已交付，也不得声称包级证据等级。

## 怎么校验

```bash
python3 tools/delivery_check.py check --package templates/example-pilot
python3 tools/delivery_check.py seal  --package templates/example-pilot --check   # 生成物是否与重算一致
```

重跑证据（验证「可复算」不是口头声明）：

```bash
cd templates/example-pilot
python3 evidence/repro/make_snapshot.py --in evidence/E-003-raw-input.csv --out /tmp/snapshot.csv
python3 evidence/repro/make_metrics.py  --in evidence/E-003-raw-input.csv --out /tmp/metrics.csv --seed 42
sha256sum /tmp/snapshot.csv /tmp/metrics.csv   # 应与登记的 output_sha256 一致
```

## 边界

- 证据是夹具：哈希真实可核，生成命令是包内脚本；但日志与回执内容为演示数据。
- 本包不构成任何线的交付，也不证明任何业务效果。
- 改本包任何文件后必须重跑 `seal`，否则 `check` 会因清单 / 回执漂移而 FAIL。
