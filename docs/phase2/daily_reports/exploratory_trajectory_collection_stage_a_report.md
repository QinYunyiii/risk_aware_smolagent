# Exploratory 48-task trajectory collection — Stage A Report

日期：2026-12-06。**Status: PASS（仅离线实现与验收）**。
真实采集尚未授权；本轮真实 Source attempts、SSH、HTTP、TLS、Qwen、GPU/vLLM 操作均为 0。
GitHub 交付连接与实验网络统计分开。

## Objectives

复用保存的 48 个 Train 实例、24 个模板，补齐 Source → Checkpoint → CONTINUE，
引入独立版本的公开多点采样和整批硬预算。保留原三动作 Runner、TaskSpec、Prompt、
Verifier、Fault Fixture、Checkpoint v2、原 Train95 与 Split；不训练模型或执行干预。

## Local Environment Work

基线 main / `9d8e7186ba7ccb17170ac730f3a2f8a1fbdb0bfb`，开始工作区干净。
完整阅读仓库规范、长期指南、README、历史日报并检查实际调用链。
本地只使用既有 Python 环境、文件和 SQLite 工具，不需要 Docker 或远端服务。
复用 saved-case loader；没有重生成任务或重复旧 95 特征/语义审计、96 CP Restore 审计。

## Remote Environment Work

无。未连接服务器、未创建 Tunnel、未查询 GPU、未请求模型列表或 Completion。
生产 NonceLedger 只读核对，28 条原记录保留，新增生产授权记录 0。

## Work Completed

### 生产接线与公开采样

- 新 Cohort `exploratory_expansion48_v2`，每任务独立 Session，原 Worker 绑定，按原 slot 顺序串行。
- 四个触发：首个合格点、首次真实工具公开错误、第三个完成的工具批次、首次重复/明确 no-progress。
  同边界合并原因，每任务最多四 CP；解析失败不计工具批次，终止/预算状态不补采。
- Source 在 CP0 停止，独立 Restore 一次，真实生产路径调用原 `resume(stream=True)` 到终止及 Verifier。
  晚期 CP 共享同一自然后缀，明确 `observed_reference_suffix`，没有独立续跑或额外模型预算。
- 每个 CP 独立本地 Restore/零发送输入拦截，核对六 Hash、工具游标、故障、Runtime、隔离 SQLite；
  对照参考路径实际下一输入。缺实际请求时保留 UNKNOWN/null，不伪造匹配。
- 原 18 特征使用累计 Source + CONTINUE 前缀；特征先冻结，终止后写独立 label_join。
  公开采样器不接收 hidden fault/expected/reference/未来 Verifier。
- 一次性投影真实 Source 已观测 attempted 计数，使恢复后的累计计数满足旧捕获不变量；
  executed_calls、请求数组和预算不增加。记录 `restored_counter_projection.json`。
- 复用既有 BudgetBoundaryAgent，只补记预算在解析前阻止工具执行的 Parsing Outcome；
  第 11 次请求测试证明没有额外 SDK 发送，普通预算终止保持原 OutcomeEvaluator 语义。

### 准入、安全与资源

新增有限作用域 `GATE_EXPANSION_TASK_SOURCE_CONTINUE`，一个任务、四个预声明 CP ID、
仅主 CP 一次 CONTINUE。旧单 CP 授权默认不变。
使用原持久 NonceLedger + DurableQuota；父批次/Run/任务一次性消费，任务执行前预留整个原上限。
Source/C 同一任务时钟，预检另有有限预算，未知执行保留最坏预留且停止。
生产模式强制本批次真实 Preflight producer 和封存的 SSH/B0 证明；旧 B2 或 Fake 不能授权新批次。
复用原 LiveProductionAdapter 的 SDK、TLS/Peer、鉴权、零重试、Usage 和资源所有权路径。
只为封存的 Source Agent 开放 NORMAL recorder，校验目标、准备消息、固定 Schema 与系统 Prompt；
旧 Adapter 和 C 仍要求 VERIFIED 输入。Source 客户端释放异常会在 C 前停止。

FormalContinueRunner 的原循环通过实例级工具工厂接入观察器；不复制第二套执行循环，
不使用全局 monkeypatch。Verifier 和其报告 Hash 指向原 ExpansionVerifier。
SafetyGuard、ReplayGuard 保留；正常可验证任务失败继续，NA/Veto/删失分别记录，
授权/身份/安全执行/预算超限/数据完整性/资源释放异常停批并保存证据。

### 一次整批预算

从原扩充设计 frozen_runtime.limits 推导，读取原 SHA 绑定 TaskSpec 和 Fixture，未从 B2 消耗放大。

| 上限 | 每任务 Source + C | 全批 |
|---|---:|---:|
| 模型请求 | 10 | 480 |
| Prompt Tokens | 50,000 | 2,400,000 |
| Completion Tokens | 10,240 | 491,520 |
| Joint Tokens | 50,000 | 2,400,000 |
| 工具尝试 | 12 | 576 |
| Task wall / Provider wall 秒 | 900 / 900 | 43,200 / 43,200 |
| Checkpoint | ≤4 | ≤192 |

Prompt/Completion 分量上限不能相加获得额外 Joint 预算。
Worker0/1 各 24 任务，每领域各 6；模型 Qwen/Qwen3-8B、版本、Prompt、Seed、Temperature、
1024 Completion、8192 Context 和每请求最多 120 秒均不变。
最多 50 次只读 SSH + 50 次认证 GET（初始双 Worker + 48 个任务边界的必要新鲜度检查），
分别 120/30 秒，合计预检上限 7500 秒；全批壁钟 50,700 秒（14 小时 5 分）。
不重试、不切换 Worker、不新建/重启 vLLM、不修改 GPU。
最坏权重校验约 800GB 逻辑只读磁盘读取，需纳入一次整批真实授权。
身份/权重/TLS 必须通过，vLLM UNKNOWN 只允许 Engineering/Exploratory，研究资格保持 false。

## Files Changed

新增采样协议、配置、冻结 Manifest、CLI、9 个 collection 模块及 3 个专项测试文件。
原跟踪文件仅 README、LiveGateAuthorization、LiveProductionAdapter 有修改；
后两者分别增加显式新 Scope 和默认仍为 VERIFIED 的 Recorder 判定 Hook。
原三动作 Runner、Checkpoint v2、原故障实现、18 特征提取器、历史协议和任务均未修改。

## Artifacts Generated

- 协议：`docs/phase2/exploratory_trajectory_sampling_v2.md`
- 配置：`configs/exploratory_trajectory_sampling_v2.yaml`
- 冻结 Manifest：`docs/phase2/audits/exploratory_trajectory_manifest_v2.json`
- Manifest SHA-256：`76791b6d7467ea5a7a001656dde04ce5ebd8995cac460a6d6f5f18d1012ddc8f`
- 离线收据：`docs/phase2/audits/exploratory_trajectory_offline_acceptance_v2.json`
- 私有离线证据：`runs/phase2_exploratory_preparation/offline_20261206_001`
- 完整 Fake E2E：`pytest_accepted_new/expansion480/collection/`，含轨迹、CP、Feature、标签、
  Provider/Wire Audit、Restore Probe、质量报告、候选预算和统一 Manifest。

### Fixture 结果（不是新增真实实验数据）

48 Source attempts / 24 模板；四领域各 12；双 Worker 各 24。
48 次独立主 CP CONTINUE，139 CP，其中 91 个共享后缀。
Step 分布：1=48、2=13、3=48、4=30；38 个 CP 有公开工具错误。
240 Mock SDK 发送、240 Provider Response、240 Parsing Outcome；139 零发送 Probe，834 项六 Hash 检查，
实际下一输入全部匹配，Source 状态和 CP 不变，全部本次资源释放。

Fake Provider 只根据公开目标、Schema 和消息生成工程响应，不使用 expected/reference/hidden fault；
它刻意不解题，48 个可验证失败都是受控 Fixture 结果，不能解释为真实 Qwen 失败率。
计划 F0/F1/F2/F3/F4/F5/F6 = 15/7/7/7/1/8/3；实际注入事件 =
`{"F1_TIMEOUT": 7, "F2_API_503": 7, "F3_INVALID_ARGUMENT": 5, "F4_STALE_OBSERVATION": 1, "F5_REPEATED_ACTION": 8, "F6_PARTIAL_FAILURE": 3}`。
F6 三种提交知识状态各有覆盖：`{"committed": 1, "not_committed": 1, "unknown": 1}`。
两例 F3 的目标 filter_data 未由本 Fixture 调用，保留未触发事实，不换任务或篡改 Fixture。

## Commands and Tests

实际命令和原始日志保存在私有证据目录。

```bash
.venv/bin/python scripts/freeze_exploratory_trajectory.py
.venv/bin/python scripts/run_exploratory_trajectory_collection.py --mode plan
OFFLINE_RECEIPT=runs/phase2_exploratory_preparation/offline_20261206_001/accepted_new_receipt.json \
.venv/bin/python runs/phase2_exploratory_preparation/offline_20261206_001/offline_tests.py \
  tests/test_exploratory_trajectory.py tests/test_exploratory_admission.py \
  tests/test_exploratory_preflight.py -xq \
  --basetemp=runs/phase2_exploratory_preparation/offline_20261206_001/pytest_accepted_new
# 21 文件既有回归命令及其日志：final_regression.log / final_regression_receipt.json
# 最后三项补验：regression_remaining.log / regression_remaining_receipt.json
.venv/bin/python -m compileall -q src scripts tests
git diff --check
```

## Test Results

- 新增测试：35 passed、0 failed、0 skipped。
- 既有相关回归：704 个不同用例通过，分段为 701 + 3；不是全仓测试声明。
  首轮最后一项 CLI 拒绝测试被测试保护器拦截，后两项因 -x 未运行；
  限定允许该无授权拒绝路径后，三项补验通过。没有为此放开子进程网络或 SSH。
- 合计 739 个不同测试用例覆盖；compileall、diff 检查通过。
- 23 个本任务交付文件敏感信息扫描通过，0 命中；runs、密钥、证书和模型不入 Git。
- 专项覆盖：四触发/合并/解析/终止/四 CP、观察器输入透明性、累计特征、标签盲选、
  双 Worker/候选/动作越界、晚期 CP 独立 rollout 拒绝、Nonce 重放、联合预算、工具上限、
  第 11 请求、任务/批次壁钟、错误 Usage、异常停批、零发送 Restore、TLS Peer 与资源释放。
- 测试网络 audit hook 始终开启，实际实验网络请求 0。
  第三方启动时的 socket.bind 与 uname 子进程尝试被拦截；本地 MockTransport 不产生网络连接。

## Acceptance Checklist

- [x] 保存的 48 TaskSpec/Verifier/Fault/预算复用，无重新生成。
- [x] 公开触发、同边界去重、最多四 CP、共享后缀语义版本化。
- [x] 原生产准入组件内新增有限 Source Scope，不能使用临时循环绕过授权。
- [x] Source 与 C 完整轨迹、六 Hash、输入合同、隔离恢复、累计预算和清理。
- [x] 四领域与 F0–F6 Fake E2E、F6 committed/not_committed/unknown。
- [x] 本批新 Scope 与旧 B2/旧单 CP/Fake Scope 分离。
- [x] 配对候选选择忽略后缀标签；新数据不自动训练或合入旧 Train95。
- [x] 历史文件与生产 Nonce 未变化，真实网络/模型采集未执行。

## Historical Evidence Integrity

原 642 跟踪文件中 639 未变化，3 个预期修改。
历史两批真实 Run 的 411 + 77 文件逐项匹配；42 份嵌套 Manifest 的 1310 项检查通过。
保存的扩充原始产物 481 文件匹配，48 TaskSpec 和原 Verifier/预算 Hash 通过。
生产 Nonce 28 条保持原样。没有重复 95 语义审计或 96 Restore 审计。
旧 Validation 汇总意外访问披露保留；本轮没有使用 Validation/Test 标签或重新选特征。

## Known Issues

真实采集为 0；离线 PASS 不证明当前远端服务可用，也不产生新的恢复率结论。
48 尝试不保证 48 有效 CP；最多 192 个 CP 仍不超过 48 任务/24 模板簇。
晚期共享后缀不是独立反事实，未来独立干预必须重新申请预算。
Fixture 有未触发目标，真实模型也可能不触发全部预置故障，质量报告必须按实际记录。
vLLM 版本 UNKNOWN 的研究资格限制仍保留。

## Remaining Work

仅待一次整批真实采集授权：引用最终交付 Commit、上述 Manifest 和硬预算，使用新 Run。
获准后自动串行执行 48 个任务，不逐任务审批。普通可验证失败继续，严重异常停批。
真实采集后输出质量报告和按公开状态选择的下一轮配对候选及预算；不直接执行 RETRY/REPLAN。
后续按模板/任务分组划分，同任务所有 CP/动作同组，保留独立评估边界。

简历结论：保留已有真实 B2 12 CP / 27 分支及其 Rescue/Harm=0 的事实。
本轮新增能力是公开多点 CP 与 48 任务有限授权生产链路；尚未新增真实故障状态或证明恢复率提升。

## Status: PASS

仅针对本轮离线实现、预算核算、Fixture E2E 和历史保护。不是真实采集或正式研究 Gate PASS。

## Git Commit

最终交付以包含本报告的 Git Commit 为准，最终回复给出 SHA 与 Push 结果。
私有 runs、原始轨迹/模型/密钥不入 Git。
