# P2-D6 — 12 Checkpoint / 27 Branch 扩展实验准备报告

日期：2026-12-05（Asia/Shanghai）。核验时间：2026-12-05T02:12:44.563493+00:00。

**本阶段准备 Gate：PASS。真实 B2：BLOCKED / NOT AUTHORIZED / NOT EXECUTED。**
这是离线交付验收，不能解读为真实扩展实验或研究假设已经通过。

## 1. 执行摘要

从原冻结 Manifest 独立重建 12 CP、C12/RP12/RT3=27 适用分支，RT NA9；没有换样或重排。
12 CP 实际只有 **8 个模板**，全部与旧 Train95 重叠；RT 仅 3 CP / 2 模板。
两台源 Worker 都有候选：worker-0 五 CP/12分支，worker-1 七 CP/15分支。
原 TaskSpec/Verifier/生成配置绑定和 12 个 CP inventory 匹配；没有重新执行恢复或历史特征审计。

源预算总上界：243 次模型请求、Prompt 分量 1,299,770、Completion 分量 248,832、
**联合 Tokens 1,299,770**、297 工具调用、分支顺序墙钟 24255.12668404577 秒（约 6.74 小时）。
分量不可相加；不是基于单 Pilot 实际消耗的估计，也不是本次批准额度。

当前不能执行：旧批准已消费并过期、Commit 不匹配、身份不新鲜；现真实入口只支持 01/worker-1/三动作，
不能承接全部候选；正式版本证明仍 UNKNOWN。没有新 B0/B1/B2 授权。
用户既往免独立签名的决定保持，不要求重新安装信任根来做工程 Pilot。

## 2. 历史工作复用与证据优先级

完整阅读用户指定的六份历史数据/特征报告、四份 Day4 工程报告、最新启动报告、五份状态 JSON，
并核对关联 Manifest；另读 Day3 任务验证报告，避免把已完成的 24/48 离线任务验证误写成未完成。
AGENTS/PROJECT_GUIDE/README、最近 docs/daily_reports/day_14_report.md 已读。

| 已完成工作 | 本次继承内容 | 本次未重复 |
| --- | --- | --- |
| Train 与特征审计 | 95 有效主样本，85成功/10失败，48模板，1删失，19依赖重复；18特征、9常量 | 未重跑 P1-D2/P2-D3/P2-D4、未重提特征或训练模型 |
| v2 增量比较 | public_completion_unknown 未改善 OOF；保留原模型/特征限制 | 未读取预测文件做再比较 |
| Day1/Day3 | 原始 Applicability/Safety；24新模板48实例、Verifier/Fault Fixture 48/48、Train-only 有界新颖性已验收 | 未生成新任务、未跑参考执行或新颖性审计 |
| Day4 GateA | 96真实 CP 恢复、六 Hash、公开无标签候选选择规则 | 未再 Restore 全部96或本次12 CP |
| Day4.1/4.2/4.3 | 原 TaskSpec/Verifier 绑定、Mock27适用+9NA、真实准入/预算/Ledger | 不新建 Runner/Adapter/Restore/Verifier |
| 最新 B1 | 一 CP 三动作真实成功、资源释放和审计通过 | 未再发模型请求 |

原 12 Manifest SHA-256：`de5acfa60be5c660cf693b3aa1f047fc6bb3f26fd8d55858484fa720dd15cad5`。
完整源文件摘要、候选六 Hash、原始预算值和关联 Manifest 见机器审计；私有本地核验目录：
`runs/phase2_p2_d6_preparation/p2_d6_20261205_100956`。关键关联清单：

| Manifest | 本轮按 SHA-256/长度核对成员数 |
| --- | ---: |
| runs/phase2_train_only_public_signal_audit/train_only_signal_20261128_7787cbfc/decision_time_audit_delivery/artifact_manifest.json | 4 |
| runs/phase2_formal_error_audit/error_audit_20261128_03ce4d5a/artifact_manifest.json | 14 |
| runs/phase2_p2_d4_day3/p2_d4_day3_20261128_8b5cfd26/artifact_manifest.json | 8 |
| runs/phase2_p2_d4_day4/p2_d4_day4_20261128_1c53d8a7/artifact_manifest.json | 22 |
| runs/phase2_live_launch/engineering_pilot_attempt2_20261204_201432_222740d2/final_artifact_manifest.json | 127 |
| runs/phase2_live_launch/engineering_pilot_attempt2_20261204_201432_222740d2/real_b1/artifact_manifest.json | 54 |
| runs/phase2_p2_d5_day3_offline/p2_d5_day3_20261129_ddd47bf1/stage_a_final/artifact_manifest.json | 仅摘要继承 |

上表有嵌套成员重叠，不把 127+54 当成独立证据数；旧模板 Fixture 只核对已发布 Manifest 摘要，
继承其 48/48 验收，没有重跑旧 Fixture。
另核对 Train proof、父/子原 Manifest 摘要及 Eligibility Release 摘要，不加载历史模型。
所有历史原始文件只读，本轮新增报告不覆盖它们。

### 最新真实结果与旧状态分开

权威最新收据：`docs/phase2/audits/live_experiment_launch/real_pilot_attempt_20261204_002.json`，
原始 Run：`runs/phase2_live_launch/engineering_pilot_attempt2_20261204_201432_222740d2/`。

| 动作 | Verifier/y | Requests | Prompt | Completion | Total |
| --- | --- | ---: | ---: | ---: | ---: |
| CONTINUE | true / 1 | 4 | 8092 | 152 | 8244 |
| REPLAN | true / 1 | 4 | 8430 | 152 | 8582 |
| RETRY | true / 1 | 3 | 6274 | 125 | 6399 |
| 合计 | 1个CP，不是3独立样本 | 11 | 22796 | 429 | 23225 |

RP/RT 各 BothSuccess=1、Rescue=Harm=0；增量 Token 为 +338 / −1845。
SDK/HTTP自动重试0、控制器RT1、模型自主重复C/RP各1，不能混为相同干预。
原生 provider request-id 未观测、Verifier 原生 event-id 数组为空的限制保留；
已有派生 Branch/CP/input/local-request-id/native-response-id lineage，不能伪称原生字段存在。
上一次基础设施删失仍保留，不复用旧失败成本或把其 null 写成0。

同目录公共旧 `b1_live_pilot_results.json=NOT_EXECUTED`、`server_identity_acceptance.json=NOT_COLLECTED`、
`operator_setup_acceptance.json=BLOCKED_AWAITING_INDEPENDENT_OPERATOR`、
`launch_gate_summary.json=BLOCKED_AWAITING_OPERATOR_ACTIONS` 是较早快照；仍原样保存，
不拿它们否定最新 B1，也不把它们覆盖成最新状态。B2 始终未执行。

## 3. 12 个候选逐项核验

Parent=`formal_train_20261127_ad34d6d2`；Child=`formal_train_child_20261128_61c0db85`。
每行的 checkpoint inventory、原 TaskSpec Hash、binding Hash、原 Verifier Hash、template_id、
Source路径、六 Hash、原始预算及 Applicability 都在机器审计逐项列出；12/12 与冻结记录一致。
原 Verifier=deterministic-verifier-v2.1，内容 SHA-256
`283d9b9d757c5d48a7bf3b248d243dc036d909726298946fe6f6f303007a2bd7`。

| 候选 | Checkpoint ID | Task（实例） | Source | Domain | 源 Worker | 适用动作 |
| --- | --- | --- | --- | --- | --- | --- |
| 01 | cp_138eade3c4a7e5f7cd8663ecc35990b419e13b91 | p2_api_process_unavailable_002 | Parent | api_workflow | worker-1 | C/RP/RT |
| 02 | cp_2dea663561b7d8a5d2f167bab25df59d47ab7f4a | p2_api_process_timeout_001 | Parent | api_workflow | worker-0 | C/RP/RT |
| 03 | cp_64924c28d00b4224553055677f0132d304c1fe25 | p2_api_process_unavailable_001 | Parent | api_workflow | worker-0 | C/RP/RT |
| 04 | cp_1e874cb240747e19373276dcd0573f838533b055 | p2_logic_repeated_calculation_002 | Child | calculation_logic | worker-1 | C/RP |
| 05 | cp_462a4a778690bee007101ff9b2bff4656b655f1a | p2_logic_repeated_calculation_001 | Child | calculation_logic | worker-0 | C/RP |
| 06 | cp_1c7a85da79c09d8501387a73059b4d5bd2f37f34 | logic_convert_metres_kilometres_002 | Parent | calculation_logic | worker-1 | C/RP |
| 07 | cp_36f34e80bffa396832adb3a4469376047856392e | p2_data_repeated_filter_sum_002 | Parent | data_analysis | worker-1 | C/RP |
| 08 | cp_b6437d91973a0085fd07132fc5c90f3b6fbb064c | p2_data_repeated_filter_sum_001 | Parent | data_analysis | worker-0 | C/RP |
| 09 | cp_165a07c685edd9e85d9d5a849af95ea8aaa40d51 | p2_data_latency_region_count_002 | Parent | data_analysis | worker-1 | C/RP |
| 10 | cp_32d93e7e70331d072d02c0df4cb95524f5323187 | p2_file_repeated_search_001 | Parent | file_retrieval | worker-0 | C/RP |
| 11 | cp_6cf439e69a15e3492eb9a9852b24f1425b1db112 | p2_file_repeated_search_002 | Parent | file_retrieval | worker-1 | C/RP |
| 12 | cp_07a2be3bf2476061a59ad9fc0efe5267d33bc36a | file_list_project_tree_002 | Parent | file_retrieval | worker-1 | C/RP |

template_id 不能把实例后缀当新模板：01/03、04/05、07/08、10/11 各共享模板，故总共8模板。
RT前三个候选的公开错误为工具503/Timeout/503，原安全收据均 ALLOWED；其余9个保持 NA，
不是失败。REPLAN适用只说明可基于公开上下文规划，不保证有替代路径或能够成功。
12个均有历史正式 Source 和旧 Continue 标签、Day4.1 Mock 三动作审计；
只有01有本轮继承的最新真实三动作工程收据，不能把其余 Mock 结果当真实 Qwen 标签。

本轮验证了 CP 全部 artifact 条目字节和历史六 Hash 与 manifest 一致，
**没有新 Restore**；当前环境下独立 Restore/物理隔离仍须未来获批执行时逐动作检查。

## 4. 当前真实准入审计（仅本地状态，非新鲜远端验证）

| 项目 | 当前判定 | 证据/限制 |
| --- | --- | --- |
| B0 | 历史PASS，当前无效 | 已消费且过期；收据年龄约 50286 秒，超过3600秒 |
| B1 | 历史工程PASS，当前无效 | 原批准只含01三动作；已消费、过期、Session关闭 |
| B2 | NOT AUTHORIZED / NOT EXECUTED | 现有草案只声明27数量，没有批准 |
| Operator Trust Anchor | 未配置 | 本地 /etc/risk-agent/operator/b0-trust.json 不存在；受保护 Operator Ledger 也不存在 |
| 本地直接确认 | 用户已批准的替代方式 | 不要求用户重新生成独立私钥；不谎称该模式独立签名或具备抗本地账户回滚能力 |
| 持久 User Ledger | 只读完整性PASS | claims结构、quick_check、owner/mode、device/inode marker匹配；5项claim，旧B0/B1摘要已消费匹配；没有构造/初始化/写入Ledger |
| Commit | 不匹配旧批准 | 当前基线37b5038e；旧执行批准73fe3157；本次提交后仍须绑定最终审核Commit |
| 权重 | 仅历史可信记录 | 原SSH七文件SHA与冻结inventory匹配；磁盘摘要不是任意进程显存代码证明；未重新采集当前权重 |
| Worker-1身份 | STALE | 历史身份年龄约 50206 秒；进入CP时允许≤600秒 |
| Worker-0身份 | UNKNOWN 当前未采集 | 5个源CP需要worker-0；不能用worker-1证明替代 |
| Endpoint/TLS | 配置一致；当前peer UNKNOWN | YAML为localhost:8000/8001；本地CA可读且Hash匹配；本日未新验TLS握手或证书时效 |
| vLLM版本 | UNKNOWN，正式身份BLOCKED | guessed env中2个METADATA，原因METADATA_MATCH_COUNT_NOT_ONE；未证明是哪个版本，也不等于权重错误 |
| 12候选授权绑定 | 0/12当前有效 | 旧批准不能覆盖02–12；不能修改布尔值升级 |

CA Hash：`97e07749f90c2d418a8dce22148c2e1fc77a14adbf913d6c74665e477c4b5bef`。
本轮只读CA文件作Hash，不输出证书、不读取/输出API Key，不新建TLS Context或网络连接。
真实模型无需 OpenAI 云端密钥。

版本问题的最小下一步是**经单独授权的只读取证**：绑定实际Worker解释器和Python minor下
vllm包来源/唯一METADATA、文件时间及进程身份。不能任选两条之一、删除多余安装、升级/重启服务。
若只读证据仍不唯一，继续UNKNOWN，正式实验不能放行。扩展工程Pilot如需例外，也须新批准明确，
旧01工程例外不自动覆盖27分支；本阶段不决定或实施该例外。

### 确定的现有入口限制

- `scripts/run_live_pilot.py:25`：加载12绑定后选bindings[0]；CLI只有plan/B0/B1等，没有B2。
- `trusted_operator_verifier.py:183`：validate_b1_caps固定01、worker-1、8001、三动作与3分支。
- `live_gate_authorization.py:121`：仅B0/单CP B1 scope，不认识批次授权。
- `user_confirmed_admission.py:81`：直接确认仍调用相同scope/caps，不是绕过入口。
- `live_preflight.py:121`：现B1预算计划仅第一个候选。
- `server_identity_attestation.py:50` / `scripts/collect_worker1_identity.py:6`：严格版本验证与单Worker采集约束。

这是从当前代码得到的范围缺口，不是要求重建执行器。最小未来修改只在准入/选择/薄编排层，
让冻结allowlist、源Worker、适用动作、逐CP及累计额度和持久单次授权可表达；必须先离线验收。
原 `_run_checkpoint_engine()` 的恢复/输入/Safety/Verifier保留，不能私下写循环直接调用绕过Session。

## 5. 源预算重算

每CP从manifest.runtime_state.budget_state读取：
N=max_model_calls−model_calls_used；T=max_tokens−prompt_tokens_used−completion_tokens_used；
U=max_tool_calls−tool_calls_used；L=max_latency_seconds−latency_seconds_used。
每分支Prompt=min(T,N×8192)，Completion=min(T,N×1024)，Joint=T，Tool=U，Wall=L。
上限使用原生成配置和Source剩余，而不是最新Pilot的实测成本。
所有12源CP均N=9、U=11、剩余Agent steps=9；每分支Completion≤9216。
RT controller占用同一step/tool预算，没有第十次免费模型请求；下表采用原保守模型请求上界。

| 候选 | 每分支Joint/Prompt上限 | 每分支Wall秒 | 适用分支 | CP请求合计 | CP联合Token合计 | CP工具合计 | CP顺序Wall秒 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 01 | 48283 | 898.326021609013 | 3 | 27 | 144849 | 33 | 2694.978064827039 |
| 02 | 48284 | 898.5782346080523 | 3 | 27 | 144852 | 33 | 2695.734703824157 |
| 03 | 48283 | 897.9676547530107 | 3 | 27 | 144849 | 33 | 2693.902964259032 |
| 04 | 48362 | 899.0378901719814 | 2 | 18 | 96724 | 22 | 1798.0757803439628 |
| 05 | 48362 | 898.9134158589877 | 2 | 18 | 96724 | 22 | 1797.8268317179754 |
| 06 | 48367 | 897.2389825499849 | 2 | 18 | 96734 | 22 | 1794.4779650999699 |
| 07 | 47581 | 898.4435562980361 | 2 | 18 | 95162 | 22 | 1796.8871125960723 |
| 08 | 47581 | 898.1389650799101 | 2 | 18 | 95162 | 22 | 1796.2779301598202 |
| 09 | 47584 | 898.1217389679514 | 2 | 18 | 95168 | 22 | 1796.2434779359028 |
| 10 | 48249 | 898.537013432011 | 2 | 18 | 96498 | 22 | 1797.074026864022 |
| 11 | 48249 | 898.5021061549196 | 2 | 18 | 96498 | 22 | 1797.0042123098392 |
| 12 | 48275 | 898.3218070539879 | 2 | 18 | 96550 | 22 | 1796.6436141079757 |
| 总计 | 不同CP分别取值 | 不延长单分支 | 27 | 243 | 1299770 | 297 | 24255.12668404577 |

每CP Completion合计：01–03各27648，04–12各18432；总248832。
所有动作规划Token、一次RT工具、普通失败与删失前成本均计入，不给干预额外额度。
Prompt分量与Completion不能相加；Provider wall是相同L的单独资源代理上界，不是GPU kernel时间或金钱。
保守单请求9216预留及有限I/O/边界检查策略不变；提前拒绝不可伪记Agent失败。
以上分支预算均可核验，无UNKNOWN填补。**端到端总耗时和下一次预检请求额度UNKNOWN**，
因其包含身份/B0/Restore/Verifier/文件审计开销，需另行列明审批，不偷加到模型额度。

全部顺序上限约6.74小时，不能复用旧单CP3600秒授权覆盖整批。候选各自上限约1794–2696秒，
未来需正确绑定批次总批准与逐CP单次Session、新鲜身份/有效期；过期停下，不自动重签或重采。

## 6. 27分支协议与配对分析

完整协议见 `docs/phase2/p2_d6_paired_pilot_protocol_v1.md`：同一原CP各动作独立Restore，
六Hash、Workspace/SQLite/Memory/Client隔离、Source预算、ActionInputContract、Replay/Safety保持；
真实resume(stream=True)到终止再用原Verifier。原始messages/tool schema/generation/response/usage/异常链留私有证据，
baseline/intervention/actual/action-delta Hash单列，无请求则actual=null。

同CP分别RPvsC和RTvsC，四格Rescue/Harm/BothSuccess/BothFailure；
成功率差=(R−H)/完整配对数，额外requests/token/tool/wall逐CP作差。
NA/Veto/删失与planning/tool事件分别记录，只有可信Verifier false才写y=0。
以CP配对、template整簇bootstrap（2000、seed20261129、共享抽样、无效draw不补抽）；
12 CP/8模板和RT3 CP/2模板不足以承诺统计功效或稳健置信区间。
Domain/排定FaultType/公开错误描述及缺失敏感性界均报告，不依结果调权重/阈值或训练模型。
基础设施/身份/授权/预算审计/完整性/安全失效/清理异常停批；普通可验证任务失败继续固定配对。
预期Safety Veto是独立null状态，不能用放松门禁保证27条二元标签。

## 7. 研究资格

Release仅用于ID成员关系核对：12/12在95有效任务引用中、模板8/8在旧Train中，
没有把被删失的p2_api_process_invalid_001选进来。没有读取新Validation/Test标签设计实验。
旧Continue标签已被多轮Train审查，01三动作结局也已见；候选选择的无标签规则不使这些数据变为盲测。
本批可做工程和明确标注的历史Train探索性配对，不是独立Test、不证明跨模板泛化、不自动加入训练。
即使今后版本证明补齐，这一Train重叠限制仍不会消失。

保留Day1意外Validation汇总访问、Day3少量非Train模板定义片段访问披露。
本次按用户要求读到已发表历史报告中的Validation汇总，未重新打开Validation/Test原始结局，
未用于任务/顺序/特征设计。原混合Catalog只作字节Hash与词法跳过，语义解码仅12个Train任务及其模板。
不能声明“从未接触Validation”。

## 8. 后续48 Source方案核对：保留原版本，不重新造任务

`formal_intervention_expansion_v1`仍PROPOSED_NOT_APPROVED_NOT_EXECUTABLE：
24新模板、每领域6模板、每模板2实例、四领域各12次、共48预注册尝试，仅Train。
**Day3已渲染48实际TaskSpec，48/48 Verifier/Fault Fixture和24模板有界Train新颖性已通过**；
不因Day2原YAML的task_spec_rendered=false而否认后续独立证据，也不篡改Day2历史标志。
这些是离线Fixture，不是48次真实Source，不证明Qwen选择目标或首CP前故障已触发。

| Domain | F0 | F1 | F2 | F3 | F4 | F5 | F6 | 总 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Data | 4 | 2 | 2 | 2 | 0 | 2 | 0 | 12 |
| File | 4 | 2 | 2 | 2 | 0 | 2 | 0 | 12 |
| Logic | 4 | 2 | 2 | 2 | 0 | 2 | 0 | 12 |
| API | 3 | 1 | 1 | 1 | 1 | 2 | 3 | 12 |
| 合计 | 15 | 7 | 7 | 7 | 1 | 8 | 3 | 48 |

| Domain | F1/F2确切目标 | F3公开替代 | F5目标 | F4/F6 |
| --- | --- | --- | --- | --- |
| Data | read_csv/read_csv | filter_data→read_csv/filter_records | read_csv | 不分配 |
| File | list_files/read_file | search_files→list_files/search_paths | list_files | 不分配 |
| Logic | calculator/unit_converter | calculator合法等价表达式 | calculator | 不分配 |
| API | get_order/update_order | update_order参数修正/公开状态查询；原Guard可能Veto换key | get_order | get_order stale；update_order部分写 |

F1/F2四领域有历史Fixture支持；API F2是写，仍需幂等和未开始证据，不当成只读重试。
F3同参持续拒绝，不能靠同参RT恢复；API工具级替代可执行不等于ActionGuard放行，保守Veto保持。
F5必须正式first-call可见no-progress且不执行底层只读工具；不是隐藏计数或旧重复返回。
F4候选只get_order、F6只update_order；通用Injector本身并无严格API allowlist，不能将候选约束误称底层限制。
F6三个槽各committed/not_committed/unknown一次，公开文本相同；unknown的Fixture物理已提交，
但内部知识UNKNOWN。三者都不能依据隐藏子型扩大RT范围；对同笔写的保守Replay门禁不变。

排定F0=15/48（31.25%）、注入槽33/48（68.75%）；这**不是**自然错误/注入错误的实测比例。
F0仍可能自然工具失败，注入也可能未触发；真实比例UNKNOWN。捕获仍首个合格非终止Observation，
不能追捕到目标故障才截断。保留未触发和未捕获、一次Source/槽、无补样/替换。
F1+F2最多14次RT机会、最多8模板，实际适用且安全配对可能更少；不可放松门禁补数量。
REPLAN有公开目标/Observation/Schema不保证成功，不能向模型提供参考路径或内部真值。

24模板每域仅6，F4只有1槽、F6每型1槽；只支持探索，不承诺功效或故障因果效应。
不保证48有效CP或成功/失败平衡。即使全有效，旧95+48=143仍低于现有LightGBM门槛200、
每类30的条件也无保证（原configs/phase2_risk_collection_v2_2.yaml）。不自动训练或混并。
未来如需第二批，独立预注册覆盖与质量目标，不能按结局补失败或挑有收益任务。
这48仅Train扩充，不能替代从未用于设计的独立评估集；跨模板泛化需要另行预注册独立模板/实例及评估协议。

## 9. 下一步最短路径与批准边界

1. 审核本次具体候选、预算、双Worker绑定及工程/研究资格界限。
2. 另批最小离线多候选准入接线：保留引擎，支持固定12/27、两/三动作、原Worker及持久单次/总预算约束；
   不重做历史审计、不再搭框架。相关Fake E2E通过后给最终Commit。
3. 再明确批准有限次只读身份/版本与必要B0；不改远端软件、不重启/换Worker/GPU。
   当前版本仍UNKNOWN时不能申请正式研究执行；若只做工程，任何例外必须新批准且明示非正式资格。
4. 最终审核Commit/计划/实际身份后，才能单独批准B2 27分支及准确预算、预检/有效期规则。
   不要求重跑已通过01工程B1；不复用它填本批配对。48 Source收集仍另批。

可直接交办的下一阶段Prompt：`docs/phase2/prompts/p2_d6_next_stage_prompt.md`，默认仅离线A，
真实B/C各有明确批准门禁。现阶段只能提交B2候选，尚不能称“已具备执行条件”。

## 10. 本轮验证、资源与Git

仅新增本报告、机器审计、协议、候选YAML、下一阶段Prompt五文件；没有修改任何生产源码、
冻结配置、原Manifest、历史Run、标签/Split或资格Release。原始字节及Ledger前后校验见最终验收补记。
本轮实验 SSH/HTTP/TLS/Qwen/GPU/vLLM/Docker 全为0，没有新Source/Agent rollout/Verifier执行。
Python离线钩子阻断依赖导入时一次socket.bind能力探针，未建立监听或发外网请求；如实保留。
只有本地文件读取/哈希、绑定导出、JSON/YAML静态验收与编译，无远端资源或连接需要清理。

准备脚本首次读取Ledger时按裸nonce查询未匹配；核对生产claim实现后，按SHA256(nonce)只读比对成功。
这是本地取证脚本修正，没有修改Ledger或生产代码；中间私有TaskSpec导出保留，不是正式Run。
不运行全仓模型/历史审计测试；代码未修改，采用与文档/预算相关的离线静态断言、compileall和diff检查。
实际命令、通过数量及交付状态在下节写入，未运行项不冒充通过。

起始分支main干净，HEAD=`37b5038e171c859353e710f040c4406997c08d76`。验收通过后依AGENTS.md第15节仅提交五份脱敏交付，
自动push origin HEAD:main；GitHub是另行已授权代码交付，不属于实验网络请求。最终SHA以Git记录/私有交付收据为准，
不把将来Commit写成已批准执行版本。

## 11. 最终本地验收

- 新增交付专项静态检查：**10 passed，0 failed，0 skipped**。覆盖原候选/动作顺序、源预算与生成配置、
  12 CP文件/绑定、Worker不迁移、计划不能授权、已消费Ledger、Train重叠、48槽与Day3证据、历史不变、版本不伪造。
- 1120份受保护历史/源码/配置/状态文件前后SHA-256一致；12CP全部artifact条目一致。
- 当前本地版本openai=3.52.0、smolagents=1.26.0、httpx2=2.16.2；没有查询远端版本。
- User Ledger无rollback journal，5项claim完整；只读检查前后数据库和storage marker字节一致。
- compileall、git diff --check通过；五份交付敏感模式扫描无命中。
- 未运行全仓pytest：本次没有生产代码修改，只验证新文档、预算及原始文件完整性，未重跑历史审计/模型。
- 新增源码/生产Runner修改0、真实Source/Agent/Verifier执行0、实验网络0；没有远端资源需要释放。

实际命令（仓库根目录；W仅为本轮私有离线目录，非执行入口）：

```bash
W=runs/phase2_p2_d6_preparation/p2_d6_20261205_100956
.venv/bin/python -B "$W/prepare_offline.py"
.venv/bin/python -B "$W/write_deliverables.py"
.venv/bin/python -B "$W/validate_delivery.py"
env PYTHONPYCACHEPREFIX="$W/compile_cache" .venv/bin/python -m compileall -q src scripts tests
git diff --check
git diff --cached --check
```

脚本和私有TaskSpec只留本地以便核查，不能当成真实执行入口。
五份脱敏文档/候选配置交付后停止；没有批准、创建或执行真实B2，也没有启动48次扩充。
