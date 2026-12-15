<div align="center">

# ⚡ OpenCurator

**带安全门禁的开源 AI 商品目录文案治理代理：模型出稿 → 确定性 YAML 规则核验 → CLI / 本地审核工作台 / MCP 人工确认 Diff → 写入前快照防并发覆盖检查 → 写后回读校验与自动止损恢复。**

[![Huizhi AI](https://img.shields.io/badge/by-Huizhi%20AI-18181b?style=flat-square)](https://github.com/huizhi-ai)
[![CI](https://github.com/huizhi-ai/OpenCurator/actions/workflows/ci.yml/badge.svg)](https://github.com/huizhi-ai/OpenCurator/actions/workflows/ci.yml)
[![Python 3.10+](https://img.shields.io/badge/python-%3E%3D3.10-3b82f6?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![MCP Ready](https://img.shields.io/badge/MCP-tools%20%2B%20resources%20%2B%20prompts-8b5cf6?style=flat-square)](docs/mcp.md)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-52525b?style=flat-square)](LICENSE)

[English](README.md) · **简体中文** · [在线文档源码](docs/index.md)

<br />

[快速开始](#快速开始) · [审核工作台截图](#审核工作台与截图) · [对比同类方案](#为什么选择-opencurator) · [安全模型](#安全模型) · [AI-Native 与 MCP](#ai-native-与-mcp-服务) · [命令行参考](#命令大全)

<br />

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/review-studio-dark.png" />
  <source media="(prefers-color-scheme: light)" srcset="docs/screenshots/review-studio-light.png" />
  <img alt="OpenCurator Review Studio 审核工作台" src="docs/screenshots/review-studio-light.png" width="100%" />
</picture>

*本地 Review Studio 审核工作台（`opencurator ui --demo`）：逐词 Diff 对比、确定性规则拦截告警（`refund_conflict`、`venue_mismatch`、`evidence_benefit`）、SHA-256 审批指纹与登记台账。*

</div>

---

## 为什么选择 `OpenCurator`？

商品目录与票务详情修改容错率极低：模型虚构数字或权益、退改承诺前后矛盾、或者静默覆盖运营同事刚刚改过的数据，都会直接导致客诉。OpenCurator 把**模型出稿**与**确定性门禁、人工审核、写前并发保护和回读止损**严格隔离：

| 对比维度 | **OpenCurator** | 临时脚本调用 LLM 批处理 | 常规 CMS / 后台批量导入 |
|---|---|---|---|
| **写入安全门禁** | **默认关闭写回**（必须显式传 `--write` / MCP `write=true`） | 脚本常直接写线上 | 导入即覆盖保存 |
| **防并发覆盖保护** | **写入前对比非目标字段（`stale_snapshot`）**，一旦他人改动自动跳过 | 静默覆盖运营人工修改 | 后写入直接覆盖前者 |
| **写失败异常恢复** | **失败不盲目重试**：仅探测一次线上态，出现第三值记为 `write_uncertain` | 自动重试易造成脏写或重复覆盖 | 人工排查 |
| **幻觉与政策校验** | **确定性 YAML 规则包**：硬拦截新增数字/权益、退改冲突、场地串区 | 仅靠 Prompt 约束 | 仅字段类型校验 |
| **人工 Diff 审核体验** | **本地 Review Studio 界面 + 终端 `diff` + SHA 指纹 + SQLite 台账** | 翻看杂乱日志文件 | 缺少逐字段 Diff 审计 |
| **AI-Native 原生支持** | **内置 stdio MCP（7 Tools / 2 Resources / 3 Prompts）、`SKILL.md`、`llms.txt`** | 需自行封装接口 | 无 |

---

## 快速开始

需要 **Python 3.10 或更高版本**。默认模型为本地离线 Mock，默认样本目录（Port Meridian、Amber Coast）为虚构数据——`opencurator demo` 与 `opencurator ui --demo` **无需联网、无需 API Key** 即可本地跑通全流程。

```bash
# 从 GitHub 安装
pip install "git+https://github.com/huizhi-ai/OpenCurator.git"

# 或使用 uvx 免环境直接体验交互式审核工作台
uvx --from "git+https://github.com/huizhi-ai/OpenCurator.git" opencurator ui --demo
```

运行离线演示或打开本地审核工作台：

```bash
opencurator demo          # 跑完 10 条写入、1 条快照过期跳过（at-1008）、10 条幂等跳过
opencurator ui --demo     # 启动 http://127.0.0.1:8766 Review Studio（仅审核，禁止写入）
```

CLI 演示预期输出：

```text
OpenCurator demo (demo)
at-1001: written
at-1002: unchanged
at-1008: Target changed after the draft snapshot; write skipped.
written: 10
stale: at-1008
idempotent_skips: 10
```

在全新目录一步脚手架并分阶段运行：

```bash
opencurator init
opencurator run --config opencurator.yaml --run-id local --stages prerun,draft,propose,register
opencurator diff --run-id local --format text
opencurator approve --run-id local --all
opencurator run --config opencurator.yaml --run-id local --stages write,readback,register --write
opencurator status --run-id local
```

最后一个命令不带 `--write` 绝不会向目标适配器发出写入请求；单独通过配置文件也无法开启写入。

---

## AI-Native 与 MCP 服务

将仓库内置的 [`SKILL.md`](SKILL.md)、[`llms.txt`](llms.txt) 和 [`.mcp.json`](.mcp.json) 交给任意支持 MCP 的 AI 编程助手，让它按安全护栏协助运营团队治理目录：

```text
安装 https://github.com/huizhi-ai/OpenCurator（按仓库 SKILL.md 接入 `opencurator mcp`），先帮我跑一遍 `opencurator demo` 并列出审核登记池里被拦截的条目和建议。
```

一键打印客户端接入配置或安装技能：

```bash
opencurator mcp-config --json
npx skills add huizhi-ai/OpenCurator
```

内置 stdio MCP（`opencurator mcp`）同时兼容**换行 JSON** 与 **`Content-Length` 帧协议**：
- **7 个工具（Tools）**：`opencurator_plan`、`opencurator_draft`、`opencurator_status`、`opencurator_show_proposal`、`opencurator_approve`（支持 `drop_fields` 与 `note`）、`opencurator_write`（未传 `write=true` 必拒绝）、`opencurator_restore`（同样需 `write=true`）
- **2 个只读资源（Resources）**：`opencurator://pack`、`opencurator://config`
- **3 个工作流模板（Prompts）**：`curate-catalog`、`triage-blocked`、`review-diff`

---

## 审核工作台与截图

`opencurator ui` 启动本机回环 Review Studio（固定监听 `127.0.0.1`，校验 `Host` 与跨站 `Origin` 防止 DNS 重绑定和 CSRF）。为守住安全边界，Web 界面**不开放任何目标库写入接口**——审稿人可在界面里直观对比词级 Diff、勾选剔除字段并按 SHA 指纹批准/拒绝，随后复制 `--write` 命令到终端执行发布。

<details>
<summary><b>展开查看浅色 / 暗色 / 中文界面截图</b></summary>
<br />
<table>
  <tr>
    <td width="50%" align="center">
      <img alt="浅色主题审核工作台" src="docs/screenshots/review-studio-light.png" width="100%" />
      <br /><sub><b>浅色模式：逐词 Diff 与审核登记台账</b></sub>
    </td>
    <td width="50%" align="center">
      <img alt="暗色主题规则拦截" src="docs/screenshots/review-studio-dark.png" width="100%" />
      <br /><sub><b>暗色模式：RuleGate 场地分区矛盾自动拦截</b></sub>
    </td>
  </tr>
  <tr>
    <td colspan="2" align="center">
      <img alt="简体中文界面预览" src="docs/screenshots/review-studio-zh.png" width="82%" />
      <br /><sub><b>简体中文界面（`?lang=zh`）与中英双语切换</b></sub>
    </td>
  </tr>
</table>
</details>

---

## 流水线与安全模型

```mermaid
flowchart TD
  source[来源适配器] --> prerun[prerun 快照]
  prerun --> draft[draft 出稿]
  llm[LLM 提供方] --> draft
  pack[规则包] --> draft
  draft --> review[人工审核: CLI / Web UI / MCP]
  review --> write[write 写入]
  source --> write
  write -->|过期、拦截或未批准| register[登记池 CSV & SQLite]
  write --> target[目标适配器]
  target --> readback[readback 回读]
  readback -->|不一致| restore[restore 恢复]
  readback --> register
```

| 阶段 | 作用 |
| --- | --- |
| `prerun` | 从来源适配器抓取并持久化基准快照。 |
| `draft` | 调用 LLM 出稿，并由规则包（`RuleGate`）做确定性过滤与打标。 |
| `propose` | 生成含旧值、新值、阻断原因和 SHA 审批指纹的提案文件。 |
| `write` | 重读线上记录：非目标字段变动即报 `stale_snapshot` 跳过；已写过的值按幂等键跳过；目标仅单次写入。 |
| `readback` | 对比线上与回读回声值，若发生意外偏差则只恢复本次写入且未遭第三方修改的字段。 |
| `restore` | 按 `--write` 显式回滚本轮写回内容；遇第三值冲突标记为 `restore_conflict` 不覆盖。 |
| `register` | 将 open / info 异常连同修复建议导出到 CSV 台账。 |

---

## 适配器、提供方与规则包

内置 Python entry points（详见 [pyproject.toml](pyproject.toml)）：

| 组名 | 内置名称 |
| --- | --- |
| `opencurator.adapters` | `json`、`csv`、`http` |
| `opencurator.assets` | `mock`、`stock` |
| `opencurator.llm_providers` | `mock`、`openai` |
| `opencurator.gates` | `rules` |
| `opencurator.packs` | `travel_ticket` |

任何第三方包均可通过实现 `opencurator.interfaces` 协议并注册 entry point 无缝接入。详情请参阅 [docs/adapters.md](docs/adapters.md)、[docs/packs.md](docs/packs.md) 与 [docs/configuration.md](docs/configuration.md)。

---

## 命令大全

```text
opencurator check
opencurator init [--dir DIR] [--force]
opencurator demo [--workdir DIR] [--lang en|zh]
opencurator ui [--run-id ID] [--port 8766] [--demo] [--lang en|zh] [--no-open]
opencurator diff --run-id ID [--item ID] [--format text|md|json]
opencurator run --run-id ID [--stages prerun,draft,propose,write,readback,register]
                [--ids a,b] [--ids-file FILE] [--write] [--approve-token FINGERPRINT]
opencurator approve --run-id ID (--all | --item ID --token FINGERPRINT)
                    [--drop-fields a,b] [--reject] [--note TEXT]
opencurator status --run-id ID
opencurator restore --run-id ID --write
opencurator plan --ids a,b,c --batch-size 20 --shards 2 [--execute --concurrency 2 --rate 10]
opencurator mcp
opencurator mcp-config [--json]
```

---

## 本地开发与验证

```bash
pip install -e ".[dev]"
ruff check .
ruff format --check .
mypy
pytest
mkdocs build --strict
pre-commit install
```

CI 要求 Python 3.10–3.13 行覆盖率 `>= 90%`、macOS/Windows 跨平台冒烟测试、`hypothesis` 属性测试、`pip-audit`、`CodeQL` 与 `gitleaks` 全部通过。协作与安全披露请见 [CONTRIBUTING.md](CONTRIBUTING.md) 与 [SECURITY.md](SECURITY.md)。

---

## 路线图与协议

后续演进计划见 [ROADMAP.md](ROADMAP.md)。

本项目基于 [Apache-2.0](LICENSE) 协议开源（另见 [NOTICE](NOTICE)）。
