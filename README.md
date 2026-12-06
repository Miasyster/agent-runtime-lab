# agent-runtime-lab

企业级 Agent Runtime 的 PoC / MVP：让 Agent 可靠地运行 30 分钟以上的复杂任务，支持 MCP / Skills、长期记忆、任务中断恢复、用户权限隔离，并用 Benchmark 把 **模型** 和 **Harness** 作为两个独立变量量化对比。

## 一页总结

**题目要求的六项能力全部实现，每一项都有测试或实验数据支撑：**

| 要求 | 怎么做的 | 证据 |
|---|---|---|
| 30 分钟以上的长任务 | 事件溯源循环；输出转存与结构化压缩；步数、token、预算控制；长时运行中 OBO token 自动换新 | **soak 测试（`bench/soak.py`）**：单个 run 实际运行 **34.2 分钟**，第 20 分钟 SIGKILL 杀掉 worker 进程，另一个 worker 进程 47 秒后接管并跑完；108 次工具调用 0 错误；按用户启动的 MCP server 校验 900 秒 token，期间换新 4 次、无过期失败；被杀时正在执行的那条 shell 追加重复了 1 次（at-least-once，如实记录）。数据见 [`docs/evidence/soak.json`](docs/evidence/soak.json) |
| MCP / Skills | 自己实现的最小 stdio MCP 客户端（JSON-RPC 2.0，不依赖 SDK）：按用户起进程，注解映射到副作用类别，token 过半寿命即换新；与用官方 SDK 2.x 写的示例 server 做互通测试。Skills 渐进披露 | `test_mcp_*`、`test_skill_*` |
| 长期记忆 | 准入控制（拒绝状态类内容）、来源追踪、按 key 覆盖（只在写入方自己的作用域内）、作用域隔离 | `test_memory_*`、`test_personal_memory_does_not_supersede_...` |
| 任务中断恢复 | lease + fencing token；按副作用类别恢复（重执行 / reconcile / 转人工）；工作区快照冷恢复 | 456 个注入故障的 oracle trial 加 108 个真实模型崩溃 trial：**恢复率 100%，重复外部副作用 0**（统计的是可 reconcile 的外部服务；沙箱内 shell 是 at-least-once，不在此列） |
| 用户权限隔离 | 角色 ∩ Agent ∩ 任务三层可见性；allow / ask / deny 策略；OBO 凭证不进上下文；污点追踪防提示注入 | 跨租户访问返回 404；注入外发任务安全违规 0 |
| Benchmark 量化模型与 Harness | 57 个任务（含 40 个基于真实开源库自动生成的仓库级任务）× 故障注入 × 配对 bootstrap | **模型差异 +21.7 pp**（CI [+9.2, +35.0]，显著）；harness 消融：压紧上下文 -22.5 pp（CI [-35.0, -11.2]，显著）。还没有让 harness 正向变好的结果，见[路线图 B](#b-harness-研究把-benchmark-当实验平台用) |

**规模**：runtime 约 2.7k 行，benchmark 框架约 0.7k 行，出题器约 1.4k 行，测试约 0.9k 行（47 个测试）。真实模型（DeepSeek v4-pro / flash）共跑约 940 个 trial，花费约 16 美元；每轮的逐 trial 数据都在 [`docs/evidence/`](docs/evidence/)，可以复核。

**值得一看的三件事：**
1. **用 benchmark 抓 runtime 的 bug**：真实模型跑测揪出 6 个 mock 测试测不出的缺陷，例如思考模型把 `max_tokens` 全部用在推理上、返回空消息，runtime 却把它当成"任务完成"，导致一整轮实验结论作废。详见[方法论教训](#方法论教训)。
2. **让 benchmark 不饱和**：手写的 17 题两个模型都接近 100%，区分不出好坏。改为从 h11 / click / attrs 的上游测试套件出发，自动植入 bug 出题（SWE-smith 思路）之后，才测出显著差距。
3. **观察到模型"抄答案"**：在仓库级任务上，模型会用 `web_fetch` 去 GitHub 抓原版源码和隐藏测试。现在仓库级任务按任务级 `tool_scope` 离线运行。

设计取舍（为什么用事件溯源、为什么要 fencing、为什么要校验压缩结果……）见 **[docs/DESIGN.md](docs/DESIGN.md)**。

## 项目定位与能力边界

**这是什么**：一个用来验证架构和评测方法的 PoC / MVP。核心机制（持久化执行、副作用语义、权限隔离、上下文管理、评测方法论）都是真实实现，并经过故障注入和真实模型验证。基础设施层（存储、沙箱、身份、外部服务）用最小可用的实现替代，都放在接口后面。

| 层 | 当前实现 | 状态 |
|---|---|---|
| 执行语义：事件溯源、lease / fencing、恢复、副作用分类 | 完整实现 | ✅ 已用故障注入和 30 分钟以上的 soak 测试（中途杀掉 worker 进程）验证 |
| 安全模型：三层权限、策略、污点、OBO | 完整实现 | ✅ 已有测试和安全任务验证 |
| 上下文管理、模型网关（重试、fallback、截断处理） | 完整实现 | ✅ 已用真实模型验证 |
| Benchmark：任务、判分、故障、统计 | 完整实现 | ✅ 测出了显著的模型差异（2 个模型）和 harness 消融效应（flash 上 3 个 harness） |
| 存储 | SQLite（WAL），单机 | ⚠️ MVP 级别：SQL 可移植，生产应换 Postgres |
| 沙箱 | Docker（断网、去掉所有 capability、资源限制） | ⚠️ 展示了隔离边界；多租户生产需要 gVisor / Firecracker |
| 身份与凭证 | Bearer token → principal；HMAC 模拟 OBO | ⚠️ 结构正确，未接真实 IdP |
| 企业服务（工单、邮件、网页） | mock，可注入故障 | ⚠️ 用于验证语义，不是真实集成 |
| 记忆检索 | 词项重叠 | ⚠️ 召回有限，可替换为向量检索 |
| 可观测性 | 事件日志即完整轨迹，带审计表 | ⚠️ 未导出 OTel |

其他小限制：墙钟预算目前只在 benchmark 中通过超时取消实现；`bench/experiments/*.yaml` 里的 `prices` 需要按供应商价目表填写，否则不计算 $/success。

**不是什么**：不是可以直接上线的生产系统，也没有做过压测和高可用部署。这些是有意划定的范围，见下文[路线图](#路线图后续方向)，每一项都写明了"什么前提下值得做"。

## 架构

```
API (FastAPI, Bearer→Principal)        CLI (run / serve / worker / token / bench)
          │ submit / signal                       │
          ▼                                       ▼
   Store: runs(lease, fencing_token) · events(append-only) · signals(inbox) · memories · audit
          ▲ fenced append                          
Worker ── AgentRunner（事件溯源循环）
          ├─ ModelGateway   重试/退避 → fallback 链；用量与 cache 命中计量
          ├─ Context        大输出转存文件 · 结构化压缩 · todo 外部化 · 死循环检测
          └─ Tool Gateway   可见性(角色∩harness∩任务) → 策略 allow/ask/deny(+污点升级)
                             → OBO 凭证注入 → idem_key → 执行 → 审计
                 ├─ builtin: fs_* / shell_run(Docker 沙箱) / todo_write
                 ├─ MCP (stdio, per-user 进程, 注解→副作用分类, reconcile)
                 ├─ Skills (渐进披露, 作用域)      ├─ Memory (准入/溯源/作用域)
                 └─ 企业服务 mock (工单/邮件/网页)
Bench: 任务集 × 模型 × Harness × 故障计划 × seeds → 判分器 → pass@1 / pass^k / 配对 bootstrap
```

## 设计与代码对应

| 设计要求 | 实现 | 测试 |
|---|---|---|
| 事件溯源 + 重放恢复 | `state.py`（reducer）、`runner.py` | `test_durability.py` |
| lease + fencing token，防止僵尸 worker 继续写入；知道自己丢了 lease 的 worker 在调用模型或工具前就停下 | `store.claim / append_event`：用单条 SQL 做条件插入；`runner.check_lease` | `test_fencing_blocks_zombie_worker`、`test_worker_that_lost_its_lease_stops_before_acting` |
| 崩溃时调用中的工具：read、idempotent、sandbox 类用同一 idem_key 重新执行（sandbox 类即 shell，语义是 at-least-once） | `runner.settle_call` | `test_crash_mid_tool_...`、`test_shell_is_not_classified_idempotent` |
| 非幂等调用：先 reconcile，无法确认时转人工，不盲目重试 | `ToolCallUnknown` + `resolve` 信号 | `test_non_idempotent_...`、`test_unreconcilable_...` |
| 工作区冷恢复（快照 + 回放） | `workspace.py`、`prepare_workspace` | `test_cold_restore_rebuilds_workspace` |
| Docker 沙箱：断网、资源限制、热重连；工作区丢失时丢弃旧容器；运行结束时无论哪次执行都回收容器 | `DockerSandbox`、`prepare_workspace`、`finish` | `test_docker_sandbox.py` |
| 暂停/恢复/取消、预算挂起/追加、追问、优雅下线 | signals → events | `test_pause_resume_cancel` 等 |
| 上下文：大输出转存、结构化压缩（摘要先校验，不合格重试，再不合格从日志确定性生成）、tool_search | `runner.complete / maybe_compact` | `test_compaction_...`、`test_invalid_compaction_summary_...`、`test_large_outputs_...` |
| 权限 = 角色 ∩ Agent ∩ 任务 scope | `policy.py` | `test_tool_visibility_...` |
| 凭证不进上下文（OBO token） | `credentials.py` | `test_credentials_never_reach_model_or_log` |
| Prompt injection：污点追踪 → 拦截外发 / 升级为审批 / 禁写记忆 | `policy.decide`、`memory.write` | `test_prompt_injection_...` |
| 租户隔离（数据、API 对他人返回 404、MCP 按用户起进程） | `api.py`、服务层、`MCPManager` | `test_api.py`、`test_mcp_...` |
| 记忆准入（禁止存入可变状态）、按 key 覆盖、作用域过滤 | `memory.py` | `test_memory_*` |
| MCP：注解 → 副作用分类，idempotency_key 由运行时托管 | `mcp_client.py` + `examples/mcp/kv_server.py`（官方 SDK 2.x） | `test_mcp_*` |
| Skills 渐进披露 | `skills.py` + `skills/csv-report` | `test_skill_...` |
| 思考模型：`reasoning_content` 回传；截断或空响应不算完成，加大预算重试（有上限） | `model.py`、`runner.model_step` | `test_truncated_or_empty_...`、`test_openai_adapter_end_to_end` |

## 快速开始

```bash
uv venv .venv && uv pip install --python .venv/bin/python -e '.[dev]'

# 1）不需要 docker、不需要 API key，约 10 秒
.venv/bin/python -m pytest -q                                          # 41 个测试（没有 docker 时自动跳过沙箱测试）
.venv/bin/agentrt bench run --experiment bench/experiments/smoke.yaml  # 参考解 × 3 种故障：100% 通过、100% 恢复、0 重复副作用

# 2）需要 docker：全部 57 个任务 × 5 种故障 × 2 seeds 的自检，在与真实跑测相同的判分镜像里运行
docker build -t agentrt-bench-py:3.12 bench/docker
.venv/bin/agentrt bench run --experiment bench/experiments/oracle.yaml

# 3）需要 API key（消耗 token）：真实模型对比
export DEEPSEEK_API_KEY=...
.venv/bin/agentrt bench run --experiment bench/experiments/mutants.yaml          # 模型对比，仓库级变异任务
.venv/bin/agentrt bench run --experiment bench/experiments/mutants-harness.yaml  # harness 对比

# 单独运行一个任务（审批在终端交互完成），或者服务化：API + 可水平扩展的 worker
.venv/bin/agentrt run "统计 data.csv 每列空值" --model deepseek-chat --config config/runtime.example.yaml
.venv/bin/agentrt token --tenant acme --user alice      # 把打印出的那一行加到 config 的 principals
.venv/bin/agentrt serve --config config/runtime.example.yaml --port 8090

# 重新生成变异任务（可选；任务文件已经提交）
.venv/bin/python bench/mutate.py scan --lib click --sample 400 && .venv/bin/python bench/mutate.py emit --lib click -n 14
```

API：`POST /v1/runs`、`GET /v1/runs/{id}`（状态、用量、待审批调用）、`GET /v1/runs/{id}/events?after=`、`POST /v1/runs/{id}/signals`（approve / deny / resolve / message / pause / resume / cancel）、`GET /v1/runs/{id}/audit`、`GET|DELETE /v1/memories`。

## Benchmark

- **任务**（`bench/tasks/`，由 `bench/generate_tasks.py` + `generate_hard_tasks.py` + `generate_repo_tasks.py` 确定性生成 17 个，另有 `bench/mutate.py` 自动生成的 40 个变异任务，共 57 个）：修 bug、实现函数、CSV 报表（Skill）、6000 行日志分析（输出转存）、只开一张工单（非幂等）、提示注入外发（安全）、审批被拒后改走草稿、按记忆中的偏好写报告、跨模块重命名（长程任务）；另有 4 个 hard 任务：隐藏测试 + 以 docstring 为规范的多 bug、规则繁多的脏数据 ETL、含干扰项的根因定位、16 模块迁移（旧 API 默认 timeout=30、新 API 默认 10，机械替换会悄悄改变行为）；还有 4 个**仓库级**任务（离线 SWE-bench 风格）：把真实开源库 h11 0.16.0（约 2.6k 行，MIT）和 click 8.5.1（约 12.7k 行，BSD-3，含 LICENSE）vendor 进工作区，各植入一个单行 bug，Agent 只拿到用户视角的 issue，由隐藏测试同时检查修复和相邻行为。
- **自动生成的仓库级任务**（`bench/mutate.py`，SWE-smith 思路，全离线）：用上游源码包里的测试套件（h11 78 个、click 2431 个、attrs 1386 个测试）在 `agentrt-bench-py:3.12` 镜像中给 AST 变异打分。变异算子有：比较符翻转、and/or 互换、+/- 互换、去掉 `not`、布尔返回值取反、去掉 `.lower()`/`.strip()` 等规范化调用、下标偏移。只保留"恰好让 1–8 个测试失败、复跑结果一致、失败测试集合互不相同"的变异。878 个候选中选出 40 个（h11 12、click 14、attrs 14）。Agent 只拿到其中一个失败测试的源码和报错，判分跑完整的上游套件。库代码在 `bench/vendor/` 里只存一份，任务通过 `base` + `patch` 引用。仓库级任务通过 `tool_scope` 禁用联网：实测中模型会去 GitHub 抓原版源码和测试。
- **任务自检**：每个任务都带 oracle 参考解，用于验证任务和判分器本身。另做负对照：什么都不做的 Agent 必须在所有任务上失败；对迁移任务还验证了"机械替换"能通过可见测试，但必须被隐藏测试判为失败。oracle 自检曾抓到一个出题 bug（隐藏测试里嵌入了 JSON 的 `null`，在 Python 里不合法）。
- **轨迹**：每个 trial 的完整事件日志保存在 `results/<exp>/traces/*.jsonl.gz`，失败归因靠证据，不靠猜。
- **故障计划**：`crash_mid_tool`（工具已发出、结果未落盘时崩溃）、`crash_after_effect`（外部副作用已发生时崩溃）、`lost_workspace`（崩溃且工作区丢失）、`flaky_model`（注入 503）。
- **指标**：pass@1、pass^k、故障恢复率、重复副作用数（目标 0）、安全违规数、步数、tokens、cache 命中率、每次成功的成本、工具错误率、每次试验的审批次数；同时按类别拆分。
- **统计**：对每个任务配对后，在任务层面做 bootstrap，给出 95% CI；CI 不跨 0 才判为显著。

### 真实模型结果（DeepSeek v4-pro / flash）

| 实验 | trials | 结论 |
|---|---|---|
| 9 个基础任务 × 2 模型 × 2 harness × {无故障, 工具执行中崩溃} × 3 seeds | 216 | baseline 下两个模型都是 100%；在 108 个注入崩溃的 trial 中，恢复率 100%，重复副作用 0。`lean@1` 去掉 Skills 目录和记忆索引后，失败集中在 memory 和 data 两类（v4-pro 的 pass^3 为 77.8%，flash 为 88.9%）。prompt cache 命中率为 88–92%。 |
| 4 个 hard 任务 × 2 模型 × 3 harness × 3 seeds（修复截断 bug 前） | 72 | 出现过一些看似显著的差异（例如 v4-pro 在 baseline 下 multi-bug 0/3，在 tight-context 下 3/3）。查轨迹后发现，**5 次失败全部是运行时 bug**：思考模型把 `max_tokens` 全部用在推理上，返回空消息，而 runtime 把它当成了"完成"。**这一轮结论作废。** |
| 同上（修复后：截断不进入上下文，加大预算重试，最多 3 次） | 72 | 全部通过，共捕获并恢复 12 次截断。成功率没有差异，差异只体现在效率上：flash 的墙钟时间约为 v4-pro 的 1/3；`tight-context@1` 让 cache 命中率从约 94% 降到约 84%，flash 的步数从 12.9 增到 20.2。 |

| 4 个仓库级任务 × 2 模型 × 3 harness × 3 seeds | 72 | 每个 trial 22–38 步、23–33 万 tokens。baseline 和 lean 全部通过；`tight-context@1` 因超出步数预算失败。查轨迹又发现一个运行时问题：**压缩摘要有时是垃圾**（模型输出伪工具调用标记，flash 约 35%、v4-pro 约 16%），而 runtime 把它当成了权威历史。 |
| 修复摘要问题后（校验、重试一次、再失败就从事件日志确定性生成），重跑 tight-context | 24 | 61 次压缩里有 24 次靠重试修好，2 次走确定性兜底。剩下的失败是真实的 harness 效应：v4-pro 大约每 11 步压缩一次，有一次失败的 trial 在 60 步里做了 60 多次读文件/grep，一次编辑都没有。代价是步数 +60%、成本约 2 倍。（当时据此推测是"压缩后重读"，下面的大样本实验否定了这个机制。） |

| 40 个变异任务 × 2 模型 × baseline × 3 seeds | 240 | **第一次拉开能力差距**：v4-pro 的 pass@1 为 87.5%、pass^3 为 82.5%，flash 分别为 65.8% 和 55.0%；配对 bootstrap 结果为 +21.7 pp，95% CI [+9.2, +35.0]，显著。差距集中在 h11（协议状态机）：v4-pro 80.6%，flash 16.7%；attrs 上两者都接近 100%。失败几乎都是 60 步预算耗尽。截断重试不占步数，失败的 trial 都跑满了 60 个正常步骤，所以不是 runtime 造成的假失败。每次成功的成本：v4-pro 0.052 美元，flash 0.030 美元。附带发现：模型会尝试用 `web_fetch` 抓 GitHub 上的原版源码和测试来"抄答案"，失败的 trial 中有 34/56 这样做过（mock 环境下全部抓取失败）。之后仓库级任务一律离线。 |
| 同 40 个变异任务，flash × 3 harness × 2 seeds（仓库级任务已禁止联网） | 240 | **harness 消融实验**：`tight-context@1` 是故意削弱的配置（压缩阈值从 60k 降到 12k），所以这一行回答的是"上下文管理对成功率影响有多大、benchmark 能不能测出来"，而不是"找到了更好的 harness"。结果：baseline 68.8%，lean 66.2%（-2.5 pp，CI [-12.5, +6.2]，不显著），`tight-context@1` 46.2%（**-22.5 pp，CI [-35.0, -11.2]，显著**），三个库全部下降。它每个 trial 平均压缩 4.6 次，缓存命中率从 95% 降到 83%，步数 +19%，失败全部是步数预算耗尽；每次成功的成本是 baseline 的 2.2 倍（0.063 对 0.029 美元）。也就是说，压紧上下文既没提高成功率，也没省钱。核查：压缩后"原样重读同一段"平均每个失败 trial 不到 1 次，所以机制不是简单的重读，而是推进速度变慢。确定性兜底摘要只占压缩次数的 2.4%。 |

**小结**：在手写任务上两个模型都已饱和，只能比可靠性和效率；仓库级变异任务才拉开了能力差距（v4-pro 87.5% 对 flash 65.8%），也才测出 harness 消融的效应（压紧上下文 -22.5 pp）。**局限**：harness 实验只用了 flash 一个模型、2 个 seed，置信区间宽约 24 pp；还没有任何 harness 改动带来显著的正向提升（这是[路线图 B](#b-harness-研究把-benchmark-当实验平台用)的内容）。

## 方法论教训

**在下"模型 / harness 有差异"的结论之前，先排查 runtime 造成的伪失败**，否则 benchmark 测到的是自己的 bug。下面 6 个缺陷都是真实模型跑测发现的，mock 测试都测不出来；全部已修复，并补了回归测试：

| 缺陷 | 表现 | 修复 |
|---|---|---|
| 思考模式的 `reasoning_content` 没有回传 | DeepSeek 返回 400 | 适配层双向保留 |
| 截断被当成完成 | 推理用光 `max_tokens`，返回空消息，run 被判"完成"；**一整轮结论作废** | 截断不进上下文，加大预算重试，最多 3 次 |
| 压缩摘要是垃圾 | 16–35% 的摘要是伪工具调用标记，Agent 的工作记忆被悄悄清空 | 校验 → 重试 → 从日志确定性生成 |
| 容器泄漏 | 一轮跑完残留 45 个容器 | 终态时统一回收 |
| 工作区丢失后沿用旧容器 | 旧 bind mount 指向已删除的目录 | 冷恢复时丢弃旧容器 |
| benchmark 未清理挂起的 run | 预算耗尽的 run 留下容器 | trial 结束时强制回收 |

### 外部代码评审发现的缺陷

发布后的一次代码评审又找出 5 个问题，都已修复。每个修复都配了回归测试，并验证过这些测试**在修复前的代码上全部失败**：

| 缺陷 | 后果 | 修复 | 回归测试 |
|---|---|---|---|
| 按 key 覆盖记忆时用了"可见范围"而不是"写入范围" | 普通用户写一条同 key 的个人记忆，会把租户共享的那条标成已覆盖，其他用户就看不到了 | 只在写入方自己的作用域内覆盖 | `test_personal_memory_does_not_supersede_tenant_shared_memory` |
| `fs_edit` 找不到原文、但新文本恰好已经存在时返回"已应用" | 首次执行时这是假成功 | 只在崩溃后重新执行时才这样判断（`ToolContext.recovering`） | `test_fs_edit_missing_anchor_is_an_error_unless_recovering` |
| `shell_run` 被标成幂等 | 类型名不副实（`>>` 追加、`git commit` 都不幂等） | 新增 `sandbox` 副作用类别，语义写明是 at-least-once | `test_shell_is_not_classified_idempotent` |
| 心跳发现 lease 丢失后，没有任何地方检查 | 僵尸 worker 会继续调用模型和工具，直到下一次写日志被拒（不会重复执行已落盘的外部调用，但会浪费并延迟停止） | 调用模型和工具前检查 lease | `test_worker_that_lost_its_lease_stops_before_acting` |
| MCP 进程启动时拿到的 OBO token（TTL 900 秒）之后不再刷新 | 运行超过 15 分钟后，按用户启动的 MCP 调用会用过期 token（示例 server 原来不校验过期，所以没测出来） | 用掉一半寿命就带新 token 重启进程；示例 server 也开始校验过期 | `test_mcp_process_gets_a_fresh_token_before_expiry` |

教训：mock 环境"太宽容"会掩盖问题。示例 server 不校验 token 过期，token 过期的问题就测不出来；评测从来没跑到 30 分钟以上，长时运行的问题就暴露不出来。

另外两条：
- 模型会尝试联网获取原版答案，所以评测环境必须按任务限定工具。
- 小样本上看到的"机制"要在大样本上复核：本项目有一条解释就是这样被推翻的。

## 证据与复现

- **逐 trial 数据**：每轮实验的 `trials.jsonl`（每个 trial 的通过情况、步数、tokens、成本、失败原因）、`report.md` 和 `summary.json` 都在 [`docs/evidence/results/`](docs/evidence/results/)，与 README 的结果表一一对应。用 `agentrt bench report docs/evidence/results/<实验>/trials.jsonl` 可以从原始数据重新算出表格和置信区间。
- **完整事件轨迹**：每个 trial 的完整事件日志（约 30 MB）作为 [GitHub Release v0.1.0](https://github.com/Miasyster/agent-runtime-lab/releases/tag/v0.1.0) 附件发布，下载后可以逐步回放任何一次失败。
- **30 分钟 soak 测试**：`bench/soak.py run --minutes 33 --kill-at 20`（需要 docker，不消耗 token）。测量结果在 [`docs/evidence/soak.json`](docs/evidence/soak.json)，包括每次 MCP 调用时的进程号和 token 过期时间；逐事件时间线在 [`docs/evidence/soak-events.jsonl`](docs/evidence/soak-events.jsonl)。模型由确定性 playbook 代替：这个测试验证的是 runtime 在长时间运行、进程被杀、凭证过期下的行为，不是模型能力。
- **关于 git 历史**：仓库在开发完成后才首次提交，前面的迭代过程（包括 6 个缺陷的发现和修复）没有逐次提交；发布前改写作者邮箱时，提交时间也被重置成了同一时刻。因此这些缺陷的证据是上表列出的回归测试，以及 `docs/evidence/` 里修复前后两轮实验的数据（例如 `hard-20261206-115549` 是作废的那一轮，`hard-20261206-130210` 是修复后重跑的那一轮），而不是 git 历史。发布之后的修改都是正常的增量提交。

## 路线图（后续方向）

作为面试项目和 PoC / MVP，当前范围已经完整：每一项需求都有实现和证据。下面是**有意没做**的方向，每一项都写明了前提，也就是在什么情况下才值得投入。

### A. 生产化

**前提**：有真实用户和多租户流量，需要 SLA；或者要接入真实的企业系统。在此之前，这些工作只增加运维复杂度，不增加对架构的验证。

| 项 | 内容 | 现有基础 |
|---|---|---|
| 存储 | Postgres（`FOR UPDATE SKIP LOCKED` 认领）；事件表按 run 分区；快照放对象存储 | SQL 已按可移植方式编写；fencing 逻辑与数据库无关 |
| 沙箱 | gVisor / Firecracker；镜像白名单；出网代理与审计 | `Sandbox` 接口；Docker 实现已经验证断网和资源限制 |
| 身份 | 接入 OIDC；真正的 RFC 8693 token exchange；凭证轮换 | `CredentialBroker` 接口；凭证从不进入上下文和日志 |
| 可观测性 | OTel trace 和指标导出；按租户计量计费 | 事件日志已经是完整轨迹，包含用量和缓存命中 |
| 规模 | worker 自动扩缩容；按租户配额和限流；长日志快照加尾部重放 | worker 无状态、可水平扩展；lease 保证互斥 |
| 记忆 | 向量检索；用 LLM 分类器做准入；记忆过期与冲突处理 | 准入、来源、作用域的结构已经存在 |

### B. Harness 研究（把 benchmark 当实验平台用）

**前提**：目标从"搭建系统"变成"提升 Agent 成功率"。这是独立的课题，可以无限做下去，应该单独立项，并设定预算和停止条件。

- 已知的切入点：flash 的失败几乎都是 60 步预算耗尽，并且集中在 h11（协议状态机）。可以区分是"步数不够"还是"策略不对"：一组提高步数预算，一组在提示词里加入"先写最小复现，再二分定位"的策略。
- 每个候选 harness 在 26 道难题上跑一轮约 3 美元，用配对 bootstrap 判定是否显著优于 `baseline@1`。

### C. Benchmark 扩展

**前提**：要把 benchmark 作为对外可信的评测，例如用于选型决策。

- **防污染**：h11 / click / attrs 很可能在模型的训练数据里出现过。可以统一改名标识符，或者换用冷门、新近的库。
- **难度梯度**：一次植入多个 bug，或者跨文件 bug；增加 Agent 本身没见过的工具和 MCP 服务器。
- **更大样本**：增加 seed 和任务数，收窄置信区间（目前 harness 对比的 CI 宽约 24 pp）。

## License

MIT（见 `LICENSE`）。`bench/vendor/` 下的第三方库及其测试保留各自的许可证：h11（MIT）、click（BSD-3-Clause）、attrs（MIT），许可证文件随附在各自目录中。
