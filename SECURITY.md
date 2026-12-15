# Security Policy

## 支持的版本 / Supported versions

本仓库只维护默认分支上的最新提交，历史提交不单独提供安全修复。

Only the latest commit on the default branch is supported.

## 报告漏洞 / Reporting a vulnerability

请**不要**通过公开 issue 报告安全问题。请使用 GitHub Security Advisories 私密报告：

**https://github.com/yimeng2026/delivery-os/security/advisories/new**

- 我们会在 7 天内确认收到并给出初步判断；
- 修复与公告会通过 advisory 发布；若判定不修复，会记录理由。

Please report vulnerabilities privately through GitHub Security Advisories
(the link above). Do not open a public issue for security problems.

## 范围

本仓库是交付格式与校验器仓库，范围包括：

- `tools/delivery_check.py`（零依赖校验器，只读校验，不联网）；
- `schema/` 下的 JSON Schema；
- `.github/workflows/` 下的 CI 配置。

**不在范围内**：样例包 `templates/example-pilot/` 中的虚构数据与夹具（不含真实客户、合同或金额）；
第三方依赖的漏洞（本仓运行时无第三方依赖）。

## 凭据与令牌

- 本仓库**不包含任何访问令牌**，也不应该在代码、日志、提交信息、issue、PR 中出现任何令牌。
- CI 只使用 GitHub Actions 自带的 `GITHUB_TOKEN`，权限在 workflow 中显式收敛为 `contents: read`。
- `tests/test_no_secrets.py` 会在每次 CI 运行中扫描仓库文件与提交信息，发现令牌形态的字符串即失败。
- 校验器默认离线运行，不读取任何环境变量形式的凭据，也不发起网络请求。
- 如果你不小心提交了令牌：请立刻在对应服务侧撤销该令牌，然后联系维护者；不要仅靠 force-push 掩盖。
