# P2-D10-C4 — Trusted Production Admission Binding

日期：2026-12-09，Asia/Shanghai。起点 HEAD：`967cf161610ec33211e4369c73d9f4c6a2129771`。

本阶段只增加单任务生产准入接线与离线验收。真实 SSH/GET/Qwen/Source/Restore/动作均为 0。
没有领取生产 Nonce、创建真实父 Session 或真实 Run。所有测试授权明确标记
`SYNTHETIC_AUTH_FIXTURE_NOT_LIVE_AUTHORIZATION`，研究数据资格始终 false。

## 1. 已有可信入口与最小缺口

| 问题 | 原有实现及本次复用 |
|---|---|
| 可信授权入口 | `user_confirmed_admission.py` 的可信本地账户模式、`AuthorizationSession`、生产入口的确切 Parent/Provider 类型检查 |
| 用户确认来源 | 既有模式要求先收到独立用户确认；引用字符串/JSON 本身没有独立签名。本次额外绑定可信交互宿主实际收到的用户事件见证 |
| 父 Session | `live_gate_authorization.py`；子 Session 通过父 Verifier 建立并在每次请求前检查 |
| 持久防重放 | 原 `NonceLedger` 和 `_open_local_ledger()`，原所有权/权限/inode/表结构检查保留 |
| 累计配额 | 原 `standing_authorization.DurableQuota`，保留原子预留/结算、未知用量保守预留 |
| Worker/模型 | 原 `configuration_identity`、V2 权重/Tokenizer/进程身份与一次认证 GET |
| TLS/SDK | 原 `LiveProductionAdapter` / `D9Provider`、严格 CA/hostname/peer、trust_env=False、零重试 |
| 时间身份 | 原 `TimeEvidenceSession`、`SeparatedIdentityVerifierV2`、`ClockBridge` 及已审核 SSH/GET transport body |
| Restore/动作 | 原 CheckpointManager；原 CONTINUE/REPLAN Runner；D10-C 原 EPR Context/Validator/Executor/Verifier |
| 清理 | 原 `ResourceLease` 与严格 PID/UTC start 匹配的本次 Windows 代理释放 |

原 Native Session 只接受 C/RP/RT，旧 D8/D9 父入口还固定了各自任务集。
本次只注册 `GATE_D10C_SINGLE_TASK` / `GATE_D10C_PHASE` 两种精确 Scope，
EPR 仅在新 Scope 中合法；旧 B1/B2 仍拒绝 EPR。新 Scope 必须由确切的 C4 父 Verifier 建立。
没有修改旧批次授权或重新授予旧 Nonce。

## 2. 用户确认的信任边界

延续用户已选择的 `USER_CONFIRMED_LOCAL_NOT_INDEPENDENTLY_SIGNED`，不要求新增管理员或独立签名环境。
它信任本地账户及交互宿主，**不是密码学签名，也不能抵抗同账户主动执行恶意 Python、篡改代码或回滚自身存储**。
不把本次接线写成独立 Operator Attestation。

既有用户确认模块新增 `UserConfirmationWitness`：不能由 JSON decoder、普通构造器或 CLI 标志创建。
受信任交互宿主只能在收到本次真实用户事件后调用 `witness_user_message`，
提供原文和 user event ID；必须明确批准 C4，且原文包含最终 HEAD、Manifest 文件 SHA、全新授权引用。
对象在进程内登记并封印，Grant Scope Hash、事件 SHA、有效期、最终 HEAD/Manifest 再次核对。
负向消息、缺失见证、自填 JSON 和伪造未登记对象全部拒绝。

`grant_from_trusted_user_event` 仅简化完整字段绑定，不能从批准文件或一个 `approved=true` 开启执行。
它不创建 Session、领取 Nonce 或发起网络。实际领取仍只在 `open_live_parent` 中发生。
本阶段没有调用正向生产见证流程；测试使用独立 Fixture Grant 和隔离的 Fixture Nonce 数据库。

原离线 CLI 保持 Fake-only。新 CLI 默认 plan；命令行单独指定 `--mode live --grant ...` 仍被拒绝，
必须由可信宿主提供上述内存见证。Grant 是数据，见证是可信应用输入，二者缺一不可。
验证器、密钥、任务、Worker、动作、预算、模型和输出目录不能由 YAML/CLI 选择或扩大。

## 3. 单任务 Grant 与冻结

合同名：`p2_d10c_single_task_grant_v1`。
绑定最终完整 HEAD、代码 Commit、Manifest 文件字节 SHA、唯一 Task/Run、TaskSpec/Fixture/Answer/PublicView，
原 EPR Schema、候选基础 Schema、基础工具 Schema、三个动作 Prompt、原 Verifier、模型/Worker、
Generation Hash、固定 Action Set、采样规则、Budget Hash、TLS/身份要求、有效期及 Nonce Scope。

唯一任务沿用 `d10c_data_twostage_threshold_total_001`；worker-0 / Qwen3-8B。
动作集合 C/RP/EPR，seed=20261209，顺序 C → EPR → RP。不包括 RETRY、第二任务或备用任务。
Manifest v2 仍为 `PROPOSED_NOT_APPROVED_NOT_EXECUTABLE`，不能成为自授权文件。
未来 CP、六 Hash、Source Prefix、双账本与实际动态 Schema Hash 保持 null。
预留 CP slot 名仅是唯一命名规则，不是未来 CP Hash 或已经捕获的证明。

先冻结代码 Commit，再从该 Commit 生成 Manifest/验收收据并提交文档。
最终完整交付 HEAD 在回复提供，用户下一次批准必须同时绑定最终 HEAD 与新 Manifest SHA。
生产入口校验干净 HEAD、代码 Commit 祖先关系和实际 Git blobs；单独核验不在 Git 中的只读历史 SSH argv 证据 Hash。
所有旧 Artifact/报告仍按旧 Commit 保留，不以 C4 的新代码 Hash 改写历史收据。

## 4. 父授权、子 Session 和持久账本

所有验证通过后才打开原生产 Ledger、领取新 reference/nonce/run 三类永久 Claim，再创建唯一私有目录。
Nonce 不会因失败、关闭或重新启动而释放。新 reference/nonce 也不能绕过已经使用的 Run Claim。
生产 Ledger 路径由原可信本地账户模块决定，不能由 CLI 或 Grant 选择。

一个原生父 `AuthorizationSession` 覆盖身份 GET 和任务模型请求；另有独立的
Source、CONTINUE、EPR、REPLAN 子 Session。每个子 Session 各有一次永久派生 Claim。
每次 Provider 发送必须同时预留父、子额度，严格配对结算，同一个 Ticket 不能重复提交。
父/子计数、预算、对象身份和 Source floor 均封印，回退或替换立即停批。
旧 Session、任意 Verifier、错误 Worker/Task、扩大动作或预算不能进入。

## 5. 生产预检与共享时间域

复用已审核的 V2 Remote Program、严格 SSH transport body 和单 GET body：
最多 prepare/refresh 两次 SSH、一次 `/v1/models`，完整准备最多一次、权重最多 16,381,550,382 bytes，
预检最多 14,550 秒，不创建隧道、不重试、不切换 Worker。
新 C4 binding 覆盖旧 D93 编排标记，不调用旧批次工厂、旧 Grant 或旧 Session。

使用同一 `TimeEvidenceSession` 与 `ClockBridge` 核验 boot/PID/process-start、remote/local monotonic、
challenge nonce、UTC interval/uncertainty、权重、Tokenizer、CA 和 peer。V1 不自动升级；
文件 mtime 不替代事件时间。模型 ID、权重、Worker、Tokenizer、TLS、时间或所有权不可证明则拒绝。
vLLM UNKNOWN 只能维持工程探索；版本/驱动元数据不能核实则 UNKNOWN，研究资格仍 false。
长时限是硬上界，不是存储性能或身份新鲜度必然通过的承诺。

预检对象及其 receipt 在产生后封印。新客户端构造前和每次发送前都重验，
不能把一个自填 TLS=True、Fake V2 对象或另一批次的 GET 记录替代真实生产证据。
仅释放本次新建且 PID 与 UTC process-start 双匹配的本地代理；不触碰旧隧道、他人资源或远端服务。

## 6. Model/SDK/动态 Schema 门禁

新 Provider 复用原 SDK 工厂、HTTP pool、Wire/Generation/TLS/Usage 检查、RecordingModel 单次发送 ContextVar。
Fake/Arbitrary Client、非本 Provider 持有的模型、未绑定 Agent/Recorder、裸 HTTP Client 调用均拒绝。
模型和 SDK 隐式重试均为零；每个子分支新建客户端，并且只关闭自己拥有的池。

Source/C/RP 只接受原基础工具与原 FinalAnswer Wire Schema。
EPR 从已校验的 Restore 构建公开 Context 后，调用原 `PlanGenerator.bound_schema` 形成权威动态 Schema。
该方法只是从原 Planner 提取绑定步骤，没有修改字段或 Validator。
实际 CP/Context/Budget/View 常量、工具交集、五工具上限必须匹配。
真正的动态 Hash 在候选发送前写入本次 Run，之后再次与内存 Context、工具列表、实际 Wire 比较。
Fixture Hash、伪造 Hash、错误 CP 常量和注册后变化不能替代真实注册。

EPR 只允许第一次 candidate、第二次原 final_answer；没有第二候选、纠正请求或 fallback。
REJECT/UNKNOWN/NEEDS_REFRESH/BLOCKED_BUDGET 保留各自弃权，不统一写成 y=0。
已通过校验的计划仍由原 ControlledExecutor、Safety/Replay/Monitor 执行，原 ExpansionVerifier 决定任务结果。

## 7. Source、Restore 与配对

Source 沿用已审核的原 Agent/工具/故障/Capture body，通过单次调用私有依赖空间注入 C4 的首合格公开边界。
不用旧 D9 的第二工具触发条件，也不使用 expected/reference/未来 Verifier 选择 CP。
无合格边界就结束，无第二 Source 或替换任务。

CONTINUE/Original REPLAN 复用原生产 engine、原 Prompt 和实际 resume 至终止。
EPR 复用原集成 branch/context/planner/executor，只有确切持有客户端的 C4 Provider 可进入受控接线。
原 `admit_offline` 没有删除或放宽；旧离线调用仍拒绝 SDK 客户端。

每分支独立 Agent/Model/Client/Session/Runtime/预算/工具状态/workspace/SQLite。
六 Hash、原输入、TaskSpec、Answer/PublicView、Source Budget、冻结 CP inventory 在执行前后检查。
CP 原预算只有 prompt/completion 时，累计 Joint 为两者之和；只在外层账本作规范化投影，不修改快照。
历史 Run、标签、任务、故障 Fixture、原 Verifier、Checkpoint v2 和研究定义均不修改。

## 8. 同预算与成本

父任务硬限：19 模型请求、118,432 Joint Tokens、20 工具、26 Agent Steps、900 秒完整任务墙钟。
预检额外最多 14,550 秒、2 SSH、1 GET；父网络上限 20 包含 19 POST 和 1 GET。
父授权最大墙钟 15,450 秒，有效期上限 18,000 秒；不把它误当任务可用时限。

原 v2 快照 10/50,000/12/900 不改。C4 继续使用 D10-C 外层 Source+各分支共同
9 请求/50,000 Joint/8 工具/10 步/300 秒，Source 子上限 3/27,648/3/3/90。
每分支仅继承同一个 Source 后剩余预算，独立子账本不因其他分支节省而增加。
EPR 候选和最终答案各一次、最多五工具，额外规划不获得额外总预算。

Source 实际成本计一次，子分支只结算 delta；父 Session 同时核验所有真实请求/Usage。
Restore 不能重置模型/Token/工具/步骤；物理 Source 墙钟与 CP 内部快照时点分开记录，
原快照时间不回写，父任务墙钟包含本地编排、Restore、规划、校验、执行与清理。
未知 Usage 保留请求上下文和阶段最坏预留、停止后续阶段；不能将 Reserved 当 Actual 或未知当 0。
正常阶段结算才释放该阶段未用预留，Nonce 和失败历史预留不释放。

## 9. 交付与真实阶段

离线验收涵盖新合同/Nonce/Scope/身份/动态 Schema/预算/清理、原 D10-B/C、Safety/Replay、Restore、Final Answer 和 Verifier。
Synthetic HTTP/SSH/Identity 只证明生产代码的 Mock 接线，不证明当前远端环境或 EPR 恢复收益。
真实环境状态本轮 UNKNOWN；不训练、不更新研究资格、不自动启动 Gate。

新授权申请绑定本次新代码、Manifest、所有合同和硬预算。
收到用户单独明确批准后，可信宿主才能以实际新用户事件生成见证并调用受控入口。
本阶段完成即停止，不在离线验收成功后自动连接服务器。
