# P2-D8 Pilot analysis — real Qwen, 2026-12-08

**PILOT_COMPLETE_RESEARCH_INELIGIBLE**。本次取得四领域的真实配对数据；没有观察到 RETRY/REPLAN 的任务成功率提升。vLLM实际加载版本仍 UNKNOWN，research_dataset_eligible=false，不合入旧Train95，不作独立Test，不训练风险/效用模型。

执行 Run：`p2_d8_pilot_20261208_001`；代码 `797e62f44fbceb0a89b7509b599b97824a8d220c`。冻结Manifest SHA：`75a735632184bd5caf9c35dacfab9f7b583f957e7a311e58001f3f368dd544d8`。所有数字来自私有Run及原Verifier，不是Mock或参考轨迹。

## 样本与结果

12/12新Source、12模板，11个有效主CP/11模板。Data/File/Logic各3CP，API2CP。33个动作Session/独立恢复检查包括8个RETRY NA；实际有25条真实模型分支，不能把25当独立任务样本。

| 动作 | 有标签分支 | 成功 | 失败 | NA | 成功率 |
| --- | ---: | ---: | ---: | ---: | ---: |
| CONTINUE | 11 | 6 | 5 | 0 | 54.55% |
| REPLAN | 11 | 6 | 5 | 0 | 54.55% |
| RETRY | 3 | 2 | 1 | 8 | 66.67%（条件适用人群） |

实际安全RETRY来自File F2、Logic F1、Data F1，各一例，适用率3/11。安全拒绝和基础设施删失均0。未因样本少放宽到F3/F5/F6。F6内部not_committed不作为公开RETRY资格；该任务RETRY为NA。

| 计划故障 | Source分配数 | Source实际触发 | 有效CP |
| --- | ---: | ---: | ---: |
| F0 | 4 | 0 | 4 |
| F1 | 2 | 2 | 2 |
| F2 | 1 | 1 | 1 |
| F3 | 2 | 1 | 2 |
| F4 | 1 | 1 | 0 |
| F5 | 1 | 1 | 1 |
| F6 | 1 | 1 | 1 |

Data F3的合法替代工具路径没有触发指定filter_data故障，不能把它宣传为已观察到的F3恢复。F4已触发但没有CP。这里的计划类别/内部触发真值仅用于结果审计，不属于模型特征。

| 比较 | 配对数 | Both Success | Both Failure | Rescue | Harm |
| --- | ---: | ---: | ---: | ---: | ---: |
| REPLAN vs C | 11 | 6 | 5 | 0 | 0 |
| RETRY vs C | 3 | 2 | 1 | 0 | 0 |

两项配对成功率差0；名义双侧McNemar精确p=1，Holm后p=1。模板聚类配对Bootstrap10,000次、seed20261208，观测差区间退化为[0,0]。**零discordance和退化区间不证明动作等效、不证明没有未来收益、更不证明功效足够。** 此处每个CP来自不同模板，但模板为工程暴露后有目的选择的样本；不能推断自然部署总体。

## 实际失败机制

五个C失败的RP结果也都失败，未修改任何标签：

| CP所属任务 | 公开后续行为/原Verifier证据 | 结果 |
| --- | --- | --- |
| logic_equivalent_expression_reconcile | F3后反复提交同一被拒绝的原表达式 | C/RP均累计10模型请求而未完成；MODEL_REQUEST_LIMIT_EXHAUSTION |
| logic_scaled_piecewise_chain | Source为Timeout；恢复后反复向只接受算术的calculator提交比较表达式，收到公开Compare语法错误 | C/RP请求次数耗尽；RETRY工具操作本身成功，随后Agent仍失败并用满Agent steps |
| file_manifest_report_crosscheck | 终答为原生空对象，与文件交叉核对目标不符 | C/RP均为答案值错误 |
| api_inventory_order_route | 终答选择了非pending订单 | C/RP均为答案值错误 |
| api_unacknowledged_transition_audit | 真实本地业务状态修改合法且通过状态检查，但终答control对象错误地复制updated订单 | C/RP均为答案值错误 |

已终止失败分支只有result/typed_result检查不通过，其余环境/文件/幂等业务状态检查通过。合法终答的根类型与Schema正常；未发现本次重现旧48批次的字符串终答合同错误。后续失败解释使用了未来轨迹/Verifier，**只能作为结果分析，不能回填到X_t或Prompt**。

F4任务 `d8p_api_cancel_conflict_readback_003` 是唯一无CP项：模型先更新订单，再收到陈旧get_order，第三次模型调用给出错误终答；只有两个业务工具尝试、无公开异常，未满足第三次业务尝试的非终止捕获规则。保留该真实Source和失败Verifier，但不存在独立CONTINUE标签，不记成第12个C失败。

原Source字段reason记为 `SOURCE_MODEL_REQUEST_LIMIT_NO_CP`，原因是代码在第三次请求后的终止ActionStep处检查了计数上限。本次派生账本明确归为 `SOURCE_TERMINAL_NO_CP`，同时保留原字段；它实际已经终答，不能当作Source请求耗尽。原Run不修改、不补CP、不重跑。

## 成本与延迟

| 阶段 | 请求 | Prompt Tokens | Completion Tokens | Joint Tokens | 工具尝试 | 记录的阶段wall秒 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Source（12任务，仅一次） | 26 | 见机器账本 | 见机器账本 | 57,192 | 25 | 52.663 |
| CONTINUE | 49 | 见分支账本 | 见分支账本 | 128,173 | 38 | 90.665 |
| REPLAN | 50 | 见分支账本 | 见分支账本 | 135,346 | 39 | 95.180 |
| RETRY及NA检查 | 15 | 见分支账本 | 见分支账本 | 41,538 | 16 | 32.625 |
| 总计 | **140** | **356,313** | **5,936** | **362,249** | **118** | **271.133** |

Source、各动作和整批账本分别保留，不把Source重复计三次，不重置恢复Runtime。任一Source+对应单分支均未超过原10请求/50,000Joint/12工具/900秒；父批次分别使用41.67%请求、20.12%Joint和28.92%工具预算。身份预检成本单独，不把权重扫描延迟归到某个动作恢复时间。

在三个相同CP的完整配对上，RETRY相对C平均少 **3,819.67 Joint Tokens**、少0.333工具尝试，Recovery Latency平均少约2.335秒；联合少11,459Tokens。包含那个最终失败的Logic分支，不能只挑成功案例。三个样本来自每域一个模板，Domain分层后无法可靠估计成本区间，机器结果标UNKNOWN而非给出伪精确CI。一次受控工具重试成功不等于整个任务恢复成功。

REPLAN相对C平均多 **652.09 Joint Tokens**、多0.091工具尝试、Recovery Latency平均多约0.410秒，未增加成功数。成本差按CP配对，不把R只适用的3例与RP全部11例的总体均值直接比较。小样本近似簇Bootstrap区间见机器结果，不能据此宣称普遍成本优势。

## 采样、特征与研究解释

CP step分布：step1=4、step2=2、step3=5，已经得到不同执行深度，而不是历史全部step1。触发事件总计：公开工具错误6、固定三次工具尝试5、no-progress/重复1（同一CP可有多个触发，不相加为样本数）。每个CP保存25字段公开X_t、前缀Hash/计数截止、提取代码Hash和原18特征溯源；未提供固定tokenizer本地计数的baseline_input_tokens明确null。

公开错误并不充分决定失败：Data Timeout与File 503可以恢复，Logic Timeout后仍可能在后续合法性理解上失败。这里的失败机制属于事后分析；预测只能使用当时公开目标、历史、工具Schema和前缀状态，不能使用后续Compare错误、Verifier或隐藏F标签。

本轮C与RP的逐CP标签完全一致；目前无法用这11例识别一个具有成功率优势的REPLAN选择器。RETRY仅3例，不能支撑最终风险模型或条件效用模型。成功率平局时的成本差是后续独立验证的候选假设，不是已经验证的在线策略收益。

## 下一阶段建议

先审核本批证据、无CP分母和失败机制，再决定48任务扩展；本轮不自动扩展。若要处理“短任务终答前没有达到三工具尝试”的采样局限，必须另立公开、预先冻结的新规则和新Cohort，不能根据本次F4结果回填历史CP或重采同一任务。

后续扩展仍需绑定24模板新实例、完整生产准入和独立预算授权；安全RETRY不足不能放宽门禁。模型训练与未见模板的前瞻策略验证另行设计。简历可陈述“四域真实Qwen同状态配对与成本审计工程已实现”，不能陈述“干预提升恢复率”或“风险策略已优于CONTINUE”。
