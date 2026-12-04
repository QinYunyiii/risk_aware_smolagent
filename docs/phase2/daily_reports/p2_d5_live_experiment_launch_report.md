# P2-D5 Live Experiment Launch Report

更新：2026-12-04，Asia/Shanghai；原启动记录日期为 2026-12-03。

## 最新验收：真实 Qwen Engineering Pilot — PASS

本节为最新独立尝试的真实结果。以下旧尝试保留原始删失状态，不覆盖、不复用、不混入本次配对。

- 授权引用：`USER_CONFIRMED_NEW_PILOT_ATTEMPT_20261204`。
- 执行冻结 Commit：`73fe3157eb6a6b458040c9ad19b1efba80668dff`，运行全程工作区干净，未修改生产代码。
- Run：`engineering_pilot_attempt2_20261204_201432_222740d2`。
- Candidate：`pilot_day4_01`；Checkpoint：`cp_138eade3c4a7e5f7cd8663ecc35990b419e13b91`。
- Source：`formal_train_20261127_ad34d6d2`；API Workflow；worker-1；Qwen/Qwen3-8B。
- 本地 Agent 执行原 `resume(stream=True)` 至终止，再执行绑定的确定性 Verifier；无参考计划替代模型执行。

### 三动作、Verifier 和成本

| 动作 | 终止 / Verifier | y | 真实模型请求 | Prompt | Completion | 联合 Token | 本次工具调用 | 控制器 RETRY | 模型自主工具重试 | 分支壁钟秒 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| CONTINUE | final_answer / verified_success | 1 | 4 | 8092 | 152 | 8244 | 3 | 0 | 1 | 9.0645 |
| REPLAN | final_answer / verified_success | 1 | 4 | 8430 | 152 | 8582 | 3 | 0 | 1 | 5.0454 |
| RETRY | final_answer / verified_success | 1 | 3 | 6274 | 125 | 6399 | 3 | 1 | 0 | 3.9106 |
| 合计 | 三分支均通过 | — | 11 | 22796 | 429 | 23225 | 9 | 1 | 2 | 18.0204 |

每个 Verifier 的结果契约检查和目标订单状态检查均为 true（每分支 2 项），verifier_error=null。
原 Outcome Schema 中的 failure_category=tool_failure_observed 表示 Source 公开历史确有工具故障，
不是终局失败；三分支实际 outcome_status 均为 verified_success。
Model Snapshot Version 仍是经七文件权重摘要验证的 Qwen3-8B-modelscope-snapshot；
vLLM 安装元数据另行记录 UNKNOWN，不将二者混为一谈。

11 次 Wire 总耗时约 17.2591 秒；授权记账的 Provider wall 为 17.2580 秒；
完整 B1 CLI 进程壁钟约 18.9243 秒。不同计时范围各自保留，未把它们当成 GPU 计算时间或货币成本。
所有实际量均低于本次批准的 27 模型请求、144849 联合 Token、2694.978 秒上限；
该壁钟上限按用户数值精确设置为 2694.978，没有向 Source 理论上界上取整。
单请求 Completion <=1024；各分支初始 Source 预算完全相同，未增加干预分支额度。

本表只统计本次新授权的成功尝试。前次 Client 删失尝试的实际 Usage 仍未知，
保留其原始最坏情况预留记录，未把该未知费用写成零，也未计入当前配对成本。

### Rescue / Harm 配对

| 比较（同一 Checkpoint） | Both Success | Rescue | Harm | Both Failure | 成功率差 | 相对 CONTINUE 的联合 Token 差 | 模型请求差 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| REPLAN vs CONTINUE | 1 | 0 | 0 | 0 | 0 | +338 | 0 |
| RETRY vs CONTINUE | 1 | 0 | 0 | 0 | 0 | -1845 | -1 |

两组各只有一个配对 Checkpoint；不是三条独立样本，更不是两个独立 Checkpoint。
CONTINUE 本身已经成功，因此本例没有 Rescue。RETRY 本例少一次模型请求/1845 Token，
只是工程个例，不能声称干预普遍更优、统计显著或跨领域有效。
分支按固定顺序执行，缓存/预热也会影响延迟；不以本次延迟差作性能结论。

### 预检、隔离、输入和安全审计

1. 新 B0 仅一次 GET /v1/models，HTTP200，返回 Qwen/Qwen3-8B；CA/hostname 校验开启，
   latency 约 0.4693 秒，0 生成/Token/Retry；Client 与 Session 关闭。
2. 新 SSH 身份检查仅一次连接/Remote Command，BatchMode、专用公钥、严格 known_hosts、
   ClearAllForwardings，SSH Exit=0，约 85.8156 秒。
   七个模型/配置文件 SHA-256 与可信清单完全一致，Worker 1 当前物理 GPU 2，
   GPU UUID 与本项目部署收据一致，进程/端口/Context/工具解析器/CA 核验通过。
   无 GPU/vLLM 修改或新 Tunnel；本次 SSH 已回收，Windows TCP Proxy 已退出，既有隧道未触及。
3. 按 CONTINUE → REPLAN → RETRY 执行，每动作独立 Restore 一次。
   三次初始 Agent、Next Input、Environment、Runtime、Identity Config、Combined 六类 Hash 全部匹配原 Checkpoint，
   初始预算相同；三个 Workspace 路径、SQLite 路径及 dev/inode 均不同，SQLite 无额外硬链接。
   Memory 与 Runtime 对齐，源 Checkpoint 不变，三个独立 SDK Client 均关闭，无 cleanup_errors。
4. 干预前共同 baseline_next_input_hash 为
   `7ffea595d4efcfdbde819865fb3aa752aa2b90f6ef868cf7c6401a23349c2e3e`。
   CONTINUE 首次实际输入等于该 baseline；REPLAN/RETRY 的首次实际输入分别精确匹配各自动作契约，
   不错误要求干预后的输入仍等于 CONTINUE。三个 first_input_contract_verified 均为 true。
5. RETRY 控制器仅执行一次原 get_order，原参数/重试参数 Hash 相同，使用新 attempt identity，
   未复用源调用身份；调用成功并消耗一个 Source step/tool-call。模型自主工具重试与控制器 RETRY 分开统计。
   实际 API 自动重试/Failover 为 0；本次无 Safety Veto、Infrastructure Censoring 或预算异常。
6. 两个 Scope 的单次授权记录均使用用户指定引用，Nonce 分别持久消费恰好一次；B1 Session
   closed=true、failed=false，没有复用上一次授权。

### Provider、Parsing、Hash 与历史保护

- 11 条真实 POST 均 HTTP200；全部 Provider Response ID 非空且各有本地 audit_request_id。
  全部保留 SDK-visible Provider Snapshot、原始 Wire JSON 审计、Usage、起止时间/延迟和 SHA-256。
- 11 条 finish_reason 均为 tool_calls（final_answer 本身也是 Agent 工具协议），
  11 条对应 parsing_outcome 均 success；实际 Usage 与请求契约/分支汇总/Session 记账逐项一致。
- 服务端未返回原生 Provider Request ID/X-Request-ID，保留 null，没有伪造；由本地请求 ID、
  Provider Response ID、分支/Checkpoint/输入 Hash 建立唯一关联。
  原 Verifier Lineage 的 model_event_ids/tool_event_ids 数组为空；不改写原收据，
  通过私有 `derived_request_lineage.json` 补充可复核的日志关联引用。
- 五份原始 Manifest（B0、B1 总体及三分支）逐项 size/SHA-256 全部匹配。
  3003 个受保护历史文件不变；上次删失 Run 的 110 个受审计文件不变，原 CONTINUE y=null 原样保留。
- 本次没有修改生产代码，不重跑此前 1974 全仓及 297 影响范围回归；验收使用以上真实产物一致性、
  预算、隔离、身份、授权消费及资源释放检查。文档交付执行 JSON 解析、敏感信息扫描和 git diff --check；
  compileall/单元回归对本次纯报告变更不适用。

原始私有目录：
`runs/phase2_live_launch/engineering_pilot_attempt2_20261204_201432_222740d2/`。
包括两项前置检查、三分支结果、Provider/Parsing 审计、工具日志、独立工作区/SQLite、最终环境/Agent/Runtime、
授权记录、资源释放、原始 Manifest、derived_request_lineage.json 和 engineering_pilot_final_audit.json。
脱敏机器可读摘要：`docs/phase2/audits/live_experiment_launch/real_pilot_attempt_20261204_002.json`。
原始轨迹、业务数据、凭据和大产物不上传 GitHub；仅提交本综合报告和摘要 JSON。

### 限制与强制停止

**Gate：ENGINEERING_PILOT_PASS。** 这是一次固定 Train Checkpoint 的真实工程链路验证，
不是正式训练/效用数据，不自动纳入 LightGBM 或正式研究集合。
vLLM 安装版本仍为 UNKNOWN（匹配到两个 METADATA 文件），按已批准工程策略记录限制。
权重、身份、TLS、安全和预算硬门禁均未放宽。

冻结 Runner 在完成后写出了 B2 的 PROPOSED_NOT_APPROVED 草案，execute=false；
该草案仅为产物，**B2 未执行、未获授权**。没有启动后续批量实验或额外模型请求。
本次授权已完成，到此停止。

---

## 上次真实尝试记录：首个请求 HTTP200 后发生本地 Client 删失；兼容修复已验收

执行 Commit：`88bc16a`；私有 Run：`runs/phase2_live_launch/real_pilot_closure_20261204_151313/`。
本轮已按用户要求完成版本审计调整并真正调用 Qwen；**三动作 Pilot 尚未完成，不能报告通过或生成 B2 计划**。

| 阶段 | 本次真实结果 |
| --- | --- |
| 刷新 B0 | 一次 GET，HTTP200，Qwen/Qwen3-8B，严格 TLS，Client/Session 关闭 |
| 当前服务器身份 | 一次 SSH 成功；七个权重/配置 SHA-256 与可信清单全部匹配，Worker 1 在物理 GPU 2，所有权/端口/CA/配置校验通过 |
| vLLM 安装元数据 | UNKNOWN；实际匹配到 2 个 METADATA 文件，作为工程限制保留，不修改服务器 |
| CONTINUE | 六类初始 Hash、首次模型输入精确匹配均通过；已发送一次真实模型请求并获得 HTTP200，随后本地 TLS 证书接口 TypeError 导致 Infrastructure Censoring，y=null |
| REPLAN / RETRY | 因基础设施异常停止，未执行 |
| Source / Client | 源未改变，Client/Session 关闭，无 cleanup_errors；本次 SSH/Windows Proxy 已退出，既有隧道未修改 |

原始首次输入 Hash 与实际首次输入 Hash 均为
`7ffea595d4efcfdbde819865fb3aa752aa2b90f6ef868cf7c6401a23349c2e3e`。
这证明真实恢复与输入边界已经执行到模型请求，但没有完成任务终止/Verifier，不能据此声称动作成功。
没有 Rescue/Harm/Both Success/Both Failure；未将删失记成 y=0。

### 已定位并修复的本地兼容缺陷

当前 httpcore2 的普通 SyncStream 返回底层 `_ssl._SSLSocket`；本地运行时检查的方法签名为
`getpeercert(der=False, /)`，不接受关键字参数。旧代码使用 `getpeercert(binary_form=True)`，
因此在 HTTP200 后、读取 Provider JSON 之前抛出 TypeError。
该路径在纯 MockTransport 中不经过，首次真实 Pilot 暴露了它。

现已最小修正为 `getpeercert(True)`，同时兼容底层 C SSL 对象和标准 SSLObject。
CA、hostname、真实对端证书 SHA-256 精确匹配、零重试和预算检查均未放宽。
新增两项原始执行引擎回归，实际进入对端证书分支：位置参数接口+匹配摘要应通过，错误摘要必须删失拒绝。
测试辅助时钟统一为固定 UTC，避免无关系统时钟变化引起偶发授权新鲜度错误；生产时钟逻辑未改。

版本审计修改已运行全仓 **1974 passed**；随后证书接口修复运行影响范围 **182 passed**，
加 Adapter/预算/资源集成 **115 passed**（共 297），compileall、git diff --check 通过。
没有将修复后的 297 项声称为再次运行全仓，也没有自动重发真实请求。
开发中测试时钟失败及后续通过收据均保留。

### 原始证据与成本解释

当前请求在对端证书读取阶段失败，响应正文、Finish Reason、Provider ID 和实际 Usage 未能持久化，
因此实测 Prompt/Completion Tokens 均为 null，不能写成零成本。
Session 保留的 Prompt 8192、Completion 1024、Provider wall 120 秒是**最坏情况预留**，不是实测消费。
Wire 路径实测耗时约 5.799 秒。原始 HTTP200、错误类型、输入 Hash、异常链、Client 释放和 Raw Audit Hash 均保留。

B0、B1 Nonce 均确认已持久消费，无重置、无复用。当前会话 failed=true/closed=true；
按本次冻结的“基础设施失败即停、零自动重试”规则，不使用剩余额度偷偷创建新授权重跑。
三个实际 Manifest（B0、B1 汇总、CONTINUE 分支）全部匹配；3003 个历史文件 SHA-256 不变。
原始 Run 不覆盖，脱敏摘要见
`docs/phase2/audits/live_experiment_launch/real_pilot_attempt_20261204_001.json`。

**当前停止点：客户端修复已完成并本地验收，等待一次新的同范围 Pilot 尝试确认。**
无需再做部署或签名安装。新尝试继续固定原 Checkpoint、Worker 1、三动作和原预算上限；
必要预检必须匹配修复后的冻结 Commit，原失败尝试保留为独立删失记录，不成为正式研究标签。

---

## 本轮执行计划与版本审计修正记录（以下为运行前记录）

用户明确要求：“尽快帮我完成修改 然后进入真实pilot”。本轮执行固定 pilot_day4_01，
不再要求单独进行 vLLM 安装路径诊断。该授权包括刷新已过期的单次 B0、一次严格 SSH 只读身份检查，
以及在必要前置检查通过后执行 CONTINUE → REPLAN → RETRY；不授权 B2 或正式采集。
原签名安装已由先前直接确认方式替代，不重新要求用户配置密钥。

修正只影响运行库安装元数据审计：

- `collect_worker1_identity.py --engineering-pilot` 在无法确认 vLLM METADATA 时输出
  vllm_version/status=UNKNOWN、固定 reason、匹配数量或时间戳；其他字段继续返回。
- 严格默认采集方式仍拒绝 UNKNOWN；独立签名/正式验证入口也保持严格。
  仅明确标为 engineering_pilot_only=true 且 research_dataset_eligible=false 的用户确认工程身份可接受 UNKNOWN。
- 完整模型权重七文件 SHA-256、Worker/进程/端口/GPU UUID、源文件时间、CA/hostname、
  Context/生成配置、六类 Restore Hash、RecordingModel、安全/ReplayGuard、预算和资源清理全部保留。
- model_version 仍表示有可信权重摘要的 Qwen Snapshot；vllm_runtime_version 是独立审计字段。
  每分支和总报告保留 VLLM_RUNTIME_VERSION_UNKNOWN 限制，不以字符串 UNKNOWN 冒充已核验版本。

固定预算沿用 Source 剩余上界，不增加资源：3 分支；最多 27 次模型请求；Prompt 分量 144849、
Completion 分量 27648、联合 Token 144849；顺序壁钟和 Provider wall 各最多 2694.978064827039 秒。
每分支仍独立受 9 次请求、联合 48283 Token、约 898.326 秒及单请求 Completion 1024 的 Source 限制。
8192 Prompt 保守预留策略不变；授权/基础设施拒绝仍为 Censoring，不能编码为任务 y=0。
仅使用现有 worker-1；不重启 vLLM、不更改 GPU/模型参数/冻结配置，不重试或切 Worker。

代码修改仅五处：远端只读 collector、metadata 校验、用户确认身份验证、Adapter 审计身份、结果汇总；
增加 20 项专项测试。相关回归 180 passed；全仓 **1974 passed，0 failed / skipped**，耗时 371.24 秒。
compileall、git diff --check 通过，3003 个历史文件 SHA-256 全部匹配。
开发首轮新增 Mock E2E 因测试收据与 Session 时钟未固定而触发新鲜度断言，已统一测试时钟后通过；
生产新鲜度约束未放宽。原失败收据保留。

全部使用新 Run：私有工作目录 `runs/phase2_live_launch/real_pilot_closure_20261204_151313/`。
先完成离线验收并冻结提交，再按同一提交运行预检和三动作，运行期间不写 tracked 文件。
真实结果尚未填写；本节不是提前报告 Pilot 成功。结果完成后仅更新脱敏报告，原始 Run 保留。

---

## 前次诊断记录：vLLM 版本取证门禁触发点已定位，身份准入仍 BLOCKED

本节覆盖下方历史准备阶段的停止点，保留旧阶段事实，不覆盖任何原始 Run。

- 2026-12-03 的真实 B0：PASS。worker-1 单次 GET /v1/models 返回 HTTP200 和
  Qwen/Qwen3-8B，严格 TLS 校验，请求约 0.6435 秒；0 Generation/Token/Retry，Client/Session 关闭，Nonce 持久消费。
  原始 Run 为 `b0_user_confirmed_20261203T142505Z_8b972a1d`。
- 随后一次真实 SSH 身份采集：SSH 认证成功，但远端程序退出 2，仅报告 RuntimeError，未生成身份收据。
  原始 Run 为 `server_identity_20261203T142750Z_ff4db036`。
- 2026-12-04 用户对上一条明确的一次只读错误码诊断提案回复“继续”；本轮只执行该范围，未推断为 B1 授权。
  本次 Run：`server_identity_guard_diag_20261204_145606_9a133bcf`，执行 Commit
  `8ab778f5dfba15630e9db455757a0595595bce69`。
- 专用公钥、严格 known_hosts、BatchMode、ClearAllForwardings；SSH Transport 成功、
  Remote Command COMPLETED_NONZERO、SSH/Remote Exit Status=2，耗时 88.3835 秒。
  一次 SSH、一个 Remote Command、0 自动重试/HTTP/TLS 握手/Qwen/新 Tunnel/GPU 或 vLLM 修改。
- 观察层只输出预先列出的固定 RuntimeError 代码。原 collector bytes 与 SHA-256 完全不变。
  实际捕获：`running_vllm_version_not_unambiguously_attestable`，
  `scripts/collect_worker1_identity.py:44`。

### 已知与未知

已经直接证明是第 41–44 行的 vLLM distribution METADATA 门禁抛出异常。
该逻辑将 Worker argv[0] 的上两级目录视为 Python 环境，在
`lib/python*/site-packages/vllm-*.dist-info/METADATA` 搜索版本文件，然后要求唯一匹配且
mtime/ctime 均不晚于 Worker 启动时间。

触发条件仍有两种可能，现有输出不能进一步区分：

1. 预设路径下匹配数量不是 1：包括路径布局不适配、没有匹配或多个匹配。
2. 唯一匹配文件的 mtime 或 ctime 晚于 Worker 进程启动时间。

不能据此宣称 Qwen 推理失败、权重错误、GPU 故障、TLS 失败，也不能预先断言采集器存在路径 Bug。
没有有效 stdout 身份数据，不能将当前版本/权重/Worker 身份标成 PASS。
本轮到达门禁的错误码是新鲜事实；部署文档中的历史 vLLM 版本仅用于比对，不能替代当前证据。

### 证据、检查及资源

私有目录：`runs/phase2_live_launch/server_identity_guard_diag_20261204_145606_9a133bcf/`。
保存原始 stdout、stderr、SSH Client Log、实际 argv、PID/起止时间/退出码、固定错误码、
资源释放与最终审计。原始 stdout 为空；SSH Log 明确记录 publickey 认证和 Exit status 2。
SSH 客户端已回收，按 PID/启动时间收据核验本次 Windows TCP Proxy 已退出；未触及既有模型隧道。
3003 个受保护历史文件 SHA-256 全部保持一致。

本轮没有修改生产代码、TLS 参数、冻结模型配置或原始 Run；未重复运行全仓测试。
当前生产代码的最近全仓结果仍为 1954 passed；本轮验证是原 collector/观察层 SHA-256、
原始证据 Hash/Manifest、错误码与源行映射、连接退出和历史完整性校验。
代码未变，compileall/影响范围单元回归对本次文档交付不适用；JSON 解析和 git diff --check 须通过。
完整脱敏摘要见 `docs/phase2/audits/live_experiment_launch/server_identity_guard_diagnostic_20261204.json`。

### 下一次最小验证与停止点

已在私有目录准备 `proposed_version_metadata_only.py`，只读取该 Worker 的解释器路径、
版本文件匹配数量、版本/时间戳与进程启动时间，并通过实际解释器的 stdlib importlib.metadata
查询 distribution 路径；不 import vLLM、不读取模型权重、不查询 GPU、不发 HTTP、不改服务或远端文件。
沿用原所有权检查；子进程只接收过滤后的非凭据环境。程序已编译检查，但**未在远端执行**。
下一次仅需单独批准这一次轻量只读 SSH，即可区分上述两项条件；本轮不自动执行。

B0 的历史 PASS 保留，但截至本轮其 3600 秒收据有效期已过；后续申请 B1 时须有新鲜 B0、
新鲜有效身份检查和明确 B1 三动作/实际预算批准。本轮未重跑 B0，未启动 B1/B2。
后续仍不需要独立签名、公钥或管理员安装。

**状态：GUARD_TRIGGER_IDENTIFIED_SERVER_IDENTITY_BLOCKED。**
本次更新仅提交脱敏报告与摘要 JSON，私有原始证据不上传。

---


## 当前修订：用户直接确认，取消独立签名安装

后续用户明确指示：“不想弄这些麻烦的东西，跳过吧”。该指示覆盖原任务中要求独立私钥、
Operator 签名和管理员安装的审批部署要求。本修订只简化审批方式，不改变研究问题、
Checkpoint、三动作语义、Prompt/Schema、预算、Split、Verifier、标签或本地/远端职责。

当前使用 **USER_CONFIRMED_LOCAL_NOT_INDEPENDENTLY_SIGNED**。原签名模式保留可选，
本次选择直接确认方式无需公钥、私钥、sudo、/etc 信任配置或管理员 Ledger。
批准记录明确标注直接用户确认，不声称独立签名或外部 Operator 认证。
原五份审计 JSON 保留为上一提交的真实状态快照，不把历史未安装/未执行记录改成 PASS。

### 现在用户需要做什么

本次“跳过”仅批准上述审批方式变更，真实 SSH/HTTP/Qwen 均未因此获得执行授权。
后续只需在聊天中分别明确批准；运行命令、证据保存和本地文件准备由 Codex 完成。

1. **先单独批准 B0**：固定 pilot_day4_01，worker-1，https://localhost:8001/v1，最多
   一次 GET /v1/models，30 秒，0 模型生成/Token，0 重试/Failover。失败即停。
2. **B0 真实成功后**，另行批准一次只读 SSH 服务端身份检查。检查既有 Worker、实际权重摘要、
   TLS 公共证书、GPU UUID、进程/端口与生成配置，不重启服务、不改变 GPU 或隧道。
3. **身份检查通过后再单独批准 B1**：同一固定 Checkpoint 的 CONTINUE → REPLAN → RETRY，
   明确实际预算。候选最大为 27 次模型请求、联合 144849 Token、Completion 分量 27648、
   Prompt 分量 144849、顺序壁钟/Provider wall 各 2694.978064827039 秒。所有分支继续各受 Source 剩余预算约束。

B0 批准不能升级为 B1；“继续”或本次“跳过”不当作这三个网络步骤的一揽子授权。
原始 B0 收据、新鲜 SSH 身份证据与 B1 实际预算仍然必须存在，取消的是外部签名要求。

### 入口与保留的检查

新增 `user_confirmed_admission.py` 只处理直接确认记录、原有 NonceLedger 的单用户持久存储、
原始 B0/SSH 证据校验。仍复用原 AuthorizationSession、LiveProductionAdapter、
RecordingModel 和 `_run_checkpoint_engine()`，不新增 Agent 执行链或网络管理框架。

- 固定用户状态目录 `~/.local/state/risk-agent/user-confirmed-pilot/`，无需管理员权限。
  只有真实执行获批准后才创建；本轮生产目录未创建。
- 目录 0700、DB/存储身份文件 0600；既有文件丢失/损坏/权限异常/符号链接/替换时停止，
  不自动修复或重置 Ledger。同一 Scope 下同一批准引用派生相同 Nonce，重启/更新时间不能自动重试。
- 本地账户是新的信任边界。直接确认引用不能由密码学验证为聊天消息，
  也不能防御同一账户故意伪造收据、回滚数据库或删除整个状态目录。
  这是此次明确放弃独立签名隔离后的限制，不宣称与原独立 Operator 机制有同等抗篡改能力。
- 真实 HTTP 仍必须由指定工厂产生并登记的 Session 放行；普通 Fake Verifier/Mock Session
  不能转入真实传输。原独立签名入口的负向测试继续保留。
- 原冻结 Commit/Manifest/Binding、CA/hostname、鉴权、零重试、联合及分量预算、Source 不变性、
  六类 Hash、分支隔离、Client 关闭检查全部保留。
- 真实服务端身份改由严格 known_hosts 的实际 SSH 采集及本地审阅提供来源，显式标为
  `USER_REVIEWED_STRICT_SSH_EVIDENCE`，不标为独立签名证明。原始 stdout SHA、SSH 退出码、
  单次连接/命令、BatchMode、StrictHostKeyChecking、ClearAllForwardings 和 0 Tunnel 都必须记录。
  Mock、失败、替换后的原始输出和过期证据仍拒绝；B1 开始采集年龄仍 <=600 秒。

离线查看计划（不授予执行权限）：

```bash
.venv/bin/python scripts/run_live_pilot.py --mode plan --approval-mode user-confirmed \
  --output runs/phase2_live_launch/<唯一离线计划目录>
```

**只有用户在聊天中明确批准 B0 后**，Codex 使用：

```bash
.venv/bin/python scripts/run_live_pilot.py --mode b0 --approval-mode user-confirmed \
  --confirm-b0 --user-approval-reference '<本次明确 B0 批准引用>' \
  --output runs/phase2_live_launch/<唯一 B0 目录>
```

无需 --approval 签名文件。原始 B0 结果记录 approval_mode=user-confirmed，
independent_signature_required=false；真实严格 TLS 才能作为 B1 前置条件。

后续单独获批的 SSH 原始采集由现有只读采集程序完成；形成带实际 stdout_sha256 的 ssh_audit.json，
保留原始 stdout/stderr/退出状态，不创建虚假采集记录。只离线打包身份：

```bash
.venv/bin/python scripts/run_live_pilot.py --mode prepare-user-server-evidence \
  --raw-metadata '<真实 SSH stdout JSON>' --ssh-audit '<对应真实 SSH 审计 JSON>' \
  --output runs/phase2_live_launch/<唯一身份整理目录>
```

**只有另行明确批准 B1 及实际预算后**，Codex 使用原 B0 结果、上述身份和审核后的预算：

```bash
.venv/bin/python scripts/run_live_pilot.py --mode b1 --approval-mode user-confirmed \
  --confirm-b1 --user-approval-reference '<本次明确 B1 动作及预算批准引用>' \
  --budget '<审核后的 B1 预算 JSON>' --b0-receipt '<真实 B0 结果 JSON>' \
  --server-attestation '<上述目录>/user_reviewed_server_evidence.json' \
  --output runs/phase2_live_launch/<唯一 B1 目录>
```

预算模板由离线 plan 的 b1_user_budget_candidate.json 提供，标记 PROPOSED_NOT_APPROVED；
不能将生成模板本身当成批准。CLI 确认参数仅记录已取得的聊天批准，不自动授予权限。
所有真实分支继续独立 Restore、执行至终止后 Verifier；普通任务失败继续其他配对动作，
基础设施/身份/预算审计/清理异常立即停止。B2 仍需后续独立批准。

### 本轮验证与交付

审批变更基线：`778926eec24c1483d7e0147036725eb78a130e27`。
私有离线审计：`runs/phase2_live_launch/user_confirmation_20261203_211230/`。
新增 37 项测试，包含无需 Operator 文件的 B0 单次发送许可、重复批准拒绝、Scope/预算变更拒绝、
持久 Ledger 不自动重置、严格 SSH/新鲜度要求、Mock B0 不能升级、B1 顺序/Source 上限、
直接确认方式的三动作完整引擎 Mock E2E，以及缺少明确批准时 CLI 在创建输出/网络资源前拒绝。
相关回归 160 passed；全仓结果见下方最终验收补记。
开发首次检查发现共享预算校验提取时缩进错误，已修复并重新通过相关测试；该失败收据保留在私有目录。
本轮不运行真实实验，全部网络测试由离线审计钩子拦截。

最终验收补记：全仓 **1954 passed，0 failed / skipped**，耗时 346.01 秒；compileall、
`git diff --check` 通过。3003 个历史文件 SHA-256 全部匹配；受测源码与回归开始后保存的字节摘要一致。
本轮真实 SSH/HTTP/Qwen/GPU/vLLM/Docker 操作均为 0，生产用户 Ledger 未创建。
完整机器可读状态见 `docs/phase2/audits/live_experiment_launch/user_confirmation_acceptance.json`，
原五份 JSON 和历史 Run 未修改。新增实现、专项测试、该验收 JSON 及本报告修订按仓库授权提交推送。

实际全仓测试命令（目录为上文私有审计目录）：

```bash
PYTHONPATH=. OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 LOKY_MAX_CPU_COUNT=1 \
  OFFLINE_RECEIPT=user_confirmation_full.json .venv/bin/python -B \
  runs/phase2_live_launch/user_confirmation_20261203_211230/offline_tests.py -q --tb=short --basetemp=runs/phase2_live_launch/user_confirmation_20261203_211230/full_fixtures
.venv/bin/python -m compileall -q src scripts tests
git diff --check
```

**停止点：READY_FOR_EXPLICIT_B0_USER_APPROVAL。真实 B0/B1 未执行，B2 不可申请。**

---

## 原独立签名方案交付快照（执行方式已由上述修订替代）

以下内容保留上一提交的验收事实和原方案说明；其中独立 Operator 安装/签署操作不再是当前直接确认方式的前置条件。

**原离线启动工程验收：PASS。原真实实验启动：BLOCKED，等待独立 Operator 操作及分阶段批准。**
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
