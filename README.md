# delivery-os

[![CI](https://github.com/YIMENGLAOSHI/delivery-os/actions/workflows/ci.yml/badge.svg)](https://github.com/YIMENGLAOSHI/delivery-os/actions/workflows/ci.yml)

> [!NOTE]
> **📌 仓库状态** · 🟢 新建 · `Python`（零依赖） · **交付与产业化**
> 🏠 [账户主页](https://github.com/YIMENGLAOSHI) ｜ 🗂 [全目录 garden-index](https://github.com/YIMENGLAOSHI/garden-index) ｜ 📜 [运营登记 garden-registry](https://github.com/YIMENGLAOSHI/garden-registry)

**研究 → 试点 → 验收 → 交接 的交付操作系统**：把仓库里的方法（预注册、证据分级、追加式审计留痕）
变成可校验的交付包——五份阶段 Schema、一套样例交付包、一个零依赖校验器、一份五条线的试点手册。

本仓库只管「交付包必须满足什么」，不判断业务结论真伪，不登记客户、合同与金额。

## 交付物

| # | 交付物 | 文件 |
| --- | --- | --- |
| ① | 五份阶段 JSON Schema（pilot charter / milestone / acceptance record / change log / handover） | [`schema/`](schema/) · 共享定义 [`schema/common.defs.json`](schema/common.defs.json) |
| ② | 交付包清单 Schema（脚本生成物） | [`schema/package-manifest.schema.json`](schema/package-manifest.schema.json) |
| ③ | 一套完整样例交付包（虚构项目，标 `example`） | [`templates/example-pilot/`](templates/example-pilot/) |
| ④ | 零依赖校验器（完整性 + 证据覆盖 + 回执可复算） | [`tools/delivery_check.py`](tools/delivery_check.py) · 规则 [`docs/DELIVERY-CHECK-RULES.md`](docs/DELIVERY-CHECK-RULES.md) |
| ⑤ | 五条线的最小试点设计 | [`docs/DELIVERY-PLAYBOOK.md`](docs/DELIVERY-PLAYBOOK.md) |
| ⑥ | 门槛预注册 | [`prereg/0001-delivery-os-gates.md`](prereg/0001-delivery-os-gates.md) |
| ⑦ | 测试与 CI | [`tests/`](tests/) · [`.github/workflows/ci.yml`](.github/workflows/ci.yml) |

## 目录

```text
schema/                     五份阶段 schema + common.defs.json + package-manifest.schema.json
tools/delivery_check.py     校验器：check / seal / selftest
templates/example-pilot/    样例交付包（00-需求确认 → 01-里程碑 → 02-验收 → 03-变更 → 04-交接 + evidence/ + receipts/）
docs/DELIVERY-PLAYBOOK.md   五条线最小试点设计
docs/DELIVERY-CHECK-RULES.md 校验项、等级门槛、退出码、确定性
prereg/                     门槛预注册
reports/                    校验报告（脚本生成，禁止手改）
tests/                      unittest：schema / 样例包 / 负控 / 确定性 / 令牌扫描 / 手册
```

## 快速开始

```bash
# 无需安装任何依赖（Python 3.9+ 标准库）

python3 tools/delivery_check.py selftest                                   # schema 可解析 + 校验器正负控 + 哈希已知向量
python3 tools/delivery_check.py check --package templates/example-pilot    # 校验样例包
python3 tools/delivery_check.py seal  --package templates/example-pilot --check   # 生成物是否与重算逐字节一致
python3 -m unittest discover -s tests -v                                   # 测试（含「缺证据必须失败」负控）
```

`check` 退出码：0 = 无 FAIL（NOT_VERIFIED 允许，`--strict` 下不允许）；1 = 存在 FAIL；2 = 用法 / IO 错误。

## 状态怎么读

校验项三态（`tools/delivery_check.py` 输出）：

| 状态 | 含义 |
| --- | --- |
| `PASS` | 该校验项通过 |
| `FAIL` | 缺证据、越级、哈希不符、引用不可解析、回执漂移等 |
| `NOT_VERIFIED` | 明确登记的未验证项：必须写原因与解除条件，必须移交到交接记录 |

交付包三态（`status` 字段）：

| 状态 | 含义 |
| --- | --- |
| `concept`（设想） | 只有设计，没有执行证据 |
| `pilot`（试点中） | 有执行证据，但仍有未验证项；不得声称包级证据等级 |
| `delivered`（已交付） | 全部验收项 pass、无未验证项、charter 冻结、验收与交接均有签字 |

## 证据等级（沿用 evidence-schema 五级量表）

| 级别 | 含义 | 本仓门槛 |
| --- | --- | --- |
| `generated` | 产生候选 | 可定位产物（路径 + SHA-256） |
| `executed` | 工具真实运行 | `produced_by`（工具 / 版本 / 命令 / 环境） |
| `machine_checked` | 机器检查接受 | 包内回执 + 哈希 + attestation，回执自带可重算 `core_sha256` |
| `numerically_reproduced` | 数值复现 | 输入 / 输出哈希 + `deterministic=true` + 容差 + 命令 |
| `externally_validated` | 外部验证 | 独立方 + 来源 + 时间；`independent=false` 最高只到上一级 |

`mock=true` 最高 `executed`；声称等级不得高于证据实际支持的水平。

## 生成物（禁止手改）

| 文件 | 生成方式 |
| --- | --- |
| `templates/example-pilot/package.json` | `python3 tools/delivery_check.py seal --package templates/example-pilot` |
| `templates/example-pilot/receipts/*.receipt.json` | 同上 |
| `reports/example-pilot.report.json`、`reports/example-pilot.report.md` | 同上 |

手写文件：五类阶段文档、`evidence/` 下的证据与重跑脚本、`templates/example-pilot/README.md`。
生成物不含时间戳，`seal --check` 会重算并逐字节比对，任何手改都会失败。

## 验证状态

| 项目 | 状态 | 证据 |
| --- | --- | --- |
| schema 可解析、`$ref` 可解析、校验器正负控、哈希已知向量 | 已验证 | `python3 tools/delivery_check.py selftest` |
| 样例包结构、交叉引用、证据覆盖、等级门槛、回执可复算 | 已验证 | `reports/example-pilot.report.md`（脚本生成） |
| 缺证据 / 越级 / 篡改回执 / 回执漂移 / 未验证项丢失必须失败 | 已验证 | `tests/test_negative_controls.py` |
| 确定性（两次 seal 逐字节一致、报告稳定） | 已验证 | `tests/test_determinism.py` |
| 样例证据可由包内脚本重跑复现 | 已验证 | `tests/test_example_package.py::test_repro_scripts_reproduce_registered_hashes` |
| 仓库内无令牌形态字符串 | 已验证 | `tests/test_no_secrets.py` |
| 五条线试点手册结构与状态口径 | 已验证 | `tests/test_playbook.py` |
| GitHub Actions 实际运行结果 | 见 CI 徽标 | 本地已用同一组命令跑通 |
| 五条线的真实试点 | **未做** | 试点状态全部为「设想」，见 `docs/DELIVERY-PLAYBOOK.md` |
| 独立方复算（`externally_validated`） | **未做** | 样例包 AC-04 记 `not_verified` |
| STALE（证据早于本次构建）判定 | **未实现** | 记为已知限制，见 `docs/DELIVERY-CHECK-RULES.md` §6 |

## 边界

- 不编造客户、合同、金额；样例包强制 `client=null`、`contract_ref=null`，且不得标 `delivered`。
- 不承诺未验证收益；成本只登记投入口径（人日 / 周 / 计算小时）并标注假设。
- 不代替法务 / 合规签字。
- 校验器只判结构、交叉引用、证据完整性与回执可复算，**不判断业务结论真伪**。
- 仓库内不得出现任何访问令牌，见 `SECURITY.md` 与 `tests/test_no_secrets.py`。

## 关联仓库

验收与回执做法的来源（本次建仓前逐条读过）：

- [drug-line](https://github.com/YIMENGLAOSHI/drug-line) —— 预注册、钉版快照、RIA 回执与「未做」清单
- [ai-revit-refactored](https://github.com/YIMENGLAOSHI/ai-revit-refactored) —— `DELIVERY/` 交付包、逐文件 SHA-256 清单、PASS / STALE / NOT_VERIFIED
- [score-universal-ir](https://github.com/YIMENGLAOSHI/score-universal-ir) —— 复现胶囊 pack / verify / replay 与「配方不完整就不重放」
- [ria-lint](https://github.com/YIMENGLAOSHI/ria-lint) —— `core_sha256` 可复算回执与漂移检查
- [evidence-schema](https://github.com/YIMENGLAOSHI/evidence-schema) —— 五级证据量表与零依赖校验 CLI

本仓尚未登记进 garden-registry（待办，未验证）。

## License

MIT，见 [`LICENSE`](LICENSE)。
