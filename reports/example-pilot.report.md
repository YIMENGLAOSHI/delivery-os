# 交付包校验报告 · EXAMPLE-PILOT-0001

> 本文件由 `tools/delivery_check.py seal` 生成，禁止手改。

| 项 | 值 |
| --- | --- |
| 交付包 | `templates/example-pilot` |
| 标题 | （虚构）样例试点：把可复算回执做成可验收的交付包 |
| 状态 | pilot |
| 样例 | true |
| 结论 | PASS |

## 汇总

| 状态 | 数量 |
| --- | --- |
| PASS | 39 |
| FAIL | 0 |
| NOT_VERIFIED | 3 |
| 合计 | 42 |

## 校验项

| 编号 | 分组 | 校验项 | 状态 | 说明 |
| --- | --- | --- | --- | --- |
| `PKG-STAGES` | package | 五类阶段文档齐全 | PASS | charter / milestone / acceptance / change-log / handover 均存在 |
| `PKG-MANIFEST` | package | 交付包清单存在、通过 schema 且与重算一致 | PASS | 清单与重算结果逐字段一致 |
| `PKG-FILES` | package | 清单登记的文件全部存在且哈希/字节数一致 | PASS | 全部文件哈希一致 |
| `PKG-UNLISTED` | package | 包内没有未登记的文件 | PASS | 包内文件全部登记在清单里 |
| `PKG-RECEIPTS` | package | 两份回执（验收 / 交付包）存在 | PASS | acceptance.receipt.json 与 package.receipt.json 均存在 |
| `SCH:00-需求确认/pilot-charter.json` | schema | 文档结构校验：00-需求确认/pilot-charter.json | PASS | 符合 pilot-charter.schema.json |
| `SCH:01-里程碑/M1.json` | schema | 文档结构校验：01-里程碑/M1.json | PASS | 符合 milestone.schema.json |
| `SCH:01-里程碑/M2.json` | schema | 文档结构校验：01-里程碑/M2.json | PASS | 符合 milestone.schema.json |
| `SCH:01-里程碑/M3.json` | schema | 文档结构校验：01-里程碑/M3.json | PASS | 符合 milestone.schema.json |
| `SCH:02-验收/acceptance-record.json` | schema | 文档结构校验：02-验收/acceptance-record.json | PASS | 符合 acceptance-record.schema.json |
| `SCH:03-变更/change-log.json` | schema | 文档结构校验：03-变更/change-log.json | PASS | 符合 change-log.schema.json |
| `SCH:04-交接/handover.json` | schema | 文档结构校验：04-交接/handover.json | PASS | 符合 handover.schema.json |
| `XREF-IDS` | crossref | package_id / charter_ref / acceptance_ref 跨文档一致 | PASS | 跨文档标识一致 |
| `XREF-CRITERIA` | crossref | 需求确认的每条验收标准都有验收结论 | PASS | 4 条判据全部有验收项 |
| `XREF-MILESTONES` | crossref | 里程碑与判据、验收项互相可解析 | PASS | 3 个里程碑引用全部可解析 |
| `XREF-CHANGELOG` | crossref | 变更记录只追加、引用可解析、改判据必须回指 charter | PASS | 变更记录顺序与引用一致 |
| `XREF-HANDOVER` | crossref | 交接记录覆盖全部验收项与未回滚的里程碑 | PASS | 交接覆盖完整 |
| `ACC:AI-01:EVIDENCE` | acceptance | 验收项 AI-01 的证据完整（存在 + 哈希一致） | PASS | 1 条证据全部可核 |
| `ACC:AI-01:LEVEL` | acceptance | 验收项 AI-01 的证据等级门槛与越级检查 | PASS | 证据支持 machine_checked，声称 machine_checked，判据要求 machine_checked |
| `ACC:AI-01:STATUS` | acceptance | 验收项 AI-01 的状态要件 | PASS | 状态 pass |
| `ACC:AI-02:EVIDENCE` | acceptance | 验收项 AI-02 的证据完整（存在 + 哈希一致） | PASS | 2 条证据全部可核 |
| `ACC:AI-02:LEVEL` | acceptance | 验收项 AI-02 的证据等级门槛与越级检查 | PASS | 证据支持 numerically_reproduced，声称 numerically_reproduced，判据要求 numerically_reproduced |
| `ACC:AI-02:STATUS` | acceptance | 验收项 AI-02 的状态要件 | PASS | 状态 pass |
| `ACC:AI-03:EVIDENCE` | acceptance | 验收项 AI-03 的证据完整（存在 + 哈希一致） | PASS | 2 条证据全部可核 |
| `ACC:AI-03:LEVEL` | acceptance | 验收项 AI-03 的证据等级门槛与越级检查 | PASS | 证据支持 numerically_reproduced，声称 numerically_reproduced，判据要求 numerically_reproduced |
| `ACC:AI-03:STATUS` | acceptance | 验收项 AI-03 的状态要件 | PASS | 状态 pass |
| `ACC:AI-04:EVIDENCE` | acceptance | 验收项 AI-04 的证据完整（存在 + 哈希一致） | PASS | 0 条证据全部可核 |
| `ACC:AI-04:LEVEL` | acceptance | 验收项 AI-04 的证据等级门槛与越级检查 | PASS | 证据支持 None，声称 None，判据要求 externally_validated |
| `ACC:AI-04:STATUS` | acceptance | 验收项 AI-04 的状态要件 | NOT_VERIFIED | 未验证：试点周期内未取得独立于交付方的第三方复算记录 |
| `PKG-ORPHAN-EVIDENCE` | acceptance | evidence/ 下没有未被任何验收项引用的文件 | PASS | 证据全部被引用 |
| `LVL-PACKAGE-CLAIM` | level | 包级声称等级不高于最弱验收项 | PASS | 状态 pilot，包级声称 None |
| `LVL-DELIVERED-GATE` | level | delivered 状态的门槛（全部 pass + 冻结 + 签字） | PASS | 未标 delivered，无需门槛 |
| `LVL-HANDOVER-CARRIED` | level | 交接带走的等级与验收记录逐项一致（不得在交接时升级） | PASS | 交接等级与验收记录一致 |
| `RCPT-ACCEPTANCE-HASH` | receipt | 验收回执 core_sha256 可重算（防篡改） | PASS | 回执哈希可重算 |
| `RCPT-ACCEPTANCE-DRIFT` | receipt | 验收回执与包内现状一致（无漂移） | PASS | 回执与包内文档、证据、schema 版本一致 |
| `RCPT-PACKAGE-HASH` | receipt | 交付包回执 core_sha256 可重算（防篡改） | PASS | 回执哈希可重算 |
| `RCPT-PACKAGE-DRIFT` | receipt | 交付包回执与清单、验收回执一致（无漂移） | PASS | 交付包回执与清单哈希、验收回执哈希一致 |
| `RCPT-EVIDENCE` | receipt | 证据引用的机器回执可重算 | PASS | 1 份机器回执全部可重算 |
| `BND-EXAMPLE` | boundary | 样例包边界（example 标记齐全、无客户/合同、不得标已交付） | PASS | 样例标记齐全 |
| `BND-NOT-VERIFIED` | boundary | 未验证项在 charter / 验收 / 交接 / 清单四处一致 | PASS | 2 条未验证项全部登记并移交 |
| `NV:AI-04` | boundary | 未验证项 AI-04（acceptance） | NOT_VERIFIED | 试点周期内未取得独立于交付方的第三方复算记录｜解除条件：独立方复算记录（party + reference + validated_at + 覆盖范围） |
| `NV:NV-01` | boundary | 未验证项 NV-01（charter） | NOT_VERIFIED | 样例包不含独立方证据；试点周期内未取得｜解除条件：独立方复算记录（party + reference + validated_at + 覆盖范围） |

## 验收项与证据等级

| 验收项 | 判据 | 状态 | 判据要求 | 证据支持 | 声称 |
| --- | --- | --- | --- | --- | --- |
| AI-01 | AC-01 | pass | machine_checked | machine_checked | machine_checked |
| AI-02 | AC-02 | pass | numerically_reproduced | numerically_reproduced | numerically_reproduced |
| AI-03 | AC-03 | pass | numerically_reproduced | numerically_reproduced | numerically_reproduced |
| AI-04 | AC-04 | not_verified | externally_validated | None | None |

包级声称等级：None

## 未验证项

| 来源 | 编号 | 原因 | 解除条件 | 责任人 |
| --- | --- | --- | --- | --- |
| charter | NV-01 | 样例包不含独立方证据；试点周期内未取得 | 独立方复算记录（party + reference + validated_at + 覆盖范围） | 验收负责人 / （示例角色）验收负责人 |
| acceptance | AI-04 | 试点周期内未取得独立于交付方的第三方复算记录 | 独立方复算记录（party + reference + validated_at + 覆盖范围） | 验收负责人 / （示例角色）验收负责人 |
| handover | AI-04 | 试点周期内未取得独立于交付方的第三方复算记录 | 独立方复算记录（party + reference + validated_at + 覆盖范围） | 验收负责人 / （示例角色）验收负责人 |
| handover | NV-01 | 需求确认阶段即已登记：样例包不含独立方证据 | 独立方复算记录（party + reference + validated_at + 覆盖范围） | 验收负责人 / （示例角色）验收负责人 |

## 回执

| 回执 | core_sha256 |
| --- | --- |
| 清单 package.json | 6300c0ae0617c37633e7acc394159e3a675e4f8aada22b0acdaf2c2bab024937 |
| 验收回执 | 3317b8e799b418e00ebf81731014202219ee58ea3fad4970e032daefab2d9c43 |
| 交付包回执 | 159c3b923beb487f4d6ec073ada2352797afba8b28bdf84d8117d5d059483026 |
