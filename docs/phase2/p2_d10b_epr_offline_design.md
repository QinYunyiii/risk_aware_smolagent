# P2-D10-B — Evidence-Preserving Replanning 离线设计

日期：2026-12-09，Asia/Shanghai。基线：`1ed8dd56e0dd61b9e06f08c9fc446293030e1594`。

本版是 **Evidence-aware Candidate Plan Validator**，不包含 LLM Planner、Agent 执行器或生产部署。
离线工程状态为 `D10B_COMPLETE_OFFLINE_PASS`；不表示 EPR 恢复率得到改善。
vLLM 运行软件版本仍 UNKNOWN，`research_dataset_eligible=false`。

## 1. 动机和范围

D10-A 的 9 条 Harm 比较共享 7 个 CP，来自四个模板。9 条 Source 消息均保留，
4 个 CP 尚无成功业务 Observation；没有记录原始自由文本计划。
本原型检查来源、筛选血缘、语义类型、未完成义务和滚动冲突，不假设历史消息被删除。
两个数值通过但来源不完整的历史分支作为特殊负例，原 Y 不变。

支持八种明确的公开目标形式：双谓词均值、双谓词总量与计数、A 均值/B 计数门控、
跨文件 units/row_count 对账、ticket 引用身份、index/report 身份、双账本差额、count/mean 联结。
解析采用完整公开句式匹配，不按 Template ID 猜测含义。
历史所选 16 CP 中 12 个支持分解，另外 3 个 API CP 和 1 个 Logic CP 为 UNKNOWN。
这不是覆盖所有四域任务的通用语义解析器。

## 2. 模块与信任边界

新命名空间为 `src/risk_agent_epr/`；现有 `src/risk_agent/` 完全不变。

| 模块 | 职责 |
|---|---|
| `public.py` | 严格白名单 PublicTaskView、公开句式和约束分解 |
| `models.py` | 冻结数据类型、事件/状态 Hash、累计预算和候选接口 |
| `ledger.py` | Evidence/Obligation 两本账；局部关系、来源与失效版本 |
| `candidate.py` | 不可信候选解析；禁止伪装成历史回放模式 |
| `validator.py` | 来源/约束/类型/预算检查，五类结果，无修复或执行 |
| `relations.py` | 本分支已发生 Observation 与输出的公开关系检查 |
| `updater.py` | 新事件追加、证据失效、Obligation 版本更新 |
| `fixtures.py` | 人工构造的合法/非法候选与预定义结构 Oracle |
| `history.py` | Hash 核验的只读公开投影、Observed Action Path 回放 |
| `evaluation.py` | 隔离的标签关联和 Fixture 指标 |
| `offline.py` | 离线组装、网络禁用、Schema/交付一致性 |

```mermaid
flowchart LR
    P[公开目标与工具合同] --> V[PublicTaskView]
    O[到当前时刻的本分支事件] --> E[Evidence Ledger]
    V --> L[Obligation Ledger]
    E --> L
    C[外部提供的候选计划] --> X[Consistency Validator]
    V --> X
    E --> X
    L --> X
    B[继承的累计预算] --> X
    X --> R[ACCEPT / REJECT / UNKNOWN / NEEDS_REFRESH / BLOCKED_BUDGET]
    O --> U[Rolling Updater]
    U --> E
    R --> F[冻结检查输出]
    F --> A[隔离 Evaluation 关联历史标签]
```

公开输入白名单只有 task_id、template_id、domain、public_goal、public_tool_contracts、
answer_contract_ref、public_definition_ref。原始 TaskSpec 不可直接传入。
公开工具合同只接收 description、inputs、output_type、output_schema，允许合法动态字段，
例如 calculator 的 `y` 参数；不能把同名字母一律误认成评估标签。

不读取 expected.result/reference_steps 来构造算法输入，不将 Fault、Verifier、最终标签、
另一分支数据或未来 Observation 传入核心。历史适配器加载混合审计容器后立即白名单投影，
丢弃 posthoc targets/usage 等字段，且不能解析 results.json/LABEL_ONLY_POSTHOC 引用。
Evaluation 在检查输出持久化冻结后，才具名提取原 Y 和固定匹配关系。
这些案例本来就依据已知 Harm 选择，绝不是标签盲选的独立测试集。

## 3. Evidence Ledger

每条 Evidence 记录独立 ID、事件引用及 Hash、可见 Step/事件序号、owner/version、
scope/predicates、columns/unit/metric、变换依赖、状态、Lock Eligibility、核验范围、
生效 Step、失效引用和不可变 revision。
`payload_json` 仅在本地内存使用；历史导出只有 payload SHA-256，不复制记录、文本或答案。

状态：TOOL_REPORTED、PUBLIC_RELATION_CHECKED、ERROR_ONLY、CONFLICTED、INVALIDATED、UNKNOWN。
Lock Eligibility 独立为 VERIFIED_PRESERVE、NOT_LOCKABLE、UNKNOWN。

局部可核验关系包括：对已观察输入执行相同公开过滤谓词，以及带来源的分组 sum/mean/row_count
与工具输出一致。这只证明公开输入与输出之间的关系，不证明输入真实、当前文件仍新鲜，
也不证明整个任务已完成。原始 read 成功始终仅为 TOOL_REPORTED，不自动锁定。

额外记录 `selection_completeness`：

- REPORTED_FULL_SOURCE：公开 read 自称返回完整来源，仍不是真值证书。
- PUBLIC_TRANSFORM_COMPLETE：对该公开输入完整应用了可核验变换。
- UNKNOWN：只有任意子集、歧义来源或缺少完整选择证明。
- NOT_APPLICABLE：错误/文件文本等无行集合完整性含义的事件。

VERIFIED_PRESERVE 必须同时有明确来源、scope、语义、局部关系和选择完整性，且无冲突/失效。
它锁定的是当前事件快照上的局部关系，不能授权跨时间、跨版本复用。
原始历史文件版本保持 UNKNOWN；不会用 mtime 或虚构版本补齐 freshness。
候选明确要求 current-version 而不能证明时，返回 NEEDS_REFRESH。

相等数值不能合并 A/B；记录归属按可观察数据流和行的多重集合检查。
两个来源内容相同、多个 scope 产生同一结果、空集来源歧义时保持 UNKNOWN。
能证明是某来源的任意子集，也不能据此证明覆盖了任务所需总体。

## 4. Obligation Ledger

约束记录 public_constraint_ref、谓词、来源、scope、语义/单位、依赖、completion_criteria、
支持 Evidence ID 和状态。状态为 UNRESOLVED、PARTIALLY_SUPPORTED、PUBLICLY_SUPPORTED、CONFLICTED、UNKNOWN。

已知目标但尚未执行为 UNRESOLVED；无法可靠分解或无法证明选择完整性为 UNKNOWN。
只有有局部证据支持的约束才进入 PUBLICLY_SUPPORTED，最终联合约束不能凭工具成功直接完成。
例如 region 已筛选，value 阈值仍待完成；A 的 mean 与 B 的 row_count 是独立义务。
公开约束引用中的 `#constraint/n` 为解析器生成的约束标识，源文本由前面的真实 Goal 引用追溯，
不是伪称原文件存在该 JSON Pointer。Answer Contract 引用则使用真实 tool_registry 数组索引。

重规划必须覆盖全部已知硬约束。已完成约束需要保存对应证据或给出合法重算；
不能只写 addressed_obligation_ids 就冒充覆盖。Validator 读取纯 snapshot，不修改两本账。

## 5. Candidate Plan 和类型检查

`schemas/p2_d10b_epr_schema_v1.json` 包含：

- `$defs/candidate_input`：未来调用者的严格结构化输入，仅 PROPOSED。
- `$defs/plan`：导出用的摘要；最终输出只有 Hash。
- Evidence、Obligation、Step、Budget、Issue、Validation、Fixture 与五份交付 JSON 的定义。

Plan 绑定 checkpoint_id、public_view_hash、budget_ledger_id 和 Source 后累计消耗；
包含保留证据、所有义务、带依赖的步骤和完整维度预算估计。
Step 包含 operation/source、多个 predicates、column/group_by/unit/metric、依赖、
期望返回类型和重验证理由。依赖必须存在、无循环且按合法顺序产生。
Records 操作不能在空账本中凭声明 source 伪造输入。

过滤顺序和工具路径可以改变。count_gate 必须保留 B.row_count >= 2；
reconciliation 必须保留 A/B units_sum 相等且 row_count 不等，不能只靠关系名称宣称覆盖。
mean/sum、row_count/group_count、units/value、category/identifier 明确区分。
原公开工具的 count 也需要 numeric value_column，不能拿 category 充当该列。

ACCEPT 表示受支持范围内的候选结构与当前公开证据不冲突，**不保证未来工具结果、最终正确性或恢复成功**。
合法候选可尚无 Evidence，只要有明确的未来读取/计算依赖；不会因需要读取而虚构已成功数据。

统一 Issue 包含 violation_code、受影响 Evidence/Obligation/Step、source_refs、explanation、uncertainty。
已确认违反条件 REJECT；缺证 UNKNOWN；陈旧/冲突 NEEDS_REFRESH；累计预算不足 BLOCKED_BUDGET。
无新信息的重复聚合作为 REDUNDANT_AGGREGATE 成本警告，不自动等同失败。
有公开来源依据的 freshness/conflict/independent verification 可重复检查。
不存在自动修复、补发模型请求、切换动作或执行候选的入口。

## 6. Rolling 更新与输出检查

RollingEvidenceUpdater 克隆同 CP 公开前缀，接收已发生的 PublicEvent，
先追加新证据，再追加 Obligation snapshot。旧对象和历史 revision 均不回写。
公开版本变化使旧证据及派生链失效；同版本矛盾进入 CONFLICTED。
新的 read 仍为 TOOL_REPORTED，不能把旧 UNKNOWN 静默升级。
ERROR_ONLY 可保留为历史，但不能用作数据依赖或完成证明。

在每条历史调用之前，仅检查当时已到达的前缀；之后才加入该条 Observation。
完整 Observed Action Path 另外在实际终止时检查。
若账本包含比检查时刻更晚的事件，立即拒绝，不读取其 payload 推断过去状态。
数据最后输出只与本分支已读来源比较，不借另一分支补齐 A 或 B。
文件条目身份可核验，但完整发现全部引用的证明尚未实现，保持 UNKNOWN。

## 7. 预算合同

Budget 是独立不可变数据，含 limits、consumed、inherited Source floor、reserved、minimum_followup。
检查 model_requests、joint_tokens、tool_attempts、wall_seconds、agent_steps；
必须同 ledger ID、同累计 consumed，不允许 Restore 重置。
估计加必要后续预留不得超过剩余额度，显式工具数不能高于声称的预算。
预留与实际消耗分开，不释放或改写任何历史预算。

历史回放的 OBSERVED_* 是内部诊断模式，不会重新扣减历史消耗，也不会为新执行提供预算。
不可信候选无法选择该模式绕过约束覆盖检查。
未来真正接线时，账本/规划 Prompt、模型修正和本地验证开销都须纳入原 Source 剩余硬预算，
当前尚无实际模型 Token 开销测量。

## 8. 可供未来 Harness 使用的接口

```python
view = PublicTaskView.from_public(public_fields)  # 可信公开投影，不是原 TaskSpec
prefix = EvidenceLedger(view, checkpoint_id=checkpoint_id)
rolling = RollingEvidenceUpdater(prefix)
rolling.observe(public_event)                    # 仅追加已有 Observation
decision = validate_candidate(
    view, rolling.evidence, candidate_json, inherited_budget,
    at_step=current_step, obligations=rolling.obligations,
)
```

这段接口不生成计划、不执行工具、不调用模型。
未来计划必须来自真实 Qwen；Python 只能检查公开关系，不代替 Qwen 生成 evaluator 参考计划。
真正调用前仍须保留原 Runner、Restore、SafetyGuard、ReplayGuard、Verifier 和原输入合同。

## 9. 验证和后续边界

27 个预定义 Fixture、108 个新增测试及 29 个 D10-A 回归；指标与局限见
[离线报告](daily_reports/p2_d10b_epr_offline_report.md)。
原始 5,552 文件、D10-A、全部生产代码、Prompt、Verifier、历史标签和预算不变。

下一步值得做受控工程验证，但须先另行审核实际 Harness 接线、Qwen 结构化输出能力、
拒绝/UNKNOWN/刷新策略、同预算成本、候选与真实工具调用一致性及新任务授权。
已知 Harm 只能作回归；正式效果须使用未见实例和独立前瞻性比较。
本轮没有授权、启动或部署任何后续真实实验。
