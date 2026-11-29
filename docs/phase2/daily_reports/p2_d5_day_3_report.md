# P2-D5 Day 3 — Task Validation & Model-backed Intervention Engine

日期：2026-11-29，Asia/Shanghai。

## Objectives

完成候选任务的离线渲染/Verifier/故障/Train-only 新颖性检查，并实现独立的
Checkpoint v2 三动作 Agent 引擎。全部模型输出均由 Fake Provider 模拟；不执行真实采集。

| Gate | 结果 | 解释 |
| --- | --- | --- |
| Stage A | PASS | 24 模板、48 个实际 TaskSpec；48/48 Verifier Fixture、48/48 故障 Fixture |
| Stage B | PASS — offline engineering | 真实 smolagents、工具、SQLite、Checkpoint/Restore、完整 resume 和 Verifier；最终 Runner 45 项通过 |
| P0 | PASS — 新 Runner 的离线覆盖范围 | F2 写安全、换 key/ID 绕过、F6 双维语义、RETRY Memory/预算与失败关断 |
| Overall | CONDITIONAL PASS | 不代表真实 Qwen 已验收、正式协议已批准或统计功效充分 |
| Day 4 | 工程前提有条件具备 | 仍须冻结无标签 Pilot 样本、审核真实客户端准入/绑定，再取得单独执行授权 |

## Initial State and Reading

初始 HEAD：`d75463d9101af45971cb078a0f5be21da46153a8`，分支 `main`，工作区干净。
已阅读 AGENTS.md、PROJECT_GUIDE.md、README.md、最近日报及用户任务要求。
核对 Day 1 审计、Day 2 协议/YAML/Manifest、Checkpoint Protocol、正式生产者说明、
原 Safety/Applicability/Intervention/Scenario/FormalContinue，以及实际 Agent/Recorder/
Capture/Restore/工具/故障/Verifier 实现。未据文件名或口头总结推断支持能力。

Day 1 意外接触已发布 Validation 汇总的披露继续保留，不能声称从未访问过 Validation。
本日早期查看共享 Catalog 文件头时，另接触了少量非 Train 模板参数定义片段；没有打开
Validation/Test 的结果/标签文件用于设计。正式新颖性视图改为只读取 Hash 绑定的真实
Train Source 公开目标和无标签 ID/Split 注册表；未用非 Train 内容调整任务。
全仓旧测试还会运行自己的合成 Split Fixture，这不作为新任务的研究设计依据。

## Local Environment Work

本日仅新增独立模块、测试、任务校验脚本及审计报告。旧源码、旧 Schema、旧故障适配器、
旧 SafetyEvaluator、旧 Verifier、冻结配置、正式 Train/Validation/Test、历史标签和模型均未改动。

私有证据目录：

`runs/phase2_p2_d5_day3_offline/p2_d5_day3_20261129_ddd47bf1/`

该目录是离线工程证据，不是正式 Run，也不是 48 次真实 Source 采集。
保留中间开发失败、收集中断及最终验收产物；不覆盖历史 Run。
最终证据以 `stage_a_final/` 和 `runner_audit_fixtures/` 为准。

## Remote Environment Work

实验室 SSH、Tunnel、远端命令、HTTP、TLS、Qwen、GPU、vLLM、Docker 操作均为 **0**。
没有读取真实 API Key、CA 内容或远端状态，没有远端资源需要释放。
离线审计钩子在导入依赖时阻断了标准库/urllib 的一次本地 IPv6 能力 `socket.bind` 探针；
不能将它写成真实连接成功，也不能隐瞒该被阻断事件。无实际网络请求发生。
验收后的 GitHub Commit/Push 属于用户明确授权的代码交付，单独记账。

## Work Completed

### Stage A：48 个真实任务与独立 Verifier

`ExpansionCase` 外层记录新 cohort、Train、离线用途和资格状态；内部仍是旧 TaskSpec
支持的 `day7_catalog` 兼容序列化角色，不修改旧 allowlist，也不把新任务混入旧 Catalog。
48 个 TaskSpec 有实际文件/CSV/订单/库存、公开 Prompt、参考工具依赖、私有 Expected 和故障配置。
Task/Template ID 与无标签注册表核对；实例和 Fault Seed 来自 Day 2 候选槽位。

| Domain | F0 | F1 | F2 | F3 | F4 | F5 | F6 | 总数 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Data | 4 | 2 | 2 | 2 | 0 | 2 | 0 | 12 |
| File | 4 | 2 | 2 | 2 | 0 | 2 | 0 | 12 |
| Logic | 4 | 2 | 2 | 2 | 0 | 2 | 0 | 12 |
| API | 3 | 1 | 1 | 1 | 1 | 2 | 3 | 12 |
| 总数 | 15 | 7 | 7 | 7 | 1 | 8 | 3 | 48 |

参考路径使用真实 TaskEnvironment/TaskToolRegistry/本地工具，答案组合器只在离线 evaluator 中。
Expected 独立地从原始 Fixture/数学目标构造；参考结果则从实际工具返回值归约，避免直接
返回 Expected 冒充执行。Runner 不导入参考答案组合器，也不读 reference_steps 规划。

独立 `intervention-expansion-verifier-v1` 在旧 Verifier 外增加：精确有类型的 JSON 结果、
完整订单/库存状态、幂等记录数及业务 Hash、文件内容与路径集合检查。
布尔值不能当数字，额外字段/记录不能静默放过，空条件不能 PASS。
每个任务验证正确结果、错误结果、缺字段、null、空对象及非法额外订单：共 **288 个检查项**。
48 个正例通过，240 个负例被拒绝；另有六个类型/边界专项用例。

F0 无人工故障；F1/F2 为实际工具 Timeout/503，底层调用未执行；F3 同参持续拒绝且
工具层存在公开合法替代；F4 实际 stale_result 与新鲜记录不同；F5 正式可见 no-progress
不调用底层只读工具；F6 检查 SQLite 状态/版本和幂等记录变化。
另执行合法非目标调用，记录真实未触发状态，不强制改成 F0。
参考路径和 Fault Fixture 不证明 Qwen 一定选择目标工具或一定在首次捕获前触发故障。

### Train-only 新颖性审查

从两个 Hash 绑定的真实 Train Source 中投影 48 个旧模板、96 个公开目标；不打开 outcome/
risk/release 标签文件。逐模板记录对比的旧 Train ID、公开目标 Hash 和新增目标要求。
24 项均完成有界审查，无 REVIEW_REQUIRED：跨源聚合/条件连接、交叉文档证据、分支计算、
多实体状态和非干扰要求等，不仅替换 ID/数字。详细理由见逐模板 JSON。

这是相对于已审查旧 Train 目标及生成器家族的人工语义判断，不能自动证明任意语义
等价关系不存在，也不能宣称 24 个新模板彼此统计独立。

### Stage B：三动作共享同一个执行引擎

流程：验证/独立 Restore → 重建同版本 Agent/Recorder/工具/Fault Adapter → 六 Hash →
动作适用性和安全检查 → 注册输入差异 → RecordingModel 精确合同 →
`resume(stream=True)` 到终止 → 同一 Verifier。

CONTINUE 不插入指令，首次模型输入 Hash 等于原 Checkpoint。
REPLAN 仅追加 Day 2 冻结的一个 TaskStep 指令；Python 不提供替代计划或额外免费模型请求。
Fake Provider 模拟规划输出，真实 Agent 执行工具并写入真实 Observation。
输入合同先校验原 Memory 前缀和目标，再只允许一次注册的类型化 suffix；同时检查 step、
tool/model/token 计数和预算上限差异。之后 RecordingModel 仍做精确校验，未关闭或绕过。

四类输入 Hash 分别记录 baseline、干预指令、注册动作 delta、实际首次请求。
不适用/预执行 Veto 没有模型请求时 actual Hash 为 null，而非伪造请求匹配证据。
首次请求之后仍保留模型身份、Schema、推理参数和累计预算门禁。
旧版/新版两个 Agent FQN 与两个 Recorder FQN 的四个组合都有合成 Checkpoint 回归；
旧 Recorder 通过实例方法绑定保留原 FQN，补充相同的共享 wall/context 上限，不改旧类。
Verifier 实现内容 Hash 也与 Checkpoint 的身份配置核对。

当前公开准入只接受明确的 OfflineExecutionConfig 和 OfflineScriptedModel。
底层 Agent/Recorder 引擎使用模型接口，Fake 没有替代 Runner；本日没有提供可直接打开
真实/正式执行的开关。真实 API 客户端、版本、零重试、鉴权/TLS 与旧真实 Checkpoint 的
绑定尚须 Day 4 前单独审核，不能把四个合成兼容测试写成真实 Qwen 恢复成功。

### P0：写操作安全

新 ActionSafetyGuard 与旧 RetrySafetyEvaluator/ReplayGuard 组合，旧规则行为未修改。
RETRY 只接受最近、唯一、公开 Timeout/工具 503 失败调用，内部再检查真实 History 与
Fault Event 的工具名、每工具调用序号、参数 Hash、未开始/未提交证据以及旧 Safety 允许。
写入还要求已注册工具、完整有类型参数、合法有界 key、合法当前状态/转换、无冲突副作用。

业务 Hash 采用 API 工具的 `order_id/expected_status/new_status` 规范化定义，与 key 和 Call ID
分离。已提交、UNKNOWN、缺失/不一致证据都不能更换 key/ID 重放；同 key 不同业务拒绝。
Memory 中的历史写与 Runtime 执行历史必须唯一对齐。整个批次在任何副作用之前检查，
冲突批次不会先执行第一笔。合法的另一业务操作可以执行。
安全 Veto 通过专用 BaseException 退出 Agent 循环，不被普通 Tool Error 恢复逻辑吞掉。
Provider 已返回的 Veto 请求仍保存原始响应和 parsing success，注明执行前 Veto；不再请求模型。

当前规则有意保守：对同一历史失败写更换 key 也拒绝，即使某些已知未提交的 REPLAN
在工具层可能安全。特别是 API F3 的工具层替代路径不等于新 Action Guard 必然放行。
该情况记录 Safety Veto/null，不当作模型失败或 y=0；未来若要支持这类修正，须单独审查
适用条件和安全证据，本日不为增加可用样本放松门禁。

### P0：F6 真值与知识

| 历史子类型 | SQLite 物理真值 | 内部证据/知识 | 新审计别名 |
| --- | --- | --- | --- |
| committed | COMMITTED | CONFIRMED_COMMITTED | committed |
| not_committed | NOT_COMMITTED | CONFIRMED_NOT_COMMITTED | not_committed |
| unknown | COMMITTED | UNKNOWN | ack_unknown_after_commit |

原 FaultType/FaultInjector/公开错误不变。原始 receipt 和数据库检查支持上述区分。
隐藏子类型和物理真值仅进入内部安全/离线审计，不进入模型消息。
这三种公开 F6 错误均不符合本轮 Timeout/503 RETRY 适用性，RETRY 为 NA；
REPLAN 尝试盲目重复同笔写则由安全门禁阻断，包括 not_committed 换 key 的保守拒绝。

### P0：RETRY Memory、预算与审计失败

控制器调用真实 `agent.process_tool_calls()`，不额外请求 Provider。
使用原工具/原参数、新 Call/Attempt ID，形成真实类型化 ActionStep，正常 finalize/append，
再同步 Runtime.agent_memory。未直接改 Memory JSON。
一次 RETRY 的剩余 Step 从 n 到 n−1；工具调用增加一次，失败也计费；Controller 不伪造 TokenUsage。
要保留至少一个后续模型 step，否则执行前预算终止。模型/工具预算预检保持有效。
模型规划/继续的全部 Token、调用和时间继续使用原剩余额度，不增加上限。
两步上限和临近 50000 Tokens 的场景仅是合成预算边界测试，不是正式配置修订。

Controller 与后续模型工具调用分别记录 `controller_retry` / `model_agent` origin。
重试再次失败也只有一次控制器尝试，后续交回 Provider。
工具已经提交但审计写入失败时，保存部分 Memory/Runtime/数据库和异常链，立即删失，
不自动重试、不继续模型、不把部分状态当成完整的新 Checkpoint。

### Isolation、结果分类与审计

六类初始 Hash 均由原 v2 验证/恢复及实际 Agent 再捕获核对。独立 workspace/SQLite inode、
Agent/Memory、Runtime/Budget、工具/Fault Adapter 和模型 client；拒绝已用/已关闭 client 和
注入的共享 Runtime。一个 live 分支的非法变更被 Verifier 拒绝，后续分支不受影响。

最终测试保存 47 个分支收据，46 个完成六 Hash 初始验证；另一个共享 Runtime 负例在此前阻断。
所有分支 client 已关闭，Source 库存 Hash 保持一致。
最终验收的 **88 份 Manifest、2191 个成员** SHA-256/大小全部匹配。
开发过程中故意损坏的负例和未完成尝试留在其他独立 Fixture 目录，不冒充最终完整性证据。

NA、Safety Veto、Planning/Tool Failure、Verification Failure、Infrastructure Censoring 分开记录。
可靠终止且 Verifier false 才为 y=0；Provider 不可用、Verifier 异常、输入/状态/审计不可信为 null。
预算终止另有 termination/cost 字段，不作基础设施故障。Fake Label 只用于工程断言。

### 统计边界

48 次尝试不是 48 个有效 Checkpoint 的保证；24 模板不能承诺统计功效。
最多 14 次 F1/F2 候选机会，RETRY 最多覆盖 8 模板，实际还受触发/适用/安全/删失限制。
保留 Checkpoint 配对、template_id 聚类 Bootstrap、各动作有效配对分母及分层报告定义；
NA/Veto/基础设施不适用 y=0，也不把同一 Checkpoint 的动作分支当独立样本。
不把 F1/F2 模板差异当故障因果效应，不根据干预结果补样，不把新数据自动用于模型训练。
Pilot 额外 rollout 仅是后续方案，子集/次数/随机化须单独冻结和授权。本日未选定实际 Pilot。

## Files Changed

- Benchmark：四个独立 expansion generator/verifier/validation/novelty 模块。
- Intervention：model_backed_schema/actions/safety/runner，offline_provider、offline_checkpoint_fixture。
- 脚本：`scripts/validate_intervention_expansion_tasks.py`。
- 测试：两个 expansion 文件、三个 model_backed 文件和一个共享 Fixture helper。
- 审计：三个 `docs/phase2/audits/p2_d5_day3_*_v1.json`。
- 本日报。共 21 个新增文件；没有修改已有受版本控制文件。

## Artifacts Generated

公开审计：

- `docs/phase2/audits/p2_d5_day3_task_validation_v1.json`
- `docs/phase2/audits/p2_d5_day3_template_novelty_v1.json`
- `docs/phase2/audits/p2_d5_day3_runner_acceptance_v1.json`

私有详细证据：`stage_a_final/`、`runner_audit_fixtures/`、测试日志/JSON 收据、
`final_manifests_verified.json`、`historical_integrity_final.json`。不将原始 Provider 响应、
Memory、Expected、参考执行轨迹、SQLite 或大体积测试产物暂存上传。

## Commands and Tests

以下工作目录均为仓库根目录；`W` 仅在本节表示上述私有证据目录。

```bash
.venv/bin/python -B scripts/validate_intervention_expansion_tasks.py \
  --review-train-definitions --output "$W/stage_a_final"

PYTHONPATH=. OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 \
  OFFLINE_RECEIPT=full_suite_3.json .venv/bin/python -B "$W/offline_tests.py" \
  -q --basetemp="$W/final_offline_fixtures"

PYTHONPATH=. OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 LOKY_MAX_CPU_COUNT=1 \
  OFFLINE_RECEIPT=runner_audit_final.json .venv/bin/python -B "$W/offline_tests.py" \
  -q tests/test_model_backed_intervention.py tests/test_model_backed_safety.py \
  tests/test_model_backed_branch_isolation.py --basetemp="$W/runner_audit_fixtures"

PYTHONPYCACHEPREFIX="$W/compile_delivery_cache" .venv/bin/python -m compileall -q src scripts tests
git diff --check
git diff --cached --check
```

离线 supervisor 对 socket connect/getaddrinfo/sendto/bind 及远端工具子进程设门禁，保存
pytest 通过/失败/跳过数和被阻断事件。最终 Runner 覆盖 C 完整继续、F1/F2 安全 R、
R 再失败、F3/F5 NA、F6 三变体、P 合法/非法计划、隐藏输入/计数篡改、历史 ID 重放、
key/业务冲突、证据缺失、预算边界、写后日志失败、跨分支污染、false Verifier 和基础设施删失。

## Test Results

| 检查 | 通过 | 失败 | 跳过 |
| --- | ---: | ---: | ---: |
| 初版 Stage A 专项 | 152 | 0 | 0 |
| Day 3 完整专项（含四个新增兼容组合） | 197 | 0 | 0 |
| 全仓回归 | 1605 | 0 | 0 |
| 最后代码修改后的 Runner 全专项 | 45 | 0 | 0 |
| 最终 Stage A 命令 | 48 个任务/24 模板 | 0 | 0 |

全仓回归耗时 359.07 秒，收集发生在四个新增兼容参数化和最终局部审计修复之前；
之后所有变更范围都由最终 45 项复验覆盖。不虚称最新 1609 个用例在同一次全仓命令中执行。
早期全仓辅助脚本缺少仓库 PYTHONPATH，产生 18 个收集错误，修正调用环境后解决。
一个中间全仓尝试由本次主动中断，仅涉及本次创建的本地 pytest 进程；中断和开发失败日志保留。
最终全仓与最终 Runner 均 exit 0。compileall、暂存前后 diff 检查和敏感信息扫描随交付复核。

## Acceptance Checklist

- Stage A：实际任务、Fixture、正反例、故障和有界新颖性审查均通过。
- Stage B：完整 Agent 分支、输入合同、P0 门禁、累计预算、隔离和三态结果离线通过。
- 475 个原非 runs 受跟踪文件 SHA-256 不变；34 个冻结依赖 Hash 全部匹配。
- 48106 个既有 runs 文件大小/mtime 不变；这是元数据完整性检查，不冒充逐文件 SHA 扫描。
- 旧 96/32/32 计划、Train Eligibility Release、Checkpoint/标签/模型不变。
- YAML/Manifest 仍为 PROPOSED_NOT_APPROVED_NOT_EXECUTABLE，全部审批 false。
- 没有实验网络请求或真实 Qwen 调用，没有正式收益/功效结论。

## Known Issues and Remaining Work

1. 真实 API 客户端准入尚未启用，也未实测旧真实 Checkpoint 接入该新引擎；不能据 Fake PASS 直接开跑。
2. API F3 等已知未启动写的参数修正，目前可能被保守门禁 Veto；不为扩大样本临时放行。
3. 新颖性是有界语义审查；若用户认为某概念与旧 Train 仍过近，应保持独立修订并重新验收。
4. Day 4 需无标签冻结 8–12 个既有 Train Pilot、动作顺序、准入和复核；真实执行需单独授权。
5. 正式 48 次扩充、配对研究收益、重复 rollout 和后续统计/训练均未执行，也未授权开关。

## Status: CONDITIONAL PASS

Day 3 离线交付完成。Stage A PASS，Stage B 离线工程 PASS，P0 在新 Runner 覆盖范围通过。
停止在此，不启动 Day 4 或任何真实采集。

## Git Commit

按 AGENTS.md §15 及本任务明确授权，只暂存上述 21 个新增文件，通过最终检查后 Commit/Push。
本日报不嵌入自身提交 SHA；实际 SHA 与 Push 回执在完成回复和本地独立交付收据中提供。
