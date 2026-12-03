# P2-D5 Live Experiment Launch Report

日期：2026-12-03，Asia/Shanghai。

**离线启动工程验收：PASS。真实实验启动：BLOCKED，等待独立 Operator 操作及分阶段批准。**
本次真实 B0、服务端身份采集、B1 均未执行；没有三动作真实结果，目前不能申请 B2。
这份任务说明明确不构成 B0/B1 的签署批准。后续沿以下同一清单推进，不再增加准备日。

## 1. 已完成与当前阻塞

已从基线 `4e93ccb4b25d8317cbd15061364e01b0c317dd90` 完成一次性公钥信任环境安装器、
B1 生产签名准入、只读身份采集程序、B0/B1 独立执行入口和离线回归。
真实分支复用原 `run_live_branch()` → `_run_checkpoint_engine()`，没有第二套 Agent/工具/Verifier 引擎。
保留原完整 Agent 生命周期、RecordingModel、RetrySafetyEvaluator、ReplayGuard、源预算和逐请求审计。

当前事实：

| 项目 | 实测状态 |
| --- | --- |
| 本地 Agent | WSL 用户 three，UID/GID 1000；属于 sudo 组 |
| 非交互 sudo | `sudo -n -l` 返回需要密码；本次未提权 |
| 固定公共信任配置 | 尚未由独立 Operator 安装 |
| 生产 Ledger / 生产签名 | 未安装 / 未签发 |
| CA / API Key | 本地 CA 可加载、Key 可读取；未输出凭据 |
| CA SHA-256 | `97e07749f90c2d418a8dce22148c2e1fc77a14adbf913d6c74665e477c4b5bef` |
| 本地 8001 | 只读 `/proc/net/tcp` 显示 127.0.0.1:8001 LISTEN；没有 TCP 探测 |
| 当前远端 Worker / 权重 / GPU / HTTPS | 尚未真实核验，不能由监听或历史记录推断通过 |
| 用户明确 B0 / B1 批准 | 尚未取得 |

签名中的 Commit 必须是本次交付后的最终 `git rev-parse HEAD`，不是上面的实现基线。
公共 JSON 的 `final_approved_commit=null` 表示尚未审核签署，不能据此执行。

## 2. 实现范围

| 文件 | 修改目的 |
| --- | --- |
| scripts/install_operator_environment.py | 独立管理员一次性安装和重复验证；不读取私钥、不签发批准 |
| trusted_operator_verifier.py | 复用 Ed25519 核心，独立 B1 域、单 Checkpoint、顺序及 Source 上限检查 |
| live_gate_authorization.py | 可选联合 Token 上限；旧接口默认行为保留 |
| live_pilot_admission.py | 固定 Operator 信任根/Ledger 的 B1 工厂和生产 Session 登记 |
| live_production_adapter.py | 真实传输只接受上述 B1 Session，Mock 入口仍独立保留 |
| live_preflight.py | 明确真实严格 TLS 预检的 TLS_verified；Mock 不能签成真实 B0 成功 |
| server_identity_attestation.py | 验证独立签名的真实 B0 收据及新鲜服务端身份 |
| scripts/collect_worker1_identity.py | 待单独批准的一次 SSH 只读身份采集，无 HTTP/TLS 握手 |
| live_experiment_launch.py | 薄编排层、分支收据汇总及 Rescue/Harm 配对 |
| scripts/run_live_pilot.py | 默认离线 plan；B0/B1 各自需要签名、确认和批准引用 |
| tests/test_live_experiment_launch.py | 新增 35 项离线测试 |

未修改原 Runner、故障适配器、TaskSpec、Verifier、Catalog、Split、标签、冻结配置及历史 Run。
没有读取 Validation/Test 标签，历史 Validation 汇总访问披露继续保留。

## 3. 信任根、Ledger 与域隔离

固定读取本地 WSL `/etc/risk-agent/operator/b0-trust.json`，同一受保护公钥用于验证不同域，
不接受审批文件注入公钥、验证器或 Ledger 路径。B1 真实入口拒绝 Fake Session/Fake Verifier。
生产 Agent 必须非 root；管理员 root 与 Agent 的权限分离。

| 对象 | 域 |
| --- | --- |
| B0 批准 | risk-agent-live-gate-b0-approval-v1 |
| B1 批准 | risk-agent-live-gate-b1-approval-v1 |
| 服务端身份 | risk-agent-worker-identity-attestation-v1 |
| 真实 B0 结果 | risk-agent-b0-result-attestation-v1 |

安装器只接收 32-byte raw Ed25519 公钥和人工独立核对的 `sha256:<hex>` 指纹。
目录 root:three 0750，公钥/策略 0440；固定 SQLite DB/journal root:three 0660，目录不可由 Agent 创建或删除文件。
持久位置 `/var/lib/risk-agent/operator/nonces.sqlite3`；沿用原 claims 表、PERSIST journal、FULL 同步、
generation 和 dev/inode 绑定，不另建消费系统。
Nonce 在真实准入时原子消费，失败也不回滚为可复用；签名检查模式不消费 Nonce。
安装发布策略文件在最后；同参数重复安装只验证，不清空数据库；部分安装、替换、损坏或身份不一致时停止。
测试用公钥从未装入生产路径，测试私钥只在隔离测试内存中存在。

B1 额外签入真实 B0 收据签名文件的 SHA-256、服务端身份签名文件的 SHA-256 和联合 Token 上限。
签入的 Commit、Manifest、Binding、Worker、模型、Endpoint、生成配置、动作、预算和有效期均参与验证。
有效生产签名只能由独立 Operator 签发；本项目未提供自动生产签名器。
边界不包含防御已获得 root、任意 Python 执行或直接数据库回滚能力的恶意管理员。

## 4. 固定 Pilot、配对规则及预算

候选 `pilot_day4_01`，Checkpoint `cp_138eade3c4a7e5f7cd8663ecc35990b419e13b91`，
Source `formal_train_20261127_ad34d6d2`，API Workflow，公开 TOOL_503，最近工具 get_order。
Pilot Manifest SHA-256：`de5acfa60be5c660cf693b3aa1f047fc6bb3f26fd8d55858484fa720dd15cad5`。

执行顺序 CONTINUE → REPLAN → RETRY；三分支分别从原 Checkpoint 恢复并校验六类 Hash，
分别创建 Workspace、SQLite、Memory、Budget、Adapter State、SDK Client 及收据。
CONTINUE 无新干预；REPLAN 使用原冻结提示且只见公开信息；RETRY 仅一次控制器重试原 503 工具及原参数，
采用新调用身份并保持 Safety/Replay 门禁。模型后续自主重复调用单独统计。
普通任务失败继续其他配对动作；基础设施、身份、预算审计、源变化、Hash 或资源释放异常停止后续。

| 上限 | 单分支 Source 剩余 | 三分支合计候选上界 |
| --- | --- | --- |
| 模型请求 | 9 | 27 |
| Prompt 分量 | 48283 | 144849 |
| Completion 分量 | 9216 | 27648 |
| Prompt + Completion 联合 | 48283 | 144849 |
| 顺序壁钟 / Provider wall 秒 | 898.326021609013 | 2694.978064827039 |
| 单请求 Completion | 1024 | 不变 |

Prompt/Completion 分量上限不能相加当成额外额度；生产 Session 同时强制独立签入的联合上限。
这些仅是最大候选值，实际额度仍须 Operator 审核，可降低、不可超过 Source。
保持 seed=20261118、temperature=0、enable_thinking=false、context=8192、原基础工具 Schema。
保守预留每请求 8192 Prompt + 1024 Completion = 9216；实际输入较小时也可能提前拒绝。
例如单分支仅余 9000 总 Token 时，即使真实请求可能更小，仍拒绝预留。
这种授权/预算不足记为 Infrastructure/Authorization Censoring、y=null，不能写成 Agent 失败。
本次不改变预留策略；壁钟为请求边界检查和有限 I/O 超时，不声称有进程级硬截止或远端强制取消。

每个分支汇总 Candidate/Checkpoint/Action、Source Hash、模型/版本/Worker、status/termination/Verifier/y、
请求与 Token、工具次数、控制器和 Agent 自主重试次数、Provider/分支延迟、Veto/Censoring、
Source Unchanged、Client Closed、Request/Response Audit Hash、Lineage。
原始请求/响应和分支证据留在私有 Run，统一 Manifest 可核对。
REPLAN/RETRY 分别相对 CONTINUE 输出 RESCUE/HARM/BOTH_SUCCESS/BOTH_FAILURE；NA/Veto/Censoring 不入四分类。
本 Pilot 仅为工程验证，不声明统计显著、跨领域有效或正式训练资格。

## 5. 一份人工操作清单

以下命令是待批准操作说明，**本次没有执行 root 安装、SSH、B0 或 B1**。
所有输出目录都使用新的唯一名称；签名、Nonce、原始模型消息不提交 Git。

### 1）独立 Operator 保管私钥，在本地 WSL 完成一次安装

在 Codex 无法访问的独立环境生成/保存专用 Ed25519 私钥（加密 PKCS8）。
只转交 raw 公钥；通过独立可信渠道核对其 SHA-256 指纹、Operator 身份、key_id 和 source_id。
不要发送私钥、加密口令、sudo 密码或模型 API Key。
管理员审核最终提交和安装脚本后，亲自在本地 WSL 交互执行一次：

```bash
cd /home/three/projects/risk-aware-smolagents
git status --short
git rev-parse HEAD
sha256sum docs/phase2/audits/p2_d5_day4_pilot_manifest_v1.json
sudo /usr/bin/python3 scripts/install_operator_environment.py \
  --agent-user three \
  --public-key '<32-byte raw 公钥文件绝对路径>' \
  --expected-fingerprint 'sha256:<独立核对的公钥指纹>' \
  --key-id '<独立公钥标识>' \
  --operator-id '<批准者身份>' \
  --source-id '<独立指纹核验来源>'
```

系统路径均在本地 WSL，不是远端 Qwen 容器。
安装失败时保留现场，不删除目录或重置 Ledger；同参数重跑只能验证完整安装。
返回的 ledger_id 是存储 generation，不是批准。生产签名操作仍在独立环境进行。

### 2）使用最终 Commit 制作并签署 B0，单独明确批准

在干净最终提交上执行离线计划，替换输出目录为新的唯一名称：

```bash
.venv/bin/python scripts/run_live_pilot.py --mode plan \
  --output runs/phase2_live_launch/<唯一离线计划目录>
```

审核 launch_plan.json 和 b0_unsigned_request.json；只含未批准草案。
Operator 填写 approval_id、approved_by、带时区的 issued_at/expires_at、全新 Nonce；有效期最多 600 秒。
用受保护配置相同的 key_id/ledger_id 按
[原独立签署过程](../b0_operator_approval_procedure_v1.md#6-独立-operator-签署)签署 B0。
签名文件权限 0600、独占创建，不能把 approved=false 草案改个布尔值就当成签名批准。

```bash
# 仅离线检查签名，不发请求、不消费 Nonce。
.venv/bin/python scripts/run_live_pilot.py --mode verify-b0 \
  --approval '<私有 B0 签名文件>' --output runs/phase2_live_launch/<唯一签名检查目录>
```

随后用户需明确批准：仅 pilot_day4_01，worker-1，https://localhost:8001/v1，
最多一次 GET /v1/models，30 秒，0 Generation/Token/Retry/Failover；不包含 B1。
**只有上述批准和有效签名均到位后**才运行：

```bash
.venv/bin/python scripts/run_live_pilot.py --mode b0 \
  --approval '<私有 B0 签名文件>' --confirm-b0 \
  --user-approval-reference '<本次独立 B0 批准引用>' \
  --output runs/phase2_live_launch/<唯一 B0 目录>
```

B0 校验 CA/hostname、鉴权、HTTP200、Model ID，记录单次请求/延迟、Client 关闭和 Session/Nonce。
失败停止，无重试/切 Worker；成功也不能自动进入 B1。

### 3）仅 B0 PASS 后，单独批准一次可信只读服务端审计

采集程序 `scripts/collect_worker1_identity.py` 通过一个 SSH Remote Command 的 stdin 执行，
固定核对历史部署收据；不另发 SSH 预检，不创建隧道，不改任何 Worker。
要求专用密钥、严格 known_hosts、BatchMode、ClearAllForwardings、ConnectionAttempts=1、
ControlMaster=no/ControlPath=none；不允许密码回退、自动重连或失败切换。
沿用已验证的 SSH 认证配置和 `windows_tcp_proxy_command()` Windows TCP 转接实现，
不为审计改变现有模型隧道。该 TCP 转接只承载 SSH，仍由 WSL OpenSSH 完成身份验证。

待批准的单条远程命令为 `python3 -`，stdin 为上述采集程序；独立保存 stdout JSON、
SSH stderr/client log、退出码、开始/结束时间和耗时。SSH/身份不一致立即停止。
该程序仅查询 Worker 1，不分配 GPU；读取约 16 GB 已有权重产生磁盘 I/O 和 CPU Hash 开销。
不加载模型、不启动/重启 vLLM、不修改 GPU，不执行 HTTP 或真实 TLS 握手。

检查当前容器/UID、部署 marker、PID 与启动 ticks、监听 inode/进程对应、GPU UUID、vLLM 版本、
实际七个权重/配置文件 SHA-256 和文件早于进程启动的证据、TLS 公共证书 DER/CA 摘要、
8192 context、bf16、hermes、auto-tool-choice 和 generation_config.json。
期望权重摘要复用 `scripts/run_p2_d2_real_qwen_gate.py:EXPECTED_WEIGHTS`。
签名须以真实原始 SSH 结果为据；历史 PID/GPU 映射只是比对基准。
进程/文件发生变化或不能证明来源时停止，不能复制历史 PASS。磁盘摘要不能等价证明任意恶意进程的显存内容。

### 4）签署真实 B0 结果、身份收据和 B1；单独明确批准实际预算

先只离线生成两份未签署收据草案：

```bash
.venv/bin/python scripts/run_live_pilot.py --mode prepare-b0-attestation \
  --b0-receipt '<真实 B0 目录>/b0_live_preflight.json' \
  --output runs/phase2_live_launch/<唯一 B0 收据草案目录>
.venv/bin/python scripts/run_live_pilot.py --mode prepare-server-attestation \
  --raw-metadata '<真实 SSH stdout JSON>' \
  --output runs/phase2_live_launch/<唯一身份收据草案目录>
```

Operator 审核真实 SSH 退出码、身份与两份实际收据，填写 document_draft 的 key_id/ledger_id，
在独立环境对 `canonical_bytes(document_draft)` 用同一受信私钥签名，追加 base64 signature；
只写签名后的 document，不把草案外层 approved/status 包装写入签名文件。
身份有效期最多 3600 秒，B1 开始时采集年龄还必须 <=600 秒；B0 结果有效期最多 3600 秒。
首次签署须在这些时间内完成；过期不能自行改日期/自动重采或重试。

B1 使用离线计划中的 b1_unsigned_request.json，Operator 审核并填写实际预算、
批准身份/日期/Nonce；有效期最多 3600 秒。b1_prerequisites 中填写两份**已签名文件 bytes** 的 SHA-256
及实际联合 Token 上限。独立签署方法与 B0 相同，仅构造消息改为：

```python
from risk_agent.intervention.live_gate_authorization import LiveGateAuthorization
from risk_agent.intervention.trusted_operator_verifier import signing_document_b1, canonical_bytes

# 独立 Operator 环境：payload/prerequisites 已完成填写和人工审核。
for name in ('candidate_ids', 'checkpoint_ids', 'permitted_actions', 'allowed_network_destinations'):
    payload[name] = tuple(payload[name])
authorization = LiveGateAuthorization(**payload)
authorization.validate()
document = signing_document_b1(authorization, verified_key_id, verified_ledger_id, prerequisites)
message = canonical_bytes(document)
# 用独立保管的 Ed25519 私钥对 message 签名，按原独立签署流程独占保存。
```

用户此时需另行明确批准 B1：固定单 Checkpoint、CONTINUE/REPLAN/RETRY、worker-1，
逐项列明实际请求、Token 联合/分量、壁钟/Provider wall 额度；不得只说“继续整个实验”。
**只有 B0 PASS、新鲜签名身份、独立 B1 签名和明确 B1 批准均到位后**运行：

```bash
.venv/bin/python scripts/run_live_pilot.py --mode b1 \
  --approval '<私有 B1 签名文件>' \
  --b0-attestation '<私有真实 B0 收据签名文件>' \
  --server-attestation '<私有服务端身份签名文件>' --confirm-b1 \
  --user-approval-reference '<本次独立 B1 动作及预算批准引用>' \
  --output runs/phase2_live_launch/<唯一 B1 目录>
```

CLI 确认参数不能代替聊天中明确授权，也不能代替独立签名。
所有真实步骤使用当前已审核干净 Commit；签名后不再更改代码/配置。
原模型 API Key 从既有安全环境读取，不申请 OpenAI 云端 Key，也不生成新 Key。

## 6. 测试、完整性与资源

私有离线审计目录：`runs/phase2_live_launch/launch_20261203_111723/`。
审计 wrapper 用 Python audit hook 拒绝 socket connect/getaddrinfo/sendto/bind 及 SSH/curl/wget/
OpenSSL/Docker/nvidia-smi 子进程；Fake/Mock 只在本地内存交互。

```bash
# 新增专项，实际已运行：35 passed。
PYTHONPATH=. OFFLINE_RECEIPT=launch_new_tests_final.json .venv/bin/python -B \
  runs/phase2_live_launch/launch_20261203_111723/offline_tests.py -q \
  tests/test_live_experiment_launch.py

# 全仓，实际已运行：1917 passed，0 failed / skipped。
PYTHONPATH=. OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 LOKY_MAX_CPU_COUNT=1 \
  OFFLINE_RECEIPT=full_regression_delivery.json .venv/bin/python -B \
  runs/phase2_live_launch/launch_20261203_111723/offline_tests.py -q --tb=short \
  --basetemp=runs/phase2_live_launch/launch_20261203_111723/full_regression_delivery_fixtures

.venv/bin/python -m compileall -q src scripts tests
git diff --check
```

既有 B0/Live Admission/Adapter 回归和本次专项的先行组合为 201 passed；
最新全仓 1917 已包含全部 1882 个原测试和新增 35 项，不以历史测试代替本次回归。
专项覆盖独立 B1 域、错 Scope/CP/Worker/顺序/预算、联合预留、Fake 不能转真实后端、
签名身份校验、安装器幂等/部分失败/不重置、完整原引擎三动作和普通 CONTINUE 失败后配对继续。
Mock 编排结果显式离线标记，不生成真实 B2 通过结论。
全仓记录一次 socket.bind 尝试被拦截，未建立网络监听；实际外部实验网络请求为零。

3003 个受保护历史文件 SHA-256 前后全部一致，包括 96 个历史 Checkpoint；
原始 12 Pilot Manifest 未变，离线计划重新加载原绑定。
现有 tracked 文件只修改上述五个 intervention 模块；冻结依赖/配置和历史审计不变。
没有真实 SSH、HTTP、Qwen、GPU、vLLM、Docker 操作；没有新建/清理隧道或触及历史服务进程。
本地只运行 Python 测试与文件审计，私有输出不进入 Git。
GitHub 代码交付按 AGENTS.md 第 15 节单独授权，不计为实验请求。

## 7. 审计 JSON、Git 与停止点

只新增本综合报告；五份状态 JSON 位于 `docs/phase2/audits/live_experiment_launch/`：

| 文件 | 当前真实状态 |
| --- | --- |
| operator_setup_acceptance.json | 软件已完成；独立 Operator 安装未执行 |
| b0_live_preflight.json | NOT_EXECUTED，result=null |
| server_identity_acceptance.json | NOT_COLLECTED，current_server_facts=null |
| b1_live_pilot_results.json | NOT_EXECUTED，branches=[]、paired_outcomes=null |
| launch_gate_summary.json | BLOCKED_AWAITING_OPERATOR_ACTIONS；离线验收 PASS |

这些是未执行状态记录，不是真实实验成功收据。后续真实 Run 采用独立目录，不覆盖它们或历史 Run。
本轮初始 main 干净；提交仅包含本任务代码、测试和脱敏报告/状态，自动提交推送依据 AGENTS.md 第 15 节。
最终 SHA 以实际交付 Commit 为准；提交后另生成私有 plan_committed，供 Operator 审核最终 Commit，
不把尚未签署的最终 Commit 伪造成已批准。

只有真实 B1 三动作完成且无基础设施/身份/预算审计/资源异常，才生成 B2 的 PROPOSED_NOT_APPROVED 计划：
沿用原 12 候选，12 CONTINUE、12 REPLAN、3 RETRY、9 RETRY NA，最多 27 适用分支；不自动执行。
当前 B1 未执行，不能申请 B2，不能给出统计结论或真实 Rescue/Harm 数字。
本轮完成全部可离线完成的工作，在上述同一人工清单处停止。
