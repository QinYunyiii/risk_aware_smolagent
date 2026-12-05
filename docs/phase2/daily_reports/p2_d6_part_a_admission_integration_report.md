# P2-D6 Part A — 最小多候选生产准入接线与离线验收

日期：2026-12-05，Asia/Shanghai。基线：`655be09ca81e6f267ed8299af20b34662fb12c62`，main 起始干净。

**Status: PASS — 仅 Part A 离线工程验收。**
**真实 B0/B1/B2 本轮均未获批、未执行；没有进入 Part B/C。**

## Objectives

将已通过单 CP 真实工程 Pilot 的准入路径扩展到原冻结12候选、27适用动作、9 RETRY NA。
只扩展授权/选择/薄编排，不新建 Agent、工具、Restore、Safety、Replay、Verifier 或 TLS 执行器。
机器验收见 [p2_d6_part_a_admission_acceptance_v1.json](../audits/p2_d6_part_a_admission_acceptance_v1.json)。

## Local Environment Work

已读 AGENTS、PROJECT_GUIDE、README、最近旧日报、P2-D6准备报告、冻结计划及下一阶段Prompt。
复用历史 Train/特征和恢复结论，不运行95样本审计、96 CP恢复审计、模型比较或新任务采集。
仅对12个冻结候选读取绑定/源预算；测试中的恢复执行属于明确标注的 Mock 工程Fixture。

原候选 Manifest SHA-256：
`de5acfa60be5c660cf693b3aa1f047fc6bb3f26fd8d55858484fa720dd15cad5`。
原执行计划 SHA-256：
`0f4c1d78df818fa4ce5ba67996cfc5123093b33d4e37956786db2987ea98e30f`。
两者保持原样；计划仍是 PROPOSED_NOT_APPROVED / execute=false。

## Work Completed：实际生产调用链

```text
单独明确的未来 B2 批准（本轮没有）
  → make_batch_approval / open_batch_user_session
  → 原 User Ledger 消费父引用和唯一 Run ID
  → 固定 Manifest 顺序，逐 CP 新鲜身份/B0/预算检查
  → 原 AuthorizationSession（单次子批准）及生产 Session 登记
  → 原 LiveProductionAdapter
  → 原 run_live_branch → _run_checkpoint_engine
  → 原 Restore / 六 Hash / ActionInputContract / Safety / Replay
  → resume(stream=True) 终止 → 原 Verifier
  → 核对已知成本、关闭 Client/CP Session → 下一固定 CP
```

薄编排中的循环经过正式父/子准入及原 Adapter，不直接调用底层引擎绕过授权。
没有新建第二套 Agent 执行器、Nonce 数据库/表、参考规划器、故障适配器或研究协议。

### 1. 精确范围与兼容性

- 原12候选、顺序、CP ID、TaskSpec、Verifier、Catalog、工具和生成配置不变。
- worker-0：02/03/05/08/10，五CP、12分支；worker-1：其余七CP、15分支。
- C12、RP12、RT3；04–12的RT保留9份NA/null收据，不创建RT分支、不执行其Restore或工具。
- 每CP按C→RP→RT（仅适用项），同时在Session与生产登记中检查顺序和单次性。
- 旧B0/B1接口和签名验证继续保留，旧B1仍只限01/worker-1/三动作。
- 用户直接确认方式继续沿用，不要求新建独立密钥/管理员环境，也不称其为独立签名。

### 2. 父批准、逐CP批准与持久防重放

新增scope：`GATE_B2_FROZEN_PILOT_BATCH`、`GATE_B2_FROZEN_CHECKPOINT`。
父批准绑定当前干净Commit、原Manifest/计划Hash、12个完整合同、原Worker/Endpoint、生成Hash、
TaskSpec/Verifier/CP inventory Hash、精确累计额度、Run ID、批准引用和有限有效期。
原输入合同/提示的实现由最终Commit及原Runner的冻结内容校验共同固定。

生产工厂没有可从YAML指定的Verifier、Ledger、公钥或任意候选；默认不批准。
CLI确认参数只能记录已有的明确聊天授权，不能代替授权；本地账户信任边界与原用户确认模式一致。

复用原claims表：父引用、Run ID、每个已开始CP分别持久消费。
同引用改变日期不能重用，另换引用不能重用同Run，已开始CP不能重新进入。
进程中断后父引用仍已消费，本实现**不自动恢复批次、不续期、不生成新Nonce重试**。
若Run重复导致第二个claim失败，已消费父引用不回滚；保持fail-closed，不隐式修复存储。

子批准只在父范围内生成，绑定一个CP及其原适用动作。有效期最多3600秒，且不晚于父过期时间；
墙钟不超过该CP原额度与父剩余时间。只允许一个活动CP。
子Session每个请求/结算都会重新检查父状态；预算或Provider异常会使父批次一并失败。
子Session和父批次关闭后不能继续发送请求或重开同动作。

### 3. 累计预算：整CP预留，已知成本归还差额

CP开始前先预留其全部适用分支的原始上界：请求、Prompt、Completion、联合Tokens、工具、
顺序Wall及Provider wall资源代理。额度不足时在创建任何分支之前停止。
每个分支仍由原Runtime/RecordingModel/Adapter强制源预算，没有给RETRY/REPLAN额外额度。

| 批次最大上界 | 值 |
| --- | ---: |
| 分支 | 27 |
| 模型请求/对应网络请求 | 243 |
| Prompt分量 | 1299770 |
| Completion分量 | 248832 |
| Prompt+Completion联合 | 1299770 |
| 工具调用 | 297 |
| 顺序分支Wall / Provider wall代理 | 24255.12668404577秒 |

分量不能相加。CP完整结束后才将实际请求/Usage/工具/时间与预留及原Session收据对齐，
归还已知差额，仅供尚未执行且已经获批的固定CP使用，不能新增动作或扩样。
授权可降低总额度，但整CP保守预留可能提前拒绝，不能为了跑完改预算。
成本未知、审计不完整、身份/源变化或清理异常保留整CP预留并停批；不把预留值冒充实测Usage。
请求失败的未知Prompt/Completion在分支结果中为null，授权最坏计费单列保留。
全局单调墙钟另受父额度约束，不能通过CP间等待或子Session重新计时获得额外总时间。

普通可信任务失败继续原配对顺序；NA/Veto/基础设施删失保持不同状态，不能填成y=0。
原Safety Veto语义保留；安全保护失效、源完整性或预算审计异常立即停批。
SDK重试仍为0，控制器RT最多一次，模型自主重复由原工具日志单独计数。

### 4. Worker-0入口与服务身份

原B0直接确认工厂现允许两个固定代表：01/worker-1/8001和02/worker-0/8000。
每份批准仍仅一次GET、30秒、零生成；不是B2批准，也不扩大旧Operator B0默认范围。
旧CLI新增受限 `--candidate-id`：02只能用于B0或本地身份收据准备，不能进入B1。
同Worker的服务级B0收据在原有效期内可供其CP准入核验，动作批准仍逐CP独立。

本地身份验证/收据准备支持明确Worker参数，默认Worker-1兼容旧接口。
B2强制严格版本检查，不继承旧单CP Engineering Pilot的UNKNOWN例外。
已为只读采集脚本增加 `--worker-id worker-0|worker-1`，默认仍Worker-1；仅选择已审计部署目录中的
worker-0.json / worker-1.json，保持原字段/版本逻辑、容器、UID、所有权、监听与进程核验。
路径根据本地已有部署报告和owned_launch_program.py的实际写入逻辑确认，不猜远端新路径。
本轮没有执行该远端采集程序，没有解决或伪造实际vLLM版本。

### 5. 默认离线的批次CLI

`scripts/run_frozen_pilot_batch.py`默认仅导出未批准计划；不读取API Key、不请求B0、不创建授权Ledger。
实际B2分支要求单独明确批准、确认参数、唯一Run、完整预算及预先取得的本地身份/B0证据。
它不调用SSH、不采集身份、不自动刷新B0或创建Tunnel；身份过期直接停止。
MockTransport只在Python测试入口显式注入，CLI没有Mock开关或备用Worker选项。
输出目录独占创建且0700；失败也不能写入已有Run。原始控制字段/响应/SQLite只在私有目录。

## Files Changed / 差异范围

| 文件 | 变化 |
| --- | --- |
| frozen_batch_admission.py（新增） | 固定合同、父批准、单CP工厂、整CP预留与持久防重放 |
| frozen_batch_launch.py（新增） | 经生产准入调用原引擎的薄编排、NA/成本/失败收据 |
| live_gate_authorization.py | 原Session支持受控子scope；Ledger复用原claim逻辑；失败向父传播 |
| live_pilot_admission.py | 批次子Session登记，兼容两/三动作，保留旧B1默认值 |
| trusted_operator_verifier.py | 直接确认路径可显式允许02的B0；Operator默认不变 |
| user_confirmed_admission.py | 两Worker身份参数及严格/旧工程版本策略的显式区分 |
| server_identity_attestation.py | Worker参数化，默认Worker-1，严格版本默认不变 |
| run_live_pilot.py | B0代表候选受限选择，B1仍01 |
| collect_worker1_identity.py | 只读生产者按既有两份部署收据选择Worker，原版本识别逻辑不变 |
| run_frozen_pilot_batch.py（新增） | 默认离线计划、独立B2批准门禁及唯一输出 |
| test_frozen_batch_admission.py / test_frozen_batch_launch.py（新增） | 73项专项与Mock E2E |
| 本报告 / 机器验收（新增） | 差异、结果、权限与后续预检提案 |

核心文件均位于src/risk_agent/intervention/，脚本位于scripts/，测试位于tests/。
没有修改原model_backed_runner/actions/safety、LiveProductionAdapter传输、Checkpoint/Restore、
RetrySafetyEvaluator、ReplayGuard、Verifier、冻结YAML、任务/故障/Prompt、Split、标签或历史Run。

## Commands and Tests

私有证据目录：`runs/phase2_p2_d6_part_a/part_a_20261205_151303/`。
最终实际命令（W仅是本地测试目录）：

```bash
W=runs/phase2_p2_d6_part_a/part_a_20261205_151303
env PYTHONPATH=.:src OFFLINE_RECEIPT="$W/final_delivery_tests.json" \
  OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 LOKY_MAX_CPU_COUNT=1 \
  .venv/bin/python -B "$W/offline_tests.py" -q \
  tests/test_frozen_batch_admission.py tests/test_frozen_batch_launch.py \
  tests/test_live_gate_authorization.py tests/test_live_production_adapter.py \
  tests/test_user_confirmed_admission.py tests/test_live_experiment_launch.py \
  tests/test_trusted_operator_verifier.py tests/test_b0_operator_nonce_ledger.py \
  tests/test_live_pilot_admission.py tests/test_b0_signed_preflight.py tests/test_live_preflight.py \
  tests/test_model_backed_intervention.py tests/test_model_backed_safety.py \
  tests/test_model_backed_branch_isolation.py --tb=short --basetemp="$W/final_delivery_fixtures"
env PYTHONPYCACHEPREFIX="$W/compile_cache" .venv/bin/python -m compileall -q src scripts tests
git diff --check
git diff --cached --check
```

## Test Results

- **357 passed，0 failed，0 skipped；61.50秒。** 包含73项新增、284项既有回归。
- 完整Mock批次：12 CP / 27分支 / 9 NA，两个源Worker正确绑定；27份六Hash与首次输入合同通过；
  Workspace和SQLite inode独立，全部Source不变、Client关闭、12子Session完成、父无失败且关闭。
- Mock Provider 102次、合成Usage 6528+2448=8976 Tokens、本地隔离Fixture工具78次、控制器RT3次。
  27个合成Verifier正例仅说明工程链路；没有真实Qwen结局，不是研究Rescue/Harm或训练数据。
- 覆盖候选/CP/动作/Worker/生成参数越界、两动作CP的RT拒绝、父/Run/子Nonce重放、额度篡改/超额、
  异常Usage、过期/时钟回拨、未知版本、源变化、清理失败、普通失败后配对继续及未授权CLI早退。
- Parent/child factory、原SDK/RecordingModel/Agent/工具/Verifier均参与完整E2E，不只测试计数器。
- compileall及diff检查通过；最终敏感扫描结果与交付文件Hash在私有delivery_receipt.json记录。
- 未跑全仓测试：本次选取准入、原Adapter、签名/Ledger、B0/B1、原Agent/Safety/隔离相关回归；
  不重复无关历史特征、95样本或96 CP恢复审计。

开发中保留的失败：合同列表误用对象专用JSON读取器，已修正；负例须捕获原BaseException型输入违约；
一条测试命令误填不存在文件，未收集测试；离线拦截器最初拒绝未授权CLI的本地子进程，
已加只限该拒绝路径且继承网络拦截的子进程入口；runpy执行CLI泄漏umask到后续测试，
已由测试Fixture恢复进程状态，7项隔离复验通过。没有修改生产安装器来迁就Fixture。
上述日志未覆盖，最终以final_delivery_tests.log/json为准。

## Historical Integrity / 资源审计

起始1125份保护记录中，仅7份本任务源码按预期改变；其余**1118份字节SHA-256匹配**。
包括历史CP、原计划/候选、原协议/预算及真实User Ledger与storage marker，均未修改。
新增生产代码和测试的受验字节Hash在机器验收中登记，不提交私有原始产物或授权Nonce。

真实实验SSH、HTTP、TLS握手、Qwen、GPU/vLLM/Docker操作均为0；没有新Source attempts。
网络审计钩子阻断了依赖IPv6能力探针的一次socket.bind和一次uname子进程探针；未建立监听或发请求。
旧CLI拒绝测试的子进程也继承网络禁止钩子；Mock SDK交互与真实HTTP请求分开计数。
只有测试自有Client/文件/SQLite；未创建/关闭真实Tunnel，未影响既有服务，无远端资源需释放。
GitHub交付依AGENTS.md第15节单独授权，与实验网络操作分别记账。

## Remaining Work：Part B预检提案，未批准、未执行

当前真实身份仍不新鲜；最近真实证据中的vLLM版本UNKNOWN没有被本轮Fake结果改变。
Part A代码PASS不能启动任何真实请求，也不能继承旧B0/B1授权。

为复用单Worker原始stdout与现有身份收据格式，建议下一次**单独审核**的精确范围：

| 后续提案 | 次数/上限 |
| --- | --- |
| 只读SSH | 每Worker一次，共2连接/2命令；各自connect 15秒、命令120秒、零重试 |
| 身份/权重/证书元数据 | 两个原部署记录；7文件Hash每Worker，约32 GB总只读磁盘I/O |
| 现有采集器只读GPU身份查询 | 共2次nvidia-smi单GPU查询；修改/分配/启停为0 |
| GET /v1/models | 每Endpoint最多一次，共2，均30秒、TLS/hostname开启、零生成 |
| 新Tunnel、Completion、Agent/Source、vLLM变更 | 全部0 |

这是相对旧Prompt“一次SSH”建议的**待批准次数细化，不是本轮获得了两次SSH权限**。
双Worker在一个SSH中返回组合stdout也可能实现，但需先验证逐Worker证据与完整stdout的绑定；
本轮没有新建组合Metadata封装或伪称拆分后的Hash是整份原始stdout。
任一身份/版本前置失败立即停止，不继续另一Worker、GET或生成，不自动重试。

版本最小只读取证计划：绑定/proc/PID/exe、实际解释器Python minor、purelib、vllm模块来源、
对应dist-info/METADATA及文件时间/Hash与进程启动身份；必要时读静态version/RECORD文件。
不导入vllm、不加载模型、不pip、不删除安装、不写远端、不重启，不任选两个METADATA之一。
现inspect_vllm_metadata仍保留原规则；如果只读证据无法唯一确认版本，保持UNKNOWN并停止。
不得把额外取证提案、历史文档的版本文字或Fixture中的offline-vllm当作当前正式版本证明。

B0/身份在未来B2各CP开始前分别受原3600/600秒新鲜度约束；过期不自动重采。
即使Part B成功，也必须再次明确批准最终Commit、12/27范围、实际总额度和有效期才能启动B2。
12 CP / 8个旧Train模板的研究资格限制继续保留；不自动升级独立Test、不训练模型、不启动48次扩充。

## Git Commit / 停止点

仅交付本任务7份修改源码、5份新增源码/测试和两份脱敏报告/验收。
验收后依AGENTS.md第15节commit并push；最终SHA和结果见Git历史及私有delivery_receipt.json。
历史冻结计划、日报、真实Run和真实批准均不覆盖。完成本次交付后停止，等待审核，不进入Part B/C。
