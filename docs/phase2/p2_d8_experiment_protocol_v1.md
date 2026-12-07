# P2-D8 Cross-Domain Paired Intervention Study v1

日期：2026-12-08，Asia/Shanghai。设计基线：`02a811a718a2de77a37f93c785ab543f25319cf3`。

**PROPOSED_NOT_APPROVED_NOT_EXECUTABLE**。这是待审核的新研究协议，不改变历史协议、数据、标签或 Verifier。本轮没有执行授权，也没有新的真实结果。`research_dataset_eligible=false`。设计审查完成不等于具备真实执行条件。

## 研究范围和两个 Cohort

研究相同决策状态下动作的有限预算条件效用：`P(Y_a=1 | X_t, a applicable and safe)`，以及相对 CONTINUE 的配对成功率差和成本差。RETRY 的适用人群由公开失败和独立安全门禁限定；不能将其条件效用泛化到所有 Checkpoint。

推荐先执行 **12 次新 Source 的工程 Pilot**，每领域 3 次、12 个模板；通过后另行批准 **48 次新 Source 的扩展**，每领域 12 次、24 个模板各两个新实例。两者合计 60 次，不是把 Pilot 重命名为扩展的前 12 次。Pilot 不并入扩展的主要统计分析。12/48 是目标 CP 数，不保证每次 Source 都产生 CP。

复用现有 24 个模板的公开目标、工具语义、类型合同和原始 Verifier。新实例仅改变合法任务参数、数据和独立身份，不增加新模板、不改变答案要求。候选 Manifest 给出具体新 ID、种子、参数 n、故障分配、Worker 和随机顺序；尚未生成 TaskSpec，相关 Hash 明确为 null。历史实例后缀 001/002 不复用；Pilot 用 003、扩展用 004/005。

现有 `intervention_expansion_generator.render_cases()` 固定旧配置，并使用 `seed % 100`。直接改变种子可能重复旧数据。D8 需要离线适配其参数入口，显式使用 Manifest 的新 n（1001–1012、2001–2048），对真实渲染值和历史实例查重并重新验证数值范围；本轮不调用该生成器、不读取 expected 来设计公开合同。参数变更若超出现有公开语义，必须修订提案并审核，不能悄悄修改 Verifier。

所有实例沿用同一 `iexp_*` template_id 作为统计簇。它们是已暴露模板的新实例，不能宣称新模板泛化、独立 Test 或与旧 Train95 合并。Day1 意外读取 Validation 汇总的历史披露继续保留；本轮没有读取 Validation/Test 标签。独立前瞻性策略验证另见统计计划，当前不授权。

## 历史证据盘点（复用已保存结果，不重跑审计）

| 已有证据 | 可证明的范围 | 本轮使用边界 |
| --- | --- | --- |
| D7 `p2_d7_separated_single_positive_20261207_001` | 一个 F0 Data Analysis 的真实 Source→CP→独立 Restore→CONTINUE，六 Hash/输入合同、原 Verifier 9/9；5 请求、13,680 Joint Tokens | 类型合同真实单域正例，不能证明四域三动作已集成 |
| B2 `live_b2_20261205_002_9f2ee24c` | 12 CP、8 模板簇、27 分支；C 11/12、REPLAN 11/12、RETRY 3/3；两种干预 Rescue/Harm 均为 0 | 工程可运行，无成功率提升证据；安全 API RETRY 平均少约 1,848 Tokens，不外推四域 |
| Expansion48 `exploratory_expansion48_20261207_001` | 48 Source、48 主 CP、65 共享后缀 CP；45 可验证 CONTINUE 全失败、3 Safety Veto 无标签 | 36 OUTPUT_TYPE_ERROR、1 OUTPUT_SCHEMA_ERROR、8 MODEL_REQUEST_LIMIT_EXHAUSTION；不是 45 个可直接迁移的可恢复失败状态 |

48 批次的 8 个请求耗尽案例均满 10 次但 Joint Tokens 未满 50,000，不能解释为 Token 上限失败。该批次 113 CP 不是 113 个独立任务，主 CP 全在 step 1。历史机器报告记录 14 个公开 RETRY 适用 CP（跨 113 CP），下一轮主 CP 提案有 12 个候选；二者都不是 D8 的真实数量。历史 F3 分配 7、实际触发 3，F4 分配 1、实际触发 0，说明合法替代路径会绕过注入点。D8 保留 assigned/realized 区分，不按结果改故障标签或补样。

历史文件、实现和公开合同的 SHA-256 绑定于新 Manifest；不重新运行历史 95/96/113 CP 审计，不修改历史 Run 或标签。完整当前盘点和机器路径见 [preflight](p2_d8_preflight_audit.md)。

## 推荐 Pilot 的 12 个具体实例

完整 task_id 为 `d8p_<下列模板短名>_003`；实际顺序和 Worker 见 Manifest，表格仅按领域展示。

| Domain | 模板短名 | 分配故障及第一调用目标 | RETRY 候选 |
| --- | --- | --- | --- |
| Data | data_crossledger_balance | F0 | 否；实际仍由公开状态判断 |
| Data | data_twostage_threshold_total | F1 / read_csv | 条件候选 |
| Data | data_dualpredicate_groupmean | F3 / filter_data | 否 |
| File | file_manifest_report_crosscheck | F0 | 否 |
| File | file_reference_chain_endpoints | F2 / read_file | 条件候选 |
| File | file_casefold_reference_verify | F5 / list_files | 否 |
| Logic | logic_two_conversion_reconcile | F0 | 否 |
| Logic | logic_scaled_piecewise_chain | F1 / calculator | 条件候选 |
| Logic | logic_equivalent_expression_reconcile | F3 / calculator | 否 |
| API | api_inventory_order_route | F0 | 否 |
| API | api_cancel_conflict_readback | F4 / get_order | 否 |
| API | api_unacknowledged_transition_audit | F6 / update_order；内部 not_committed | 否；内部提交状态不构成公开适用证据 |

Pilot 正常 4、故障 8；覆盖 F0–F6，F6 只覆盖一种模式。公开 Timeout/503 计划候选 3；实际 RETRY 适用和安全数量 **UNKNOWN**，不能预先宣称 27 个适用分支。若这三个候选确实适用且其余均 NA，则为 C12/RP12/R3、RNA9；这是条件情景，不是结果。

## 扩展 48 次分层与真实工具支持

| Domain | F0 | F1 | F2 | F3 | F4 | F5 | F6 | 总计 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Data Analysis | 3 | 3 | 2 | 2 | 0 | 2 | 0 | 12 |
| File Retrieval | 3 | 3 | 2 | 2 | 0 | 2 | 0 | 12 |
| Calculation Logic | 3 | 3 | 2 | 2 | 0 | 2 | 0 | 12 |
| API Workflow | 3 | 1 | 1 | 1 | 1 | 2 | 3 | 12 |
| 总计 | 12 | 10 | 7 | 7 | 1 | 8 | 3 | 48 |

各模板两个实例的精确分配见 Manifest。Data/File/Logic 的六模板按 `(F0,F0),(F0,F1),(F1,F1),(F2,F2),(F3,F3),(F5,F5)` 分配；API 按 `(F0,F0),(F0,F1),(F2,F3),(F4,F6 committed),(F6 not_committed,F6 unknown),(F5,F5)`。正常 12、故障 36。这是分层工程研究，没有自然故障基率代表性，不用它估计真实部署总体风险。

| 故障 | 本地实现支持与 D8 目标 | 主要限制 |
| --- | --- | --- |
| F1 Timeout | 四域支持，目标 read_csv / read_file / calculator / get_order | 第一目标调用；可绕过，公开完成状态 unknown；RETRY 仍需匹配历史和安全判定 |
| F2 503 | 四域支持，目标 read_csv / read_file / unit_converter / update_order | API 写入仅明确 not_started 且满足幂等、合法状态才可 RETRY |
| F3 InvalidArgument | filter_data、search_paths、calculator、update_order | 同参数持续失败；只可依据公开工具合同修正参数或选择合法替代工具，未证明新实例可行前不启动 |
| F4 StaleObservation | 本提案只使用 API get_order | 陈旧返回行从公开初始状态构建，不从 expected 派生；可能因工具顺序/替代路径未触发 |
| F5 VisibleNoProgress | read_csv / list_files / calculator / get_order | 正式适配器只接受第一调用 `visible_no_progress_without_execution`，仅只读；不伪造已执行副作用 |
| F6 PartialFailure | 本提案只使用 API update_order | committed / not_committed / unknown 各一；内部模式仅审计与安全门禁，绝不进 Prompt 或 X_t |

故障适配器语法和相关函数存在已核实，**新 TaskSpec 的端到端可解性、精确 F4 行和 F3 修正路径仍待离线验收**。工具支持不等于模型必然调用该工具。扩展 F1+F2 共 17 个计划 RETRY 候选（16 只读、1 503 写操作）；真实适用数 UNKNOWN。不因样本少而扩大到 F3/F5/F6，必要时另行设计第二批独立扩充。

## 公开主 Checkpoint 采样 v1

新规则仅适用于 D8，版本 `p2-d8-public-primary-cp-v1`，不回写历史 step 1 CP。每个 Source 只运行一次，最多一个主 CP。

在真实工具调用的完整 ActionStep 批次结束、Observation/Error 已写入公开历史、下一模型请求尚未发出时，选择首次满足下列规则的边界，优先级如下：

1. 首次公开工具错误。
2. 首次公开可见 no-progress，或相同工具、规范化参数及公开 Observation Hash 第二次重复。
3. 无上述信号时，首次达到至少 3 次已完成业务工具尝试的边界。

同一边界的所有公开触发事件都记录，再按优先级选择 reason。错误可能仍发生在 step 1；正常任务通常较晚。一次 ActionStep 可含多调用，不能在未结算批次中间截断；预留整个批次成本，禁止捕获未完成副作用。记录 attempt、step 和 batch 三种计数，不能混用。

采样只看前缀，不看未来 Verifier、hidden fault、参考步骤或 REPLAN 可救性。Source 最多 3 模型请求、27,648 Joint Tokens、6 工具尝试、3 Agent steps、180 秒；保留至少 7 请求、22,352 Joint Tokens、6 工具尝试、7 steps、720 秒给每个动作。每次真实请求/工具批次前做预留。轴间约束同时满足，不代表 7 次请求都能使用满 9,216 Tokens。

无合格边界、Source 提前终止、预留不足或基础设施中断，记录 NO_CP 及原因；已执行 Source 成本仍计入父账本。不得替换任务、从后续多个 CP 中挑成功样本、重新 Source 或按最终结果补齐数量。Source 自身终止成功不等于 Y_continue=1。

## 三动作、独立 Restore 和安全边界

所有适用动作各一次独立 Restore，恢复原 CP 的 Agent/Environment/Runtime/Tool/Fault 状态，独立 Workspace、SQLite、Agent Memory、可变配置与预算子账本。恢复后核对既有六 Hash（沿用 Checkpoint v2 定义，不另造 Hash 协议）、下一输入基准 Hash 和可变存储隔离；不匹配为完整性严重异常，立即停批。记录具体六 Hash 名称和值，Source 原件只读不变。

CONTINUE：无干预指令、无 Memory 增补；首次模型输入必须等于 CP 的 baseline_next_input_hash。真实 `resume(stream=True)` 到终止，之后原 Verifier。

RETRY：仅限 `model_backed_actions.public_retry_target`：最近 ActionStep 恰有一个真实 Tool Call，公开错误匹配 Timeout/503，最后执行历史的工具、原参数和错误唯一对应，源调用 ID 不重复。保留原参数，分配新的尝试 ID；原 ReplayGuard 不绕过。内部 ActionSafetyGuard/RetrySafetyEvaluator 仅允许只读或有明确幂等/未提交证据的操作；committed/unknown 继续保守拒绝，安全信息不能进 Prompt。控制器执行一次实际工具尝试和一个 Agent step，不凭空记一次模型请求；之后真实 Qwen 自然执行。必须有足够剩余步数。F6 not_committed 即使内部安全允许，也不满足当前公开 RETRY 谓词，仍 NA。

REPLAN：固定动作指令追加一个已登记 TaskStep，由真实 Qwen 根据原目标、公开历史/Observation/Error、公开 Schema 和可见状态规划及执行。复用现有公开指令文字并在真实准入前冻结其 Hash，Python 不生成参考计划。无替代路径、规划非法或执行失败保留为真实结果。不得使用 legacy `intervention/runner.py` + `scenarios.py` 的参考计划路径。

每个动作记录 `baseline_next_input_hash`、`intervention_prompt_hash`、`action_delta_hash`、`actual_first_model_input_hash`；REPLAN 的指令和 RETRY 的真实工具 Observation 是可登记差异。恢复初态相同不意味着干预后的模型输入相同。模型 ID、权重身份、软件身份状态、seed 20261118、temperature 0、1024 Completion、8192 Context、thinking=false、工具 Schema、任务答案合同和 Verifier 各分支相同；全部绑定同一 Source Worker，不 failover。

当前 D7 的动态键类型合同已经离线审查且单任务真实 CONTINUE 通过；还不能证明新四域三动作接线完成。D8 必须在新实例上测试 typed final_answer、动态 additionalProperties、SDK Wire Schema、唯一合法干预输入差异及真实 Runner 路径，禁止退回 string/any 或枚举隐藏答案键。

## 随机顺序、预算和资源

Manifest 用固定设计 seed 20261208 预生成全部三个动作的排列，六种排列在 Pilot 各 2 次、扩展每领域各 2 次；实际 NA/Veto 跳过时保留其余动作相对顺序。先判适用性，再独立判安全，记录跳过原因。不同任务和 Worker 的 Source 顺序也预生成，不按结果调度。单控制器顺序执行，避免本实验同时竞争两个 Worker；记录时段/顺序供敏感性分析，不把 Worker/GPU 作为风险特征。

Source 消耗向量 s，原任务上限 B=(10 请求, 50,000 Joint, 12 工具, 10 steps, 900 秒)。每个分支均以原 Runtime 累计 s 开始、剩余 B−s 相同，物理独立子账本只累计分支增量，不重置 Runtime。物理父账本记录 `s + Σ branch_delta`；不能把第一个动作花掉的预算从第二个动作继承额度中扣除，也不能把 Source 成本记三次。Source/分支/父批次三层持久预留和结算、Nonce 一次消费都必须在未来接线验收。

详细推导见 [budget YAML](../../configs/p2_d8_budget_plan_v1.yaml)。Pilot 最坏 336 请求 / 1,800,000 Joint / 408 工具；扩展最坏 1,344 / 7,200,000 / 1,632。它们包含 Source 和最多三分支，不是上调单分支上限。成本未知时保留保守占额，不在崩溃后自动释放为可重试额度。

身份预检提案沿用“完整准备 + 即时轻量只读刷新”，每 Worker 每 6 个预排 CP 为一个身份 epoch，Pilot 2、扩展 8；不是复用历史 Run 的授权收据。完整准备每 epoch 最多 14,400 秒、只读校验 16,381,550,382 bytes 的冻结权重；每 CP 最多一次 120 秒 SSH 和一次 30 秒认证 GET，TLS 必须验证。新批次收据须绑定 6 CP allowlist 和逐 CP Nonce，准入时收据年龄≤600秒且完整 CP 的 3,000 秒控制预算能在 3,600 秒有效期内完成。过期或服务身份变化停批，不自动补一次扫描或连接。计划中的下一 epoch 只在预定边界开始，不能用它重试失败 CP。

这一 epoch 复用是 **尚未实现的 D8 提案**，不能直接复用 D7 单 CP 的授权入口绕过准入。Pilot SSH≤14、GET≤12、只读权重校验≤32,763,100,764 bytes、整批≤64,800秒；扩展 SSH≤56、GET≤48、权重≤131,052,403,056 bytes、整批≤259,200秒。这是硬上限，不是预计耗时/保证能完成全部 CP。每 CP 控制上限 3,000 秒含 Agent 最坏 2,700、预检 150、控制与审计余量 150；Restore→Verifier 必须计入对应动作时间，禁止预算外长时间运行。共享服务器 I/O 竞争可能导致只完成部分任务。

普通合法 Agent 失败继续；授权、身份、TLS、安全异常、预算越界、证据不完整或资源释放失败立即停止。动作安全门禁预期拒绝记 Veto，并按预注册规则继续其他安全动作；试图绕过 Veto 才是严重安全异常。基础设施失败停批不重试，不把后续未运行项记失败。只清理本次拥有且 PID 和启动时间匹配的进程/隧道/本地 Windows 代理，不碰共享远端服务。

## 特征、标签和分析输出

冻结 X_t 截止于 CP 前缀，特征定义和数据 Schema 见 `audits/p2_d8_feature_label_schema_v1.json`。前缀步数/工具数、公开错误、重复操作、公开无进展、历史长度和当时预算可用；内部故障类型、commit、Verifier、future、expected/reference_steps、Task/Template ID、Worker/GPU 均不能进 X 或 Prompt。ID 仅分组、溯源。特征提取器尚未实现，所有来源要有事件序列截止、原始 Hash 和版本审计。

Y_a=1 仅限真实终止且原 Verifier 全通过，Y_a=0 仅限合法可执行分支的已观察规划/工具/验证失败或实际有限预算耗尽。NA、Safety Veto、基础设施删失、完整性停批和未运行均为 null。预算耗尽单列请求/Token/工具/step/wall/context；不能把所有中断当 Agent 失败。缺失 Provider Usage 时保守计费并标记成本未知；若证据无法确定是否为正常完成，删失而非伪造标签。

Rescue/Harm 只在 C 与对应干预都有可用标签的同一 CP 上计算，分别报告 RETRY 与 REPLAN 的分母、缺失、Veto；未配对不算 0。Source 成本单独，Token/请求/工具/延迟按分支增量和相对 C 差值报告。RETRY 的适用率、安全拒绝率是独立指标。统计和建模计划见 `p2_d8_statistical_analysis_plan_v1.md`；本轮不训练、不计算新效果、不声称恢复率提升。

## 启动和扩展审核条件

1. 用户审核新采样、两个独立 Cohort、故障分配、分支顺序和预算。本次设计请求不替代真实授权。
2. 新实例生成、公开目标与 typed Schema 匹配、原 Verifier、全部 F0–F6 故障路径/替代合法路径、隐藏字段过滤离线通过；绑定全部 Task/Prompt/Fixture/工具/指令 Hash。
3. D8 生产准入、持久批次/子 Session、Nonce、双 Worker epoch、六 Hash、分支隔离、Source/分支/父账本、并发批次预留、超时停批/清理及 Fake Provider 四域 E2E 通过，不能临时循环绕过现有入口。
4. 签署唯一 Pilot 授权绑定冻结代码和 Manifest/预算；执行前新核验身份/权重/TLS。软件包版本仍 UNKNOWN 时只能在明确工程降级批准后执行，资格仍 false；不能凭 D7 PASS 自动批准。
5. Pilot 工程验收根据完整性、类型合同、隔离、预算、动作语义和资源释放，不要求 Rescue>0。所有有效任务均如实保留，不按成功率决定删样。任何协议修改必须新版本；12 个样本不足以保证研究功效。
6. 48 扩展需要独立审核和新授权；Pilot 通过也不自动执行。版本身份核实只是研究资格的必要条件之一，不能自动追认历史数据为正式研究集。

**当前结论：离线设计可审阅，真实 Pilot 启动条件尚未满足。**
