# P2-D5 Day 4.1 — Production Adapter Integration Closure

日期：2026-11-29，Asia/Shanghai。

## Objectives

关闭 Day 4 Gate A 留下的任务定义、生产 SDK 结构接入、身份/Lineage/资源释放接线缺口。
使用未改变的 12 个冻结 Pilot、真实历史 Checkpoint 副本和 Mock Provider 完成完整 Agent E2E。
本阶段不执行真实 Qwen、不进入真实 Gate B。

## Initial State and Read-only Audit

初始 HEAD：`4b309f18b57e2b51d9399f346563b4d7a6ecdf9c`，main，工作区干净。
先阅读 AGENTS.md、PROJECT_GUIDE.md、README.md、Day 14 最近日报、Day 3 日报/审计、
Day 4 日报/Acceptance/Pilot/Client Review，并检查真实 Agent/Checkpoint/生产者/工具/
Verifier/工厂/预算/动作/安全/输入合同实现。

只读时确认的旧链路和缺口：

| 节点 | 实际位置 | Day 4.1 前的限制 |
| --- | --- | --- |
| Pilot | p2_d5_day4_pilot_manifest_v1.json | 12 个候选已冻结；没有执行授权 |
| 来源和恢复审计 | checkpoint_admission_audit.py | 只有 RestoreIdentity，无完整 TaskSpec/evaluator |
| Checkpoint Restore | checkpoint/manager.py、v2_manager.py | v2 验证/恢复已可复用，无须改 Schema |
| SDK 工厂 | agent/agent_factory.py | TLS/零重试工厂存在，但新 Runner 不接纳它 |
| RecordingModel / Agent | recording_model.py、checkpointable_tool_agent.py 及版本子类 | 精确输入/预算/Replay 已存在 |
| 新 Runner | intervention/model_backed_runner.py | 只接受 OfflineScriptedModel；若干身份、close 与 Verifier 选择仍为离线占位 |
| Verifier | benchmark/verifier.py | 准确版本未由完整原任务链路绑定 |

执行计划是先绑定原任务及 Verifier，再为同一 Runner 注入生产 SDK Mock Adapter，
最后补齐身份、资源门禁和 12 候选 E2E；没有另建一套 Agent 框架。

## Local Environment Work

唯一工作根：

`runs/phase2_p2_d5_day4_1/p2_d5_day4_1_20261129_5e56376c/`

保留全部开发失败、中断日志及最终证据，不覆盖旧 Run。
最终 E2E 以 `pilot_e2e_delivery/` 为准；最终专项为 `closure_scope_final.json`；
最终全仓为 `full_regression_delivery.json`。原始任务控制字段、Memory、SQLite、
模型模拟响应和 HTTP 传输响应均只保留本地，不上传原始产物。

## Remote Environment Work

实验室 SSH/Tunnel、HTTP/TLS 真实连接、Qwen、GPU/vLLM、Docker 和远端文件/进程操作均为 0。
不读取真实 API Key 或生产 CA 内容。Mock 客户端使用明确假凭据与测试 CA Store，保持
CERT_REQUIRED、hostname verification、trust_env=false；这不是对当前生产 CA 的真实握手证明。
导入依赖时标准库/urllib 的本地 IPv6 `socket.bind` 能力探针被离线门禁拒绝，收据如实保留。
最终 GitHub 交付另计，不能混称模型实验网络访问。

## Work Completed

### Stage A — 原始 TaskSpec / Verifier / Catalog

两个 Train Source Run 没有逐任务保存“渲染后完整 TaskSpec JSON”。本轮没有从 checkpoint_id、
RestoreIdentity、公开错误或 Source 观察结果补造 Expected/Reference Steps。

完整原任务内容来自 P2-D1 权威历史序列化 Catalog：

`runs/phase2_catalog/p2_d1_20261123_004/task_catalog.json`

原始文件 SHA-256：`0aed3890ebe6ac67f373c01394407b07fde432f9cb2c4ab674153539f6e5dab0`，
与原 P2-D1 日报/Manifest 一致。Catalog 保存完整 agent_view、environment_setup、
evaluation_control（含 Expected 和 Reference Steps）。其 canonical Catalog 是冻结 v2.1 的
未修订父 Catalog；Source 的 v2.2 身份配置则绑定最终 effective_catalog。

`train_task_binding.py` 只按原 Pilot/Day 4 来源映射索引入选任务，不生成新任务或替换实例。
读取原文件进行整体 SHA 检查，并按 JSON 字节结构跳过未选记录；只对 12 个 Train task 和
对应模板做 JSON 解码，不加载整份混合 Catalog 的 Validation/Test 内容。
该容器的其他字节被 Hash/词法遍历触及，不能把它描述为从未接触混合容器；测试明确证明未选记录
不会交给 JSON 解码器，未解析新的 Validation/Test 任务字段、结果或标签。

从原始序列化字段恢复完整 TaskSpec 后，复用原冻结 v2.1 exact-identifier 与 v2.2 output-contract
公开 Prompt 修订链，逐字匹配 Source Checkpoint 的原目标；不从 Checkpoint 推导私有任务答案。
原生成器、Schema、工具 Catalog、Verifier 和公开修订器依赖都有 Hash 核验。
记录原序列化记录 Hash、原 base TaskSpec Hash、最终有效 TaskSpec Hash 和文件 Hash，
不伪称历史存在另一份渲染后 TaskSpec 文件。

**12/12 完整绑定通过**，各条包含：CP/Task/Source Run、完整 TaskSpec Hash、领域/Split、
原文件和记录 Hash、Verifier ID/version/content hash、Catalog version/hash、Tool version/
content hash、初始环境 hash。每次准入重新对照原 Catalog 私有契约，连“改 Expected 后自行
重算 taskspec_hash/绑定记录 Hash”也不能冒充原任务。

Verifier 通过版本/内容绑定后才实例化原 `DeterministicVerifier`，不依据任务领域随意替换。
新的 `BoundVerifier` 仅在原 Verifier 前检查绑定和工具作用域之外的环境破坏；原 Verifier 源码、
检查公式和任务成功定义未改。非法文件/库存/订单身份等不可信副作用会使执行删失/null，
不会强行改为任务失败 y=0。对原任务明确指定的错误订单状态，则原 Verifier 正常返回 false。
12 个任务完成 60 个正例/错结果/不完整结果/状态检查；Verifier 异常另由 E2E 测试证明返回 CENSORING。

Expected/Reference Steps 只在内部绑定和独立 evaluator fixture 使用，不参与 Provider 规划。
除原输入合同外，生产路径还阻断携带私有控制字段的畸形 Tool Observation；改写 REPLAN 指令、
插入 Expected/Reference Steps 等未注册 Memory 差异在下一模型请求前拒绝。
公开 `validate_result` 工具参数 expected 和 API 的 expected_status 是合法 Schema，未把它们当作私有标签删除。

### Stage B — Production Adapter 与同一 Runner

最终链路：

```mermaid
flowchart TD
    P[冻结 Pilot Manifest] --> T[Train-only 原 TaskSpec / Verifier / Catalog Binding]
    T --> A[生产身份和 MockTransport 准入]
    A --> C[原 SDK Factory / 独立 Owned Client]
    C --> R[同一个 ModelBackedInterventionRunner 执行函数]
    R --> S[原 CheckpointManager 验证与独立 Restore]
    S --> H[六 Hash / Replay / ActionSafetyGuard / 输入合同]
    H --> M[原版本 Agent 与 RecordingModel]
    M --> D[生产 SDK Adapter / Mock Provider]
    D --> L[本地真实工具与 Memory / 累计预算]
    L --> M
    M --> V[绑定的原 Verifier]
    V --> O[结果 / Source 与 Branch Lineage / 资源审计]
```

`run_checkpoint()` 仍只接受原 OfflineExecutionConfig 和 OfflineScriptedModel；
**没有修改 OfflineExecutionConfig**。
新 `run_bound_checkpoint()` 只接受准确的 BoundTask、ProductionAdapter 和
MockProductionExecutionConfig。两个入口调用同一个 `_run_checkpoint_engine()`，
共用全部 Restore、动作、安全、预算、Memory、Replay、输入合同和 Verifier 流程。

Adapter 复用 `_create_openai_server_model` 的原函数代码，并在每次构造的独立 globals
namespace 中只注入 HTTP 构造依赖。这是局部依赖注入：没有改旧工厂源码、冻结 Hash，
没有全局 monkeypatch，也没有重写另一套 OpenAI 请求逻辑。SDK/模型对象和真实生产工厂相同。
创建即登记 HTTP Pool，SDK 构造失败也能关闭已创建资源。

当前只允许精确的 MockTransport 类型，原工厂只得到假凭据和测试 CA；任何真实 transport、
环境变量授权、错误 config 类型或未核验身份均被拒绝。
真实请求授权对象/外部授权验证不由本日代码签发，也没有被本日的 PASS 自动授予。
`request_live()` 保持 BLOCKED_BY_LIVE_GATE；单独的 Gate B 必须提供明确审批及其验证接线，
并重新核验 TLS/鉴权/服务身份。不能把此交付当作可立即发送真实请求的批准。

RecordingModel 激活 Adapter 私有传输上下文；直接调用暴露的 SDK Client，无法绕过记录边界
到达 Mock handler。新生产入口仍执行原 ActionInputContract；没有免费规划请求或关闭精确校验。
每个 Adapter/Client 状态只用于一个分支，拒绝跨分支复用。

### 请求/响应与重试

全部生产请求合同比原 ProviderResponseAudit 保留更多派生索引：模型/版本、Endpoint ID、Worker、
local audit_request_id、已观测 request/response ID、Agent messages hash、tool schema hash、
generation hash、Usage、开始/结束时间、延迟及 Provider 状态。
SDK 转换后 messages/schema 的 Hash 另记在 wire 审计，不与 Agent canonical input Hash 混同。

SDK 可能在返回 ChatMessage 前就拒绝不完整响应或 Usage 缺失，因此 Adapter 增加 Mock 传输边界
响应保存：原始响应、HTTP 状态、时间、异常和 wire-observed ID 在 SDK 解析前保留。
SDK 没观测到的字段仍然 null，wire 观测单列，不冒充 SDK 已读取。
本次 102 个模拟请求未提供 x-request-id，统一保留 null，不用 local ID 或 response ID 冒充它。

SDK max_retries=0、smolagents max_attempts=1、MockTransport 无重试中间件。
200、401、429、503、ReadTimeout、ConnectTimeout、不完整响应、Usage 缺失均验证恰好一次
Mock 传输尝试，构造失败不发送请求。Provider Timeout 仍为基础设施删失，不混成工具 Timeout。
RecordingModel 拒绝 SDK/smolagents 重试策略篡改。

### Stage C — Identity / Source / Branch Lineage

每个分支保存 model_id/version、Endpoint、Worker、generation、SDK/smolagents 版本。
配置的远端值为 **DECLARED_NOT_LIVE_VERIFIED**；worker_runtime_version 未知为 null，
相应远端验证为 BLOCKED_BY_LIVE_GATE，不用本地配置冒充当前服务器事实。

Source Lineage 绑定真实 source_checkpoint_id/hash、source_run_id/task_id、source_taskspec_hash、
原 Verifier/Catalog version，以及当前 action/唯一 branch_id。
Outcome 的 source_task_run_id 也使用原 Manifest 值，生产工具审计使用正确的声明模型/Worker/Prompt 身份。
保存 baseline/actual first input/intervention prompt/action delta 四 Hash 与最终 Agent/Environment/Runtime Hash。

36 次恢复六类初始 Hash 全部通过，36 个 workspace 和 SQLite inode 独立。
Source 原字节不变；同一 CP 的动作从同一源副本独立恢复，Memory/Budget/工具 Adapter/Client 不共享。
源文件被修改、绑定/版本/Catalog 不一致、分支状态复用等负例均拒绝，而不是修改 Hash 凑通过。

### Stage D — Ownership 与生命周期

`ResourceLease` 明确拥有者、幂等 close、Stream close 和独立 cleanup error 记录。
Runner 创建的 Client/Pool 必须关闭；显式借用的 owned=false Client 保持打开，由调用者释放。
清理异常不能掩盖原执行/构造异常；close 失败或无法确认 owned pool 关闭会使结果删失，
即使 Verifier 通过也不会对外给出可信 y=1。

20 个专项生命周期用例覆盖：正常、模型错误、工具错误、Safety Veto、预算、Verifier/Restore/
绑定/初始化异常、Stream 中断、关闭失败、初始化后的二次关闭失败、外部借用等。
失败注入后的测试资源由测试显式释放，只作用于当次创建的池；未清理他人资源。
最终 36 个 Pilot 分支拥有的 36 个 Client/Pool 全部关闭，正常收据无 cleanup error。

### Stage E — 12 Pilot 完整离线 E2E

使用真实历史 CP 副本、完整原 TaskSpec、原工具 Schema/Catalog、准确原 Verifier、
生产 SDK/Adapter、Fake Provider 和同一 Runner，完整 `resume(stream=True)` 到终止。

| 动作 | 完整执行并由原 Verifier 验收 | 不适用 |
| --- | ---: | ---: |
| CONTINUE | 12/12 | 0 |
| REPLAN | 12/12 | 0 |
| RETRY | 3/3 | 9/9 保持 NOT_APPLICABLE |

共 36 条分支收据，其中 27 条适用分支终止并通过原 Verifier；9 条 NA 不请求模型、不制造失败标签。
102 次模拟 SDK 请求、8976 个模拟额外 Tokens，成本和模型调用均从原剩余预算扣除；不包括新 Qwen 消耗。
CONTINUE 首次输入与原 CP 一致；REPLAN 只注册原 Day 2 指令；RETRY 保留原参数/新身份，
只执行一次控制器重试并准确扣除一次 step/tool call，然后交还模拟 Provider。

`PublicPilotMockProvider` 只获得实际公开 messages/schema，不 import TaskSpec、Expected、
reference_steps、故障/Verifier/参考解析器；只依据公开目标、Observation/Error 决策。
一个 Data 候选在恢复后才实际遇到 persistent invalid-argument，初版模拟规划未正确处理，
开发失败产物保留；最终规划按公开错误/Schema 改用等价 filter_data，再聚合，未读取隐藏故障或参考路径。
这些是 Fake Provider 工程断言，不报告为真实 Qwen 成功率或干预收益。

### Stage F — 安全负例

覆盖未经授权的真实 transport/环境变量开关、错误模型版本/Endpoint、改 TaskSpec 后重算 Hash、
错误 Verifier/Catalog/Tool version、改 Source Hash、REPLAN 控制字段注入、畸形 Observation、
RETRY 改原参数/key、直接 SDK 绕过、隐式重试和 Source 在执行中被改等情况。
原 F2 写安全、F6 UNKNOWN 重放、已提交写换 key/ID、预算/Memory 和状态串扰负例继续在
同一执行引擎的原专项回归中通过；本次 3 个 Pilot RETRY 都是公开失败的只读 get_order，
不伪称它们本身覆盖了 F6 写重试，也不改名单来扩大覆盖。

## Files Changed

- 修改 `model_backed_runner.py`：共用引擎、生产准入入口、元数据/Lineage 注入、绑定 Verifier 和 ownership 清理。
- 新增 `train_task_binding.py`：原 Catalog 选择性解码、完整绑定、准确 Verifier 和环境完整性准入。
- 新增 `production_adapter.py`：原 SDK 工厂局部依赖注入、Mock 准入、Recording 边界、资源租约与传输审计。
- 新增 `pilot_mock_provider.py`：仅公开消息的独立模拟 Provider。
- 新增 `validate_production_adapter_pilot.py`、三个测试文件和共享 Helper。
- 新增本日报与六个 Day 4.1 审计 JSON。

原 OfflineExecutionConfig、Checkpoint Schema、Factory/Safety/动作定义、原 Verifier、Day 2 协议、
Day 3/4 审计及冻结 Pilot 未改；所有审批字段保持原值，没有开启真实执行。

## Commands and Tests

`W` 表示本日私有工作根；复现必须使用新目录，不能覆盖已有输出。

```bash
.venv/bin/python -B scripts/validate_production_adapter_pilot.py --output "$W/pilot_e2e_delivery"

PYTHONPATH=. OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 \
  OFFLINE_RECEIPT=closure_scope_final.json .venv/bin/python -B "$W/offline_tests.py" \
  -q tests/test_production_task_binding.py tests/test_production_adapter_integration.py \
  tests/test_production_client_lifecycle.py tests/test_model_backed_intervention.py \
  tests/test_model_backed_safety.py tests/test_model_backed_branch_isolation.py \
  tests/test_model_backed_budget_classification.py --basetemp="$W/closure_scope_final_fixtures"

PYTHONPATH=. OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 LOKY_MAX_CPU_COUNT=1 \
  OFFLINE_RECEIPT=full_regression_delivery.json .venv/bin/python -B "$W/offline_tests.py" \
  -q --basetemp="$W/full_regression_delivery_fixtures"

PYTHONPYCACHEPREFIX="$W/compile_delivery_cache" .venv/bin/python -m compileall -q src scripts tests
git diff --check
git diff --cached --check
```

新增 82 项生产专项（绑定 13、集成 49、生命周期 20），加原引擎 54 项共 **136 passed**。
最终 E2E 36 条收据全部符合各自动作预期，Verifier Fixture 60 项通过。
| 最终验证 | 通过 | 失败 | 跳过 |
| --- | ---: | ---: | ---: |
| 新增生产专项 | 82 | 0 | 0 |
| 新旧引擎合并专项 | 136 | 0 | 0 |
| 最后代码修改后的全仓 | **1715** | **0** | **0** |

最终全仓耗时 358.34 秒（5 分 58 秒），exit 0，不复用旧 1633。
compileall / diff 检查通过；历史和最终 E2E Manifest 946 个成员核验通过。

开发中曾发生依赖误用旧 freeze 层、名称遮蔽和测试目录已存在等错误，均在授权范围内修正，
没有改旧测试期望或放松安全门禁；失败日志保留。
为补齐 SDK 解析前响应证据，只中断了本次可证明拥有的旧 pytest 进程，保留中断日志；
最终全仓从最后代码重新开始。清理注入失败场景与真实资源泄漏不能混同。

## Artifacts Generated

六份脱敏公开审计：

- `p2_d5_day4_1_taskspec_verifier_binding_v1.json`
- `p2_d5_day4_1_production_adapter_acceptance_v1.json`
- `p2_d5_day4_1_identity_lineage_acceptance_v1.json`
- `p2_d5_day4_1_lifecycle_acceptance_v1.json`
- `p2_d5_day4_1_pilot_offline_e2e_v1.json`
- `p2_d5_day4_1_gate_acceptance_v1.json`

全部位于 `docs/phase2/audits/`。详细模型输入/原始响应、Expected/Reference Steps、
数据库及测试负例只在本地独立目录；不把原始证据加入 Git。

## Historical Integrity and Access Disclosure

原受跟踪文件只授权修改 Runner；505 个原文件对照，Day 2/3/4 的 10 份受保护文档 Hash 不变，
34 个 Day 2 冻结依赖 Hash 均保持。156423 个既有稳定普通文件的大小/mtime 未变；
这不是全历史逐字节 SHA 扫描，也没有把动态 procfs 符号链接作为稳定普通文件登记。
本轮实际 Source 的原字节库存和最终 E2E Manifest 946 个成员全部匹配。

Day 1 曾意外接触已发布 Validation 汇总、Day 3 曾接触共享 Catalog 头的披露继续保留，
不能声称 Validation 从未被访问。本阶段不读取新的 Validation/Test 标签，不依据结果选样；
历史混合 Catalog 的字节 Hash/跳过式遍历与完整语义加载的边界如 Stage A 披露。

## Acceptance Checklist and Status

本阶段 Gate A（12 个完整原任务）、B（SDK Mock Adapter 与记录准入）、C（身份/Lineage/
生命周期）、D（12/12 C、12/12 P、3/3 R 和 9/9 NA）均有独立可检查证据。
最终 Gate E 仅在最后代码的全仓回归、compileall、完整性和脱敏检查实际通过后发布。
不把本地配置或 Mock 验收冒充当前远端身份/真实模型实验。

**Status: PASS。** Gate A–E 的本阶段离线验收通过；P0/P1 离线工程阻塞为 0。
工程状态为 **READY_TO_REQUEST_LIVE_GATE_B**，不等于 Gate B 已批准或当前允许真实发送。
六个审计 JSON 均在 final 收据完成后独占生成，Gate Acceptance 绑定其文件 SHA-256。

## Remaining Work

审核本次完整离线闭环。若批准申请真实 Gate B，另行明确授权对象与验证、运行范围和
新鲜远端/TLS/鉴权/模型/Worker 证据；现有 mock admission 继续拒绝真实 transport。
这项外部授权边界不是本轮生成的自动开关。没有启用真实 48 次扩充、正式干预或 Pilot 重复 rollout。

## Git Commit

按 AGENTS.md §15 及本任务明确授权，通过最终验收后仅暂存本阶段代码和脱敏报告并推送 main。
实际提交 SHA/Push 收据保存本地并在完成回复提供。本日完成后停止，等待用户审核，不进入真实 Gate B。
