# P2-D10-C — EPR Harness Integration Design

日期：2026-12-09，Asia/Shanghai。D10-B 基线：`9a88bfe731ea02f90d332698ecac0276eaf230d8`。

本版为独立 EPR Adapter 的离线工程接线。实际 smolagents、Checkpoint v2、工具分发、
SafetyGuard、ReplayGuard、Answer Contract 和 ExpansionVerifier 运行于合成 Fixture，
模型端使用 Fake Provider；另以实际 SDK 加 MockTransport 检查 Wire Schema。
没有真实 Qwen 候选或恢复收益，`research_dataset_eligible=false`。

## 1. 接线和边界

```mermaid
flowchart TD
    CP[冻结 Checkpoint] --> R[原生 Verify / Restore / 六 Hash]
    R --> C[公开 Context / Evidence / Obligation / Budget]
    C --> P[一次 RecordingModel 结构化候选请求]
    P --> V[冻结 D10-B Validator]
    V -->|ACCEPT| B[只读工具绑定与实际参数校验]
    V -->|其他四种决定| S[记录弃权或拒绝并停止 EPR]
    B --> T[原 Agent 分发 / Safety / Replay / Monitor]
    T --> U[追加公开 Observation / 滚动双账本]
    U --> V2[剩余计划再次校验]
    V2 -->|下一步仍合法| T
    V2 -->|计划完成| F[一次原 final_answer 请求]
    F --> E[原 ExpansionVerifier]
    V2 -->|冲突或预算耗尽| S
```

新增代码位于 `src/risk_agent_epr/integration/`，不修改原生产模块和 D10-B 核心。

| 模块 | 实际职责 |
|---|---|
| `context.py` | PublicAnswerTask、真实工具合同、公开历史白名单投影与六项 Context Hash |
| `planner.py` | 一次结构化候选声明、实际 RecordingModel 请求合同、原生对象解析 |
| `executor.py` | 机械参数绑定、原分发链、剩余计划重验、不可变候选封印 |
| `path_evidence.py` | 路径式过滤的独立、追加式公开输入/输出关系证明 |
| `budget.py` | Source 下限、五维累计高水位、规划及 Final Answer 预留 |
| `harness.py` | 复用原生 Agent / Checkpoint / 工具 / 故障恢复及原对照 Runner |
| `branch.py` | 一次 EPR 分支生命周期、Verifier、停止分类与清理 |
| `controller.py` | 同 CP 三分支、固定随机顺序、配对 Hash 与对象隔离检查 |
| `recorder.py` | 本地只追加审计；写入失败 fail-closed |
| `sdk_probe.py` | 真实 SDK 序列化加 MockTransport，零外部请求 |
| `fixtures.py`、`offline.py` | Fake 模型、实例级 Mock Runtime、先冻结 Oracle 的 E2E 与脱敏收据 |
| `proposal.py`、`approval.py` | 新实例与预算候选、静态授权绑定检查；不领取 Nonce、不授予执行权限 |

交付 CLI `scripts/run_p2_d10c_epr_offline.py` 只有 build/validate 两种离线模式。
`run_epr`、`run_fake_pair` 和合成 Source 入口只接受 exact `OfflineScriptedModel`。
通用的 Context Builder、PlanGenerator 和 ControlledExecutor 接收既有 Harness 对象，
本身不创建 HTTP Client，也不构成生产授权入口。真实阶段必须由独立通过准入的父控制器提供
RecordingModel、客户端、Session 和恢复状态，并将实际 Wire 请求绑定至新授权；
不得用更换 Fake Client 类型、改配置或静态审批检查绕过原生产门禁。
本次没有新增 D10-C live CLI，也没有声称现有 D8/D9 的特定批次授权能直接用于 EPR。

## 2. 公开输入合同

输入根白名单为 `public_task/public_view/evidence/obligations/budget/visible_errors/source_prefix_hash/version`。
任务对象限 `PublicAnswerTask`；工具合同来自当前 Agent 注册表。
runtime 工具历史必须逐条关联至 CP 内实际 ActionStep 和 ToolCall，不接收未来事件。
错误 Observation 保留 ERROR_ONLY，不伪造有效数据或必要证据。

记录 Source Prefix、PublicTaskView、Evidence Ledger、Obligation Ledger、Budget Ledger、
Context Hash 及构建版本；完整原 Source 消息仍保留，EPR 仅追加已登记公开指令。
TaskSpec 中 evaluator-only 的 expected、reference_steps、隐藏故障及最终标签不进入算法输入。
合成任务构造和 Verifier 仍依法使用 evaluator 真值，二者与 Planner 隔离。

公开解析能力沿用 D10-B 的八种明确句式，不按 Template ID 补全含义。
API/不支持的 Logic 仍可能 UNKNOWN；本版执行准入进一步限制为 Train 的只读 Data/File。
File Retrieval 的文件读取/列举有绑定，但 search/derive 等抽象操作没有执行绑定；
不能将公开解析支持等同于所有任务都具备完整可执行方案。

## 3. 一次候选与原 SDK

候选通过 `epr_candidate_plan(candidate: object)` 提交，字段来自原 D10-B Candidate Schema。
传给模型前，仅作收紧：固定 CP/View/Budget/Consumed 值、工具取注册表与执行白名单交集、
一个真实过滤调用一个谓词、执行阶段 model_requests/joint_tokens 为 0。
规划和最终答案请求另由共享账本付费。禁止候选内嵌最终答案。

模型回复不会由 Python 修复或重新规划。SDK 的外层 function.arguments 字符串只进行原
smolagents 同样的一次 transport envelope decode；嵌套 candidate 或 answer 字符串不解析。
纯文本不能推断成工具调用。只接受一个候选调用，解析失败、REJECT、UNKNOWN、
NEEDS_REFRESH、BLOCKED_BUDGET 均没有第二候选、纠正请求或 Original REPLAN fallback。

实际 OpenAI-compatible SDK 通过 exact MockTransport 测试了候选动态合同、工具选择、
原 FinalAnswer Schema、零重试和输入合同。证明仅限客户端序列化与接线，
不证明当前远端 Qwen 能在 1024 Completion Tokens 内生成合法候选。

## 4. 受控执行与滚动证明

可执行绑定：`read_csv`、`filter_data`、`filter_records`、`aggregate_data`、
`aggregate_records`、`read_file`、`list_files`。
只允许现有工具，禁止代码、Shell、HTTP、未知工具、API 写操作和任意路径。
records 参数必须来自实际已观察依赖；过滤与聚合参数来自已验证 PlanStep，
调用前核对公开 Schema、实际列、只读属性、SafetyGuard 和恢复调用 ID 保护。
每次生成独立调用 ID，受原 ReplayGuard 管理。

候选本体 Hash 不变，实际参数与机械绑定结果必须一致。每一步实际 Observation 进入
RollingEvidenceUpdater，更新双账本；剩余计划仅删除已完成步骤、将步骤依赖替换为实际
Evidence ID，并继承最新累计预算和已证明证据，不改原候选的目标、谓词和语义。
每次都重新调用冻结 Validator。新冲突、义务遗漏、工具失败或预算不足立即停止 EPR。

路径式 `filter_data` 的原事件仍为 TOOL_REPORTED。
若同一来源的先前公开完整行集合唯一可确定，Adapter 才能追加一次公开过滤关系证明：
实际结果必须等于该公开输入应用该谓词的结果；不一致为 CONFLICTED。
这使合法路径式与 records 式过滤都可执行。该证明不认证文件新鲜度或输入真值，
不改变 D10-B Validator，也不把任意子集当作完整结果。

重复聚合的原 WARNING 会在执行准入中保守阻止，除非候选提供可验证的公开重验理由。
合法替代、过滤顺序交换、必要重读和有据重验分别测试，不能锁死成 CONTINUE 唯一路径。

计划完成后只允许一次原 `final_answer`。原 Answer Guard 接收原生值，
EPR 不改答案、不二次 JSON 解析；ExpansionVerifier 继续独立决定原二元任务标签。

## 5. 配对和隔离

TaskSpec、Source Prefix、Checkpoint inventory、六 Hash、首次恢复输入、PublicTaskView、
Answer Contract、基础 Tool Schema、Generation Config 和配对预算 Hash 必须一致。
每分支独立 Agent、Model、客户端、runtime、预算对象、workspace、SQLite 和结果目录。
强引用保留至隔离检查结束，避免 Python 对象 ID 重用造成假象。
任何恢复前身份/完整性异常或清理失败都不进入下一分支。
执行边界的预算/审计异常保持原异常链；ActionStep 内仅使用原生可序列化 AgentError
表示错误，避免保存快照时掩盖根因。最终单个证据文件写入失败会降为基础设施删失，
保留其他可写收据并停止配对，不把未执行的工具当作缺失调用或模型计划错误。

CONTINUE / Original REPLAN 使用原 Runner 的公开 offline admission、ActionInputContract、
原 Prompt、resume(stream=True)、Safety/Replay 和 Verifier；仅注入相同的原生 Answer Contract
及本研究共同预算上限。使用与现有 Harness 相同的每次调用私有依赖命名空间，
不全局 monkeypatch、不编辑生产 Runner。
EPR 为独立候选检查与执行路径。

随机种子 `20261209`，本版顺序为 **CONTINUE → EPR → REPLAN**，在结果前固定。
各分支恢复时六 Hash 相同；允许之后因动作不同而产生不同的首次实际输入，分别记录
baseline/expected/actual 输入 Hash、Prompt Hash、action_delta_hash 和配对预算 Hash。

## 6. 公平预算与成本

原 Checkpoint v2 固定上限必须保持，不能因本实验派生预算而改写快照协议。
从已实现的五工具重读路径推导更严格的实验外层上限，而非复制 D9 批次额度：

| 维度 | 原 v2 上限 | Source 子上限 | Source + 每个分支共同外层上限 |
|---|---:|---:|---:|
| Model Requests | 10 | 3 | 9 |
| Joint Tokens | 50,000 | 27,648 | 50,000 |
| Tool Attempts | 12 | 3 | 8 |
| Agent Steps | 10 | 3 | 10 |
| Wall Seconds | 900 | 90 | 300 |

每请求保守预留 9,216 Joint Tokens；原 Harness 还会验证 Usage 与 8,192 context ceiling。
Generation 保持 1024 Completion Tokens、原 seed/temperature；不放宽任何原有检查。
EPR 候选和 Final Answer 各一请求/一步/9,216 Tokens/30 秒预留；本次候选路径最多五个工具。
三个分支从相同 Source 后剩余额度开始，EPR 不额外获得规划预算。

Source 实际消耗只算一次，每分支独立继承 Source floors。
五维高水位拒绝请求、Token、工具、步数、时间计数回退；Restore 不退款。
规划、解析、初验、执行、滚动重验全部进入分支墙钟，模型 Usage 按实际 Recorder 累计。
各 phase timing 存在包含关系，禁止简单相加为独立总耗时；总恢复延迟另在控制器记录。
Usage 缺失时 Joint Cost=null，保留每次 9,216 的未知用量预留并删失，不能记为 0。
输入合同、未知 Usage、身份异常不伪装成预算耗尽。

对一个 Source、两个原分支和 EPR，申请硬上界为 19 请求、118,432 Joint Tokens、
20 工具、26 Agent Steps、900 秒任务墙钟。完整推导、预检单独开销及不保证完成的限制
见单任务 Manifest/授权申请。额度是新候选，尚未批准。

## 7. 结果分类和分析

Validator 五种结果永久保留；工具执行和最终 Verifier 另记录。
拒绝/弃权/安全否决/基础设施删失为不同状态，不能统一当 y=0。
只有原 Verifier 运行后才记录其二元标签；错误原生答案合同也不修复后改判。

真实 Gate 获批并执行后，按同 CP 配对报告原 Verifier、公开 Evidence/Obligation 违反、
工具、请求、实际 Joint Tokens、恢复延迟；EPR 另报候选生成、五种决定、弃权、执行违规、
账本构建、验证和规划成本。无法对对照路径作可靠公开结构判断时记 UNKNOWN。
拒绝率按所有 EPR 尝试为分母；执行成功另按 ACCEPT 且实际进入执行为分母，保留删失数。
一个任务不能证明总体收益、不能宣称优于 Original REPLAN、不能训练最终风险模型。

## 8. 冻结、证据和真实阶段

新 Schema 只校验 D10-C 收据/候选 Manifest；原 D10-B Schema、答案合同、原 Verifier 和
历史产物不修改。源文件与依赖 SHA 绑定在五份收据内，六份 JSON 再做 Schema 与跨文件检查。
先提交不可变代码冻结 Commit，再由该 Commit 重新生成收据/Manifest并提交交付文档；
用户新授权必须同时绑定最终交付 HEAD、代码冻结 Commit 和 Manifest 文件 SHA，
避免在同一 Commit 内伪造自引用 SHA。

未来 CP/Source Prefix/六 Hash/双账本及上下文绑定后的 Wire Schema Hash 全为 null，
只能在获批的一次真实 Source 中生成。
新实例使用两条件筛选及总量/行数四项义务，避免直接挑最简单公开形式。
没有合格 CP 就结束；无第二 Source、无替换、无重试、无 fallback。

本轮实验网络为 0，未核验远端现状。实际服务进程、Python/vLLM、CUDA/驱动、
权重/Tokenizer 和 TLS 当前状态均不能由离线代码证明，标记 UNKNOWN。
新版身份时间合同、权重 Hash、TLS 和单次新授权门禁仍是未来真实阶段的必要条件。
vLLM UNKNOWN 的工程降级不授予研究数据资格。GitHub Push 仅为获准的分支交付网络操作。
