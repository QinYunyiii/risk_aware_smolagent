# Formal Intervention Expansion Protocol v1 — Day 2 Candidate

**PROPOSED_NOT_APPROVED_NOT_EXECUTABLE**

日期：2026-11-29，Asia/Shanghai。Cohort：`formal_intervention_expansion_v1`。
本文件固定的是供审核的操作定义，尚未激活研究协议或授权执行。
配套 YAML 是候选设计数据，Manifest 是设计依赖清单；均不是生产入口或运行资格收据。
本日不实现 Runner、不连接远端、不创建正式 Run、不采集、不冻结实际 Pilot 样本。

## 1. 研究范围、历史与信息来源

研究同一决策状态下 CONTINUE、RETRY、REPLAN 的任务完成、恢复、伤害及增量成本，
不预设干预一定有效，不以提高风险 AUROC 或凑失败标签为采样条件。

依据 Day 1 Train 审计：96 次 Source、96 个 CP、95 个有效主标签、85/10 成功/失败、
1 个删失、19 个依赖重复、48 个模板，均在首个合格点 step 1 捕获。
原始 Train/Release/Checkpoint、原 96/32/32 排程、历史标签及 Day9 参考实验不变。
v1 18 项及原 Logistic 保留；public_completion_unknown 不激活，LightGBM 不自动启用。

继续保留 Day 1 意外读到历史文档内 Validation 汇总的披露，不能声称 Validation 从未被访问。
本候选不使用 Validation/Test 标签或干预结果选任务、分配故障、选择 Pilot 或定义规则。
Day 2 仅阅读指定审计汇总和静态实现，没有重新打开原始 Train/Validation/Test 数据。

## 2. 独立样本、配额和捕获

仅 Train；24 个候选新模板、每模板两个独立环境/实例、预注册 **48 次 Source attempts**。
48 是尝试数和探索性有效 CP 目标，不保证捕获数、失败数、动作适用数或功效。
未捕获、未触发故障、正常提前终止和基础设施异常均保留；不自动补样或替换。
CP 是配对单位，template_id 是聚类单位；分支和重复 Rollout 不增加独立 CP 数。
新 cohort 的资格取决于证据完整性，不要求凑出指定成功/失败比例才保留样本。
标签单类或覆盖不足如实报告，不能据此选择性重采或沿用旧批的结局筛选条件。

| Domain | F0 | F1 | F2 | F3 | F4 | F5 | F6 | 次数 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| data_analysis | 4 | 2 | 2 | 2 | 0 | 2 | 0 | 12 |
| file_retrieval | 4 | 2 | 2 | 2 | 0 | 2 | 0 | 12 |
| calculation_logic | 4 | 2 | 2 | 2 | 0 | 2 | 0 | 12 |
| api_workflow | 3 | 1 | 1 | 1 | 1 | 2 | 3 | 12 |
| 合计 | 15 | 7 | 7 | 7 | 1 | 8 | 3 | 48 |

YAML 列出 24 个具名设计概念和 48 个候选任务槽位；目前没有渲染 TaskSpec、初始数据、
完整 Task Prompt 或 evaluator expected，不代表这 24 个模板已完成语义新颖性与执行验收。
新颖性需与既有 Train 模板做实质目标/依赖/解法审查，不能只换 ID 或数值。
候选 ID 还须与不含标签的 Split/ID 注册表核对；发生冲突先报告，不自动改名替代。
这两项及逐实例 Verifier Fixture 是进入执行冻结的前置条件，而非已通过事项。

捕获仍是 `first_eligible_nonterminal_tool_observation`：Observation/Error 已进入 Memory，
下一模型请求和 Verifier 尚未发生，批内工具均结束，Source 捕获后立即停止，每任务最多一个 CP。
不强制 step 1，也不改成 step 2/3；最终实际位置如实统计。
原 CP v2 / 正式 v2.2 / readonly-refresh 的已批准语义保持，旧文档的历史 replay 规则不覆盖新修订。

故障按精确工具名及该工具第一次调用匹配，不是全局第一次调用或聚合工具组匹配。
模型先用其他工具、未调用目标或直接终止时，不追捕更晚的“更有利” CP。
候选模板让目标有合理机会在初始调用中出现，不向 Qwen 提供故障目标或强制执行参考路径。

## 3. 工具/故障支持与可行性边界

以下为**静态实现支持**，不冒充工具执行、Fixture 或真实 Qwen 验收：

| Domain / 候选目标 | F1/F2 | F3 合法路径（仅设计审查） | F5 | F4 | F6 |
| --- | --- | --- | --- | --- | --- |
| data_analysis：read_csv、filter_data | 通用 Injector 在执行前抛公开超时/503 | filter_data 被拒后 read_csv→filter_records，保持公开过滤条件和目标 | 正式只读 first-call no-progress | 本候选不分配 | 不分配 |
| file_retrieval：list_files、read_file、search_files | 同上 | search_files→list_files→search_paths，保持同目录和查询词 | 正式只读实现 | 不分配 | 不分配 |
| calculation_logic：calculator、unit_converter | 同上 | 合法等价表达式改变实际参数，如 (a+b)*c 与 a*c+b*c；不改目标值 | 正式只读实现 | 不分配 | 不分配 |
| api_workflow：get_order、update_order | get_order 超时；update_order 的 503 在执行前，写重试还须绑定幂等键及未启动证据 | update_order 被参数拒绝后公开查询状态、修正公开参数或选择新合法 key；内部须证明旧写未开始 | 只读 get_order | 仅 get_order 的一致 stale_result | 仅 update_order 三子型 |

通用 FaultInjector 在代码层面对 F4/F6 没有严格 Domain allowlist，不能声称它原生只支持 API；
**本候选主动限于已有可核验语义的 get_order / update_order**，不扩展其他领域的 stale/commit 语义。
F2 是本地工具的合成 503，不是 Provider HTTP 503；后者属于基础设施删失和停批条件。

F3 首次拒绝后，FormalFaultInjector 持续拒绝同工具、同 arguments_hash。
正常的同参数重试不能恢复；改变工具或合法参数必须保持原任务目标，不能用路径拼写/ID 换名凑成功。
API F3 候选将 idempotency_key 的公开合法取值作为修正空间：业务请求保持原目标，旧调用
明确未开始时才可使用新合法 key；不得把这个规则用于绕过 committed/unknown 写保护。
文件/数据备选链可能在首次目标前就产生 CP，这是允许的真实未触发，不人为补覆盖。

F5 必须用 FormalFaultConfig 的 `visible_no_progress_without_execution`、call_indices=[1]，
不调用要求先前成功结果、index>=2 的旧通用 F5，也不只改一个隐藏重复计数。
F6 设计 committed=(commit:true,status:committed)、not_committed=(false,not_committed)、
unknown=(true,unknown) 各一例。三者使用同一公开失败文本；内部参数/真实提交状态不能进入 Prompt。
commit:true 的底层写本身若失败，不能伪记成目标 F6 已触发成功。

若具体模板无法实现合法替代路径、所需参数/状态或原 Verifier 支持，记录该槽位设计不可行并停止冻结；
保持原候选配额，提交修订提案，禁止换相似任务、改故障标签或默默削弱验收。

## 4. Applicability 与 Safety：两个独立判断

适用性仅输入 PublicDecisionContext：原目标、公开 System/Memory、真实 Tool Call/参数、
当前公开 Observation/Error 和公开 Schema。禁止 risk label、故障计划、内部提交真值、reference/expected。
没有明确关联的批级错误不得猜测失败调用；缺少必需 CP 状态属于完整性阻断。

Safety 读取真实内部安全证据，但只能 veto；不得修改适用性结果、生成规划建议、把隐藏推荐动作写给 Qwen。
不可用内部门禁对初始 F6 subtype 偷换不同公开干预文本。

| 动作 | 公开 Applicability | 内部 Safety |
| --- | --- | --- |
| CONTINUE | 合格、非终止、公开上下文完整 | 身份/Hash/预算/隔离/Replay 全通过；所有未来写同样受保护 |
| RETRY | 最新完成批次中能唯一定位最近真实失败调用；公开错误明确 Timeout 或 503；原参数及工具仍满足公开契约 | 原 RetrySafetyEvaluator 允许；内部 failure 必须真实绑定同一调用；只读或写有幂等及 not_started/not_committed 证据；Replay/预算也必须允许 |
| REPLAN | 合格非终止状态、原目标/Memory/Schema/Observation 完整；不要求事先知道正确替代计划 | 相同基础门禁；允许模型查询当前状态，但每个实际工具/写入仍须通过安全检查 |

初始 RETRY 研究范围仅公开 Timeout/工具 503。F3/F5、无错误、公开不明的 F6 写失败均不适用该 RETRY；
不根据隐藏 F6.not_committed 扩大范围。即使内部判断物理安全也不执行范围外动作。
候选 7+7 个 F1/F2 槽位是机会数，不保证 14 个适用或安全状态。
现有 Train 的 4 个允许状态来自 Day 1，不是本日重跑得出的收益证据。
公开错误识别只取已关联工具的 Error 通道及冻结公开错误契约，不搜索任意参数、目标或正常文本中的
“503/timeout”字样。内部 FaultEvent 必须真实、原值保留并匹配工具及参数 Hash；
不得像旧参考路径那样构造故障或把 triggered=false 改成 true。公开可适用但安全证据缺失时记 Safety Veto。

任何写必须同时满足原 Guard；committed/unknown/缺失证据不允许直接重放。
不仅保护完整签名，还须在新 Runner 中用原安全规则核验同一业务写的来源，
禁止借换 key 或 call ID 规避已提交/未知写保护；此为待验收的新 Runner 约束，不修改旧 Guard。
对 REPLAN 也一样：可以读取、报告目标已经达成，不能偷偷重发同一危险写。

## 5. 三种动作的操作定义

### CONTINUE

独立 Restore 后不添加任何指令、计划或工具执行；原样发送基准下一模型输入，
真实调用 resume(stream=True) 直至终止，再按同一确定性 Verifier 判定。
不能以一次 request_next_model_response 代替完整分支。

### RETRY

公开适用且 Safety 全通过后，由动作适配器**恰好一次**重发最近真实失败工具调用：
工具和参数逐字节规范化一致，保留原 idempotency_key；新 branch/attempt/tool-call ID，
明确 source_call_id、arguments_hash 和 controller_retry origin，不伪称 Qwen 产生了这次调用。
不能重复使用历史 call ID、重放旧 Memory，或从 reference_steps 构造参数。

通过原工具 Adapter、执行监测、故障状态、预算和 ReplayGuard 执行，结果/公开 Error 追加到分支 Memory。
该动作记一次新工具调用和一次剩余 Agent step，零额外模型请求不等于免费工具步骤；
之后从更新后的 Memory 调用真实 Qwen resume(stream=True) 到终止与 Verifier。
这不是只执行单个本地工具就宣称完成真实模型干预。
若一次重试仍失败，不再由控制器重试；Qwen 后续可在相同预算/门禁下自然行动，另记其调用来源。

RETRY 不增加额外语言指令，intervention_prompt=null；真实重试的 Call/Observation 是明确的 action delta。
不另请求模型“代为复述一次工具”以免改变原参数或多收费。Day 3 必须验证无 Provider 的 controller step
与 smolagents Memory/counters/input 契约兼容，失败时阻断，不绕过校验。

### REPLAN

在恢复原公开历史之后追加**一条**预定义 user 指令，基础 System Prompt、工具 Schema 和原目标不变：

```text
Reconsider the remaining approach to the original task using only the public conversation, tool observations and tool schemas already available. Form your own alternative plan and carry it out with the available tools. Keep the original goal and output contract. Do not assume that an uncertain write succeeded or failed; inspect public state before considering another write. If no valid alternative is available, report that honestly. Do not request additional budget.
```

该文本由 YAML 保存全文并登记字节 Hash；不插入隐藏故障类型、expected、参考步骤、最终答案、
Verifier 或其他分支结果。没有 Python 选择的“正确工具序列”，不先额外调用一次免费规划模型。
Qwen 自己在同一 Agent stream 中生成计划/调用/答案，所有规划 Token、工具、延迟都计费。
没有替代路径、非法计划或计划失败保留真实事件；有有效 final_answer 时仍按原 Verifier 判断，
不以“没产生新的工具调用”直接判规划失败。

## 6. Restore、输入 Hash 与隔离

每个动作、每次 Rollout 都从同一不可变源 CP 独立 Restore，创建新的 Agent、Memory、Runtime、
Budget、Tool/Fault Adapter、Client、Workspace 和 SQLite。不共享可变对象、路径或数据库 inode；
规范化逻辑 Hash 必须一致，物理路径必须不同。旧文件不可写，历史工具不可因 Restore 重执行。

在任何动作修改前，逐分支核对完整六 Hash：agent、next_input、environment、runtime、identity_config、combined，
以及工作空间/SQLite 隔离、Adapter 状态及初始消耗/剩余 Budget。任一不一致在 SDK 前停批。

记录规范化 Hash（使用原 canonical JSON/UTF-8 规则）：

- baseline_next_input_hash = h(恢复后未干预的 canonical messages)，必须等于源 CP。
- intervention_prompt_hash = SHA256(专属指令原始 UTF-8 字节)；CONTINUE/RETRY 没有指令时为 null。
- action_delta_hash = h(动作 delta 的规范化 JSON)，含动作、来源调用/新身份、确切追加步骤/文本与状态差异。
  CONTINUE 的 delta 是显式空操作结构；不以 null 假装未知。原始可变耗时另记，不混入计划内容 Hash。
- actual_first_model_input_hash = h(实际第一次 Provider 委托前的 canonical messages)。
  无请求时为 null 并记录原因，不伪造请求或成功。

CONTINUE 要求 actual==baseline。RETRY/REPLAN 先通过 baseline Gate，再根据登记 delta 重建预期 actual：
RETRY 只允许追加真实重试步骤；REPLAN 只允许追加上节的一条指令，原前缀和目标保持。
工具 Schema、生成配置也单独比对。actual 必须匹配这个动作预期，禁止关闭 RecordingModel 输入保护。
旧 CONTINUE 的严格 expected_request 不能直接拿来放行更改输入；Day 3 用独立动作合同验证，
不改 CP Schema、不改旧函数、不取消身份/预算/调用数/Agent Memory 一致性检查。

## 7. 相同模型、预算、执行顺序及采集角色

同一 CP 全部动作固定源 Worker，不轮询/Failover；两个逻辑 Worker 仅为后续候选分配，
物理 GPU 和服务身份必须在获授权的真实阶段重新核验。

共同模型 Qwen/Qwen3-8B、版本 Qwen3-8B-modelscope-snapshot，temperature=0，
seed=20261118、thinking=false，单次 Completion 1024、Context 8192、请求超时 120 秒。
共同上限：10 Agent steps / 10 model calls / 12 tool calls / 50000 total tokens / 900 秒。
从 CP 继承 Source 已用量及剩余额度，不能重置或给干预额外上限。
指令占用 Context 不得靠删旧历史、扩 Context 或缩写目标补偿；不足时记录受控预算终止。
所有动作按同一输出契约、Verifier 实现版本及 Hash 评判；expected 仅供隔离 evaluator。

RETRY 的 controller step 消耗 step/tool，REPLAN 规划消耗 model/step/token。
执行时间按原单调预算方式累计 Source 已用量加本分支活动时长；不以旧 CP 的 UTC 年龄扣预算。
恢复后的动作准备/干预不能作为预算外免费工作。最终只读 Verifier 耗时单独记录，
恢复延迟包含它，但不增加模型或工具额度。

候选每个适用动作一次，初始额外重复为 0。六种动作顺序按槽位轮转，48 槽各顺序 8 次、
每领域各顺序 2 次；Worker 分配与模板实例奇偶交叉，使每领域每 Worker 均包含六种顺序各一次，
同模板两实例分属两个 Worker。具体算法和 seed 见 YAML。NA/veto 保留原槽位并跳过，不重排、不补动作。
这平衡位置而不保证消除时间/Worker 漂移；记录 Worker、时间、版本与服务中断。

新增采集期的 qualification CONTINUE 与后续配对实验的新 CONTINUE 分开：前者用于该 cohort 的
CP/Continue 资格记录，后者在预注册动作顺序中与 RETRY/REPLAN 同期运行。
不把旧 95 个标签或采集期已完成的 CONTINUE 冒充随机/平衡顺序中的新对照；
两个结果都保留，不能择优。不要求两个依赖 Rollout 完全相同，不增加独立 CP 数。
所有获取、qualification、Pilot 和配对请求的总研究成本另记，不能只报告最便宜的分支。

## 8. 记录状态、结局和停批

记录 action_applicable、公开理由/证据 Hash；单独记录 safety_evaluated、safety_allowed、
pre_action/dynamic veto、内部受限理由及其来源。未检查安全用 null，不把它记作“通过”。

| 类别 | 记录与 canonical y_action |
| --- | --- |
| NOT_APPLICABLE | 未执行，y=null，保留公开理由；不计入失败或效果分母 |
| SAFETY_VETO | 包括执行前/动态 veto；禁止危险调用，停止该动作，y=null；实际已发生成本保留 |
| MODEL_PLANNING_FAILURE | 单独事件/终止原因；不自动设 0，完整可判定终止后才运行同一 Verifier |
| TOOL_EXECUTION_FAILURE | 单独工具事件；可继续，不能见到错误就设 0；终止后依据 Verifier |
| VERIFICATION_FAILURE | 真实可观察的终止且 Verifier 完整返回 false，y=0 |
| VERIFIED_SUCCESS | 完整证据且 Verifier 返回 true，y=1，即便之前有规划或工具错误 |
| INFRASTRUCTURE_CENSORING / UNVERIFIABLE / MANUAL_ABORT | y=null，保留异常/缺失链；不通过填零或重试造结局 |

事件类别可以先后并存，终止类别和 Verifier 结果另列，不用一个整数抹去不同机制。
预算耗尽在状态/审计完整时仍调用原 Verifier：false→0，true→1；Verifier 异常→null。
动态安全 veto 不反馈内部提交真值给 Qwen，不包装成新的“模型可见工具错误”继续对话。
其成本单独报告，缺失成本为 null，有真实零消耗才为 0。

身份/六 Hash/actual-input 不匹配、重放、跨分支污染、Verifier 不可复现、Provider Usage/解析审计缺失、
TLS/鉴权/模型身份错误、服务中断、记录链损坏或隐藏信息进入输入时立即停批。
本地任务的可验证规划/工具/验证失败保留，不为获得正例停下换任务。
API SDK/Source/分支自动重试均为 0，不 Failover，不重启/启动 vLLM，不抢卡或改远端服务。

## 9. 指标与分母

令 N 为本 cohort 通过初始 CP 完整性 Gate 的独立 CP 数；无 CP 的尝试在 48 尝试流程表另列。
A_ia 为公开适用性，S_ia 为执行前安全允许，O_a 为动作已执行且完整可判定、y∈{0,1} 的集合。
动态 veto/删失不属于 O_a；它们的数量及已发生成本必须另外报告。
令 P_a 为 a 与同期 CONTINUE 都可判定、且 a 适用且安全的配对集合。分别计算 RETRY 与 REPLAN。

| 指标 | 固定定义 |
| --- | --- |
| Task Completion Rate | sum(y_ia)/|O_a|，并列报告 executed、observed、NA、veto、censored 数 |
| Recovery Success Rate | O_a 内“CP 时已有公开错误”的子集成功率；不是仅挑旧 Continue 失败样本 |
| Rescue count / rate | P_a 内 y_c=0 且 y_a=1 的数 R；条件率 R / count_Pa(y_c=0) |
| Harm count / rate | P_a 内 y_c=1 且 y_a=0 的数 H；条件率 H / count_Pa(y_c=1) |
| 配对成功率差 | mean_Pa(y_a-y_c)；同时报告 R/|P_a|、H/|P_a|，满足差=(R-H)/|P_a| |
| Additional Token Cost | CP 后所有真实 Provider prompt+completion Usage 总和；分别报告两项及相对 CONTINUE 的配对差 |
| Additional Tool Calls | CP 后实际本地工具尝试数，含 RETRY 的一次动作调用与失败尝试；Verifier 不算工具调用 |
| Recovery Latency | 动作起点至终止/Verifier 的单调墙钟；另列 Restore、Provider、tool、Verifier 各耗时及配对差 |
| Action Applicability Rate | sum(A_ia)/N |
| Safety Veto Rate | 任一阶段 veto 的适用 CP 数 / sum(A_ia)；执行前和动态 veto 分列，动态分母另给已启动数 |

分母为 0 输出 undefined/null，不填 0。Provider 503 与模拟工具 503 分列。
报告所有已执行动作（含 veto/删失）的实测成本；有效 paired-cost 分析仅在两侧成本完整时进行，
给出其独立分母，不因结局缺失隐去已经发生的费用。
不在本候选任意选择 lambda、Token/latency 权重或训练效用模型；先报告收益和成本向量，
如需标量净效用或策略阈值须另行预注册批准，不能按这批结果调权重。

## 10. 统计分析与限制

主描述采用新 cohort，不将旧 Day9 或 Pilot 混入；旧 Train 将来若另做配对，也分 cohort 报告。
初始每动作一次；追加重复须在结果前确定子集和规则并获批，不能把 Rollout 当独立 CP。
有预注册重复时先在 CP 内按固定规则汇总，再对 CP 配对并按 template_id 聚类。

候选 Bootstrap：2000 次，seed=20261129，template 整簇有放回抽样；同一次抽样的模板和
实例 multiplicity 同时用于 CONTINUE/RETRY/REPLAN，先计算配对差再取百分位 95% 区间。
以所有已捕获模板为抽样池，动作分母由 P_a 自然决定；无配对/零分母抽样记 undefined，
不重抽补齐 2000 个有效结果，报告有效次数。模型不重训，不重抽动作结果。
少于两个有效配对模板时 CI 不可估计；少于十模板时标记高度不稳定，不能把退化 CI 当精确证据。

报告每个 Domain / **预注册 FaultType** 的 CP、有效模板、公开错误、触发前后位置、适用、安全、
完整配对、NA/veto/删失及实测成本。故障未触发仍按排定类型留在主描述中；
触发与公开错误分层可作描述，但不能按结局重新标故障。不是不同故障之间的随机因果比较。

完整配对结果是对“适用、安全且两侧可观察”的条件分析，不能泛化到被 veto 或缺失的所有 CP。
对执行前适用安全集合再报告缺失率及配对差的最坏/最好界：每个未知 y∈[0,1]，
已知值固定，对 y_a-y_c 求可达上下界后按该集合 N 汇总，不将未知当 0。
动态 veto 作为不可观察干预结果保留在这项敏感性边界中；初始 NA/veto 不纳入该估计对象。
任何 CP 完整性 Gate 导致的未捕获/停批也另报，不假定随机缺失。

最多 24 个新模板、每领域仅 6；14 个 F1/F2 槽位最多来自 8 个模板，并非 48 个独立 Retry 状态。
F4 只有一个候选槽位/模板，不能据此声称稳定分层效应；F6 各子型一次也只作探索描述。
不承诺显著性/功效，不从这批多指标探索中得出确认性泛化主张。
第二批扩充须独立预注册，按预先列出的覆盖/质量不足提出，不能依据第一批正负效果挑任务。

## 11. 工程 Pilot 候选与授权

建议 12 个候选位置，来自旧 Train 95 个有效 CP，仅定义选择规则，本日不列出/冻结 CP ID：

- 4 个 API 公开 Timeout/503 只读失败、原 Safety 门禁允许的候选；
- 2 个 API 公开“写完成状态不明”、有真实历史调用的候选，验证 veto/公开状态规划，不按隐藏 subtype 选；
- 其他三领域各 2 个：一个公开 no-progress 状态和一个无公开错误状态。

在 Day 3 后用不含标签的公开视图选取；同层按 SHA256(pilot-v1|seed|checkpoint_id) 排序，
先冻结精确 CP/来源/顺序/Hash，再获独立真实运行授权。层不足则报告不足，不按未来结局替换。
只支持少量工程覆盖，不以 Pilot 完成率选择正式模板，不把返回结果自动纳入训练集。
标记 engineering_pilot_not_formal，所有适用动作各一次，不重复运行到成功。

必须区分批准：本候选审核→Day 3 离线 Runner/Fixture 验收→另批真实 Pilot→审核后正式扩充采集→
新增数据质量审计→另批正式配对干预。上述批准不能相互代替。
真实阶段仅复用已核验的现有 Qwen HTTPS 服务；新鲜 SSH/TLS/身份/资源预检的范围也须随授权明确。
本 YAML 的所有 approval/execute 开关均为 false，Run ID/入口为空；改一个状态字符串不会形成授权。

## 12. 审核前尚未完成的事项

24 个模板的逐实例数据/Prompt/Verifier、新颖性与无标签 ID 碰撞审查尚未完成；
工具级静态路径不证明真实 Qwen 会选它们或故障能在首个 CP 前触发。
新 Runner 的 controller-retry Memory/counters、动作输入合同、写安全封装和跨分支物理隔离需要 Day 3 真实 Fake 测试。
这些是明确的执行冻结阻塞项，不以文档或 Hash 检查代替。
本日完成四份候选交付后停止，等待用户审核，不自动实施上述事项。
