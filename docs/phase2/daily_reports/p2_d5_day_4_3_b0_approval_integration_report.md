# P2-D5 Day 4.3 — B0 Trusted Operator Approval Integration

日期：2026-12-03，Asia/Shanghai。

## Objectives / Initial State

初始 HEAD：`8fcf3ee437c33df2fc2560ff9a200b7a1d17f061`，与审核基线一致；main，工作区干净。
阅读仓库规范、Day 4.2 日报/三个 JSON、授权/Session/Ledger、Live/Mock Adapter、Runner、
任务绑定和 Dry-run 入口。没有回退、重写历史或扩大为实际 B0/B1 执行。

目标仅为独立 B0 信任验证链和审批准备，真实公钥、私钥、批准和 Operator Ledger 均不由 Codex 自动配置。

## Audit Before Implementation

修改代码前保存 `initial_authorization_audit.json`，结论如下：

| 原实现 | 已有能力 | 本阶段需补齐 |
| --- | --- | --- |
| LiveGateAuthorization / Envelope | 全 payload digest、身份/范围/日期/预算绑定 | 成熟密码学库签名验证和可信 key 来源 |
| NonceLedger | SQLite 唯一约束和原子 INSERT | 缺文件时可自动创建；缺生产路径/父目录/inode/generation 固定 |
| open_live_session | 显式依赖注入，默认拒绝 | 生产 B0 不能沿用可注入 Fake Verifier 的入口 |
| models_preflight | 固定 GET、零生成、一次请求、严格 TLS | 真实 HTTPTransport 创建前要求生产准入凭据 |
| 原 Mock Adapter / 引擎 | Mock-only、Recording、Restore、安全和预算 | 保留其行为，不修改动作语义 |

## Local Environment Work

唯一审计根：`runs/phase2_p2_d5_day4_3/day4_3_20261203_100905/`。
原项目 venv 没有 cryptography；系统已有 root 所有的 cryptography 41.0.7，Python 3.12 兼容性和
Ed25519 能力在独立本地进程中验证。只在 venv 创建该库、dist-info、CFFI backend 的链接，
没有下载、修改系统包或执行管理员命令。能力探针的临时测试密钥只在内存中存在，不是生产密钥。
新增独立 `requirements-operator-approval.txt`；原 pyproject 和 requirements.lock 保持原字节。

本阶段不读取新的 Validation/Test 结果或标签，不重新选择候选；继续保留 Day 1 Validation 汇总、
Day 3 Catalog 头及 Day 4.1 混合 Catalog 字节 Hash/跳过式遍历的历史披露。

## Stage A — Ed25519 / Trust Source

新增 `trusted_operator_verifier.py`，使用 cryptography 的 Ed25519PublicKey.verify，不自行实现算法。
签名消息是唯一 UTF-8、sorted keys、compact JSON、no NaN 格式，签入完整授权 payload、
authorization_digest、schema_version、signature_algorithm、key_id、B0 domain 及 ledger_id。
域为 `risk-agent-live-gate-b0-approval-v1`；只接受 Ed25519，拒绝重复 JSON Key、额外公钥、
错误 key ID/算法/域/签名、字段篡改和合法签名但越权的预算。
没有修改原 LiveGateAuthorization 字段或业务语义。

`Ed25519B0ApprovalVerifier` 是可用测试 raw key 的密码学核心，不能获得生产准入。
生产使用独立 `TrustedOperatorApprovalVerifier.from_operator_config()`，不能传 raw key、
动态类名、普通 YAML 或环境变量选择验证器。

新增 `operator_trust_store.py`，固定读取 `/etc/risk-agent/operator/b0-trust.json`。
公共配置和公钥须 root 所有、无 symlink/多 hardlink，Agent 和祖先目录不可写（含 os.access ACL 检查）；
Agent UID 不得为 Operator UID 0。独立配置固定 raw 32-byte 公钥 SHA-256 指纹和来源，
验证期间重新检查配置内容、key fingerprint、Commit/绑定；文件变化拒绝，不自动换 key。
本地实际检查：**BLOCKED_BY_OPERATOR_TRUST_ANCHOR**，没有独立真实公钥或指纹可发布。
没有配置真实信任根，不把测试签名成功描述为已建立真实 Operator 来源。

## Stage B — Reuse and Harden NonceLedger

仍然使用原 `claims(nonce,digest)` SQLite 表和同一原子 INSERT；不建立第二个消费数据库。
测试/开发构造保留兼容接口，但已有实例 claim 不会自动重建被删除的 DB。
生产新增 existing-only 打开模式：mode=rw、无 CREATE DB/表、主文件和父目录 inode 固定、
拒绝 symlink/hardlink、校验 SQLite header/schema/quick_check 和 Operator generation。
损坏、权限不足、锁、路径或 journal 替换均失败关闭；已消费 Nonce 不回滚为可用。

Operator 固定持久目录 `/var/lib/risk-agent/operator/`，DB 与预建 PERSIST journal 由 root 所有，
Agent 组可写两个文件但不能写目录，因此可 INSERT 而不能创建/删除/重命名存储文件。
PERSIST、synchronous=FULL，journal 也固定 device/inode。
本地只读目录 SQLite 探针和专项验证了这种写入方式，无须给 Agent 目录创建/删除权限。
签名另绑定 ledger_id，管理员更换 generation 后旧批准不能迁移。
生产目录或 Ledger 本轮没有被实际创建、登记或删除。

多进程竞争仅一个消费成功；进程立即退出/重启后消费仍保留；生产入口没有 Ledger 路径注入。
这些是已审核入口的防重放控制，不宣称能抵御恶意 root、任意代码执行或直接 DB 数据回滚。
Operator 不得恢复旧 DB 并复用同一 generation；故障恢复需独立审计和新 generation/批准。

## Stage C / D — Frozen B0 Request and Identity Boundary

新待审批请求只包括 worker-1、`https://localhost:8001/v1`、一次 `GET /v1/models`。
Scope=GATE_B0_MODELS_PREFLIGHT；network=1、model=0、prompt=0、completion=0、branch=0、actions=[]；
wall/provider wall 上限各 30 秒，批准有效期上限 600 秒，自动重试=0。
合法签名也不能放宽这些上限；没有批准 B1 或改变原 Source 预算。

Candidate 固定 `pilot_day4_01`，Checkpoint
`cp_138eade3c4a7e5f7cd8663ecc35990b419e13b91`，Manifest/Binding/Model/Prompt/SDK 配置沿用审核记录。
Model ID 为 Qwen/Qwen3-8B，model version 声明 Qwen3-8B-modelscope-snapshot，context 声明 8192。
这些和历史 worker-1 使用 GPU 2 的报告都不是本阶段新鲜服务器事实。

B0 只能证明 HTTPS、TLS/hostname、鉴权、状态和返回 Model ID；不能证明权重版本/替换、
物理 GPU、当前 Worker 进程归属或 vLLM 进程延续性。B1 前仍需独立的新鲜可信服务端审计。
沿用 Day 4.2 请求边界和有限 I/O Timeout，不宣称新增了进程级强制取消保证。

## Stage E — Admission and Offline E2E

新增 `b0_operator_admission.py`，生产入口 `open_b0_operator_session()` 没有 verifier/key/path/ledger 参数，
从固定 Operator policy 校验签名、干净的最终 Commit/Manifest/完整身份，再消费持久 Nonce。
真实 HTTPTransport 前还需要该入口登记的单次生产发送凭据；测试签名和密码学核心实例均不能获得它。
旧 `open_live_session()` 的通用依赖注入入口明确拒绝 B0。

离线 E2E：测试签署完整授权 → 验证 → Session → 测试 Ledger 消费 → Mock `/v1/models` →
一次 GET/零生成 → 关闭 Client → 同进程/跨进程重放拒绝 → B1/分支升级拒绝。
Fake Server/TLS/401/503/Timeout/redirect/错误 Model/关闭失败均验证无自动重试或 Failover。
签名失败不消费 Nonce，已消费后执行失败则不可恢复。原 Client 生命周期和安全门禁继续有效。
没有实际创建 HTTPTransport、SSH、Tunnel、TLS 握手或真实生成。

## Tests / Commands

| 最终检查 | Passed | Failed | Skipped | Blocked |
| --- | ---: | ---: | ---: | ---: |
| 新增签名 / Ledger / signed B0 专项 | 76 | 0 | 0 | 0 |
| 原 91 Live Gate + 136 Production Adapter | 227 | 0 | 0 | 0 |
| 最后代码的全仓回归 | **1882** | **0** | **0** | **0** |

全仓耗时 347.69 秒，exit 0；compileall、git diff --check、pip check 均通过。
所有源码修改先于本次最终完整回归，之后源码 Hash 保持一致。
全仓网络门禁仅拦截一次依赖导入的本地 socket.bind 能力探针，实际外部请求为 0。

`W=runs/phase2_p2_d5_day4_3/day4_3_20261203_100905`，主要实际命令：

```bash
PYTHONPATH=. OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 \
  OFFLINE_RECEIPT=new_scope_delivery_fixed.json .venv/bin/python -B "$W/offline_tests.py" -q \
  tests/test_trusted_operator_verifier.py tests/test_b0_operator_nonce_ledger.py \
  tests/test_b0_signed_preflight.py --tb=short
PYTHONPATH=. OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 \
  LOKY_MAX_CPU_COUNT=1 OFFLINE_RECEIPT=full_regression_final_clock.json \
  .venv/bin/python -B "$W/offline_tests.py" -q --tb=short \
  --basetemp="$W/full_regression_final_clock_fixtures"
.venv/bin/python -B scripts/preflight_live_gate_b.py --output "$W/dry_run_final"
.venv/bin/python -m compileall -q src scripts tests
git diff --check
```

原 91 项 Live Gate 和 136 项 Production Adapter 以同一离线入口合计 227 项专项复核，收据另存。
所有测试使用进程审计钩子阻断网络；多进程测试使用继承离线门禁的本地 fork/pipe，没有外部连接。
没有把 Day 4.2 的 1806 passed 复用为本轮结果。

开发失败保留：首次添加可选依赖到 pyproject 触发早期冻结检查，collection 1 error；
恢复 pyproject 原字节，将新依赖移至独立文件，不更新或放松原冻结清单。
另两项负例最初因临时目录不可作为信任源而先被权限门禁拒绝，改为准确模拟缺失文件后通过。
没有删除失败测试、减少验收范围或放宽生产授权规则。

随后完整回归保留 1881 passed / 1 failed：原合法 Fake Server 夹具在 setup 时触发
stale/future 门禁，尚未执行所需的 context-window 篡改断言。夹具和 Session 分别读取实时钟，
其宿主时钟原因无法由现存日志确认。只将合法 Fake 身份、Session 及共享分支改用同一可控 UTC，
生产有效期、未来/过期、context mismatch 规则未改。修复后原 91+136 合计 227 项再次通过；
最终全仓从最后代码重新运行，不复用该失败结果。

## Historical Integrity / Access

2,934 个受保护文件 SHA-256 全部匹配；96/96 原始 Train Checkpoint 库存与历史锚点一致；32/32 Day 2 冻结依赖一致；pyproject 原始 SHA 恢复且全部历史审计 JSON 未改变。
原 CONTINUE/RETRY/REPLAN、SafetyGuard、Checkpoint Schema、Source、预算、Split、标签、
冻结 Pilot 和 Day 4.2 审批标记均不修改。只增加 B0 授权验证和存储/准入安全检查。
原 Mock ProductionAdapter、LiveProductionAdapter 和 Runner 未修改。

## Remote Environment Work / Resources

本阶段主动发起的实验/模型 DNS、SSH、Tunnel、HTTP/TLS、Qwen、GPU/vLLM、Docker 操作为 0。
未查询、修改或回收之前部署的 Worker、隧道或其他用户进程。
生产私钥生成=0、有效生产签署=0、真实 Operator 配置/持久 Ledger 创建=0。
只有隔离测试密钥、Fake 身份、测试 SQLite 和 Mock GET；正式标签新增=0。
GitHub 代码交付网络单独统计，不包含在“模型实验网络为零”的范围。

## Files Changed / Artifacts

- 新增可信 Operator verifier、固定 trust store、B0 production admission 三个模块。
- 加固原 NonceLedger；旧 B0 注入入口拒绝、真实发送前增加准入凭据检查。
- 三份测试、独立测试 Helper、独立可选依赖文件。
- 原 Fake Live Helper 和共享分支测试只调整同源可控时钟，保留原负例期望。
- `docs/phase2/b0_operator_approval_procedure_v1.md`：最终 Commit/Manifest/端点/预算/指纹审核、
  独立签名、私钥保管、Ledger 配置、签名检查、未来执行和收据检查。
- 四份 `p2_d5_day4_3_*.json` 及本日报。待审批请求仍 approved=false、
  real_execution_authorized=false、live_gate_b_authorized=false，签名/Nonce/最终 Commit 为空。

原始签名测试收据、TaskSpec、Mock Provider 数据、Ledger 故障数据库只保留本地，不上传。
最终可签 Commit 需在交付后由 Operator 填入，不能用初始版本或自引用报告 Hash 假装批准。

## Status / Remaining Work

**Status: CONDITIONAL PASS。Engineering readiness: READY_TO_REQUEST_B0_OPERATOR_APPROVAL。**
本阶段离线工程验收通过；实际公钥信任来源、Operator Ledger 配置和独立有效签名尚未提供，真实执行继续被 `BLOCKED_BY_OPERATOR_TRUST_ANCHOR` 和批准缺失阻塞。
工程目标是 READY_TO_REQUEST_B0_OPERATOR_APPROVAL，而非 B0_APPROVED/B0_EXECUTED。
独立 Operator 仍需审核最终 Commit、建立公钥来源和固定持久 Ledger、批准并签署 B0 预算/有效期。
不自动进入 B0、B1、27 分支 Pilot 或 48 次扩充。

## Git Commit

按 AGENTS.md §15，只提交本任务实现、测试和脱敏材料并推送 main；
最终 Commit SHA/Push 结果在交付消息提供。完成后停止等待用户审核。
