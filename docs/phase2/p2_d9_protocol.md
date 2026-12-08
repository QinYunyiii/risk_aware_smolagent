# P2-D9 Expansion-48 paired intervention protocol v1

2026-12-08，Asia/Shanghai。基线 `1f8578ebc2e671d527fae772456f8af4f5b6d3a0`。
用户附件 SHA：`fa92548a8f54395598024700d4ed40b3b682077fd4bf76184f84da31cac4960a`，
授权引用 `USER_CONFIRMED_P2_D9_EXPANSION48_20261208_01`；用户确认二次工具采样、固定Worker-0、完整配对优先，并明确要求实施。

## Scientific question and hypotheses

同一真实 Agent Checkpoint 的 CONTINUE、RETRY、REPLAN 是否有不同的条件成功率和恢复成本？
分别比较 REPLAN-C 和安全适用 RETRY-C；成功率差可为正、负、零，Rescue/Harm均为真实观测。
主要效用为原Verifier成功；Tokens/请求/工具/恢复延迟独立报告，不用成本权重制造优势。
不以观察到Rescue作为工程通过条件，不训练风险或效用模型。

## Cohort and instances

48次新Source，24原有公开模板各两实例，四域各12次/6模板；沿用D8扩展提案的n=2001–2048、种子、故障和动作排列。
新任务ID为d9e_*_004/005，template_id继续为iexp_*，不通过改模板名伪造独立簇。
显式n生成真实不同Fixture；不使用旧seed%100。验证Prompt/Fixture/Task/故障/公开答案合同Hash和两个实例内容独立性。
四批各12，按seed20261208随机：每领域打乱六模板，每模板随机挑一实例进入前两批（每批3），另一个进入后两批（每批3），批内再打乱；不看结果调度。
全部Worker-0，Qwen/Qwen3-8B，temperature0、seed20261118、Completion1024、Context8192、thinking=false；工具、公开系统合同和既有REPLAN指令保持相同。
本Cohort独立探索，不混入旧Train95、D8、历史48、Validation或Test。旧Validation汇总误读披露保留。

计划F0–F6数量：12/10/7/7/1/8/3。四域支持F1 Timeout、F2 503、F3；F5仅正式第一调用visible_no_progress_without_execution且只读。
F4仅get_order，F6仅update_order，committed/not_committed/unknown各一。故障可能被合法工具路径绕过，记录Assigned和Actual分别统计，不改标签凑数。
所有API写入仅为本地隔离SQLite Benchmark，不访问生产业务API。

## Checkpoint sampling and public features

每任务一次Source、最多一个CP；只在完整工具ActionStep结算后、终答前、下一次请求前按以下优先级捕获：
首次公开工具错误、重复公开参数、重复同工具/参数/Observation、公开no-progress、至少第二次完整业务工具尝试。
重复参数和重复Observation分别记录；所有同时触发原因保留。不得依据hidden Fault、expected、Verifier或未来可救性选择。
终答先于Source计数上限分类；无CP明确终止/Source局部预算/安全Veto/基础设施原因，不补采。
源模型最多3请求、27,648Joint、6工具、3steps、180秒；保留最低7请求、22,352Joint、6工具、7steps、720秒。
达到第二工具阈值不保证每任务产CP，目标40+不是制造样本的理由。

沿用25个公开前缀特征及既有18特征溯源，记录提取时间/代码Hash、前缀截止和Source Prefix Hash；未知tokenizer计数为null。
Task/Template/Worker/种子只用于血缘分组，hidden fault/commit、安全内部证据、未来错误/Token、终答/Verifier不得进入X_t或Prompt。
内部Fault事件全量隔离日志与模型公开Observation分流。

## Actions and independent branches

每个CP按冻结随机排列独立Restore三动作；NA/Veto跳过不重排、不补动作。恢复原Agent/Memory、Environment、Runtime、Tool/Fault状态，独立Workspace/SQLite/客户端。
六Hash、Source不可变、baseline_next_input_hash及允许的action_delta在发送前核验。
CONTINUE无新增指令，首次输入完全一致；REPLAN只追加既有公开指令，由Qwen自己规划和执行；不使用参考步骤或Python参考计划。
RETRY仅按既有public_retry_target绑定最近唯一真实Timeout/503工具失败，保留参数、新调用身份、安全只读/明确幂等和原ReplayGuard。
F6内部未提交不自动构成公开适用性，committed/unknown保守门禁不放宽；NA不调用模型。
各分支真实resume(stream=True)到终止，之后原Verifier；不更改答案Schema或Verifier成功标准。

## Fair budgets and authorization

每动作Runtime继承同一Source累计消耗s，上限B=(10请求,50000Joint,12工具,10steps,900秒)，独立子账本只计增量B-s；Source物理成本一次。
父批次630请求、1,630,120Joint、531工具、129,600Agent秒；整体259,200秒。
每任务先持久预留最坏完整组28/150000/34/2700，结束按实际结算；80%逐轴预警，不足以下一组时正常停批，未执行null。
未知Usage保留已发请求最大预留，不伪造精确实际成本、不释放成重试权限。持久批次/逐任务/逐动作Nonce防重放。
完整配对优先，不能保证48Source和全部分支都在预算内完成；不扩大预算、不借其他动作余量突破局部上限。

八个预排身份epoch各6任务，每epoch一次完整Hash、每任务一次轻量刷新和一次认证GET。
最多57SSH（含一次20秒只读软件metadata）、48GET、131052403056只读权重bytes；身份年龄≤600秒且剩余有效期≥3000秒，最长3600秒。
元数据读取不能冒充新权重Hash；不得重启/安装/下载/改GPU、服务、TLS或鉴权。只清理本次PID与启动身份匹配资源，不清理旧持久隧道。

网络沿用零自动重发，工具动作RETRY不等于网络重试。明确临时Completion读取/服务5xx等记删失、保留占额，结束当前CP，下一任务自身预排身份/GET检查正常才继续。
认证、TLS、身份、预算/Usage不可信、Hash、泄漏、隔离或清理异常立即停批；预检失败不循环、不更换Worker。
正常任务失败、局部预算耗尽、NA/Veto继续。每12任务核对映射、Hash、预算、证据和释放，无严重问题自动下一批。

## Outcomes and statistics

Y=1仅原Verifier全通过；合法可观察的终答/规划/工具/Schema或局部预算失败为0，原因细分。
NA/Veto/基础设施删失/完整性停批/未运行为null。请求、Joint、工具、Context、Agent steps、任务wall耗尽分别标记，不用计数猜测覆盖明确拒绝事件。
Source提前终答可单列Source Verifier结果，不赋不存在的Y_continue。

分别报告C/RP/R成功率及分母，Rescue(C0/A1)、Harm(C1/A0)、BothSuccess/Failure、缺失、覆盖、Domain/计划及实际Fault分层。
McNemar双侧精确p在CP层为名义配对结果，同模板实例相关性另作说明；两主比较Holm校正，α=.05。
配对Template-clustered Bootstrap10000次、seed20261208，按Domain重采完整模板，保留其所有实例/动作/缺失结构，95%百分位区间；有效重采不足95%记UNKNOWN。
小簇/零discordance/退化CI不等于等效或足够功效。成本报告Source/分支增量、配对差及全部执行和成功子集两种平均，明确每成功任务总成本是否包含失败成本。
不按显著性停试、挑标签补样或调特征；未完成配对不填0。

## Gates, qualification and delivery

真实执行前：全部现有回归和新增测试、48任务Mock E2E、故障/Schema/Verifier、采样、六Hash、隔离、预算/Token、NA/Veto/删失、Nonce、导出和无泄漏检查通过。
模型运行版本UNKNOWN可继续工程探索，但资格false。资格按环境身份、真实执行、可复现状态、隔离、前缀特征、标签、原始产物、协议一致性逐项有证据才成立，不自动宣称独立Test或追认历史数据。
正常预算停批或研究资格缺失为CONDITIONAL PASS；严重身份/安全/完整性失败为BLOCKED。PASS还需48Source完成、适用配对完成、验收与资格成立。CP不足必须有可审计原因。
交付统一p2_d9协议、报告、分析、环境/采样审计和结果/任务/CP/分支/预算/Runtime/原始Manifest索引；大原始证据只留私有runs。
实验前代码本地冻结Commit以满足干净工作区/HEAD绑定；完成后结果另提交，只Push实验分支，不修改main、force、历史数据/清单或原Verifier。
