# 预注册 0001：交付操作系统的校验门槛

- 编号：`0001-delivery-os-gates`
- 状态：**预注册**（本文件在任何真实试点产生结果之前提交）
- 范围：只定义「交付包必须满足什么」，不声称任何业务效果
- 变更规则：结果与本文件不一致时，不得修改本文件去迁就结果；必须新开预注册编号或新开变更记录

## 0. 目的

把「研究 → 试点 → 验收 → 交接」写成可机器校验的门槛，让「已交付 / 试点中 / 设想」三种状态有客观判据，
而不是靠汇报口径。本预注册只回答一个问题：

> 一个交付包在什么条件下可以说「已交付」，在什么条件下只能说「试点中」？

## 1. 假设与判据

| 编号 | 假设 | 判据 |
| --- | --- | --- |
| H0 | 交付包是可校验的对象：文档、证据、清单、回执都在包内且可哈希 | 清单逐文件 SHA-256 与字节数一致 |
| H1 | 缺证据必须失败：pass 却没有证据的验收项不能通过 | `ACC:<项>:EVIDENCE` 为 FAIL |
| H2 | 不得越级：声称等级不得高于证据实际支持的水平 | `ACC:<项>:LEVEL` / `LVL-PACKAGE-CLAIM` 为 FAIL |
| H3 | 回执可复算且不漂移 | `RCPT-*-HASH` / `RCPT-*-DRIFT` 为 PASS |
| H4 | 未验证项不得在交接时消失 | `BND-NOT-VERIFIED` 为 PASS，且未验证项出现在交接记录里 |

H1 ~ H4 是**通过 / 失败判据**，由 `tools/delivery_check.py` 判定，不靠人工结论。

## 2. 状态定义（冻结）

| 状态 | 判据 |
| --- | --- |
| `delivered`（已交付） | 全部验收项 pass、无未验证项、charter 冻结、验收与交接均有签字、包级声称等级不高于最弱验收项 |
| `pilot`（试点中） | 有执行证据，但存在未验证项或未完成验收项；不得声称包级证据等级 |
| `concept`（设想） | 只有设计，没有执行证据 |

## 3. 证据分级

沿用 evidence-schema 五级量表：`generated < executed < machine_checked < numerically_reproduced < externally_validated`。
本预注册只约束「最多允许声称什么」，不判断结论真伪。

## 4. 停止条件

1. 校验器出现「缺证据却 PASS」或「越级却 PASS」→ 停止，先修校验器，不得放宽判据。
2. `seal --check` 出现漂移 → 停止交付，重跑 `seal` 后再提交。
3. 样例包被标为 `delivered` 或出现客户 / 合同字段 → 停止，改回夹具定位。

## 5. 排除项

- 不判断业务或科学结论的真伪。
- 不登记客户、合同、金额与收益。
- 不替代法务 / 合规签字。
- 不实现「证据早于本次构建」的 STALE 判定（记为已知限制）。

## 6. 复现命令

```bash
python3 tools/delivery_check.py selftest
python3 tools/delivery_check.py check --package templates/example-pilot
python3 tools/delivery_check.py seal  --package templates/example-pilot --check
python3 -m unittest discover -s tests -v
```

## 7. 本预注册的验证状态

| 项 | 状态 |
| --- | --- |
| 门槛已在样例包上跑通 | 已验证（`reports/example-pilot.report.md`，脚本生成） |
| 负控（缺证据 / 越级 / 篡改回执 / 漂移 / 未验证项丢失） | 已验证（`tests/test_negative_controls.py`） |
| 确定性（两次 seal 逐字节一致） | 已验证（`tests/test_determinism.py`） |
| 真实试点上的表现 | **未验证**（五条线试点均为设想） |
