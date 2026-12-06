# Exploratory trajectory sampling v2 — 48 saved attempts

2026-12-06。独立探索性 Cohort `exploratory_expansion48_v2`。
本版本实现离线准备；真实批次仍需一次明确授权。原
`formal_intervention_expansion_v1.yaml` 保持原状，包括其未批准状态。
不合并 Train95，不作为 Test，不自动训练风险模型，不执行 RETRY/REPLAN。

## 保存任务与版本

复用 Day 3 已保存的 24 个模板、每模板两个实例、共 48 个 Train Source attempts。
`saved_expansion_cases.load_saved_cases` 校验原设计、验收收据、原始 Artifact Manifest、
每个 TaskSpec/Prompt/Fixture/expected/reference/Fault hash，以及 ExpansionVerifier。
F4 的 Observation 复用原保存记录。不能重新渲染任务或重建 Fault Fixture。
新采样 Manifest 列出全部 48 个任务和原 Worker 绑定，固定原 slot 顺序串行执行。
采样变更只适用于本 Cohort，不回写旧 95 个 Checkpoint、标签、Split 或 Release。

## 采样规则

Source 首次合格决策点捕获 CP0 并停止其流；从 CP0 独立 Restore 一次，执行原始
`resume(stream=True)` CONTINUE 到终止，再调用原 ExpansionVerifier。
沿这一次自然 CONTINUE 观察并捕获后续状态，最多四个不同边界。

1. **first_eligible**：原 DecisionCheckpointCapture 的首个合格非终止工具 Observation。
2. **first_public_tool_error**：首次已真实尝试的工具操作在公开 ActionStep Error 中失败。
   纯解析失败不计；不搜索任意工具返回值中的“error”关键字。
3. **fixed_tool_batch**：第三个已完成工具操作批次之后。一个 ActionStep 的多个工具计一次；
   Agent.step_number 单独保存。没有实际工具尝试的解析失败不计。
4. **first_repeat_or_no_progress**：首次重复相同 canonical tool-name/arguments，或工具公开
   Error 明确报告 no-progress。重复读取可能合法，重复不等价于没有进展。

同一边界合并触发原因，只保存一个 CP。事件在所有工具操作结束、ActionStep 已进入
AgentMemory、下一模型请求与 Verifier 之前处理。普通 step_callback 发生得过早，不能作为
捕获入口。沿用一次性 DecisionCheckpointCapture，每次新选中边界创建独立捕获实例。
无剩余预算、终止状态、未发生的触发不补采、不回溯、不换任务。
首次错误/重复事件若不合格也不在后续边界补造其触发标签。

采样器只接收公开边界投影，不接收 hidden fault、expected、reference_steps、Verifier
或未来结果。触发状态保存在外部审计记录中，不加入模型 Prompt 或 Checkpoint Schema。
同任务的 CP 共享 task/template/attempt/trajectory 身份，保存 phase、Agent step、工具批次数、
触发原因、时间、六 Hash、模型输入合同和公开前缀来源。

旧捕获不变量要求累计 attempted_calls 等于累计 model_calls_used。恢复后的 Recorder
原本只从零统计新尝试；新生产者在恢复一次累计 used 计数时，同步投影已实际观测的 Source
attempted 计数，并保存 `restored_counter_projection.json`。不增加 executed_calls、请求记录、
预算或网络权限，不修改旧 Recorder/捕获算法；保证晚期 CP 仍满足原不变量。

## Restore、输入与标签

每个 CP 在独立工作目录/SQLite 中进行一次本地零发送 Restore probe：恢复工具和故障
适配器，检查 Agent、Environment、Runtime、Combined、IdentityConfig、NextInput 六 Hash；
恢复 Agent 并在真实 resume 的模型边界拦截，证明首次输入匹配。Probe 不执行工具或模型请求。
对照同一参考路径实际发出的下一模型输入；若没有后续请求，明确保留缺证原因。

CP0 的 `label_basis=primary_independent_continue`；后续 CP 为
`observed_reference_suffix`，其 `reference_suffix_y` 来自同一次已观测自然后缀。
后续 CP **没有**独立执行 CONTINUE，不能作为独立反事实证据。
标签在终止和 Verifier 之后写入独立 `label_join.json`；不会回写 CP 或特征。
最多 192 CP 仍只有最多 48 独立任务、24 个模板簇。

沿用 18 个公开决策时刻特征。晚期 CP 使用累计 Source + reference CONTINUE 前缀，
不能只用 Source 请求记录解释累计 Token 或延迟。Feature 文件先于未来请求与标签保存。
NA、正常可验证失败、Safety Veto、基础设施/不可验证删失分开；Veto/删失为 null。
正常预算终止沿用原 OutcomeEvaluator 的 Verifier 语义，不自动编码为基础设施失败。

## 生产准入与资源

新增 SourceCaseBinding 绑定原保存 TaskSpec、Worker、故障、预算、模型和新 Manifest，
在 CP 尚不存在时不伪造 CP 文件。新增有限作用域
`GATE_EXPANSION_TASK_SOURCE_CONTINUE`：每任务一次 Session、四个预声明确定性 CP ID、
仅一个 CP0 CONTINUE；Source → reference_continue 单向切换，禁止新增干预或重复 Session。
父批次、每任务和 Run ID 由原持久 NonceLedger 消费；使用 DurableQuota 在任务执行前
预留整个原始任务上限，事后结算实际消耗。未知执行保持完整预留并停止，不能自动续跑。

Source 和 CONTINUE 使用原 LiveProductionAdapter 的 SDK/HTTPTransport、严格 TLS、
证书 Peer 绑定、鉴权、零重试和 Usage 结算。新适配器只为本批次已封存的 Source Agent
允许 NORMAL Recorder，并校验原目标、准备好的消息、固定工具 Schema 和系统 Prompt。
旧适配器仍严格要求 VERIFIED；CONTINUE 保留首次恢复输入合同和 ReplayGuard。
原三动作 Runner 不修改。既有 FormalContinueRunner 的循环通过实例级工具工厂接入观察器，
没有第二套执行循环或全局 monkeypatch；其 Verifier 与报告 Hash 指向真实 ExpansionVerifier。
新 Cohort 复用现有 `budget_boundary_audit.CheckpointableToolCallingAgent`：它继承原 lossless
Agent，只补记预算在解析前阻止工具执行时的 `not_attempted` Parsing Outcome。
这保证第十次响应触及终止预算时不会因缺一条解析审计而被误记为基础设施删失；
不会允许第十一次真实请求或额外工具执行。新 CP 与 Probe 使用同一已存在的 Agent 类。

身份、权重、TLS 均需通过，vLLM UNKNOWN 仅沿用 Engineering/Exploratory 降级规则，
`research_dataset_eligible=false`。不开新服务、不切 Worker、不改 GPU，不自动重试。
Source、CONTINUE、Probe 各拥有其客户端并独立关闭；不关闭其他进程或连接。
普通可验证失败继续；授权、身份、预算、完整性、危险操作或释放异常停止批次。

## 一次整批预算

预算来自原扩充设计 frozen_runtime.limits，不能从 B2 实际消耗放大。
Source 与 CONTINUE 共用原任务时钟，捕获/Restore/工具/验证占用同一 900 秒，不重置预算。

| 上限 | 每任务合计 | 全 48 任务 |
|---|---:|---:|
| Agent steps / 模型请求 | 10 / 10 | 480 / 480 |
| Prompt Tokens | 50,000 | 2,400,000 |
| Completion Tokens | 10,240 | 491,520 |
| **Joint Tokens** | **50,000** | **2,400,000** |
| 工具尝试 | 12 | 576 |
| Task wall / Provider wall 秒 | 900 / 900 | 43,200 / 43,200 |
| Checkpoint 数 | ≤4 | ≤192 |

Prompt 与 Completion 是分量上限，不能相加获得额外 Joint 预算。
每请求 Completion ≤1024，Context=8192，Timeout ≤120 秒，温度/Seed/Prompt 不变。
Worker0/1 各 24 任务，每领域各 6；每 Worker 最多 240 请求、1,200,000 Joint Tokens、288 工具尝试。
不承诺产生 48 有效 CP，更不承诺 192 个有效独立样本。

未来批次最多 **50 次只读 SSH + 50 次认证 GET /v1/models**：两 Worker 初始检查和最多
48 次任务开始时的预注册新鲜度检查。缓存仍新鲜则不发请求；失败不会重试。
SSH ≤120 秒（ConnectTimeout=15）、GET ≤30 秒；身份在任务开始时年龄 ≤600 秒，
必须覆盖任务最长 900 秒，证据有效期 ≤3600 秒。Preflight 总上限 7500 秒；
全批壁钟 ≤50,700 秒（14 小时 5 分），到期只允许资源回收和证据保存。
最坏 50 次完整权重 Hash 约 800GB 逻辑只读磁盘读取，实际数量取决于新鲜度缓存；
真实授权需同时覆盖这一资源影响。无需新 GPU/vLLM 分配。

## 采集后分析与停止边界

自动输出有效任务/CP、步数、公开错误、CONTINUE 失败、四领域、计划与实际触发 F0–F6、
安全 RETRY 适用性、REPLAN 公开上下文、成本及任务/模板簇数量。
后续干预候选按公开错误、重复、较晚步数的预注册优先级选取：最多每任务一个、每模板两个，
不按后缀标签或 Verifier 选择。列出每 CP 原剩余预算及三动作总预算，仅为待批准方案。
风险建模必须按 template/task 分组；同任务所有 CP/分支同组，保留独立评估边界。
不自动并入旧 Train95、不启动训练、不宣称恢复率提高。

默认 CLI `--mode plan` 完全离线。`live` 需要新的明确整批批准、通过离线验收的
Manifest、干净冻结 Commit、新 Run 和专用 Nonce。离线 PASS 不构成真实采集授权。

```bash
.venv/bin/python scripts/run_exploratory_trajectory_collection.py --mode plan
```
