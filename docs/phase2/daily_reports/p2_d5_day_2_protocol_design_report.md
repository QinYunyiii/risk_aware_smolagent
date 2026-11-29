# P2-D5 Day 2 — Protocol Design Report

日期：2026-11-29，Asia/Shanghai。

## Objectives

完成独立干预扩充的候选协议、48 次 Source 分配、动作/安全/输入合同、统计与授权边界。
本日仅设计与本地静态检查，交付后停止。

**Status: CONDITIONAL PASS。** 四份候选文件及静态检查完成；不代表研究协议已经批准，
也不代表 24 个模板已完成渲染、新颖性和 Verifier Fixture 验收或可进行真实执行。
YAML 和 Manifest 均为 **PROPOSED_NOT_APPROVED_NOT_EXECUTABLE**。

## Initial State and Reading

初始 HEAD：`9c1d32cbd0154bba1464dd593586033b7fa62851`，main，工作区干净。
已完整审阅用户指定的 Day 1 日报/JSON、Checkpoint Protocol、正式生产者说明、
RetrySafetyEvaluator、BranchApplicabilityEvaluator、旧 Intervention Runner/Scenarios 和 FormalContinueRunner。
另检查实际工具 Registry、公开 Schema、四领域工具、FaultInjector/FormalFaultInjector、
ContinueOutcomeEvaluator、readonly-refresh、预算/模型配置及旧 CLI 的固定计划加载路径。

本轮不读取新的 Validation/Test 标签。Day 1 已披露历史文档夹带 Validation 汇总的意外暴露，
在协议、配置和 Manifest 中继续保留；不能声称 Validation 从未被访问。
48 槽设计依据是 Day 1 Train 的动作覆盖和当前代码支持，不根据干预结果或验证集标签调整。

## Local Environment Work

新增四份文件；没有修改任何旧源码、配置、清单、任务、Release、模型或标签。
本地设计证据：`runs/phase2_p2_d5_day2_design/p2_d5_day2_20261129_75f2237f/`。
这是设计检查目录，不是新正式采集 Run。
私有辅助脚本只解析文档/YAML/JSON、AST 和 Hash，不导入 risk_agent 的执行模块。
没有构造 Agent、Environment、模型 Client 或恢复/执行任何历史任务。

## Remote Environment Work

实验室 SSH、Tunnel、TLS/HTTP、Qwen、GPU、vLLM、Docker 操作均为 0。
API Key、CA 内容及远端运行状态均不需要读取。没有远端资源需释放。
验收后的 GitHub Push 仅为文档交付，另记收据，不是实验服务器访问。

## Work Completed

### 三种动作的候选最终定义

| 动作 | 操作语义 | 输入和预算 |
| --- | --- | --- |
| CONTINUE | 独立恢复原状态，真实 resume(stream=True) 到终止，再执行同一 Verifier | 原始首次输入，不增加指令 |
| RETRY | 唯一绑定最近公开 Timeout/503 失败调用，Safety 全通过后原工具/原参数一次重试，再交回 Qwen 到终止 | 新调用身份，保留原幂等键；一次 step/tool charge，不增加上限，不伪称该调用由 Qwen 生成 |
| REPLAN | 原公开历史后追加一条固定 user 指令，由 Qwen 自行规划并执行到终止 | 无参考计划或额外免费规划请求；所有规划开销计入同一预算 |

RETRY 不改参数去“修好”错误，不自动连试；F3/F5 和范围外写错误不因物理只读而强行纳入。
后续 Qwen 自然行动与控制器的一次重试分开记录。REPLAN 的完整指令及 UTF-8 Hash 位于 YAML。
原 System Prompt、目标、基础 Schema、模型版本、temperature、token/step/tool/model/wall 限额保持一致。

### 48 次候选分配与具体槽位

| Domain | F0 | F1 | F2 | F3 | F4 | F5 | F6 | 总数 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| data_analysis | 4 | 2 | 2 | 2 | 0 | 2 | 0 | 12 |
| file_retrieval | 4 | 2 | 2 | 2 | 0 | 2 | 0 | 12 |
| calculation_logic | 4 | 2 | 2 | 2 | 0 | 2 | 0 | 12 |
| api_workflow | 3 | 1 | 1 | 1 | 1 | 2 | 3 | 12 |
| 合计 | 15 | 7 | 7 | 7 | 1 | 8 | 3 | 48 |

YAML 的 candidate_templates / candidate_slots 给出全部 24 个概念、48 个候选 Task ID、
Domain、实例/fault seed、故障目标、内部参数、逻辑 Worker 与动作顺序。
候选 ID 不等于已渲染的生产 TaskSpec；所有 task_spec_rendered=false。

| Domain | 六个设计概念（每项两个实例） | 两实例故障顺序 |
| --- | --- | --- |
| Data | 跨账本余额、跨表计数门控均值、双阈值区域汇总、跨文件单位核对、双谓词均值、计数/均值一致性 | 00、00、11、22、33、55 |
| File | 索引/报告交叉证据、版本冲突证据、owner/scope 核对、引用链端点、双查询交集、大小写引用确认 | 00、00、11、22、33、55 |
| Logic | 双转换核对、分段单位预算、阈值缩放链、量纲总和、等价表达式核对、守恒拆分链 | 00、00、11、22、33、55 |
| API | 库存/订单路由、关联订单依赖、发运确认/控制订单回读、取消/冲突回读、未确认写审计、无进展状态比较 | 00、01、23、46(committed)、6(not_committed)/6(unknown)、55 |

每槽最多一次 Source，未捕获/未触发不补样、不改标签。新 cohort 不按成功失败比例筛选资格。
仍在第一个合格 Observation/Error 后捕获；不为获得错误状态延迟到 step 2/3。
新模板必须审查实质目标/依赖/合法解法；不靠改 ID、表面数字或借用隐藏答案冒充扩充。

### 工具与故障支持矩阵

| 领域 | F1 目标 | F2 目标 | F3 目标和公开合法修正空间 | F5 目标 |
| --- | --- | --- | --- | --- |
| Data | read_csv | read_csv | filter_data；可改用 read_csv + filter_records 保持两项公开过滤条件 | read_csv |
| File | list_files | read_file | search_files；list_files + search_paths 保持目录/查询词 | list_files |
| Logic | calculator | unit_converter | calculator；按公开数学关系构造不同合法等价表达式 | calculator |
| API | get_order | update_order | update_order；公开刷新状态后在旧写未启动时修正合法参数/调用者自选幂等 key | get_order |

F1/F2 由通用 Injector 支持，发生在目标调用执行前；API F2 的候选是带幂等约束的写，
安全检查不能只因为它是 503 就跳过 key 和未启动证据。Provider HTTP 503 与模拟工具 503 不混用。
F3 的同工具/同参数持续拒绝规则保持，不能使用旧 Day9 的参考步骤或改写该适配器。
数学等价实例后续应限制在可稳定核验的数字范围，不能把浮点误差当作新故障修复。
F5 使用正式 first-call visible no-progress，不使用旧通用 repeated-result 实现。

F4 仅分配一个 API get_order 槽位；F6 仅分配三个 API update_order 槽位，分别 committed、
not_committed、unknown。通用代码并未天然限制 F4/F6 的领域，**这两个 API 限制是候选支持边界**。
未知提交与已提交的写仍禁止直接重放；key 或身份变化都不是豁免。
F4 的具体 stale_result 尚未按实例渲染，配置明确留空并声明 required_unrendered_fault_fields。
故障位置可能晚于首个 CP，或目标没有被模型选择，均应保留而非强行注入/补采。

### 公开适用性和内部安全分离

公开 Applicability 仅看目标、Memory、Schema、真实调用和当前公开 Error/Observation；
内部 Safety 只 veto，不生成计划建议，不把隐藏 fault/commit 真值注入 Prompt。
RETRY 初始范围为已关联工具 Error 中的明确 Timeout/503，不能搜索参数或目标中的关键词。
内部 failure 必须真实匹配调用与参数，不仿造 FaultEvent、不强改 triggered=true。
缺少内部安全证据不能反向宣称公开不适用，应分别记录公开适用与 Safety Veto。

NOT_APPLICABLE、SAFETY_VETO、规划失败、工具失败、Verifier 失败、基础设施删失分别保留。
NA/veto/删失的 y 为 null；规划/工具事件不自动等于 0，完整可观察终止才由同一 Verifier 产生 1/0。
安全动态 veto 不向 Qwen 反馈内部拒绝依据，已发生的请求和成本仍记录。

### 配对、Hash、顺序与成本

动作前独立 Restore 并验证六类 Hash、实际 Workspace/SQLite 隔离、初始 Budget 与 Adapter 状态。
记录 baseline_next_input_hash、intervention_prompt_hash、actual_first_model_input_hash、action_delta_hash。
CONTINUE actual==baseline；RETRY/REPLAN actual 必须匹配已验证 baseline 加精确登记的动作差异，
不能取消 RecordingModel/ReplayGuard。无首次真实请求时 actual=null，不伪造 Hash。

共同上限仍为 10 steps/10 model calls/12 tools/50000 tokens/900 秒、每 Completion 1024、
Context 8192、temperature0、seed20261118、thinking=false。继承 Source 剩余预算，
干预不获额外额度，规划与控制器重试均计费。每 CP 所有动作固定源 Worker，无 Failover。

六种顺序在 48 槽各出现 8 次；每领域各 2 次；每领域每 Worker 六种顺序各一次。
同模板两实例分配不同 Worker，动作内不切换 Worker。NA/veto 跳过但不重排。
这是候选平衡规则，不是当前 Worker 所有权或资源可用性证明。

采集期 qualification CONTINUE 与正式配对期的新 CONTINUE 分别记录，不能用先跑完的旧标签
充当平衡顺序里的新对照。两者结果不择优、不覆盖，成本全记录，均不增加独立 CP 数。

## Metrics and Statistical Methods

详细公式与分母见协议第 9–10 节，分别报告 Retry/Replan：

- 完成率：完整可观察已执行动作中的成功率，列明实际分母与所有缺失类型。
- 恢复成功率：CP 时已有公开错误的可观察动作子集成功率，不按旧 CONTINUE 标签筛样本。
- Rescue/Harm：各报告计数、以 Continue 失败/成功为分母的条件率，及占完整配对数的联合频率。
- 配对差：mean(y_a-y_c)=(Rescue-Harm)/完整配对数。
- CP 后 Token、工具尝试及恢复墙钟；相对 CONTINUE 的配对差，含干预开销；缺失不填 0。
- Applicability rate、执行前/动态 Safety Veto rate、NA/veto/删失与已发生成本。

按 CP 配对、template_id 整簇 Bootstrap，2000 次、seed20261129、共享模板抽样、百分位 95% 区间。
零分母抽样记 undefined 不重抽；少于两个配对模板时 CI 不可估计，少于十个模板提示高度不稳定。
按 Domain/预注册 FaultType 描述，同时区分决策前实际触发和公开错误，不按结局重标故障。
完整配对分析只对适用、安全、可观察集合成立；另给缺失率及未知 y∈[0,1] 的配对差上下界。
不把 veto/删失当失败，不把分支/重复当独立样本，不将 Pilot、旧 Day9 或不同 cohort 混算。
不调 scalar utility 权重、阈值或模型，不启动 LightGBM。

24 模板仅是探索规模，每领域最多 6；14 个 F1/F2 槽位最多分布于 8 个模板。
实际 Retry 适用和独立模板数可能更少；F4 单槽无可靠分层区间，F6 三子型各一次不能证明异质性。
第二批只能在独立预注册和授权后按公开覆盖/质量不足提出，不按第一批正负收益选题补样。

## Pilot Candidate and Authorization

建议 12 个位置，不是已选样本：4 API 只读公开 Timeout/503 安全候选、2 API 公开未确认写候选，
再加其他三个领域各一例公开 no-progress 与一例无公开错误。
不按最终 CONTINUE 标签或隐藏 F6 子型选择；同层采用固定 Hash 排序。
本日 selected_checkpoint_ids=[]、selection_frozen=false，不读取旧 CP 来实际选人。

Pilot 仅 engineering_pilot_not_formal；它不产生正式研究数据，也不为正式采集授权。
协议审核、Day 3 离线 Runner、实际 Pilot 选择/独立授权、正式扩充授权、质量审核、正式配对授权
分别是独立前置条件。YAML 九个批准开关全为 false，入口和 Run ID 均为空。
现有 CLI 的 PLAN 固定指向旧 formal_collection_v1.yaml，没有新候选加载入口；生产代码保持不变。

## Files Changed and Manifest

1. `docs/phase2/formal_intervention_expansion_protocol_v1.md`：操作、输入、统计、授权与未决项。
2. `configs/formal_intervention_expansion_v1.yaml`：不可执行候选、24 概念/48 槽位、预算与选择规则。
3. `docs/phase2/formal_intervention_expansion_manifest_v1.json`：32 项可信原依赖及 2 份候选内容 Hash。
4. 本日报：检查结果及设计局限。

候选 Manifest SHA-256：
`40e8c9e406c30e1f987cf075a642177d6833c3ba073f5644f7715ca9a2e05262`。
Manifest 不嵌入自身 Hash，也不绑定引用其 Hash 的事后日报，避免循环；Git/交付收据绑定全部四文件。
本清单不证明任务已渲染、Runner 已验收、真实 Worker 可用、Pilot 获批或数据可训练。

## Commands and Tests

```bash
git status --short
git rev-parse HEAD
.venv/bin/python -I -B runs/phase2_p2_d5_day2_design/p2_d5_day2_20261129_75f2237f/static_check_delivery.py
git diff --check
```

最终静态检查 PASS：YAML/JSON 解析、48 槽/24 概念、各领域/故障/目标/种子/新身份、
每领域每 Worker 顺序平衡、32 份旧依赖/2 份新协议内容 Hash 均匹配。
**15 个负向设计检查全部正确拒绝**：提前激活/授权、Source 重试、预算增大/重置、捕获改变、
Retry 扩围、不安全写、提前冻结 Pilot、非法工具组合、重复 ID、参考规划器、禁用 ReplayGuard、
额外规划额度以及 Worker/顺序纠缠。它们只是设计文件检查，不是新执行器的安全验收。

初版检查在全跟踪文件完整性阶段试图读取历史 runs 产物，被禁读 Hook 正确阻断；
保留受阻收据，后版不放宽权限，改为复核 471 份非 runs 跟踪文件 Hash 和 48,089 份历史元数据。
最初 Git 完整性基线曾对 15 份已跟踪历史产物字节仅计算 Hash、未解析或使用标签；
不能把整个会话描述为“没有读取任何历史字节”。最终设计检查进程没有打开原始实验文件。

候选 Worker 平衡修订前的设计 Hash 与收据也留在私有目录；未覆盖任何历史实验或旧候选协议。
本报告对应最后一次检查的 Manifest Hash，不混用中间草稿。
最终检查阻断事件 0，真实网络/模型/工具/Restore 为 0；未安装或升级依赖。

无项目 Python/生产测试修改，新增生产测试 0，全仓回归未运行；仓库 compileall 不适用。
私有辅助脚本内存编译通过，JSON/YAML 语法、敏感信息和空白检查通过后提交。
原始历史证据只做上述受限完整性核验，不调用历史 Gate 或重跑旧任务。

## Known Issues and Remaining Work

- 24 个设计概念尚未与既有 Train 模板逐一做语义新颖性审查，候选 ID 尚未做注册表碰撞审核。
- 逐实例数据、原始 Prompt/TaskSpec Hash、Verifier Fixture 及 F4 stale_result 尚未渲染/冻结。
- F3 合法替代空间来自静态接口，不保证真实模型会发现；目标可能不在首次 CP 前触发。
- 新 Runner 的 RETRY controller Memory/step 合同、REPLAN 输入差异保护、同业务写保护和物理隔离
  尚未实现/测试，不能将旧 Day9 Runner 改名后宣称可用。
- 稀疏 Retry/F4/F6 和模板聚类限制统计精度；不预设效果，也不承诺 48 个有效 CP。
- 先前 Validation 汇总暴露保持披露，未授权的新数据读取不因本设计而放行。

这些是进入执行冻结前必须解决或审核的事项，没有发现应通过改故障标签/替换任务来掩盖的问题。
下一步仅等待用户审核候选协议与动作定义；不能因静态 PASS 自动进入 Day 3。
需要修订候选时保留本版和审核记录，另立版本，不修改原 Formal 配置/Manifest。

## Acceptance Checklist

- [x] 独立不可执行候选文件，48 次候选分配且不改旧 96/32/32。
- [x] 三动作、公开适用/内部安全、六 Hash/动作 delta、预算和统计分母明确。
- [x] Domain/Tool/Fault 支持从当前源码审计，F3/F5/F4/F6 约束与局限明确。
- [x] 仅定义 Pilot 候选规则，没有冻结实际 CP、运行模型或创建正式 Run。
- [x] 未修改生产 Runner/故障适配器/旧数据和历史结果；未用验证集标签设计。
- [x] 静态正向与 15 个负向检查通过，依赖 Hash 与历史元数据保持。
- [ ] 具体模板/实例/Verifier、执行合同的离线 E2E 与真实 Pilot 尚待后续授权和验收。
- [ ] 候选协议本身尚未获得正式实施/运行批准。

## Status: CONDITIONAL PASS

Day 2 设计交付完成；静态一致性通过。尚未验证的模板和新执行合同禁止被当成已获批可执行协议。
完成后停止，等待审核。

## Git Commit

按 AGENTS.md 第 15 节仅提交四份本任务候选文档/配置，敏感产物与私有辅助脚本不上传。
代码依据为 `9c1d32c`；最终 Commit/Push 和干净工作区另存本地交付收据，并在回复中报告。
