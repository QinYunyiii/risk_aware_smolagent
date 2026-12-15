# Recovery-Bench / Risk-Aware smolagents

研究工具调用 Agent 在执行中的失败风险，以及同一状态下 CONTINUE、REPLAN、RETRY
的成功率与成本。代号 MiniToolBench-R，真实模型 Qwen3-8B；本地执行 Agent 与工具，
远端现有 vLLM Worker 只负责推理。

**2026-12-16 · P2-D18 真实多任务工程验证通过。**
24 个新实例全部审计，20 项形成完整配对，4 项未取得合格检查点。EPR 的 20 条原始计划均一次通过并完成验证。
10 项 CONTINUE 失败中，7 项只有 EPR 恢复，3 项 EPR 与 REPLAN 共同恢复。两个区组方向一致。
复用受公开证据约束，结果限于本批两个已见模板。工具额度拦截在离线测试中通过，本批真实运行未触发。
见[真实验证报告](docs/phase2/daily_reports/p2_d18_live_20261216_report.md)、
[离线验收](docs/phase2/daily_reports/p2_d18_engineering_20261216_report.md)及[逐项证据](docs/phase2/audits/p2_d18_evidence_20261216.json)。

**2026-12-15 · P2-D17 真实验证已停批，状态 BLOCKED。**
24 项中前 19 项完成审计，第 20 项 CONTINUE 达到 6 次工具上限后，下一次派发被本地拦截并触发停批。最后 4 项未启动。
16 个可比较检查点的计划输入均未超窗，但全部因过滤步骤多填 `source` 被拒绝。完整三元组为 0，EPR 恢复收益无法估计。
见[真实验证报告](docs/phase2/daily_reports/p2_d17_live_20261215_report.md)、
[计划诊断](docs/phase2/audits/p2_d17_candidate_diagnostics_20261215.json)和[停止审计](docs/phase2/audits/p2_d17_stopped_20261215_results.json)。

**2026-12-15 · P2-D16 工程修复已通过离线验收和 CPU Tokenizer 复测。**
按新格式重建 D15 的 26 条输入，合计缩小 40.35%。原先超窗的 14 条均进入 6656 token 输入上限，最少剩余 2283。
24 个脚本模型用例均复用已有证据并通过原验证器。未新增 Qwen 推理，D15 的空标签保留。
见[工程报告](docs/phase2/daily_reports/p2_d16_offline_20261215_report.md)、
[逐条计量](docs/phase2/audits/p2_d16_context_20261215.json)和[离线总账](docs/phase2/audits/p2_d16_offline_20261215.json)。

**2026-12-15 · P2-D15 已完成 24 项真实实验，EPR 独立恢复收益无法估计。**
首次公开工具错误前已有成功记录的合格检查点共 19 个，另 5 项未到达指定故障位置。
EPR 有 7 项计划输入超窗、7 项最终答案输入超窗、5 项计划解析失败，全部保留空标签。
CONTINUE 和 REPLAN 各成功 6/19。完整三元组为 0，13 次 CONTINUE 失败均无法用于三方恢复比较。
见[真实实验报告](docs/phase2/daily_reports/p2_d15_live_20261215_report.md)、
[逐项明细](docs/phase2/audits/p2_d15_comparable_slots_20261215.json)和[离线登记](docs/phase2/daily_reports/p2_d15_offline_20261215_report.md)。

**2026-12-15 · P2-D14 三类故障实验完成。EPR 总成功率领先，未观察到独立挽救。**
首次读取超时、503、无进展各 8 项。24 个检查点均通过审计，EPR 成功 24/24，CONTINUE 和 REPLAN 各 20/24。
4 次 CONTINUE 失败均被两种方法共同挽救。EPR 多成功的 4 项发生在 CONTINUE 已成功的任务上。
EPR 分支比 REPLAN 少用 24.1% 的联合 Token，累计分支耗时多 16.9%。
见[真实实验报告](docs/phase2/daily_reports/p2_d14_live_20261215_report.md)、
[配对明细](docs/phase2/audits/p2_d14_comparable_slots_20261215.json)和[离线验收](docs/phase2/daily_reports/p2_d14_offline_20261215_report.md)。

**2026-12-15 · P2-D13-C-R2 真实续批完成，未达到两组同时正向复现的标准。**
18 个未启动过的实例均通过逐项审计。CONTINUE 成功 15/18，EPR 18/18，REPLAN 16/18。
EPR 和 REPLAN 挽救了相同的 3 个均值任务，REPLAN 另在两项漏报计数。
两个复现组中 EPR 对 CONTINUE 的成功率差分别为 0 和 +12.5 个百分点，另 8 项均值专项单列。
旧批次和 R1 保持中止状态，未重复运行。见[真实实验报告](docs/phase2/daily_reports/p2_d13cr2_live_20261215_report.md)、
[配对明细](docs/phase2/audits/p2_d13cr2_comparable_slots_20261215.json)和[离线验收](docs/phase2/daily_reports/p2_d13cr2_offline_20261215_report.md)。

**2026-12-14 · P2-D13 多任务故障恢复扩展实验完成。**
16 个新 Train 实例均触发首次读取 503，获得 16 个合格检查点和 48 个有效标签。
CONTINUE 成功 13/16，EPR 16/16，REPLAN 15/16。EPR 和 REPLAN 挽救了相同的 3 个均值任务，
REPLAN 另有 1 项遗漏总额。EPR 的分支 Token 分别比 CONTINUE 和 REPLAN 少 43.7% 和 31.3%。
两个已见模板、单一故障，仅限工程分析。未合并历史样本或训练。
见[真实实验报告](docs/phase2/daily_reports/p2_d13_live_20261214_report.md)、
[离线验收](docs/phase2/daily_reports/p2_d13_offline_20261214_report.md)和
[配对明细](docs/phase2/audits/p2_d13_comparable_slots_20261214.json)。

**2026-12-11：P2-D10-C5 离线修复与历史窗口验收通过。**
复用服务器既有环境，仅以 CPU 精确复现 C4 全部 12 条历史请求的输入 Token 数。
旧输入为 7,232 Tokens，压缩方案 A 为 5,935，独立规划方案 B 为 4,199；
B 加 1,024 输出预留和 512 安全余量共 5,735，距 8,192 窗口上限还余 2,457。
主套件 481、独立 Provider Audit 16、新增回归 141 分别通过，独立 JUnit 的 failures/errors/skipped 均为零。
最终状态为 `C5_OFFLINE_REPAIR_PASS_AWAITING_NEW_LIVE_AUTHORIZATION`，C4 原始 REJECT、y=null 和全部 Hash 保留。
身份材料属于经审计的历史 SSH/连续性观测，研究资格仍为 false；
历史计量收据仅支持封存的输入，未来真实 Gate 须重新预检当前 Worker 并计量实际新输入。
本轮没有 HTTP 或模型生成请求，没有启动新 Gate。
见[最终报告](docs/phase2/daily_reports/p2_d10c5_cpu_calibration_20261211_report.md)、
[最终机器验收](docs/phase2/audits/p2_d10c5_final_20261211_results.json)。

**2026-12-09：D9续批按预算安全结束，原48任务累计完成47/48。**
新Run完成27/28 Source、27 CP、81次独立Restore/动作检查；最后一任务在启动前因完整配对Token预留不足停止，未赋失败标签。
本次309请求、819,577 Joint Tokens、258工具；32份新版时间证据通过，身份/TLS/隔离/Hash/清理核验通过。
合并原20任务得到47 CP、141次动作检查、102二元标签、34 RETRY NA及5 Safety Veto。
CONTINUE33/44、REPLAN26/45、RETRY7/13；配对REPLAN Rescue0/Harm7、RETRY Rescue0/Harm2，未观察到恢复率提升。
vLLM仍UNKNOWN、研究资格false；原Run及标签不变，未训练或自动启动剩余任务。
见[续批报告](docs/phase2/daily_reports/p2_d93_continuation28_final_report.md)、
[配对分析](docs/phase2/p2_d93_continuation28_paired_analysis.md)和[质量审计](docs/phase2/audits/p2_d93_continuation28_quality_audit.json)。

**2026-12-08历史：P2-D9 Expansion-48 执行20/48，状态 BLOCKED。**
获得20个真实CP、60次独立Restore/动作检查；44条分支发模型，42条有二元Y，16条RETRY NA、2条Safety Veto。
CONTINUE 14/19、REPLAN 11/19、RETRY 2/4；REPLAN Rescue0/Harm3，RETRY Rescue/Harm均0。
实际206请求、524,258 Joint Tokens、167工具尝试；4个RETRY配对平均少2,097.5 Tokens，仅为小样本观测。
第21任务因跨主机身份时间顺序冲突停止，后28任务未执行，不记为失败；原始证据完整、资源释放通过。
vLLM加载版本UNKNOWN、研究资格false；不训练、不宣称恢复率提升，不自动续批。
见[最终报告](docs/phase2/daily_reports/p2_d9_final_report.md)、[配对分析](docs/phase2/p2_d9_analysis.md)、
[48任务执行与成本对账](docs/phase2/audits/p2_d9_execution_audit.json)。下列D8描述为其当时的历史状态。

**2026-12-08：P2-D8 四域真实配对 Pilot 完成（PILOT_COMPLETE_RESEARCH_INELIGIBLE）。**
12次新Source获得11个主Checkpoint；25条真实模型分支、8条RETRY NA检查。
CONTINUE与REPLAN均6/11成功，安全适用RETRY为2/3；Rescue/Harm均0，未观察到成功率提升。
实际140次模型请求、362,249 Joint Tokens、118次工具尝试，六Hash/输入合同、预算和资源释放核对通过。
在3个同CP配对中RETRY平均少约3,819.67 Joint Tokens，仅为小样本成本观测。
vLLM运行版本仍UNKNOWN，研究数据资格false；未启动48任务扩展或模型训练。
见[真实Pilot报告](docs/phase2/daily_reports/p2_d8_pilot_final_report.md)、
[机器结果](docs/phase2/audits/p2_d8_pilot_results.json)和[配对分析](docs/phase2/p2_d8_pilot_analysis.md)。

**2026-12-07：P2-D7 两阶段单任务真实正例通过（P2_D7_PASS，工程）。**
工程 Pilot、历史确定性参考实验与 Train OOF 均不能当作独立 Test 结论。

P2-D7 Stage 1/2 已完成离线验收：按公开定义审计 24 模板/48 任务的答案根类型，
新增严格 typed final_answer 合同、首次非法答案停机和 Source/CONTINUE 共享预算保护。
工具证据溯源已按 24 模板整改；该轮 419 项离线测试通过（32 项新增），实验网络请求为 0。
最新真实 Run `p2_d7_separated_single_positive_20261207_001` 完成一次完整权重准备、
一次在线复核和原 worker-0 单任务：1 Source、1 主 CP、1 独立 Restore/CONTINUE，
最终原生 dict 通过 Schema 和原 Verifier 九项检查；六 Hash、首次输入和共享预算验证通过。
实际使用 5 次模型请求、13,680 Joint Tokens、4 次工具尝试，任务约 25.80 秒。
完整准备约 230.97 秒，未受旧 120 秒同步扫描限制；不宣称存储性能已修复。
见[真实正例报告](docs/phase2/daily_reports/p2_d7_separated_single_positive_20261207_001_report.md)与
[机器结果](docs/phase2/audits/p2_d7_separated_single_positive_20261207_001_results.json)。
本次只证明一个 F0 数据任务的工程链路，vLLM 仍 UNKNOWN，research_dataset_eligible=false；
不自动扩大采集、训练或声称恢复率提升。

此前独立批准的单阶段 Stage 3 保持 **STAGE3_FAILED**：SSH 公钥认证通过，但只读身份命令在
120 秒内未返回完整结果，按原门禁停止。GET、Source、Qwen 请求均为 0，不赋任务失败标签。
见[第一次真实尝试报告](docs/phase2/daily_reports/p2_d7_stage3_single_positive_report.md)。
用户随后批准的一次独立重试也在同一 SSH 身份预检超时停止；
[Attempt 002](docs/phase2/daily_reports/p2_d7_stage3_20261207_002_report.md)同样没有 GET 或模型请求，原结果保留。
后续只读诊断实测权重顺序扫描约 1.46 MiB/s，并观察到较高 I/O 压力；
历史诊断与[管理员交接](docs/phase2/daily_reports/p2_d7_ssh_identity_io_diagnosis.md)保留。
为减少反复扫描到 120 秒被中断，已完成“独立完整身份准备＋短时在线复核”的离线接线，
519 项测试通过，原 Agent 预算与完整 Hash 要求保留，随后真实验收结果见上；
见[离线验收](docs/phase2/daily_reports/p2_d7_separated_identity_offline_report.md)及
[当时的两阶段授权方案](docs/phase2/p2_d7_separated_stage3_authorization_request.md)。
该单次授权已完成关闭，不能复用。
见[离线验收](docs/phase2/daily_reports/p2_d7_stage2_offline_acceptance.md)和
[独立单任务授权申请](docs/phase2/p2_d7_stage3_authorization_request.md)。

历史扩充 Run `exploratory_expansion48_20261207_001` 完成 48/48 次 Source、48 次独立 CONTINUE，
保存 **113 CP（48 主 CP、65 共享后缀）/ 24 模板**；300 请求、663,906 Joint Tokens。
45 条完成 Verifier：成功 0、失败 45；另 3 条 Safety Veto 不赋失败标签。
36 个最终答案仍是字符串，1 个为对象，另 8 个用满 10 次请求但未耗尽 50,000 Token。新 Wire 已允许原生对象，
输出格式问题仍主导失败；不训练、不合入旧 Train95，不宣称恢复率提升。
见[完整采集报告](docs/phase2/daily_reports/exploratory_expansion48_20261207_001_report.md)、
[真实结果](docs/phase2/audits/exploratory_expansion48_20261207_001_results.json)。

此前真实扩充 Run `exploratory_expansion48_20261206_002` 已执行 26/48 次 Source，
保存 65 个 CP（26 个主 CP、39 个共享后缀 CP），完成 25 次独立 CONTINUE；
169 请求、405,060 Joint Tokens。第 26 任务因授权 UTC 有效性门禁停批，另 22 个任务未执行。
25 个冻结 Verifier 结果均为失败；离线审计确认 SDK 把 final_answer 的 any 转为 string，
与任务要求原生 JSON 对象存在合同冲突，因此不把该 0/25 结果当作模型语义能力结论或新训练集。
该批保留 BLOCKED_OR_PARTIAL，原始记录和标签不修改。

上述两项已在独立 v3 兼容版本完成离线修复：授权采用保留期限的 UTC/单调时间桥接，
实际 final_answer Wire Schema 恢复原生 JSON；离线修复时 392 项测试通过。随后新版真实结果见上。
详见[兼容修复报告](docs/phase2/daily_reports/exploratory_expansion48_compatibility_v3_report.md)。
见[最新执行与兼容性审计](docs/phase2/daily_reports/exploratory_expansion48_20261206_002_report.md)、
[48 任务状态](docs/phase2/audits/exploratory_expansion48_20261206_002_results.json)。

先前 Run `exploratory_expansion48_20261206_001` 在首次 GET 因本地 TCP 拒绝停批，
Source 0/48、CP 0，[其历史报告](docs/phase2/daily_reports/exploratory_expansion48_20261206_001_report.md)保留不变。

随后按新的通信修复指令建立了本次拥有的持久 SSH 转发：WSL 127.0.0.1:8000/8001
分别到远端 127.0.0.1:8000/8001。两端认证 GET 均 HTTP 200、TLS 验证通过，
模型均为 Qwen/Qwen3-8B；生成请求为 0。
见[通信修复与连接管理](docs/phase2/daily_reports/communication_repair_20261206_001_report.md)。
旧采集 Run 保持 BLOCKED，通信修复未复用其授权或重启任务。

## 当前可核查进度

| 项目 | 进度 |
|---|---|
| 历史正式 Train | 95 有效主 Checkpoint、48 模板；CONTINUE 成功 85、失败 10 |
| 风险特征 | 原有 18 个公开决策时刻特征，不含隐藏故障、未来或最终状态 |
| 模型比较 | 3 折 template OOF：Majority、LR、Random Forest、Gradient Boosting |
| 最新真实三动作 | D9两Run累计47 CP / 24模板 / 141动作检查；C33/44、RP26/45、RT7/13；34 RETRY NA、5 Veto；47/48任务，研究资格false |
| 冻结 B2 | 12 CP、27 适用分支、9 RETRY NA 全部完成；C 与 RP 均 11/12，RT 3/3 |
| 轨迹扩充 | 新版 Source 48/48、113 CP / 24 模板；48 独立 C，45 验证失败、3 安全否决；工程完成，格式问题待审，不训练 |
| 风险策略 | 五策略共同观测 12/12 CP，均 11/12 成功；未观察到成功率收益 |

上轮因错误整数时限停在首 CP，旧 Run 永久保持 BLOCKED_OR_PARTIAL。
用户授权新独立尝试后，本轮从 CP01 重新执行完整批次，原 Worker 绑定和预算不变。
两 Worker 身份、权重和 TLS 通过；vLLM 版本仍 UNKNOWN，仅为 Engineering/Exploratory。
详见[完整真实 B2 报告](docs/phase2/daily_reports/p2_d6_b2_retry_20261205_01_report.md)、
[机器可读结果](docs/phase2/audits/p2_d6_b2_retry_20261205_01_results.json)；
[上轮记录](docs/phase2/recovery_bench_results_20261205.md)保留不变。

## 架构与边界

![架构](docs/phase2/figures/recovery_bench_20261205/architecture.svg)

Windows/WSL 本地运行 smolagents、四领域工具、故障、轨迹、Checkpoint v2、Restore、
Verifier、风险模型和调度。远端共享服务器上两个独立 Worker 提供经严格 TLS 与鉴权的
OpenAI-compatible API；模型不能直接访问本地文件或 Docker。现有 Recovery-Bench/Harbor
Adapter 保持只读，不迁移环境。Worker 固定到源绑定，不重试网络、不自动切换 Worker、
不重启 vLLM、不调整共享 GPU。API Key 来自已有环境，不需要 OpenAI 云端 Key。

## 同状态三动作

![三动作](docs/phase2/figures/recovery_bench_20261205/three_actions.svg)

- CONTINUE：精确原输入，真实 `resume(stream=True)` 至终止后运行原 Verifier。
- REPLAN：Qwen 只用公开目标、历史、Observation/Error 和工具 Schema，不用参考步骤。
- RETRY：绑定真实失败调用，保留参数、生成新身份，保留安全门禁和 ReplayGuard。

各分支独立恢复 Agent/Environment/Runtime、工作目录与 SQLite，校验六类 Hash 和首次输入。
同 CP 分支按配对观测分析。NA、Safety Veto、Unverifiable、基础设施删失与任务失败分开保留。
干预不能获得额外总预算。

## 风险模型与策略

目标：`P(CONTINUE failure | public history)`，`p_success = 1 - p_failure`。
模板隔离，预处理只拟合训练折，固定模型参数和 .5 阈值。

| 历史 Train OOF，失败为正类 | AUROC | AUPRC | Brier |
|---|---:|---:|---:|
| Majority fold prior | .4629 | .0988 | .0944 |
| Logistic Regression | .6659 | .5367 | .0804 |
| Random Forest | .8400 | .5502 | .1299 |
| Gradient Boosting | .9276 | .7355 | .0572 |

![ROC/PR](docs/phase2/figures/recovery_bench_20261205/roc_pr.svg)

这些是 **95 历史 Train 样本的探索性 OOF**，既知特征捷径和仅 10 个失败仍限制结论。
LR 在固定 .5 阈值下失败召回率为 0，排序能力不等于策略有效。模板 Bootstrap 为
2,000 次、seed 20261129；完整区间、分领域、校准和混淆矩阵见报告。
旧 AUROC=1.0 不作为有效研究结果引用。

策略包括 Always CONTINUE、Always REPLAN、Static Rule、固定 LR OOF 风险和仅观测
Oracle 上界。没有填造未观测反事实。本轮共同支持 12 CP / 8 模板，Rescue/Harm 均为 0。
LR 风险均低于固定 .5 阈值，风险策略选择 12 次 CONTINUE；不能声称提高可靠性。
在 3 个 API 只读配对案例中，受控 RETRY 各少一次模型请求，平均少 1,847.67 Tokens；
REPLAN 平均多 460.58 Tokens，未增加成功数。这些有限场景结果不外推到其他领域或写操作。

![本轮实际成本](docs/phase2/figures/p2_d6_b2_retry_20261205_01/action_costs.svg)

## 复现

Python 3.12，现有固定项目依赖；可选绘图依赖见
[requirements-plotting.lock](requirements-plotting.lock)。

```bash
# 默认离线，不产生网络请求
.venv/bin/python scripts/run_recovery_bench_autonomous.py --mode plan --output runs/phase2_autonomous/my_unique_plan

# 仅离线，读取已经存在的私有真实证据
.venv/bin/python scripts/analyze_recovery_bench.py --output runs/phase2_autonomous/my_unique_analysis --batch <private-b2-directory>/batch_results.json --plots
```

只分析新 B2 而不重新训练旧模型，可使用
`scripts/analyze_frozen_b2.py`，指定已有 OOF Manifest SHA；实际命令见完整 B2 报告。

真实入口有有限授权、持久 Nonce 和累计预算。本轮父 Session 已完成并关闭，不能再次复用；
旧失败 Session 也不能续接或换 Run 自动重试。
48 实例的 Source→Checkpoint→CONTINUE 生产接线已实现。新版采样最多每任务四个 CP，
只在主 CP 独立恢复一次 CONTINUE；晚期 CP 明确使用同一参考后缀，不能当作独立试验。
默认入口只输出离线计划，真实 48 任务整批采集须新的明确授权与持久准入。
三次真实批次授权均已消费；新版完成关闭，旧两次停批记录保留，不复用授权或 Run。
本地通信已在独立修复中恢复，持久转发保留；新批次执行前仍需按原门禁重新核验身份和 TLS。
当前入口使用[兼容协议 v3](docs/phase2/exploratory_trajectory_compatibility_v3.md)，
[原采样协议和硬预算](docs/phase2/exploratory_trajectory_sampling_v2.md)作为历史版本保留。
每任务共享原 10 请求 / 50,000 Joint Tokens / 12 工具尝试 / 900 秒，不因 CP 增多而增加预算。

```bash
.venv/bin/python scripts/run_exploratory_trajectory_collection.py --mode plan
```

原始轨迹、CP、模型和逐样本预测留在忽略的私有 `runs/`；Git 发布代码、脱敏汇总与图表。

- [执行依赖和预算](docs/phase2/recovery_bench_autonomous_v1.md)
- [复现详情](docs/phase2/recovery_bench_reproducibility.md)
- [真实结果、统计限制和剩余问题](docs/phase2/recovery_bench_results_20261205.md)
- [完整 B2 结果与成本](docs/phase2/daily_reports/p2_d6_b2_retry_20261205_01_report.md)
- [技术面试说明](docs/interview_recovery_bench.md)
- [两版简历表述](docs/resume_recovery_bench.md)
- [开发规范](AGENTS.md) / [长期指南](PROJECT_GUIDE.md)

## 结果边界与下一步

Day 1–14 确定性参考实验、旧 B1、正式 Train、旧失败 B2、完整新 B2 和未来扩充分别保存。
历史 Day 1 意外读取 Validation 汇总的披露保留；本轮未使用 Validation/Test 标签选模型或策略。
完整 B2 已完成；原 48 实例的新版生产接线已通过离线 Fixture 验收。
新版真实批次完成 48 次 Source、113 个状态，2 次 raw UTC 倒序未打断有限授权；
原预算与 Verifier 未改变，系统 UTC 同步本身未经修复或认证。
严格结果为 0/45、另 3 次安全否决；格式失败主导，不作为风险模型训练集或泛化结论。
旧 25 个失败标签保留，本轮也未做 JSON 解码后改判。
P2-D7 已取得一个真实正例；下一步先设计小规模多领域/故障验收，不自动重跑整批或执行干预候选。
新增 Cohort 独立保存，不直接合入旧 Train95，不作为 Test，不自动训练；后续按模板/任务分组评估。
离线 Fixture 数量不能当作新增真实数据，计划 48 次也不能替代实际有效 CP 数量。
