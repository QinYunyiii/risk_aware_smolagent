# P2-D6：冻结 Pilot 的 27 分支配对协议候选 v1

2026-12-05，Asia/Shanghai。**PROPOSED_NOT_APPROVED；execute=false。**

这是历史 Train 工程 Pilot 的扩展方案，不是正式新 cohort 发布、执行授权或独立 Test。
候选、动作含义、输入合同、预算和评价器沿用既有版本；本文件不激活执行入口。
机器计划见 `configs/p2_d6_b2_execution_plan_v1.yaml`，逐候选证据与精确预算见
`docs/phase2/audits/p2_d6_expanded_pilot_readiness_v1.json`。

## 1. 冻结对象与历史结果

唯一候选源为 `docs/phase2/audits/p2_d5_day4_pilot_manifest_v1.json`，SHA-256
`de5acfa60be5c660cf693b3aa1f047fc6bb3f26fd8d55858484fa720dd15cad5`。
按 pilot_day4_01 至 12 原顺序，每个执行 CONTINUE → REPLAN → RETRY，最后一项仅在原始
Manifest 适用时执行：C=12、RP=12、RT=3；另记 RT NA=9，不创建九个真实 RT 分支。
不得按已知结果换样、调整顺序或补缺。

12 CP 属于 8 个旧 Train 模板；worker-0 为 02/03/05/08/10，共 12 个分支，
worker-1 为其余七个，共 15 个分支。保留源 Worker/Endpoint，禁止转为全 worker-1 或 Failover。
01 的旧三动作结果与历史 CONTINUE 标签均保留；若未来批准完整 27 分支，01 是明确预注册的新一次
配对重复，仍只算一个 CP，不能用旧三条结果填新批，也不能声称新增 12 个独立 CP。

## 2. 先身份、后授权、再预算

实际执行前需要：审核后干净最终 Commit、固定候选/绑定/生成配置 Hash、当前 Worker 及端点身份、
CA/hostname/peer certificate 校验、真实 B0 收据、有效且未消费的对应动作授权、可写独占审计目录。
本次全部未执行；旧 B0/B1 已消费、过期且绑定旧 Commit，不可复用。
GET /v1/models 只能证明返回 Model ID，不能证明权重、GPU 或运行时版本。

用户已经批准的本地直接确认方式继续有效，不要求重新搭建独立签名环境；该模式的本地账户信任限制
继续披露。Operator 路径缺失不能被写成已安装，也不是强加给工程 Pilot 的新前置条件。
现有准入仅支持 01/worker-1/三动作；须先单独批准最小的多候选准入接线和离线测试，
复用原 Session/Ledger/Adapter/引擎，不能用临时循环绕过候选、Worker 或动作检查。

正式研究身份必须唯一核验 vLLM 版本，不能继承旧工程 Pilot 的 UNKNOWN 例外。
若仅申请扩展工程 Pilot，也必须在新授权中明确记录版本限制和 research_dataset_eligible=false；
旧例外不自动延伸至本批。当前方案不自行批准任何例外。

现有单 CP 授权有效期最多 3600 秒，B0 收据最多 3600 秒、身份在 CP 开始时年龄最多 600 秒。
约 6.74 小时是所有源分支上限之和，不能套入一个 3600 秒 Session。
未来接线需将已批准的固定批次范围与各 CP 的独立、单次、有时限 Session 绑定，累计额度不得超批次或
每 CP 上限；不能自动续期、换 Nonce 重做已开始动作或超出父批准范围。
过期即停止；需重新采集身份/B0 时，只有另行明确获批的次数/目的允许才可请求。
本计划没有给预检次数和时间隐含授权，端到端总时长（预检/Restore/Verifier/文件审计）目前 UNKNOWN。

## 3. 唯一执行路径与动作定义

仅复用 `ModelBackedInterventionRunner.run_live_branch()` → `_run_checkpoint_engine()`。
不增加 Agent 执行器、参考规划器、连接管理框架或另一套 Verifier。
每个动作从原 CP 独立 Restore，核验：

- agent_state_hash、next_model_input_hash、environment_state_hash、runtime_state_hash、
  identity_config_hash、combined_state_hash。
- Agent/Memory、Runtime/Budget、Tool/Fault Adapter、SDK Client 不共享可变对象；
  Workspace/SQLite 路径与 inode 隔离，继承相同 Source 已用量和剩余额度。
- 原 TaskSpec、Verifier 内容、基础 Prompt、工具 Schema、生成参数与身份一致。

CONTINUE 不添加指令，首个实际请求必须等于原 baseline。
REPLAN 仅增加原冻结公开指令（UTF-8 SHA-256
`ae0514bb6eb2811e130a74c49d0b5a9ece5fb722551219b54a75bb67398d4b0e`），
由 Qwen 规划并执行；不额外赠送规划请求。
RETRY 仅对唯一关联的公开 Timeout/工具 503，使用原工具、原参数/幂等键、新调用/尝试身份，
原 RetrySafetyEvaluator、ReplayGuard、ActionSafetyGuard 全通过后，控制器恰好一次执行；
计一次工具和一步，追加真实 Observation，再交回模型。F3/F5/无错误不扩大为 RT 适用。
committed/unknown/证据缺失写继续拒绝，不通过换 ID/key 重放。

记录 baseline_next_input_hash、intervention_prompt_hash、action_delta_hash、
expected_first_model_input_hash、actual_first_model_input_hash。
先确认动作前状态一致，再验证该动作的确切差异；无 Provider 请求则实际输入 Hash=null。
模型只能获得原目标、公开历史/Observation/Error、公开 Schema；不得输入 expected、reference_steps、
隐藏故障/提交状态、Verifier 结果、旧标签或另一动作结果。

真实调用 `resume(stream=True)` 至 Agent 终止，再运行同一原始确定性 Verifier。
单次 request_next_model_response 不能替代完整动作。
原参数保持 Qwen/Qwen3-8B、Source snapshot、seed=20261118、temperature=0、
enable_thinking=false、Completion=1024、context=8192、请求超时=120 秒；不重置 Source Budget。

## 4. 预算、状态与停批

每分支模型请求≤9、Completion≤9216、工具≤11，联合 Token/墙钟取该 CP 的精确剩余值。
RETRY 控制器调用也从同一个步数/工具上限扣除，不额外加额度。
243 请求是包含可能终止回退请求的保守上界，不保证耗尽所有额度。
Prompt 与 Completion 分量共享联合上限，不能把两项相加。每次保守预留仍为 8192+1024=9216，
可能在实际输入更短时提前拒绝，保留其原删失语义，不修改预留策略。
壁钟按请求边界和有限 I/O 超时控制，不宣称操作系统强制截止或远端取消保证。

普通工具/规划错误不能直接写 y=0。可信终止且原 Verifier=false 才是普通失败；
Verifier=true 为 y=1。NOT_APPLICABLE、SAFETY_VETO、INFRASTRUCTURE_CENSORING、
UNVERIFIABLE、MANUAL_ABORT 保留各自状态，y=null。
合法源预算耗尽仍按原 Verifier 判定；授权额度不足、预算计量不完整或超额属于停批异常，不能混同。
预期门禁 Veto 停止该动作且记 null；安全保护失效、发生危险副作用或 Replay/状态不一致则立即停批。

身份、授权、基础设施、输入/六 Hash、预算审计、源数据完整性、证据写入或资源释放异常，立即停止余下动作；
普通可验证任务失败保留并继续固定配对顺序。自动重试=0、Failover=0、替换=0，
不启停 vLLM、不换 GPU/Worker、不修改历史结果。

每分支独立保存 outcome/termination、Verifier 全部检查、y、请求数、Prompt/Completion/Total Usage、
工具尝试数、Provider latency、分支 wall、Restore/Verifier 时间、控制器 RT 次数、模型自主重复次数、
SDK/HTTP 自动重试次数、Source Integrity、Safety/Veto/Censoring、清理状态。
保存 Provider 原始响应、finish_reason、解析结果、异常链及逐请求输入/工具 Schema Hash。
缺失 Usage 为 null/审计异常，不能填 0；缺失原生 request-id 如实记 null，以本地 request-id、
原生 response-id、Branch/CP/input Hash 建立派生 lineage，不伪造 Verifier 原生事件 ID。

## 5. 配对分析，预先固定分母

分别对 RP vs C、RT vs C：只将动作适用、安全且两侧结果可信可观察的 CP 放入完整配对集合 P。

| C | 干预 | 分类 |
| --- | --- | --- |
| 0 | 1 | Rescue |
| 1 | 0 | Harm |
| 1 | 1 | Both Success |
| 0 | 0 | Both Failure |

配对成功率差 = mean(y_action−y_C) = (Rescue−Harm)/|P|。
条件 Rescue Rate = Rescue / count_P(C=0)，Harm Rate = Harm / count_P(C=1)。
另报两者除以完整配对数的比例，零分母=null，不混用分母。
按同 CP 计算增量 requests、prompt/completion/total tokens、工具、provider latency、wall；
成本缺失与结局缺失分开计数，删失/Veto 已发生成本保留，不能只报告完成分支成本。
报告 applicability、执行前/动态 Veto、infrastructure censoring、普通失败数量及完整流程表。

CP 是配对单位，template_id 是聚类单位；12 CP 只有 8 模板，RT 的 3 CP 只有 2 模板。
沿用原候选统计：2000 次整模板 bootstrap、seed=20261129、共享模板抽样用于所有动作，
percentile 95% CI；从全部冻结候选模板抽样，零有效配对 draw 记 undefined、不补抽；
有效配对模板少于 2 不估 CI、少于 10 明示不稳定。
这批无论区间是否退化，都不作为确认性显著性证据。按 Domain 和原排定 FaultType 描述，
也列公开错误分层，禁止见结果后改分层、阈值、权重或替换候选。
安全适用集合对未知 y 保持 [0,1] 做配对差上下界，不能把 null 填零。
不估计/训练标量效用权重，不启动风险或效用模型训练。

## 6. 研究资格与交付

全部 12 CP 与旧 Train95、旧 Train48 模板重叠；旧 CONTINUE 结果及 01 三动作已见，
候选虽按公开规则无标签冻结，也不能恢复为盲测、独立 Test 或跨模板泛化证据。
新一轮 C 必须和新 RP/RT 同期执行，旧 C 标签不能充当新的配对对照。
若后续单独批准，将本批标为历史 Train 工程/探索性配对 cohort，保持旧标签、Split 和资格 Release 不变；
严禁自动混入正式训练或与 Day9 确定性参考结果混合。

每次使用新 Run ID、单次授权记录、统一 Manifest（所有原始流/响应/结果/成本/清理记录）、
源文件前后 SHA-256 和源 CP inventory 对照。旧 Run 只读保留，失败也不覆盖。
脱敏报告进入 Git，原始 Prompt/Response/SQLite/授权凭据留本地。
全部资源只能关闭本次 Client/本次可证明所有权的连接；不触及历史 Tunnel、Worker 或他人进程。
工程完成、研究资格、配对可观察性分别验收；不得因准备 PASS 写成 B2 PASS。

本阶段没有执行任何分支，完成后停止。下一阶段的离线接线、真实身份预检与 B2 必须按各自范围获得批准。
