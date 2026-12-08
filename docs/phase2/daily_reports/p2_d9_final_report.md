# P2-D9 Final Report — BLOCKED

## Objectives

完成48个新实例的真实 Source→Checkpoint→CONTINUE/REPLAN/安全RETRY配对扩展；
四域各12次、24模板各两个实例。目标40+CP不是降低有效性标准的理由。

Run `p2_d9_expansion48_20261208_001`；执行冻结 Commit `b44bb9fecf6b0bf1b3b4bfc58a9f74354bcce51c`。
Manifest SHA-256 `881abd1484277fa6c1c6493afd8f32382ab3130120cd69dfdbca47faf98ebce1`。
日期：2026-12-08（Asia/Shanghai）；下列取证时间明确使用 UTC。

## Status and actual execution

最终实验状态 **BLOCKED**，不是 Expansion-48 完成，也不是 CONDITIONAL PASS。
离线工程验收PASS；已完成数据的证据审计PASS；两者不覆盖真实批次停机状态。

- 20/48 Source、20有效CP、20不同模板；剩余28个Source未执行。
- 60次独立Restore/动作检查：CONTINUE20、REPLAN20、RETRY20（16 NA）。
- 44条分支发出真实模型请求，其中2条最终Safety Veto；42条有二元Y。
- 三动作各自独立Agent/Environment/Runtime/工具状态、Workspace和SQLite。
- 每CP三个动作检查已完成后才开始下一个任务；没有执行中CP被缺失的对照分支截断。
- 第一批12任务边界审计通过；第二批完成8任务后，第21任务预检停批。

| 动作 | 成功/有Y分支 | 成功率 | NA | Safety Veto |
| --- | --- | --- | --- | --- |
| CONTINUE | 14/19 | 73.68% | 0 | 1 |
| REPLAN | 11/19 | 57.89% | 0 | 1 |
| RETRY | 2/4 | 50.00% | 16 | 0 |

NA、Veto、未执行均不赋0。局部预算耗尽作为有原因的失败保留。
这些分母是条件执行/可判定子集，不是48任务总体成功率。

## Stop evidence and remote environment work

第21任务 `d9e_data_crossfile_unit_reconcile_005`：身份刷新SSH退出0，
随后 `validate_pair` 的 `full_time <= refresh_time <= local_now` 检查拒绝，
异常 `LiveAdmissionDenied: separated_observation_time_order_invalid`。
该任务未发认证GET、未Source、未Checkpoint、未模型生成。

- 本epoch完整身份时间：`2026-12-08T07:49:52.935252+00:00`。
- 远端刷新时间：`2026-12-08T07:50:47.901709+00:00`。
- 本地原始刷新文件mtime：`2026-12-08T07:50:45.761201+00:00`。
- 本地最终结果mtime：`2026-12-08T07:50:45.829041+00:00`。

远端刷新时间比本地写入证据约快2.140508秒。原始完整/刷新顺序正常，
跨主机比较出现时间顺序冲突。**未持久化校验时精确now**，文件mtime只作辅助观测；
不能确定是远端快、本地慢、时钟跳变，不能直接宣称NTP或vLLM故障。
身份门禁正确停止，未加容差、未改时钟、未重试。

Worker-0 / Qwen/Qwen3-8B；容器36f825bcc5da/root，物理GPU0，沿用现有Worker绑定。
实际26次只读SSH、20次认证GET；4次完整权重扫描，共65,526,201,528 bytes。
已有安装元数据为0.34.0，实际加载版本仍UNKNOWN；没有重启/安装/下载/新分配GPU。
旧持久隧道经本地/proc只读核验仍属原进程；本次新建隧道0。

## Local environment work and implementation

新增版本化D9薄适配器；复用原CheckpointManager、生产模型客户端、
独立Restore、SafetyGuard、ReplayGuard、Verifier与原生答案合同。
第二次已结算业务工具尝试/公开错误等采样、完整配对预留、持久Nonce、
累计额度、保守未知Usage处理和实际故障事件记录均已接入。
未修改原Verifier、答案Schema、历史D8源模块或历史Run。
四域48实例原工具/Fault Fixture/Verifier离线验收通过；Logic数值输入位于公开目标，
分别记录真实空环境Hash及公开输入Fixture Hash，没有添加伪差异文件。

## Pairing, cost and statistics

REPLAN-C有19对：Rescue0、Harm3、BothSuccess11、BothFailure5；
成功率差-15.79个百分点；McNemar精确p=.25，Holm p=.50。
Domain分层Template-clustered Bootstrap描述区间[-31.58,-5.26]个百分点。
小样本、只有单向discordance的百分位区间不能推翻精确检验、不能认定普遍有害。

RETRY-C有4对：Rescue0、Harm0、BothSuccess2、BothFailure2；p=1，Holm p=1。
平均少2,097.5 Joint Tokens，工具调用平均多0.25次、恢复延迟少0.631秒。
部分Domain只有一个RETRY模板，置信区间标UNKNOWN，不以退化区间宣称等效。

实际执行206模型请求、524,258 Joint Tokens（Prompt514,176 / Completion10,082）、
167工具尝试；Agent执行累计409.502秒，整批单调壁钟625.496秒。
Source独计32请求、67,642 Tokens、32工具、59.646秒；其余为独立分支增量。
20个任务组平均26,212.9 Tokens、20.475 Agent秒，包含失败及Veto成本，
不等于单动作恢复成本。更多条件成本见分析报告与机器账本。

停止时父账本尚保留第21任务未使用的完整组预留28请求/150,000 Tokens/34工具/2700秒。
父配额保守占额为234/674,258/201/3109.502，**不是实际调用成本**。
不回写释放或改动原Run；独立执行审计明确两者。全批未耗尽预算、80%预警未触发。

## Failure cases and coverage

20CP覆盖Data5、File5、Logic6、API4；未完成原定四域各12的配额。
Step1=8、step2=12；公开错误触发11、visible no-progress3、固定两工具12，原因可重叠。
48任务计划包含F0–F6，但本次实际执行前缀未到F6，不能声称真实F6已覆盖。
Source故障assigned与实际触发独立记录，合法绕路/晚期目标不算已触发。

42个有Y分支中失败15：验证失败8、工具执行失败4、局部预算失败3。
其中2个确实达到10次请求但未耗尽50,000 Joint Tokens，归请求上限；另1个Agent步数耗尽。
另有2 Safety Veto、16 RETRY NA；生成阶段Infrastructure Censoring为0，预检阻塞1任务。
3个Harm案例分别为File大小写引用验证、Data双条件分组均值、Data均值/计数门槛；
原Verifier标签不改，未将REPLAN当作必然有效的恢复。

## Artifacts generated and integrity

原始证据仅私有保存于 `runs/phase2_p2_d9_expansion/p2_d9_expansion48_20261208_001/`。
原始Artifact Manifest SHA `d1eb378926ed7719afff098fc3f3277d2ddc91ad7de0b13453a98987b3f5bc48`；
2,355成员的存在、长度、SHA及成员全集全部一致。
60次Restore六Hash通过，44条生成分支首次输入合同通过，20个Source特征前缀核对通过。
所有已创建模型客户端、SSH和本次PID/UTC启动身份匹配的Windows代理已关闭；未清理旧隧道。

公开交付：协议、最终报告、分析、环境/采样审计、结果/任务/CP/分支/预算/Runtime/
Artifact Manifest和补充 `p2_d9_execution_audit.json`。
补充审计列齐48个任务：20完成、1预检阻塞、27停批后未开始；未执行动作Y均null。
冻结导出器的 `actual_executed_branches=42` 指有二元Y的分支；
真实发模型的44条（含2 Veto）由补充审计明确，不能混用。

## Commands and tests

- 全仓离线回归：2,565 passed、0 failed、0 skipped，893.75秒。
- D9专项复核57 passed，106.65秒；与全仓重叠，不累计相加。
- 新增5个离线对账测试及相关导出回归：11 passed、56 deselected，0.54秒。
  最终独立测试覆盖为原2,565加新增5；未重复整仓运行。
- `compileall`、`git diff --check`、导出`--check`、原Run Hash复核、敏感值扫描通过。
- 测试/事后分析无真实实验网络请求；真实批次的26SSH/20GET/206生成单列。

启动前曾因我填错完整Commit参数被本地入口拒绝，未创建批次授权/Nonce、未发网络；
保留 `runs/phase2_p2_d9_engineering/p2_d9_engineering_20261208_001/live_console.log`。
修正为Git返回的SHA后，只有一次正式批次；没有网络请求自动重发。

## Research eligibility and remaining work

`research_dataset_eligible=false`；实际服务加载vLLM版本UNKNOWN、批次不完整、
样本少且模板已暴露。结构化公开特征/截止/源前缀检查通过，不声称独立Test资格，
保留历史Validation汇总误读披露，不训练风险模型，不并入旧Train95。

没有Rescue收益证据；存在3个真实Harm及4个适用配对的RETRY成本下降观测。
当前不应训练或宣称提升恢复率。建议先离线修复跨主机时钟证据绑定/取证，
保留硬期限和严格身份要求，再提交新冻结版本、剩余28任务方案及跨Run累计额度审核。
原授权与Nonce不可复用，不能默认给续批再发完整630请求或额外预检预算；
已有20个任务不得作为新独立样本重跑。此次不执行任何续批或新真实验证。

## Git Commit

实验分支 `exp/p2-d9-expansion-48`，执行冻结Commit见页首。
结果与离线对账脚本另作交付提交；完整交付HEAD及Push结果由最终回复提供。
不推送main、不force、不上传大规模私有原始证据。
