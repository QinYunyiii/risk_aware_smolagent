# P2-D5 Day 4.2 — Live Gate B Authorization & Preflight Readiness

日期：2026-12-02，Asia/Shanghai。

## Objectives / Baseline

本阶段仅离线实现真实执行准入、独立 Live Adapter、Dry-run 和 B1 计划。
开始 HEAD 为 `ef9ecdb`，工作区干净。相对指定基线
`aae84c72efa9574aa9c0a912af12c7037646b1e8`，仅多出 README、部署状态文档和
2026-12-02 GPU 0/2 部署报告，共三个文档；研究代码及冻结文件相同。
保留该提交，没有 Reset、Rebase、覆盖历史或撤销既有部署。

已阅读仓库规范、Day 14 / Gate A / Day 4.1 报告、六份 Day 4.1 审计和冻结 Pilot；
检查原 SDK 工厂、Router、RecordingModel、CheckpointManager、任务绑定、安全与预算调用链。
Day 4.1 的 1715 项离线测试不能代替本轮真实授权或新鲜远端身份。

## Local Environment Work

私有审计根：`runs/phase2_p2_d5_day4_2/day4_2_20261202_183349/`。
只使用 Train Checkpoint 和冻结 Pilot，不读取新的 Validation/Test 标签或改样本顺序。
原 TaskSpec、Expected、Reference Steps 仅留在内部绑定/Verifier 路径，没有进入 Provider 输入。
继续保留 Day 1 意外接触 Validation 汇总、Day 3 共享 Catalog 头及 Day 4.1
混合 Catalog 字节 Hash / 跳过式遍历的历史披露；不能声称 Validation 从未被访问。

## Remote Environment Work

本阶段主动发起的 DNS、SSH、Tunnel、HTTP/TLS、Qwen、GPU/vLLM、Docker 操作为 **0**。
没有重验、停止或修改上一阶段留下的模型服务及隧道。
此前部署的 HTTP 200 / READY 只是历史观察，不作为 Day 4.2 的新鲜服务身份或 TLS 证明。
GitHub 交付网络另计，不混入模型实验的零请求声明。

## Work Completed — Authorization

新增 `live_gate_authorization.py`：不可变 `LiveGateAuthorization` / `ApprovalEnvelope`、
显式 `OperatorApprovalVerifier` 接口、默认拒绝验证器、持久 SQLite Nonce Ledger 和授权 Session。
没有创建签名密钥、信任根或有效审批文件；Fake Verifier 只存在于测试文件。
生产信任来源缺失时明确为 `BLOCKED_BY_OPERATOR_APPROVAL`。

授权绑定 approval_id、scope、approved_by、起止时间、当前 Commit、Manifest Hash、
唯一候选及 Checkpoint、动作、TaskSpec Binding、Model/Version、Endpoint/ID、Worker、
Prompt、Generation Hash、SDK/smolagents 版本、分支/请求/输入输出 Token/时间/计算代理预算、
唯一网络 origin 和 Nonce。时间必须带时区，数值必须有限且类型正确，不接受布尔值冒充限额。

环境变量和 YAML 不能选择信任验证器；Mock Config 不能作为 Live 授权。
未来实际执行还要求干净、已审核的当前 Commit，全部输入与签署范围再次匹配。
一次授权只绑定一个候选，最多各动作一次，不能自动扩展全部 12 个候选。
Nonce 在发送前原子消费；失败或关闭后仍被记住，新 Session / 进程不能复用。
Ledger 的固定持久路径和权限由独立 Operator 管理；删除/替换 Ledger 不属于受支持的恢复方式。

`GATE_B0_MODELS_PREFLIGHT` 与 `GATE_B1_SINGLE_CHECKPOINT` 是不同审批范围：
B0 只允许一个 models GET，生成与分支额度均为零；B0 不能自动升级为 B1。
签名/证明验证器必须由独立人工步骤配置，不能从本日报的待审批 JSON 自动构造可信批准。
这是受控应用入口的权限边界，不是阻止任意 Python 代码访问操作系统的沙箱。

## Work Completed — Live Adapter / Same Engine

新增 `live_production_adapter.py` 和 `live_pilot_admission.py`，保留原
`ProductionAdapter` 的 Mock-only 代码及 `request_live()` 拒绝行为。
Live Adapter 复用原 `_create_openai_server_model` SDK 工厂和独立 HTTP Pool；
准入后仍进入原 `_run_checkpoint_engine()`，没有第二套 Agent、参考计划器或工具执行器。
Source Restore、六 Hash、Replay、ActionInputContract、SafetyGuard、预算、resume 到终止和
准确绑定的 Verifier 均复用原流程。

原 Runner 唯一调整是证据角色、phase、实验 ID、真实发送尝试计数和授权收据的元数据接线，
避免未来 Live 请求被错误标为 offline/零请求；原动作定义、恢复/安全/预算算法没有改变。
Mock 注入仍标为 `offline_fixture_not_formal`，不能升级为真实结果或正式研究数据。

SDK `max_retries=0`、smolagents `max_attempts=1`、HTTPTransport `retries=0`，
TLS CERT_REQUIRED、hostname verification、trust_env=false、redirects=false。
每次 wire send 都重验范围/源绑定/配置/有效期，并要求 RecordingModel 已验证输入合同。
每次 Recorder delegation 的发送许可只能消费一次；直接或嵌套 SDK 调用均不能借用上下文发送第二次。
未提供、过期、篡改或越权批准在 Backend.handle_request 前被拒绝。

输入 Token 无可信本地精确计数时，按独立证据确认的 8192 context 上界保守预留；
再核对实际 Provider Usage，超额/缺失 Usage 或未知请求结果立即停止后续执行。
保留原 Source 总 Token 上限。保守预留可能提前拒绝一个实际较小的请求，按基础设施删失处理，
不当作任务失败或擅自增加预算；未来正式研究使用此策略仍须独立审核。
API Key 不写命令、公开审计或日志；错误消息不传播不可信 Provider 的原始文本，
响应如回显凭据则先脱敏并拒绝交给 SDK/Agent。
Client/Stream 异常清理复用 ResourceLease；B0 也独立保证关闭失败不覆盖原始错误。

## Identity / TLS Findings

| 项目 | 本地核实结果 | 本阶段远端状态 |
| --- | --- | --- |
| Model ID | `Qwen/Qwen3-8B` | 未重新请求 |
| Model version 声明 | `Qwen3-8B-modelscope-snapshot` | 未作为实际远端版本认定 |
| B1 Worker | `worker-1` | 尚需新鲜所有权证据 |
| B1 Endpoint | `https://localhost:8001/v1` | 未重新请求 |
| Prompt version | `risk-continue-v2.2-json-observation-v1` | 与 Source 生成配置绑定 |
| Generation | seed 20261118、temperature 0、completion cap 1024、thinking=false | 不变 |
| OpenAI SDK / smolagents | 3.52.0 / 1.26.0 | 本地包版本 |
| CA / API Key | 存在、可读；CA 可加载，严格验证配置开启 | 未进行远端握手或认证 |

CA SHA-256：`97e07749f90c2d418a8dce22148c2e1fc77a14adbf913d6c74665e477c4b5bef`。
没有在报告中保存密钥、证书正文或私有 CA 路径。

新增独立 `ServerIdentityVerifier` 接口。B1 必须获得可信来源验证的模型版本/权重摘要、
Worker 进程身份摘要、Endpoint/Worker/生成配置、证书摘要、8192 context、观测时间和有效期。
真正的验证器必须核实实际权重版本和进程归属，不能只是签署一份 YAML 声明。
当前没有部署该可信验证器；Fake 身份不能充当真实服务器证据。
`/v1/models` 只能验证返回的 Model ID，不能单凭这个 GET 证明权重修订或物理 GPU/Worker 归属。

## Dry-run / Future B0

`scripts/preflight_live_gate_b.py` 默认且唯一 CLI 模式为 `DRY_RUN`，要求新的私有输出目录。
内置审计钩子拒绝 DNS、网络发送及除本地 Git 身份命令之外的子进程。
最终 Dry-run：**PASS**；12/12 TaskSpec、Verifier、Catalog、Checkpoint 库存与客户端配置绑定通过，
本地 TLS/凭据检查通过；SDK Client 创建 0、Nonce 消费 0、被阻断网络操作 0、实际网络请求 0。
远端身份及批准未解决时仍为阻塞，不把本地可读性当作远端成功。

未来 `models_preflight()` 需要单独 B0 Session，只允许固定 Endpoint 一次 GET，不调用 Completion。
TLS、401、非 200、重定向、Model/Worker/Endpoint/Commit/源绑定不匹配、预算不足均停止，
不重试或 Failover。通过后关闭 Client，结果仍明确不具备 B1 执行许可。
本轮没有调用该真实网络路径；仅以 MockTransport 测试它。

## B1 Plan / Budget

固定选择原 Manifest 中首个公开 RETRY 适用候选 `pilot_day4_01`：
`cp_138eade3c4a7e5f7cd8663ecc35990b419e13b91`，来源
`formal_train_20261127_ad34d6d2`，api_workflow，公开 TOOL_503，最近工具 get_order。
该 Source 绑定 worker-1，不能为方便而改到 worker-0。

执行顺序冻结为 CONTINUE → REPLAN → RETRY，每分支从同一原始 Checkpoint 独立 Restore。
不共享 Memory、Workspace、SQLite、Budget 或 Client。CONTINUE 使用原精确输入；
REPLAN 仅追加原冻结公开指令；RETRY 先保留原参数、新 attempt ID、Replay 和安全检查进行一次
控制器重试，再交给 Qwen。控制器 RETRY 与 Qwen 自主重复调用分别记录，控制器消耗一个 step/tool call。

Source 已用 prompt 1690、completion 27，共 1717 Token；初始上限 50000，剩余 48283。
model calls 10 次上限已用 1 次，剩余上界 9；tool calls 12 次上限已用 1 次，剩余 11。
源延迟额度 900 秒已用 1.673978391 秒，剩余 898.326021609 秒。

| 上界 | 单分支 | 三分支合计 |
| --- | ---: | ---: |
| 模型请求 | 9 | 27 |
| Prompt tokens（分量上界） | 48,283 | 144,849 |
| Completion tokens（每次最多 1024） | 9,216 | 27,648 |
| Prompt + Completion 联合上界 | 48,283 | 144,849 |
| 顺序壁钟秒数 | 898.326021609 | 2694.978064827 |

输入/输出分量上界不能相加；共同受 Source 剩余总 Token 限制。
9 次是包含潜在终止请求的保守模型调用上界，RETRY 额外消耗原 step 额度，不获额外预算。
计算预算提议采用 `provider_wall_seconds`，是服务占用时间代理，不是实测 GPU kernel 秒或货币费用。
约 21.6 GiB/Worker 只引用既有部署观察，本阶段没有重新测量或占用 GPU。
实际 B1 预算和有效期仍为 `BLOCKED_BY_OPERATOR_BUDGET` / 待批准；B0 与 B1 有效期分别提议
600 / 3600 秒，但 issued_at、expires_at、approved_by、proof、Nonce 仍为空。

壁钟约束在准入和响应边界检查，并配置有限 HTTP I/O Timeout；这不是操作系统级的强制抢占证明。
本阶段没有宣称已实测真实服务器端取消或对阻塞本地工具进行进程级截止。
独立 Operator 审核 B1 时须同时确认这项执行边界，不能将提议上界当作实测资源消耗。

## Tests / Integrity

| 最终验证 | 通过 | 失败 | 跳过 |
| --- | ---: | ---: | ---: |
| 新增专项（最后代码） | 91 | 0 | 0 |
| 原 Day 4.1 专项 | 136 | 0 | 0 |
| 最后代码的全仓回归 | **1806** | **0** | **0** |

最终全仓 355.53 秒，exit 0；所有代码修改均先于这次完整回归。
compileall、git diff --check 通过。全仓审计钩子仅拦截一次依赖导入的本地 socket.bind 能力探针，
不是已发送的外部请求；Dry-run 自身的被阻断网络事件为零。

实际命令（`W=runs/phase2_p2_d5_day4_2/day4_2_20261202_183349`）：

```bash
.venv/bin/python -B scripts/preflight_live_gate_b.py --output "$W/dry_run_final"
PYTHONPATH=. OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 \
  OFFLINE_RECEIPT=live_scope_delivery.json .venv/bin/python -B "$W/offline_tests.py" -q \
  tests/test_live_gate_authorization.py tests/test_live_production_adapter.py \
  tests/test_live_preflight.py tests/test_live_pilot_admission.py --tb=short
PYTHONPATH=. OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 \
  LOKY_MAX_CPU_COUNT=1 OFFLINE_RECEIPT=full_regression_delivery.json \
  .venv/bin/python -B "$W/offline_tests.py" -q --tb=short \
  --basetemp="$W/full_regression_delivery_fixtures"
.venv/bin/python -m compileall -q src scripts tests
git diff --check
```

安全专项涵盖授权正常/过期/未来时间/篡改、所有身份字段、Nonce 并发持久重放、NaN/越权/预算、
直接和嵌套 SDK 绕过、TLS/401/超时/Usage/响应身份失败、凭据泄露、源/Verifier/Catalog 篡改、
Client/Agent Stream/清理失败、NA/Veto、同一授权下三分支的六 Hash、SQLite/Workspace/Client 隔离。
所有 Fake 授权/身份/Provider 仅用于离线工程验证，不产生新的真实 Pilot 标签。

开发初轮 79 passed、2 failed，原因是测试误假设 Source Worker 和调用了与 Adapter 绑定不同的动作；
修正测试，不放松准入规则。为补齐 B0 关闭失败负例，只中断一次已核验归属的本轮 pytest，
保留 327 passed 的中断收据；其结果不作为最终全仓回归。

历史检查：96/96 原始 Train Checkpoint 库存与 Day 4 Gate A 锚点一致；32/32 Day 2 源依赖一致；
2,796 个本轮预先登记的历史文件 SHA-256 不变；Day 4.1 Gate 指向的五份独立审计 Hash 一致，
六份 Day 4.1 文件本身也均在保护清单内。没有修改历史 Checkpoint、Manifest、审批标记或原 96/32/32 计划。

## Files Changed / Artifacts

- 新增四个 `live_*.py` 模块、Dry-run CLI。
- 原 Runner 仅新增证据元数据接线。
- 四份新测试和测试专用 Fake Helper。
- 本日报及三个 `docs/phase2/audits/p2_d5_day4_2_*.json`。

原始任务绑定、Mock 原始输入/响应、SQLite 和测试收据只保留本地；不上传密钥、证书、模型或私有原始证据。
公开审批请求为 `NOT_APPROVED_PENDING_OPERATOR_REVIEW`，执行计划为
`PROPOSED_NOT_APPROVED_NOT_EXECUTABLE`；两者都不能直接加载成有效授权。
最终签署 Commit 必须由人工在交付后绑定，避免将实现前 HEAD 或包含自身 Hash 的草稿当作批准。

## Final Review Questions

1. **真实配置来源？** 原 `remote_model_continue_v2_2.yaml` 及 Source Snapshot，不从历史对话猜测服务器状态。
2. **Model/Endpoint 已核实？** 本地配置与 Source 已核实；本阶段没有进行远端重新验证。
3. **TLS 满足要求？** 本地严格配置和 CA 可读性通过；当前远端握手/证书仍待 B0。
4. **独立 Live Adapter？** 已实现独立受控 SDK 路径及同一 Runner 接线。
5. **Mock 保留？** 保留，原 Mock-only 拒绝规则未改。
6. **RecordingModel 绕过？** 已测试直接/嵌套发送均拒绝，每次 delegation 单次许可。
7. **能阻止越权？** 逐字段绑定、单候选/动作/目的地/预算校验；默认可信验证器缺失即拒绝。
8. **能阻止重复授权？** Operator 固定持久 Ledger 原子消费 Nonce，跨 Session 重放拒绝。
9. **Dry-run 离线？** 是，没有 Client、Nonce、DNS 或远端请求。
10. **B1 具备真实执行条件？** 尚未具备：缺批准/信任来源、预算批准及新鲜服务端证据。
11. **预算？** 三分支最多 27 请求、144849 联合 Token、2694.978064827 秒，均为待批上界。
12. **人工还需批准？** 审核最终 Commit/信任来源、独立 B0 范围与预算、服务器身份来源，之后再单独决定 B1。
13. **全仓数量？** 1806 passed，0 failed，0 skipped；新增专项 91、原专项 136 均通过。
14. **可以申请 B0？** 可以提交该待审批请求；不等于已获准，也不能跳过可信审批验证器的部署。

## Status / Remaining Work

**Status: CONDITIONAL PASS。Engineering readiness: READY_FOR_OPERATOR_REVIEW。**
本阶段离线工程验收完成；真实执行继续受审批信任来源、明确预算和新鲜服务端证据阻塞。
不声明 READY_TO_EXECUTE_LIVE_PILOT，`real_execution_authorized=false`、`live_gate_b_authorized=false`。
完成交付后停止，等待审核，不执行 B0、B1、27 分支 Pilot 或 48 次扩充。

## Git Commit

起始 HEAD 和基线差异如上。按 AGENTS.md 仅提交本任务代码、测试及脱敏报告并推送 main；
最终 Commit SHA / Push 结果在交付消息中提供。本日报及草稿均不是对新 Commit 的独立人工批准。
