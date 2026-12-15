# 校验规则说明 · tools/delivery_check.py

规范版本：1.0.0　·　入口：[`tools/delivery_check.py`](../tools/delivery_check.py)　·　Schema：[`schema/`](../schema/)

## 1. 校验什么

| 维度 | 问题 | 对应校验项 |
| --- | --- | --- |
| 完整性 | 五类阶段文档齐全？清单登记的文件都在、哈希都对？包内有没有未登记的文件？ | `PKG-STAGES` `PKG-MANIFEST` `PKG-FILES` `PKG-UNLISTED` `PKG-RECEIPTS` |
| 结构 | 每份文档符合自己的 JSON Schema？ | `SCH:<路径>` |
| 交叉引用 | 判据 / 里程碑 / 验收项 / 变更 / 交接之间的引用可解析且一致？ | `XREF-IDS` `XREF-CRITERIA` `XREF-MILESTONES` `XREF-CHANGELOG` `XREF-HANDOVER` |
| 证据 | 每条 pass 验收项都有证据？证据文件在包内、哈希一致？ | `ACC:<项>:EVIDENCE` `PKG-ORPHAN-EVIDENCE` |
| 证据等级 | 门槛满足？有没有越级？mock / 非独立外部验证有没有超上限？ | `ACC:<项>:LEVEL` `ACC:<项>:STATUS` `LVL-PACKAGE-CLAIM` `LVL-DELIVERED-GATE` `LVL-HANDOVER-CARRIED` |
| 回执 | `core_sha256` 可重算？回执与包内现状一致（无漂移）？证据引用的机器回执可重算？ | `RCPT-ACCEPTANCE-HASH` `RCPT-ACCEPTANCE-DRIFT` `RCPT-PACKAGE-HASH` `RCPT-PACKAGE-DRIFT` `RCPT-EVIDENCE` |
| 边界 | 样例包标记齐全、无客户 / 合同、不得标已交付？未验证项四处一致？ | `BND-EXAMPLE` `BND-NOT-VERIFIED` `NV:<编号>` |

## 2. 证据等级门槛（与 evidence-schema 五级量表对齐）

按「该等级自己的门槛」核验，不是逐级累积；`executed` 是所有高于 `generated` 等级的共同底线。

| 等级 | 必须提供 | 上限规则 |
| --- | --- | --- |
| `generated` | 可定位产物：`path` + `sha256` + `bytes` | — |
| `executed` | `produced_by{tool, version, command, environment}` | — |
| `machine_checked` | `machine_check{receipt_path, receipt_sha256, attestation}`；回执必须在包内、哈希可核、自带可重算的 `core_sha256` | `attestation=self_computed_example` 必须标 `mock=true`，最高 `executed` |
| `numerically_reproduced` | `reproduction{input_path, input_sha256, output_sha256, tolerance, deterministic=true, command}`；输入 / 输出 / 脚本哈希与包内文件一致 | — |
| `externally_validated` | `external_validation{party, independent=true, reference, validated_at}` | `independent=false` 最高 `numerically_reproduced` |

- `mock=true` 的证据最高 `executed`。
- 验收项的 `supported_level` = 各证据实际支持等级的最大值。
- pass 项必须：`supported_level ≥ required_level`（判据要求），且 `claimed_level ≤ supported_level`。
- 非 pass 项不得声称等级（`claimed_level` 必须为 null）。
- 包级 `claimed_level`：`delivered` 时必填且不得高于最弱 pass 项；其余状态必须为 null。

## 3. 状态与退出码

| 状态 | 含义 |
| --- | --- |
| `PASS` | 该校验项通过 |
| `FAIL` | 该校验项不通过（缺证据、越级、哈希不符、引用不可解析、回执漂移……） |
| `NOT_VERIFIED` | 明确登记的未验证项（验收项 `not_verified`、未被引用的证据文件、charter 未验证项） |

| 退出码 | 含义 |
| --- | --- |
| 0 | 无 FAIL（NOT_VERIFIED 允许；`--strict` 下不允许） |
| 1 | 存在 FAIL，或 `seal --check` 发现生成物漂移 |
| 2 | 用法 / IO 错误、schema 缺失或 `$ref` 无法解析 |

## 4. 确定性

- 报告、清单与回执**不含时间戳**；所有列表按键排序；JSON 统一 `sort_keys + 缩进 2 + UTF-8 + 末尾换行`。
- 哈希算法与 ria-lint `receipt.sha_obj` 一致：`json.dumps(sort_keys=True, ensure_ascii=False, separators=(",", ":"))` 的 UTF-8 SHA-256；
  哈希对象里禁止出现浮点数。
- `seal --check` 会重算清单、两份回执与报告，并与已提交文件**逐字节比对**；任何手改都会失败。

## 5. 生成物（禁止手改）

| 文件 | 生成方式 |
| --- | --- |
| `<包>/package.json` | `python3 tools/delivery_check.py seal --package <包>` |
| `<包>/receipts/acceptance.receipt.json` | 同上 |
| `<包>/receipts/package.receipt.json` | 同上 |
| `reports/<包名>.report.json`、`reports/<包名>.report.md` | 同上 |

手写文件：五类阶段文档、`evidence/` 下的证据、`<包>/README.md`。

## 6. 已知限制

- JSON Schema 只实现了 draft 2020-12 的实用子集（不支持远程 `$ref`、`$dynamicRef`、`unevaluatedProperties` 等）。
- 没有实现「证据早于本次构建」的 STALE 判定（ai-revit 有此口径）：本仓的证据以包内哈希 + 回执复算为准，不绑定 commit。
- 校验器只判结构、交叉引用、证据完整性与回执可复算，**不判断业务结论真伪**。
