# P2-D5 Day 1 — Checkpoint Intervention Applicability Audit

日期：2026-11-29，Asia/Shanghai。

## Objectives

只审计现有正式 Train Checkpoint 是否适合后续干预研究，并提出独立扩充建议。
不修改代码、正式配置、动作语义、捕获协议、历史 Manifest 或标签；不进入 Day 2。

**Status: CONDITIONAL PASS。** Train 完整性和本地适用性核验通过；
95 个有效 Checkpoint 可复用，但当前只有 4 个状态通过原 Retry 门禁，
尚无可直接运行真实 Qwen RETRY/REPLAN 的新 Runner。扩充方案只供审核。
另外，本轮曾在历史方法文档中意外读到已发布 Validation 汇总，必须披露这一访问偏差；
没有打开 Validation 原始结果或 Test 数据，没有用这些汇总决定动作或分配样本。

## Initial State and Git

- 初始 HEAD：`744cd77ea3729f3592f7e941e2bf06f8f5fa1483`，分支 main，工作区干净。
- 已阅读 AGENTS、PROJECT_GUIDE、README、最新 P2-D4 日报、正式 Train/Continuation 报告、
  Checkpoint Protocol、P2-D2 精确标识符真实 Gate 和旧 Day9 报告及其实现。
- 初始 484 个跟踪文件及 48,069 个历史文件大小/mtime 建立保护基线。
- 交付只新增本日报和 `docs/phase2/audits/p2_d5_checkpoint_applicability_v1.json`。
  审计辅助脚本和逐 Checkpoint 元数据仅保存于新的本地审计目录，未改项目 Python 文件。

## Local Environment Work

审计 ID：`p2_d5_day1_20261129_ac974114`。
私有目录：`runs/phase2_p2_d5_day1_audit/p2_d5_day1_20261129_ac974114/`。
这是离线审计目录，不是新的正式采集 Run。

使用现有 Python 的 `-I -S -B` 和未修改的 ReadPolicy；登记专用 Train proof，
再登记两个可信 Train Manifest 的精确文件，封闭后开始分析。
与 P2-D4 公开信号审计的输入权限不同，本任务明确允许内部状态安全审计，
因此授权读取这两个 Train Run 的状态、历史 Restore 记录和重复分支，
不将内部数据当作模型可见信息。没有放行 Validation/Test 数据目录或任意第三方包。

通过原源码 AST 复用纯 Hash、Agent 提取、SQLite 逻辑导出和安全门禁函数；
未构造 TaskEnvironment、Agent、CheckpointManager 或模型客户端。
SQLite backup 先按 Manifest 验 Hash，再 deserialize 到内存，并设 query_only，
执行 integrity_check 和逻辑表比对。未直接打开历史数据库连接，不产生 WAL/SHM。
没有重新 Restore、执行工具或调用 Verifier。

## Remote Environment Work

SSH、Tunnel、TLS/HTTP、Qwen、GPU、vLLM、Docker 操作均为 0。
无需读取 API Key，没有远端资源需要清理。GitHub 交付与审计进程的禁网范围分开记录。

## Evidence Integrity

专用 Train proof SHA-256：
`04c30487e661cd378c3375efd995ae71a6f6a9dc14f287944b1097eb0a350472`。
其路径虽然位于历史 validation_stage_a 准备目录，但文件仅索引 Train；未打开该目录其他数据。

| 来源 | 已验证成员 | Manifest SHA-256 |
| --- | ---: | --- |
| formal_train_20261127_ad34d6d2 | 4325 | `8b9b4c938cec15610fb0eb7186bbdad6d327a5a9603b54ac252885fff11ccd00` |
| formal_train_child_20261128_61c0db85 | 993 | `bf5b52442f49a1c101c5ac3b2eb9c7963ae6d4a49cc9f40449e59da4380fd957` |

Train Eligibility Release SHA-256：
`05dd527b55a51cdb82e1b01ab0e886eb11811893c31d1259ce07ab906eca1c63`。

5318 个成员长度/Hash 匹配，包含 proof 和两个 Manifest 共 5321 个授权输入重新验 Hash。
任务、Checkpoint、Risk、Continue 的 append-only 记录链及关联通过。
95 条资格引用一一对应原风险记录，没有引入重复分支或 Smoke。

96 个 Checkpoint 均重新计算六类 Hash，与内部 Manifest 和外部 CP record 完全一致。
同时核验 Agent 冗余 artifacts、真实调用及参数关联、环境文件、SQLite 内容、
Mock API/idempotency 表、Tool/Fault adapter、预算、配置、next-model-input 和捕获位置。
95 主分支及 19 重复的历史 Restore/首次输入/Replay/不可变性收据通过；
主分支还将 outcome lineage 的起始 combined/input Hash 与源 CP 对照。
这是已保存证据的复核，不是新的真实 Restore Gate 或当前远端健康证明。

## Current Data Coverage

| 项目 | 本轮从原始证据复核 |
| --- | ---: |
| 唯一 Source attempts / Checkpoint | 96 / 96 |
| 有效主标签 | 95 |
| CONTINUE 成功 / 失败 | 85 / 10 |
| 保留删失 | 1 |
| 同 Checkpoint 重复分支 | 19，不增加独立样本数 |
| 重复与主标签不一致 | 1，保持原样 |
| 有效模板 | 48 |
| 全部 CP 捕获 step | step 1：96 |
| 有效 CP 捕获 step | step 1：95 |

旧父 Run 的 BLOCKED、历史 Parsing 缺口导致的 null 及资格发布边界保留。
删失 CP 的状态本身完整，不因此事后补标签或纳入本次 95 行。

### 原 96/32/32 排程的完成状态

- Train 96：从两个可信 Run 和 Release 证实完成，95 个有效标签及一个显式删失。
- Validation 32：本地文件元数据中存在 `formal_validation_20261128_9e97715e`，
  有 32 个 source_result 文件和 32 个源 CP Manifest；本日未打开这些文件。
  这证明相关产物存在，不足以再次认证整批质量、资格发布或其标签。
  不能把旧 Train Continuation 报告的“当时未执行”误写成 Validation 现在仍未开始。
- Test 32：初始本地清单没有 phase2_formal_test Run 文件；内容保持封存。
  本日不认证其完成，也不根据其他目录名推测 Test 结果。

Validation 质量重验不属于本日授权，报告其状态为 NOT_REVERIFIED_UNAUTHORIZED，
不能宣称整个 160 任务正式数据集已经验收。

## Action Applicability

| 维度 | 95 个有效 CP 的结果 | 含义 |
| --- | ---: | --- |
| CONTINUE 可复用 | 95 | 状态和历史真实完整 CONTINUE 证据齐全 |
| 最后一次公开失败操作可识别 | 17 | 实际 Assistant Call、参数和公开 Error 可对应 |
| 其中失败的只读操作 | 15 | 物理副作用风险低，不等于动作适用 |
| 其中失败的写操作 | 2 | 两者均有相同请求的幂等收据，但仍受禁止重放约束 |
| 原 RetrySafety/Branch 门禁允许 | 4 | 两个只读 Timeout、两个只读 503，全部 API |
| REPLAN 公开上下文齐全 | 95 | 原目标、Memory、Schema 和当前 Observation/Error 足够构建输入 |
| 原确定性 Runner 的 REPLAN 门禁允许 | 0 | 正式 CP 没有旧 Runner 需要的 replan_steps/replan_observation |
| 新真实 Qwen RETRY/REPLAN 已验证 | 0 | 本日没有运行分支，新 Runner 仍待协议批准后实现 |

### RETRY 安全与适用性

15 个失败只读操作分别是：F1 的 2 个、F2 的 2 个、F5 的 8 个、F0 下真实参数/标识符错误 3 个。
原门禁只允许前 4 个。F5 明确被原规则排除；3 个真实工具错误没有 last_failure 注入元数据，
相同错误参数也不应被假定能通过盲重试修复。不能把 15 写成“15 个可执行 Retry”。

两次失败写操作分别已有 committed / unknown 内部状态，都有 key/request 一致的幂等记录。
原 RetrySafetyEvaluator 和 ReplayGuard 仍禁止直接重放。
**存在幂等键不是绕过 committed/unknown 门禁的授权。** 状态刷新可供将来模型规划使用，
不能把内部提交真值或隐藏 F6 子类型放进模型提示，也不在本日改安全规则。

### REPLAN 公开信息条件

95 个 CP 都有完整公开输入；结构化消息/工具 Schema 未出现 reference_steps、fault_identity、
fault_plan、未来标签或 Verifier 结果等内部字段。公开 tool 参数 expected_status
与 evaluator-only TaskSpec.expected 不是同一概念。

公开输入的可构建性不等于替代路径存在、模型会正确规划或最终恢复成功。
数据/文件工具提供多种读取和变换方式，逻辑工具可重新计算/验证，API 可先刷新状态；
具体路径仍须按新任务公开目标和真实 Schema 离线验证，不能读取参考步骤替模型规划。

## Domain and Fault Coverage at the Decision Boundary

下表只统计捕获时已经发生的公开信息，不能用后续 CONTINUE 中的故障补足它。

| Domain | 有效 CP | 模板 | 公开错误 | 失败只读操作 | 原门禁安全 Retry | Replan 公开上下文 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| data_analysis | 24 | 12 | 2 | 2 | 0 | 24 |
| file_retrieval | 24 | 12 | 2 | 2 | 0 | 24 |
| api_workflow | 23 | 12 | 11 | 9 | 4 | 23 |
| calculation_logic | 24 | 12 | 2 | 2 | 0 | 24 |
| 合计 | 95 | 48 | 17 | 15 | 4 | 95 |

| 内部排定故障（仅审计） | 有效 CP | CP 前已触发 | CP 已有公开错误 |
| --- | ---: | ---: | ---: |
| F0 | 59 | 0 | 3 |
| F1 | 8 | 2 | 2 |
| F2 | 8 | 2 | 2 |
| F3 | 7 | 0 | 0 |
| F4 | 1 | 1 | 0 |
| F5 | 8 | 8 | 8 |
| F6 | 4 | 2 | 2 |

59 个 F0 表示没有人工注入，不表示没有自然工具错误。15 次已触发中 F4 没有报错，
加上 F0 的 3 个自然错误，得到 17 个公开错误。不能将三者混同。

目前三类非 API 领域在决策点只观察到 F5 注入错误，缺少 Timeout/503 的安全 Retry 覆盖。
F3 在所有有效决策点尚未触发，F6 的两个 not_committed 排程在首个 CP 时仍先完成只读调用，
不能当作已观察到的未提交写失败。主要原因是捕获早于目标操作，不是 CP 损坏。
保持首个合格点规则；不要将旧 CP 改为 step 2/3 或按最终标签挑选新捕获位置。

## Legacy Runner Audit

- `scripts/run_day9_interventions.py:46` 明确只允许 deterministic_local_reference。
- `intervention/scenarios.py:90` 之后使用 task.reference_steps 构造 pending 和 replan_steps。
- `intervention/runner.py:81` 使用旧 restore；`:226` 将 CONTINUE/RETRY 变成单个 pending 工具，
  `:230` 直接执行预存 replan_steps；`:242` 的模型 Token 为本地实测零。
- `branching/runner.py` 同样为本地参考路径，并在 Python 中执行状态刷新和参数修正。
- `branching/applicability.py:38` 的 REPLAN 条件检查上述旧字段，不是模型公开规划能力检测。

这批工程数据保留，不能将其控制器改名后混入真实 Qwen 干预数据。
现有 `formal_continue.py:157` 已调用 resume(stream=True) 并运行最终 Verifier，
可作为后续 CONTINUE 基础；真实 RETRY/REPLAN 应另写 Runner，复用已验证的恢复/预算/监测组件。
P2-D2 5/5 Gate 的范围是精确恢复和一次真实恢复请求，本日没有重复该 Gate，
也没有把它直接当成三动作到终止的验收。

## Proposed Independent Expansion — Not Approved

现有 CP 足以在新 Runner 验收后支持 8–12 个工程 Pilot，但不足以覆盖跨领域安全 Retry，
也没有真实模型三动作配对结果。建议新增任务模板，而不是继续加风险特征或改旧 Catalog。

建议 cohort 名称 `formal_intervention_expansion_v1`，仅 Train；24 个实质性新模板，
每领域 6 个，每模板 2 个独立实例，共预注册 48 次 Source attempts。
以下是待审议的配额，不是活动配置，也没有生成 Task ID 或新任务文件。

| Domain | F0 | F1 | F2 | F3 | F4 | F5 | F6 | 合计 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| data_analysis | 4 | 2 | 2 | 2 | 0 | 2 | 0 | 12 |
| file_retrieval | 4 | 2 | 2 | 2 | 0 | 2 | 0 | 12 |
| calculation_logic | 4 | 2 | 2 | 2 | 0 | 2 | 0 | 12 |
| api_workflow | 3 | 1 | 1 | 1 | 1 | 2 | 3 | 12 |
| 合计 | 15 | 7 | 7 | 7 | 1 | 8 | 3 | 48 |

依据当前工具/适配器代码，F1/F2/F3 和正式 F5 可针对四领域只读操作；
F5 必须使用正式 first-call visible-no-progress 修订，不能调用通用旧 F5 配置硬凑。
F4 只规划到已有 get_order stale-result 支持；F6 只规划到 update_order，
三个子场景 committed/not_committed/unknown 各 1。非 API 不虚构可提交的写操作。

Day 2 必须审议并逐工具冻结以下设计，不在本日激活：

1. 新目标应有实质性组合变化及公开可行的替代路径，不能只改模板/任务 ID。
2. 按新模板预先指定真实支持的故障目标与调用序号，尽量使故障能在首个合格点前公开出现。
   不改捕获规则，不强制模型选工具；若改用其他路径而没触发，应保留真实未触发记录。
3. F3 要确认公开参数修正或不同合法路径可行；不泄漏 expected/reference，也不保证能恢复。
4. F6 需要适合首个决策点的写操作任务结构和显式幂等约束；不能偷看内部提交状态教模型行动。
5. 模板只进入 Train，先按不含结果的 Split/ID 元数据排除碰撞。新旧修订及旧 95 行保持分开。
6. 48 是有效 CP 目标，不是已达到的数量或功效门槛；初始固定 48 次尝试，未捕获不自动补样，
   不按成功/失败筛选。若不足，报告实际数，再独立审核下一批预注册计划。

即便全部合格，独立主样本也只是 95+48=143，不自动满足既有 LightGBM 门槛；
本阶段重点是动作覆盖、恢复收益与成本，不以提升 AUROC 为采样条件。

## Protocol Questions for Day 2

不修改研究协议；以下问题必须在动作定义批准时明确：

- 区分模型依据公开信息判断动作的条件，与内部安全检查的 veto；不能用隐藏故障类型教模型选动作。
- 所有动作 Restore 后先核对同一初始六 Hash 和基准 next-input；REPLAN 添加公开干预指令、
  RETRY 执行后产生新 Observation，实际首次请求必然可能变化。需分别记录基准 Hash、
  动作引入的确切差异及实际输入 Hash，不能伪称变化后的输入仍与未干预输入相同。
- RETRY 必须绑定最近真实失败调用及参数，用新的尝试身份；不能冒用源 call ID、绕过 ReplayGuard，
  或将不适用记录填为失败标签。对 committed/unknown 写操作保留现有保守门禁。
- 新 Pilot 的选择和顺序要在执行任何动作前冻结；不按旧成功/失败标签挑选“有救”的样本。

这些是下一日待审批事项，不是本日已实施的新 Schema 或动作语义。

## Commands and Tests

```bash
git status --short
git rev-parse HEAD
git log -8 --oneline
.venv/bin/python -I -S -B runs/phase2_p2_d5_day1_audit/p2_d5_day1_20261129_ac974114/audit_train.py
.venv/bin/python -I -S -B runs/phase2_p2_d5_day1_audit/p2_d5_day1_20261129_ac974114/independent_verify_v2.py
git diff --check
```

以上本地辅助入口的产物独占创建；再次复现应使用新的审计目录，不能覆盖本次输出。
独立核验通过 **106 组断言**，包括 96 份 CP record/Manifest 对照及资格、标签、
领域、17 个公开错误、15 个只读失败、4 个旧 Retry 门禁、重复/删失与历史元数据的独立复算。
没有运行 Agent、工具、恢复任务、模型拟合或新 Verifier。

早期辅助检查曾误用未带后缀的父 Manifest 文件名，读取失败后按可信 proof 的实际文件名处理；
没有创建或改写父 Manifest。独立核验初版在数据核对后尝试读取未登记的跟踪配置，
被 ReadPolicy 正确拒绝；失败收据保留，后版将仓库完整性检查分离到交付阶段，
没有扩大 Train 数据权限。最终核验拒绝事件为 0，不将早期受阻过程隐去。

本日无项目 Python/配置/生产测试修改，新增生产测试 0；全仓测试未运行，
compileall 对仓库改动不适用。私有辅助 Python 在内存编译检查，不向历史目录写 bytecode。
JSON 可解析性、统计交叉核对、文件 Hash、Git 空白检查与敏感信息扫描完成后交付。

## Access Boundary Disclosure

审阅 `aggregate_fault_target_revision_proposal_v1.md` 的方法内容时，意外读到其夹带的
已发布 Validation 汇总。随后停止读取这类混合文档，没有打开 Validation raw outcome、
Verifier、eligibility 或模型预测；本轮动作条件和扩充建议仅由 Train 原始决策证据及工具支持推导。
报告不复述或使用该汇总指标，不能声称本轮对任何 Validation 信息的暴露为零。
共享静态排程中的 Split/故障分配元数据曾读取；未打开 Test 任务实例或结果内容。

上述偏差和未重验的 Validation 质量是 CONDITIONAL 的披露项，不据此改变历史结果或启动验证集审计。
任何后续评估仍须披露历史 Validation 工程使用情况，不能宣称它从未被查看。

## Artifacts Generated

- 本日报：结论、覆盖矩阵、旧 Runner 边界、48 样本建议及未决事项。
- `docs/phase2/audits/p2_d5_checkpoint_applicability_v1.json`：脱敏机器可读汇总，
  公开信息与内部安全维度分开，包含数据引用和私有详细审计 Hash。
- 私有审计目录保留 start、完整访问表/日志、逐 CP 检查、辅助脚本、受阻收据、独立核验及交付证据。
  原工具参数、Memory、SQLite、内部故障原文和个体标签不复制到公开交付文件。

## Acceptance Checklist

- [x] 96/96 Checkpoint、95 个有效主标签、85/10、1 删失、19 重复、48 模板已复核。
- [x] 96 个 CP 实际 step 1、Agent/Environment/Runtime 和六 Hash 已复核。
- [x] CONTINUE 可复用性、Retry 安全与适用性、Replan 公开上下文分别统计。
- [x] F0、实际错误、已触发故障和未来故障区分，内部安全状态没有进入公开规划谓词。
- [x] 旧 Day9 的 evaluator 参考路径明确排除在真实 Qwen 实验外。
- [x] 提出独立 48 次尝试的配额及能力/新模板前置条件，未激活新协议。
- [x] 无真实远程、模型、工具、Docker 或新正式采集。
- [x] 原始数据、清单、配置及标签不变。
- [ ] 未认证 Validation 质量或整个 160 任务数据集完成；本日没有该授权。
- [ ] 未声称零 Validation 汇总暴露；访问偏差已披露。
- [ ] 未实现或运行新 model-backed RETRY/REPLAN Runner/Pilot。

## Remaining Work

等待用户审核本日审计，再进入 Day 2 起草独立扩充协议、配对动作定义与样本分配。
本日不创建可执行扩充配置、不实现 Runner、不选择正式 Pilot 子集、不调用 Qwen。
Day 3 离线 Runner 通过后，Day 4 Pilot 仍须单独授权；正式采集和正式三动作实验分别另行授权。

## Status: CONDITIONAL PASS

核心 Train 审计通过；可复用状态和干预覆盖缺口已经明确。上述有限信息暴露和未核验范围如实保留。
本状态不代表真实干预 Runner/Pilot 已就绪，不自动进入下一天。

## Git Commit

审计依据代码为初始 `744cd77`，没有修改代码或旧配置。按 AGENTS.md 第 15 节仅提交两个
脱敏文档；原始数据和私有辅助脚本不上传。交付 Commit/Push 结果另存本地收据并在回复中报告。
