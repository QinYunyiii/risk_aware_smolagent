# P2-D8 Statistical Analysis Plan v1

2026-12-08 Asia/Shanghai；**PROPOSED_NOT_APPROVED_NOT_EXECUTABLE**。本文件预注册提案，不运行模型训练或效果检验。关联 `p2_d8_experiment_protocol_v1.md`、候选 Manifest、特征 Schema 和预算 YAML。

## 单位、人群和估计目标

采样单位为一次新 Task Instance 的唯一主 Checkpoint；动作是在同一 CP 下独立恢复的配对干预。template_id 为聚类单位，Domain 为预注册分层。48 扩展最多 48 CP、24 模板簇，每域 6 簇；Pilot 最多 12 CP、12 簇、每域 3 簇，纯工程描述，不并入扩展主分析。Source 前终止/未捕获任务仍计入招募流程，不能用其他任务补齐。

主要报告两个 action-specific 效果：`Δ_a=mean(Y_a−Y_C)`，a∈{RETRY, REPLAN}，仅在各自适用、安全且 C/a 均有标签的配对人群。两种比较的样本和总体不同，不能直接比较它们的表观成功率。额外在 C/R/RP 三方共同可执行完整对上作探索比较，不能强迫补齐 RETRY。

成功率、恢复率、Rescue/Harm 统一写明分母：

- Task Completion Rate：可观察且合法可执行动作分支的 Verifier 成功数/该动作可用标签数；另列所有计划任务流程。
- Recovery Success Rate：CP 有公开错误/无进展信号的人群中动作成功率；不能按 hidden fault 或未来失败来选该人群。
- Rescue 数 `n01`：C=0,a=1；Harm 数 `n10`：C=1,a=0。
- 配对成功率差 `(n01−n10)/n_pair`；联合 Rescue/Harm 率分别除以 n_pair。
- 条件 Rescue Rate 除以配对中 C=0 数，条件 Harm Rate 除以配对中 C=1 数；分母 0 时报告 NA，不写 0%。
- Applicability Rate：公开适用数/具有足够公开证据的 CP 数；未知数量另列。Safety Veto Rate：Veto 数/已检查的适用动作数。工程指标不能混入 y=0。

故障分配类别和内部提交模式只用于结果分层/安全审计，不用于模型输入、CP 捕获或挑选效果。必须同时报告 assigned 与 realized trigger，支持矩阵里的结构性空格不补齐。Domain/FaultType/F6 mode 分层均探索性，小分母只列计数，不作功效或泛化保证。

## 缺失、有限预算和删失

NA、Safety Veto、Infrastructure Censoring、Integrity Stop、Not Run 的 Y=null，分列数量及原因，不能填 0。预算公平前提是每动作恢复相同 s、独立使用 B−s；实际耗尽请求、Joint、工具、Agent step、任务 wall 或 Context 且执行证据完整时是有限预算策略的失败 Y=0，单列 BUDGET_EXHAUSTION 子类。Provider/SSH 中断造成的超时是删失，不能同任务 wall 耗尽混淆。

主要分析 complete eligible pairs，另列计划→Source→CP→适用→安全→可观察→配对流程。对删失报告二元效果的极端上下界（可行的缺失分支全成功/全失败），不使用未来标签插补。若严重异常停批，报告部分结果且不补任务；不把 partial 当已完成 48 CP。

## McNemar、Bootstrap 和多重比较

1. 对每种干预给出 2×2 配对表。McNemar 双侧精确检验：discordant 数 d=n01+n10，`p=min(1, 2*P[Binomial(d,0.5) <= min(n01,n10)])`；d=0 时 p=1。
2. 两个预注册主比较 RETRY vs C、REPLAN vs C 使用 Holm step-down，family α=0.05。缺少可检验配对时该项记不可估计并不作显著性声明；不得减少比较家族后重新包装为预注册结论。报告原始及校正 p。
3. **CP 级 McNemar 的“精确”条件要求配对之间独立，而同模板两个实例可能相关。** 因此该 p 仅作为名义、描述性配对结果；不得把它称为模板聚类后仍精确的总体推断。
4. 不确定性主报告为配对 **template-clustered Bootstrap**：10,000 次、seed=20261208，按 Domain 分层有放回抽取完整模板簇，保留同模板所有实例、全部动作/缺失结构和配对关系。每次重新计算 Δ、Rescue/Harm、成本差；取 2.5/97.5 百分位区间。绝不独立重采样动作分支。可估计 replicate 数和空 RETRY 分母次数须报告；有效 replicate 不足 95% 时 CI=UNKNOWN。
5. 聚类 CI 为近似区间、每域 6 簇仍很小；Pilot 每域 3 簇只作描述。两比较家族可附 97.5% 边际 CI 作为保守多重性展示，不把普通 95% 区间误称为 familywise 95%。
6. 零 discordance 导致 Bootstrap [0,0] 是观测数据退化，不是“证明没有效果”或功效足够。可以报告按模板整簇交换动作标签的随机化敏感性分析，但只有成对动作可交换的额外假设合理时才解释；不能把这种分析当动作本身随机分配的证据。随机化的是执行顺序，不是把样本随机分到动作。

不按效果中途停试、不补齐失败/成功比例、不根据 p 值新增样本。任何独立第二批必须新协议/授权。48 attempts 不是样本量功效保证，实际 RETRY 可能远少于 17。模板覆盖、真实 C 失败数、有效 discordance 和删失决定后续是否有研究价值。

## 成本、延迟和效用

Source 成本每任务仅记一次；各动作列增量 Prompt/Completion/Joint Tokens、请求、业务工具尝试、Agent steps、Provider wall、恢复到 Verifier 的 Recovery Latency。控制器 RETRY 真实多一次工具和 step，不制造虚拟模型请求；Agent 自发重试与控制器重试分别计数。Unknown usage 保留成本区间/保守上界，不捏造精确点值。

配对 `ΔToken=T_a−T_C`、`ΔLatency=L_a−L_C` 可以为负；报告均值、中位数、簇 Bootstrap 区间、总成本和分层分布。记录动作执行位置/时段，做顺序敏感性分析，不能把共享服务器负载变化当恢复能力。恢复/验证/动作规划和不成功执行也计费，Source 不混入某个分支优势。

主要效用 `U_a=Y_a`，成本为单独次要结果；相同成功概率时选择预测较低 Joint Tokens，再以延迟打破平局，最终固定动作顺序 C→RETRY→REPLAN。探索敏感性 `U_a=Y_a−λ_T*T_a/J_remaining−λ_L*L_a/W_remaining`，预先固定 λ_T,λ_L∈{0,0.01,0.05,0.1}；不根据新标签挑最佳权重，所有网格均披露为探索性。不可用动作从可选集排除，不能赋予 0 效用。

Oracle 最优动作是该 CP 可用动作中 U 最大的**集合**，允许并列。它是事后描述，不可作为 X_t，也不能报告成已实现的线上策略。未观察动作不补 oracle 标签。

## 风险预测 Logistic Regression Baseline

目的为预测 `P(Y_continue=0|X_t)`。只用新扩展中合法可用 C 标签；不自动并入历史全失败合同问题数据、旧 Train95、Pilot 或历史 B2。X_t 见独立 Schema，剔除身份/隐藏字段；每特征保留前缀事件溯源。当前未实现提取器，不训练。

外层 6 折按模板分组，并按 Domain 固定每折留出 1 个模板（共 4 模板、最多 8 CP），其余 20 模板训练；确定性 seed=20261208，折分配在看标签前冻结。一个模板所有实例及全部动作永远同折。报告有效任务/模板数和每折两类数量。不能以 branch 为独立样本随机切分。

预处理仅训练折：数值中位数填充+缺失指示、标准化；类别常量缺失+one-hot(handle_unknown=ignore)。L2 LogisticRegression，C=1.0、class_weight=None、max_iter=1000、seed 固定；不调参。无类别或有效失败/成功模板过少时停止该折训练、标记 NOT_ESTIMABLE，不伪造 AUC/OOF。

报告 OOF AUROC、AUPRC（失败正类）、Brier、log loss、校准图及按模板 Bootstrap 区间，固定 0.5 阈值的混淆表仅描述；与训练折失败基率常数预测作比较。若需要调整特征、正则、阈值或校准，用内层 template-grouped CV 并新版本，不用留出折/未来验证标签调参。小样本高维风险：25 个候选特征只供审阅，样本不足时优先报告不可估计，不通过结果驱动删特征制造提升。

## Action Utility Estimator 和策略

每动作单独预测成功概率（固定同类 L2 LR）及 `log1p` Token/延迟（固定 Ridge α=1）。仅使用该动作公开适用、安全且结果可观测的数据；无足够独立模板或无两类时记不可估计，按安全默认 CONTINUE，不承诺存在可训练的 RETRY 模型。阶段内只做分组 OOF 探索估计，成本模型也不能见未来折结果。

策略执行前先依据当时公开信息计算可用动作，再由内部安全门禁 Veto；安全信息不作为预测特征。按固定效用/平局规则选择，未训练可估计的动作不通过均值回填假装预测成功。报告 coverage、abstention、与 always-C 的配对差，任何“策略收益”必须来自留出模板 OOF 或前瞻性新实验，不能使用训练内 oracle。

## 独立前瞻性策略验证

48 扩展完成后，先冻结特征、模型、阈值/成本规则、代码/数据 Hash；再提出一个**未被当前模板设计/调试暴露的新模板 Cohort**。建议起点四域各 2 新模板、每模板 2 实例（16 CP 目标），功效仍未知，须独立设计、离线验收、预算和授权。当前预算不包含这批任务，也不授权创建或运行。

在前瞻样本同一新 CP 比较 always-C 与冻结策略选择动作，独立 Restore、公平剩余预算、随机执行顺序，按模板聚类分析。不得先看到 C 的结果再决定策略动作或纳入样本；NA/Veto/censor 的处理事先冻结。

仅对现有 24 模板生成新实例，可称时间前瞻的**同模板验证**，不能声称未见模板泛化。旧 Validation 汇总访问披露和所有工程调试暴露继续保留。不重新利用旧 Test 标签选择模型。vLLM UNKNOWN 期间所有产物保持工程探索资格，元数据核实后也需重新审核完整研究资格，不能自动追认。
