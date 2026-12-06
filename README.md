# agent-runtime-lab

企业级 Agent Runtime：让 Agent 可靠地运行 30 分钟以上的长任务。支持 MCP / Skills、长期记忆、任务中断恢复、用户权限隔离，并能用 Benchmark 把 **模型** 和 **Harness** 作为两个独立变量量化对比。

三条设计主线：

1. **事件日志是唯一事实来源**：运行状态从不单独存储，每次都由事件日志折叠得到，恢复执行就是重放日志。
2. **Tool Gateway 是唯一副作用出口**：权限、凭证注入、幂等、审计全部集中在这一处。
3. **Harness 是可版本化的实验变量**：`baseline@1`、`lean@1` 等配置直接作为 Benchmark 的实验维度。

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
| lease + fencing token，防止僵尸 worker 继续写入 | `store.claim / append_event`：用单条 SQL 做条件插入 | `test_fencing_blocks_zombie_worker` |
| 崩溃时调用中的工具：read 和 idempotent 类用同一 idem_key 重新执行 | `runner.settle_call` | `test_crash_mid_tool_...` |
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
.venv/bin/python -m pytest -q                      # 41 个测试，不消耗 token

# 验证任务集与判分器：oracle 参考解 × 5 种故障 × 3 seeds，要求全部通过
.venv/bin/agentrt bench run --experiment bench/experiments/oracle.yaml

# 仓库级变异任务：先构建判分镜像（pytest + hypothesis），再重新扫描/出题（可选；任务文件已经提交）
docker build -t agentrt-bench-py:3.12 bench/docker
.venv/bin/python bench/mutate.py scan --lib click --sample 400 && .venv/bin/python bench/mutate.py emit --lib click -n 14

# 真实模型对比（消耗 token；沙箱为 docker）
export DEEPSEEK_API_KEY=...
.venv/bin/agentrt bench run --experiment bench/experiments/models.yaml

# 运行一个任务，审批在终端交互完成
.venv/bin/agentrt run "统计 data.csv 每列空值" --model deepseek-chat --config config/runtime.example.yaml

# 服务化：API + worker（worker 可以单独起多份，水平扩展）
.venv/bin/agentrt token --tenant acme --user alice      # 把打印出的那一行加到 config 的 principals
.venv/bin/agentrt serve --config config/runtime.example.yaml --port 8090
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
| 修复摘要问题后（校验、重试一次、再失败就从事件日志确定性生成），重跑 tight-context | 24 | 61 次压缩里有 24 次靠重试修好，2 次走确定性兜底。剩下的失败是真实的 harness 效应：v4-pro 大约每 11 步压缩一次，60 步里做了 60 多次读文件/grep，**一次编辑都没有**；压缩一扔掉刚读的代码，它就再读一遍（"探索失忆"）。代价是步数 +60%、成本约 2 倍。 |

| 40 个变异任务 × 2 模型 × baseline × 3 seeds | 240 | **第一次拉开能力差距**：v4-pro 的 pass@1 为 87.5%、pass^3 为 82.5%，flash 分别为 65.8% 和 55.0%；配对 bootstrap 结果为 +21.7 pp，95% CI [+9.2, +35.0]，显著。差距集中在 h11（协议状态机）：v4-pro 80.6%，flash 16.7%；attrs 上两者都接近 100%。失败几乎都是 60 步预算耗尽。截断重试不占步数，失败的 trial 都跑满了 60 个正常步骤，所以不是 runtime 造成的假失败。每次成功的成本：v4-pro 0.052 美元，flash 0.030 美元。附带发现：模型会尝试用 `web_fetch` 抓 GitHub 上的原版源码和测试来"抄答案"，失败的 trial 中有 34/56 这样做过（mock 环境下全部抓取失败）。之后仓库级任务一律离线。 |
| 同 40 个变异任务，flash × 3 harness × 2 seeds（仓库级任务已禁止联网） | 240 | **第一次在大样本上测出显著的 harness 效应**：baseline 68.8%，lean 66.2%（-2.5 pp，CI [-12.5, +6.2]，不显著），`tight-context@1` 46.2%（**-22.5 pp，CI [-35.0, -11.2]，显著**），三个库全部下降。它每个 trial 平均压缩 4.6 次，缓存命中率从 95% 降到 83%，步数 +19%，失败全部是步数预算耗尽；每次成功的成本是 baseline 的 2.2 倍（0.063 对 0.029 美元）。也就是说，压紧上下文既没提高成功率，也没省钱。核查：压缩后"原样重读同一段"平均每个失败 trial 不到 1 次，所以机制不是简单的重读，而是推进速度变慢。确定性兜底摘要只占压缩次数的 2.4%。 |

**结论（基础/hard 任务）**：在这些任务上，两款模型的能力已经饱和，可靠性和效率才是区分它们的维度。真实仓库级的变异任务（上表最后一行）才拉开了能力差距。另外一条方法论教训：**在下"模型/harness 差异"的结论之前，先排查运行时造成的伪失败**（截断、协议错误），否则 benchmark 测到的是自己的 bug。真实模型跑测一共揪出 6 个运行时缺陷，全部已修并补了测试：reasoning_content 没回传、截断被当成完成、容器泄漏、工作区丢失后沿用陈旧容器、垃圾压缩摘要、benchmark 结束时未清理挂起 run 的容器。

## 已知边界（MVP）

- 存储默认 SQLite（WAL），SQL 按可移植方式编写，生产环境应换 Postgres。尚未分库，没有对象存储，快照目前在本地磁盘。
- `LocalSandbox` 只用于开发；隔离边界是 Docker（`--network none`、cap-drop、资源限制），生产应升级到 gVisor / Firecracker。
- 沙箱内副作用（shell）在恢复时按 at-least-once 语义处理；外部副作用按 exactly-once 处理（idem_key 加 reconcile，无法确认时转人工）。
- 凭证代理用 HMAC 模拟 RFC 8693 token exchange；记忆检索用词项重叠，尚未接入向量检索；记忆准入靠规则，尚未接入 LLM 分类器。
- `bench/experiments/*.yaml` 里的 `prices` 需要按供应商价目表填写，否则不计算 $/success。
- 还没有 OTel trace 导出；事件日志本身已经包含完整轨迹。墙钟预算只在 bench 中通过超时取消实现。
