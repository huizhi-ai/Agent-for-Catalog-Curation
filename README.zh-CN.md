# OpenCurator

起草商品文案，交给人审核，只有在目标仍与草稿快照一致时才写回，然后再读回来核对。

[![CI](https://github.com/huizhi-ai/OpenCurator/actions/workflows/ci.yml/badge.svg)](https://github.com/huizhi-ai/OpenCurator/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.10%20%7C%203.11%20%7C%203.12-blue)](https://www.python.org/downloads/)
[![License](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)
[![PyPI](https://img.shields.io/pypi/v/opencurator)](https://pypi.org/project/opencurator/)

OpenCurator 是一个开源的商品目录内容治理代理。模型可以提议修改。确定性规则决定哪些内容可以发布。人批准差异。如果线上记录已经变了，写入会被跳过。写完之后再读回，核对目标是否与写下的内容一致。

默认模型是假的。默认目录是虚构的。`opencurator demo` 在本机跑完整条链路，不需要网络，也不需要 API 密钥。

English: [README.md](README.md)

## 快速开始

需要 Python 3.10 或更高版本。

```bash
pip install -e ".[dev]"
opencurator demo
```

你会看到每条样本的结果：10 条写入、1 条因快照过期被跳过，以及第二遍运行记下来的幂等跳过：

```text
OpenCurator demo (demo)
at-1001: written
at-1002: unchanged
at-1008: Target changed after the draft snapshot; write skipped.
written: 10
stale: at-1008
idempotent_skips: 10
```

演示会把内置目录复制到 `.opencurator/demo/`，出稿，以演示审核人的身份批准提案，然后在快照之后改掉其中一条的城市，再执行写入。城市被改掉的那一条就是 `stale_snapshot`：写入被跳过，原文保留。提案、运行记录和 `register/demo.csv` 都在这个目录里。

也可以分步执行：

```bash
opencurator run --run-id local --stages prerun,draft,propose
opencurator approve --run-id local --all
opencurator run --run-id local --stages write,readback,register --write
opencurator status --run-id local
```

最后一条命令不带 `--write` 时，不会向目标写入。配置文件不能单独打开写入。

## 流程

```mermaid
flowchart TD
  source[来源适配器] --> prerun[prerun 快照]
  prerun --> draft[draft 出稿]
  llm[LLM 提供方] --> draft
  pack[规则包] --> draft
  draft --> review[人工审核]
  review --> write[write 写入]
  source --> write
  write -->|过期、拦截或未批准| register[登记池]
  write --> target[目标适配器]
  target --> readback[readback 回读]
  readback -->|不一致| restore[restore 恢复]
  readback --> register
```

| 阶段 | 作用 |
| --- | --- |
| prerun | 从来源适配器保存快照。 |
| draft | 向 LLM 要 JSON，并跑规则包。 |
| propose | 写出提案：旧值、新值、批准指纹。 |
| write | 重读线上记录。非目标字段有变化则跳过整条。已写过的字段跳过。目标只调用一次。 |
| readback | 把线上记录和本次写入对比。若其他字段变了，恢复本次写过的字段。 |
| restore | 把本次写过的值写回去；若线上已是第三种值则不动。 |
| register | 把审核队列导出为 CSV。 |

## 安全模型

- **默认不写。** 必须带 `--write` 才会调用目标。
- **默认要审核。** `review.required: true` 时，写入还要求提案已批准，且字段新值与草稿一致。
- **快照过期。** 写入前把线上记录和快照比较，忽略本稿打算修改的字段。其余任何差异都是 `stale_snapshot`，该条不写。
- **失败不盲目重试。** 目标抛错后只再读一次线上记录。只有每个字段都已经等于新稿才记成功。出现第三种值则记 `write_uncertain`，不会覆盖。
- **幂等。** 成功写入按目标 + 条目 + 字段 + 内容哈希保存。相同内容不会再发一次。
- **恢复冲突。** 回读恢复和显式 restore 只处理「线上值仍等于本次写入值」的字段。
- **有据闸。** 数字、权益、退改条件和场地分区都来自规则包。草稿不能引入原文不支持的数字或权益。
- **密钥只在环境变量里。** OpenAI 兼容提供方读取 `llm.api_key_env` 指定的变量。没有默认地址，也没有默认密钥。

## 功能

- 来源/目标适配器、LLM 提供方、门禁和规则包，均用 Python entry points 注册
- JSON 与 CSV 文件适配器，可以直接从磁盘跑一份目录
- 用于离线测试的 mock LLM，以及按条目覆盖的 fixture
- 需要真实模型时使用的 OpenAI 兼容聊天提供方
- 通用的景点票 / 游览票规则包：有据、退改冲突、场地分区、转售话术清理
- 人工审核：每条提案一个指纹，可剔除字段，也可整批批准
- SQLite 审核库：事件、登记池、幂等键
- JSON、CSV，以及可配置的 HTTP 目录适配器（没有默认地址；写入不重试）
- 图片素材提供方（含离线 mock），并保存许可证和署名
- `opencurator plan --execute` 用工作池执行，带并发上限、启动速率、检查点和优雅停止
- stdio MCP：计划、出稿、查看提案、批准；写入工具在 `write` 不为 true 时拒绝
- 命令行帮助为英文；登记详情为英文；`--lang zh` 提供简短中文说明

## 配置

优先级从低到高：包内默认值、`--config` 文件、环境变量 `OPENCURATOR_PACK` 与 `OPENCURATOR_WORKSPACE`、可重复的 `--set key=value`（值按 YAML 解析）。以 `pack.` 开头的键会改规则包，并把版本标成 `+local`。

```yaml
pack: travel_ticket
workspace: .opencurator
language: en
limits:
  max_items_per_run: 50
review:
  required: true
llm:
  provider: mock
  model: ""
  api_url: ""
  api_key_env: OPENCURATOR_LLM_API_KEY
  timeout_sec: 30
  temperature: 0
adapters:
  target_name: sample
  source:
    name: json
    options:
      path: examples/attractions.json
  target:
    name: json
    options:
      path: examples/attractions.json
gates:
  - rules
```

`opencurator check` 会加载配置、构造适配器和提供方并清点条目。它不会访问网络。

路径相对于当前工作目录。样本目录是虚构的：Port Meridian、Amber Coast 以及其他名字都不是真实地点或供应商。

## 适配器与规则包

内置 entry points：

| 组 | 名称 |
| --- | --- |
| `opencurator.adapters` | `json`、`csv` |
| `opencurator.llm_providers` | `mock`、`openai` |
| `opencurator.gates` | `rules` |
| `opencurator.packs` | `travel_ticket` |

插件包可以往同一组里再注册一个名字。核心只调用 `opencurator.interfaces` 里的协议：`list_ids`、`fetch_snapshot`、`fetch_live`、`write`、`readback`、`restore`、`complete`。

`fetch_live` 必须能看见目标刚刚写进去的内容。来源和目标指向同一个文件时，OpenCurator 只用一个适配器实例，让过期检查和写入看到同一份状态。

景点票规则包在 `src/opencurator/bundled/travel_ticket.yaml`。字段、权益短语、退改用语、场地分区、提示词和阈值都在这个文件里。详见 [docs/packs.md](docs/packs.md) 和 [docs/adapters.md](docs/adapters.md)。

JSON 范围过滤：`city:NAME` 和 `id:a,b`。条目数超过 `limits.max_items_per_run` 时会拒绝运行，除非加上 `--allow-bulk`。

## 命令

```text
opencurator check
opencurator demo [--workdir DIR] [--lang en|zh]
opencurator run --run-id ID [--stages prerun,draft,propose,write,readback,register]
                [--ids a,b] [--ids-file FILE] [--write] [--approve-token FINGERPRINT]
opencurator approve --run-id ID (--all | --item ID --token FINGERPRINT)
                    [--drop-fields a,b] [--reject]
opencurator status --run-id ID
opencurator restore --run-id ID --write
opencurator plan --ids a,b,c --batch-size 20 --shards 2
```

## 开发

```bash
pip install -e ".[dev]"
ruff check .
ruff format --check .
mypy
pytest
pre-commit install
```

覆盖率低于 90% 会失败。测试不访问网络。`hypothesis` 覆盖过期检测和幂等键。`mkdocs build --strict` 会构建文档。

## 路线图

- 按 `opencurator plan` 的切分启动 worker（目前只切分 id）
- 更多目录适配器，沿用同一套协议
- 可选的图片与素材提供方
- 只读和出稿用的 stdio MCP 服务
- 发布流程确定后再发到 PyPI

## 许可证

Apache-2.0。见 [LICENSE](LICENSE) 和 [NOTICE](NOTICE)。

## 支持

这是第一个公开版本。欢迎 issue 和 pull request，但不保证回复时效。安全问题请按 [SECURITY.md](SECURITY.md) 报告。
