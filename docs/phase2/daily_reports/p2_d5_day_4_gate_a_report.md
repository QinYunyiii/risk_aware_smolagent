# P2-D5 Day 4 Gate A — Historical Checkpoint Admission & Pilot Freeze

日期：2026-11-29，Asia/Shanghai。

## Objectives

修复预算状态分类，离线验证真实历史 Source Checkpoint 的 Restore/输入合同，
按公开状态冻结 Pilot 候选，审查真实 SDK Client 的接入边界。本阶段不执行真实模型实验。

**Status: CONDITIONAL PASS。** 预算修复、96 个可信 Train 状态恢复、12 个无标签候选冻结和
Mock Client 审查完成。当前仍不具备直接执行真实 Gate B 的条件：生产 Client 准入、
完整 Train TaskSpec/Verifier 绑定、真实身份与生命周期审计接线尚未完成。没有开启真实执行开关。

## Initial State and Read-only Audit

初始 HEAD：`91c767531ee998ff33b10f24c807354465d709df`，`main`，工作区干净。
先完整阅读 AGENTS.md、PROJECT_GUIDE.md、README.md、最近 Day 14 日报、Day 3 日报、
三个 Day 3 审计 JSON，核对所有记录及关联 Agent/Recorder/Action/Safety/Checkpoint/Client 代码。
同时检查 Day 1 来源证明、正式 Source 生产者与预算/输出合同；没有直接启用真实客户端。

只读审计确认两个关键边界后实施：预算状态确有被覆盖的缺陷；现有 Runner 的准入仍只接受
OfflineExecutionConfig/OfflineScriptedModel，Day 3 的合成兼容测试不能代替历史真实状态恢复。
实施范围限于该预算分类修复、新增只读恢复审计/选择器、测试及报告；不修改安全约束、动作语义、
任务模板、故障适配器、Checkpoint Schema 或正式研究配置。

## Local Environment Work

独立本地工作目录：

`runs/phase2_p2_d5_day4_gate_a/p2_d5_day4_gate_a_20261129_6bddf517/`

保留 `start.json`、开发失败和最终测试收据、`admission_final/`、所有历史状态的独立副本及 Restore、
公开选择输入、Manifest、Hash/完整性记录。详细 Memory、Fault Adapter、SQLite 和 SDK 原始响应
只保留在本地。新增的审计证据为 `offline_fixture_not_formal`；来源状态另标明真实历史 Qwen Train。

首次预算测试误复用了 Day 3 辅助脚本路径，导致一个**本次新建**收据最初出现在旧目录。
已立即把该新文件移到本日目录，之后使用本日复制的辅助脚本。没有覆盖旧证据文件；
最终核对旧目录文件集合、Hash 和历史元数据，不能把这一步写成从未发生。

## Remote Environment Work

实验室 SSH/Tunnel、HTTP/TLS 握手、Qwen、GPU、vLLM、Docker、远端文件/进程操作均为 **0**。
不读取真实凭据，也不验证当前远端服务是否仍可用。
Client 测试仅使用 MockTransport 和明确的假凭据，不产生外部请求或真实 API 消耗。
依赖导入时标准库/urllib 的本地 IPv6 `socket.bind` 能力探针被离线门禁拒绝；该拒绝在收据保留，
没有完成实际 bind 或外部连接。验收后 GitHub 代码交付另计，不属于模型实验网络请求。

## Work Completed

### 1. 预算分类修复

原调用链：异常分支先设置 `BUDGET_EXHAUSTION`，随后 Verifier false 在 `label == 0`
分支被覆盖成规划/工具/验证失败。正常耗尽 Step 后的退出也可能先写回 VERIFIED。
Token 超限的后续拒绝实际是 `Model request differs at token_budget`，不能只按异常文本中
是否出现一般的 budget 字样粗略判断。

本次在新 Runner 中识别明确的资源拒绝及其异常链，给预算 termination 保留状态优先级；
Step、Token、Latency 耗尽不再被普通失败覆盖。Latency 拒绝保留已观察的共享 wall 消耗。
Unknown Usage、输入不匹配和 Provider Timeout 不冒充预算耗尽。
没有修改预算上限或 Verifier 成功定义，预算下未完成仍按原 Verifier 得到 y=0。

| 情况 | status | termination | y |
| --- | --- | --- | --- |
| RETRY 缺少工具步骤及后续模型步骤额度 | BUDGET_EXHAUSTION | budget_exhaustion | 0 |
| Agent 运行中 Token/Step/Latency 耗尽、未完成 | BUDGET_EXHAUSTION | budget_exhaustion | 0 |
| 正常返回错误答案 | VERIFICATION_FAILURE | final_answer | 0 |
| 工具执行错误后返回错误答案 | TOOL_EXECUTION_FAILURE | final_answer | 0 |
| Provider 不可用/超时、Usage 不可验证、输入合同不可信 | INFRASTRUCTURE_CENSORING | 按原基础设施/不可验证原因 | null |
| 安全 Veto / 不适用 | SAFETY_VETO / NOT_APPLICABLE | 保持原门禁终止记录 | null |

规划失败仍与工具/Verifier 失败分开，未更改原错误恢复和任务成功含义。
若 Verifier 本身异常，则删失/null，不能为了保留预算类别伪造可靠 y=0。

### 2. 真实历史来源盘点

可信根为 Day 1 已使用、独立 Hash 绑定的 Train Source proof：

`runs/phase2_validation_stage_a/validation_stage_a_20261128_32d73e67/train_proof.json`

SHA-256：`04c30487e661cd378c3375efd995ae71a6f6a9dc14f287944b1097eb0a350472`。
只使用其中两个 Train Run 的来源/Manifest 引用，**不打开其指向的 eligibility release**。

| 来源 | Checkpoint | 可信 outer Manifest SHA-256 |
| --- | ---: | --- |
| formal_train_20261127_ad34d6d2 | 79 | 8b9b4c938cec15610fb0eb7186bbdad6d327a5a9603b54ac252885fff11ccd00 |
| formal_train_child_20261128_61c0db85 | 17 | bf5b52442f49a1c101c5ac3b2eb9c7963ae6d4a49cc9f40449e59da4380fd957 |
| 合计 | **96** | 两条 append-only Checkpoint 来源链均验证 |

核验 real/formal/Train/offline=false 标志、模型 ID/版本、每个 CP 原始文件 Hash、来源记录链、
Source 请求和原始 Provider 响应/Usage/served model 及输入 Hash。模型为 `Qwen/Qwen3-8B`，
版本 `Qwen3-8B-modelscope-snapshot`。仅凭目录名、model_id 或 smoke 字样不足以认定真实来源。

Source Provider 容器混有 Continue/Repeat：只作为完整字节做 Hash 校验，再只语义解析
`phase=source` 的 96 条记录；不解析其他阶段的响应，不打开 risk/continues/outcome/Verifier
结果或资格 release。审计源码对这些路径及新的 Validation 结果读取设置拒绝条件。

Phase 1/较早 Gate 另做**元数据清单**：共 50 份候选 Checkpoint Manifest，3 份是旧环境/
Runtime-only v1，标记 INCOMPATIBLE；47 份 v2 尚未纳入该可信来源证明，标记 MISSING_EVIDENCE，
不声称是伪数据，不把它们算成已经确认的真实状态或恢复通过。
Day 02/08 根目录有模型/工具日志而无完整 Agent Checkpoint v2；未发现 Day 01 Run 根目录。
P2-D5 Day 1 的真实状态来源就是上述两个 Train Run。

因此 **96 是本轮来源核实且逐个恢复的真实状态数**，不是宣称整个历史目录只有 96 个真实 Checkpoint。
较早 47 个 v2 的模型身份声明和 Manifest Hash 在独立清单保留；继续认证需要其完整来源链，
本轮不读取未来标签以补齐证明，也不降低准入标准。

### 3. Restore 与新 Runner 组件兼容性

全部恢复发生在本日独立目录：先把 CP 所有文件复制并核对原字节，然后对副本调用原
`CheckpointManager.verify_v2` / `restore_v2`。未在原历史 CP 上写入或修复任何字段。

96/96 完成：

- Agent State、next input、Environment、Runtime、Identity Config、Combined 六 Hash；
- 用 Day 3 相同 `build_agent` 和严格 FQN 重建 Agent/Recorder，真实恢复类型化 Memory 并重新 capture；
- Runtime.agent_memory 和 live Memory 相同，Tool History 与公布调用逐条对齐；
- Budget 完整，Tool Adapter/Fault Adapter 状态 roundtrip 精确一致；
- Verifier 内容 Hash 与当前冻结旧 Verifier 一致，不执行新 Verifier；
- SQLite 独立副本/inode，原 Checkpoint Hash 库存与来源记录/外层清单一致；
- CONTINUE 原输入合同、REPLAN 冻结指令 TaskStep 合同能够注册，无模型请求。

Agent 分别是 79 个 `output_contract.CheckpointableToolCallingAgent`、17 个
`budget_boundary_audit.CheckpointableToolCallingAgent`，Recorder 均为
`continue_acceptance.AcceptanceRecordingModel`。两种真实 FQN 不是通过替换旧 Snapshot 来兼容。

此处使用明确的 `RestoreIdentity` 投影：只含真实 ID/Split/Seed/Domain/公开目标，
**不是重新构造的完整 TaskSpec**，也没有伪造 expected/reference_steps 去满足 Schema。
原 CheckpointManager 恢复本身只需这些身份字段；NoRequestModel 仅重建相同模型配置，
`generate` 一旦被调用就报错。没有调用 run/resume/工具/Verifier。

结论应分清：**真实状态及新 Runner 所复用的恢复/输入合同组件兼容已证实；新 Runner 的真实
客户端准入仍关闭，真实完整 TaskSpec/evaluator 接线未完成**。不能称为“真实干预 Runner 已通过”。
所有 CP 的逐条 eligibility/rejection_reason 和恢复字段见 acceptance JSON。

### 4. 无标签 Pilot 冻结

选择器仅接受独立 `PublicPilotState` 类型，包含 Domain、公开最近错误/工具、剩余预算、
完整性与来源标志、公开 RETRY 适用性，以及稳定来源 ID；不能接收 hidden fault、y、expected、
Verifier Outcome、其他分支结果。内部 Safety 在恢复审计中另算，不作为排序字段。

固定规则：四领域各取 3 个，先公开 Timeout/工具 503，再其他公开错误，最后无公开错误；
同层按 source_run_id/checkpoint_id 稳定排序。没有按动作最终成功或标签选择，未做随机补样。
候选从全部 96 个通过完整性审计的 Source 状态选取，**不读取旧 95 标签资格 release**；
这不会改变旧资格或把历史删失改成失败，工程状态资格与历史结果资格分开。

| Domain | Pilot 数量 | CONTINUE | RETRY | REPLAN |
| --- | ---: | ---: | ---: | ---: |
| API Workflow | 3 | 3 | 3 | 3 |
| Calculation & Logic | 3 | 3 | 0 | 3 |
| Data Analysis | 3 | 3 | 0 | 3 |
| File Retrieval | 3 | 3 | 0 | 3 |
| 总数 | **12** | **12** | **3** | **12** |

9 个 Pilot 的 RETRY 为 NOT_APPLICABLE，不制造失败来凑适用性；入选 RETRY 的 3 个均能唯一
定位原调用/参数且通过原 Safety + Day 3 ActionSafetyGuard，剩余 step/tool/token/latency 足够。
全部 96 个恢复状态中，RETRY 共 4 个适用；固定三名额/领域规则自然只入选其中 3 个。
这是工程覆盖选择，不代表跨领域 RETRY 效用或统计功效足够。

84 个通过验证的 Train 状态因预注册领域配额/公开排序未入选，另 50 个历史元数据候选因
版本/来源证据单列排除。所有 12 个保存 source_checkpoint_hash、公开摘要、逐动作审计、
选择理由、label_free_selection=true、pilot_reserved=true、formal_experiment=false。
Pilot 尚未执行，real_execution_authorized=false。以后不得依照 Pilot 结果换名单，
保留 reservation，不能与正式确认性样本混用。

冻结文件含不带自身 Hash 字段的 canonical payload SHA；确切 JSON 文件 SHA-256 记录在
独立 acceptance JSON，避免要求文件自包含自身的字节 Hash。原 Day 2 YAML/Manifest 状态仍为
`PROPOSED_NOT_APPROVED_NOT_EXECUTABLE`，所有审批 false。

### 5. Client Adapter 离线审查

检查现有真实 factory/RecordingModel/SDK 实现，并用 MockTransport 走现有
`_create_openai_server_model`，没有创建新的生产接入入口。

| 项目 | 本轮证据与边界 |
| --- | --- |
| 模型/版本/Endpoint | 冻结配置及 factory 元数据可追踪；当前远端身份未验证 |
| TLS/代理 | 生产 factory 使用 CERT_REQUIRED/check_hostname、trust_env=false；Mock 不证明真实握手 |
| Authentication | 生产从环境变量解析；测试只有假值，不读取真实凭据、不写入审计 |
| Timeout | request/read 120s，connect 30s；Record/共享预算仍可进一步收紧 |
| 重试 | SDK max_retries=0、smolagents max_attempts=1；401/429/503/ReadTimeout 每个仅一次 Mock 尝试 |
| Retry 配置篡改 | RecordingModel 在请求前拒绝 SDK/smolagents 重试次数变化 |
| 请求 | 实际 SDK 请求的 messages、tool schema、model/seed/temperature/max_tokens/thinking 参数可核对 |
| 响应 | 原始 SDK response、Usage、response ID、已提供的 HTTP request ID、input hash 持久化 |
| 生命周期 | 所有 Mock Client/连接池正常关闭；生产异常路径与新 Runner 仍需专门绑定 |
| 准入 | 生产 SDK Provider 仍被 OfflineExecutionConfig 拒绝；没有绕过合同或 Safety |

历史 96 个 Source 的 HTTP `x-request-id` 均未观测，provider response ID 均已观测。
Mock 证明“服务器提供时能保存 request ID”，不能据此填补历史缺失字段；历史仍为 null，
保留 local audit_request_id、真实 response ID 和请求/响应 Hash 作为追溯证据。

### 6. Gate B 条件与阻塞

当前**不能申请直接执行真实 Gate B**。应先完成以下离线接线审查：

1. 受明确授权约束的生产 Provider 准入与 worker/model/version 绑定，保留原 OfflineExecutionConfig 限制；
2. Train-only 完整原 TaskSpec/精确 Verifier/catalog 绑定，不能用 RestoreIdentity 代替 evaluator 输入；
3. 新 Runner 的生产 Endpoint/身份/Source lineage 和异常 client close 接线，不能继续写 offline 元数据。

这些是具体实现缺口，不通过本轮放宽准入或修改研究语义解决。
之后再请求针对上述已冻结 Pilot 的单独真实 Gate B 授权；TLS/鉴权/服务/所有权新鲜性等
必须联网才能确定的内容明确为 BLOCKED_BY_LIVE_GATE。仍禁止真实 48 次扩充和正式配对采集。

## Commands and Tests

`W` 在下列复现记录中表示本日私有工作目录；每次复现应使用新的输出/收据目录，不能覆盖。

```bash
.venv/bin/python -B scripts/audit_intervention_checkpoint_admission.py --output "$W/admission_final"

PYTHONPATH=. OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 LOKY_MAX_CPU_COUNT=1 \
  OFFLINE_RECEIPT=gate_a_scope_final.json .venv/bin/python -B "$W/offline_tests.py" \
  -q tests/test_model_backed_budget_classification.py tests/test_intervention_checkpoint_admission.py \
  tests/test_intervention_client_adapter_review.py tests/test_model_backed_intervention.py \
  tests/test_model_backed_safety.py tests/test_model_backed_branch_isolation.py \
  --basetemp="$W/scope_final_fixtures"

PYTHONPATH=. OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 LOKY_MAX_CPU_COUNT=1 \
  OFFLINE_RECEIPT=full_regression_final.json .venv/bin/python -B "$W/offline_tests.py" \
  -q --basetemp="$W/full_regression_fixtures"

PYTHONPYCACHEPREFIX="$W/compile_cache" .venv/bin/python -m compileall -q src scripts tests
git diff --check
git diff --cached --check
```

全仓最终命令在所有代码修改完成之后执行；不复用 Day 3 的 1605 项结果。
本日新增 24 个测试：预算 9、准入/冻结 6、Client Mock 9；Runner 与 Gate A 合并专项 69 项通过。
包括真实 manager 的合成负例、损坏 CP 不能修复冒充通过、无来源不能准入、选择器拒绝标签字段、
安全否决不改变选择、精确冻结 Hash，以及 SDK 零重试/close/准入拒绝。
首轮 Token 测试发现还需处理 RecordingModel 的明确 `token_budget` 拒绝格式，已修复并复验；
首轮 Client 测试误传 dict 给只接收 ChatMessage 的 recorder，修正为真实接口后通过，未修改生产接口。
失败日志全部保留，没有跳过失败测试、修改旧测试期望或放松 Safety。

| 最终检查 | 通过 | 失败 | 跳过 |
| --- | ---: | ---: | ---: |
| 新增 Gate A 测试 | 24 | 0 | 0 |
| Gate A 与 Runner 合并专项 | 69 | 0 | 0 |
| 最后代码修改后的全仓回归 | **1633** | **0** | **0** |

全仓耗时 367.69 秒（6 分 7 秒），实际 exit 0。compileall、Git Diff 空白检查通过。
最终审计 Manifest 的 3068 个成员 Hash/大小全部匹配，来源访问器核对 2886 次输入 Hash。
496 个原受跟踪文件中仅授权的 Runner 文件改变，34 个 Day 2 冻结依赖 Hash 均匹配，
Day 3 四份审计/日报 Hash 不变。
历史元数据初始登记 105253 项；其中一项是旧测试指向 `/proc/self/maps` 的符号链接，
其目标是进程动态信息，已单列披露并排除，105252 个稳定历史文件大小/mtime 全部保持。
这不是对全部历史文件逐字节 SHA 扫描；本轮实际使用的 Checkpoint 原文件另有逐字节 Hash 核验。
敏感信息扫描、暂存前后 Diff 检查和交付收据随最终提交保存。

## Files Changed and Git Diff Summary

- 修改 `model_backed_runner.py`：仅预算拒绝识别、终止状态优先级及预算原因/elapsed 审计。
- 新增 `checkpoint_admission_audit.py`：只读 Restore、NoRequest 模型、公开选择器和冻结清单。
- 新增 `scripts/audit_intervention_checkpoint_admission.py`：固定可信 Train 来源、Source 审计、独立复制和清单产出。
- 新增三个测试文件：预算分类、历史准入/选择器、SDK Mock 审查。
- 新增本日报及三个 Day 4 Gate A/Pilot/Client JSON。

没有修改 Day 3 审计、旧数据/Manifest、Checkpoint Schema、任务 Catalog、Split、故障/预算/三动作定义、
SafetyEvaluator、TLS 策略或真实执行开关。只提交本任务代码和脱敏汇总，不上传私有原始数据。

## Acceptance Checklist

- 预算分类修复并经过完整新回归；原任务成功定义保持。
- 来源核实的 96 个真实 Train 状态全部通过原 manager Restore、live Memory、六 Hash 和 Adapter 核验。
- 逐个状态保留 VERIFIED / INCOMPATIBLE / MISSING_EVIDENCE / INFRASTRUCTURE_CENSORING 分类，不合格不算通过。
- 12 个候选按公开信息冻结，C=12、R=3、P=12，RETRY NA=9，全部保留 pilot_reserved。
- 不读取未来标签选择候选；历史 Validation 暴露披露继续保留，不能声称从未访问过 Validation。
- Mock SDK 审查完成，明确列出生产准入/TaskSpec/生命周期缺口；不把 Mock 或无请求恢复当成真实 rollout。
- 实验外网/真实 Qwen/远端资源使用为 0，历史数据及 Day 3 审计未被覆盖。

## Known Issues and Remaining Work

三个生产接线缺口阻止直接运行 Gate B。另 47 个早期 v2 的来源认证不在本轮可信 Train 证据包内，
保持 MISSING_EVIDENCE；3 个 v1 不兼容完整 Agent 恢复。历史 HTTP request ID 缺失保留为事实。
RETRY 仅覆盖 3 个 API Pilot，不推导跨领域收益或统计功效，不为扩大样本放松安全门禁。

下一步应是**离线完成受控生产 Adapter 接线与验收**，之后再申请真实 Gate B；本轮停止于此。

## Status: CONDITIONAL PASS

Gate A 的预算、历史恢复、无标签候选冻结及 Client 审查已交付。由于生产接线和早期来源证明
仍有明确限制，不宣称完整真实干预链路可执行，不进入 Gate B。

## Git Commit

按 AGENTS.md §15 在最终测试、完整性、脱敏和 Diff 检查通过后，只提交本阶段相关文件并推送 main。
实际 Commit SHA/Push 回执另存本地并在完成回复报告；本文件不嵌入自身提交 Hash。
