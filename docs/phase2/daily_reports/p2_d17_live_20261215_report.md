# P2-D17 真实多任务验证报告

2026-12-15，上海时间。批次 `p2_d17_20261215T133953Z_7f324c22`。**BLOCKED**。计划 24 项，启动 20 项，前 19 项完成逐项审计。第 20 项在 CONTINUE 派发前触发工具上限，按登记规则停批。第 21–24 项未启动。

## Objectives

按 [D17 预注册](../p2_d17_pilot.md)和[登记清单](../audits/p2_d17_public_registration.json)检验 D16 的输入长度、计划合规性、证据复用及恢复收益。只使用原始二元结果作配对比较，区分实际派发和模型声明。

## Local Environment Work

运行前核验冻结代码、24 份独立测试收据、任务顺序、预算、凭据配置、本机专项及委托来源。执行检查返回 `local_project_delegation` 和 `actual_terminal_confirmation_required=false`。登记与执行相互独立，专项仅消费一次，计时保护实测 8.017 秒。所有工具、原验证器、恢复和审计均在本地。未修改既有检查点与历史结果。

## Remote Environment Work

使用已有 worker-0 和 Qwen3-8B。共一次临时转发、40 次身份 SSH、20 次计量 SSH 和 20 次模型列表 GET。校准 340 次，校准后计量 212 次，包含 196 次实际发送的请求和 16 次 EPR 派发前额外计量。全程保留 TLS 及主机密钥校验。无重试、重连、权重下载、服务修改或 GPU 重新分配。身份根据 SSH 观测与文件摘要核实，无独立签名。

20 项的 CPU 子进程回收、临时目录清理和连接释放均有记录。临时转发与代理确认释放。第 20 项的模型客户端已释放，父会话和 CONTINUE 原生会话没有正常完成记账，详见下文。

## Work Completed

### 可计入的样本

下表只统计前 19 项。第 8、13、18 项在 Source 请求上限内未取得合格检查点，没有分支标签。16 项命中指定故障、核对完整前缀并执行三个分支。EPR 均无二元标签。成功数分母为对应组合格数。

|分组|分配|完成审计|合格|CONTINUE 成功|REPLAN 成功|
|---|---:|---:|---:|---:|---:|
|整体|24|19|16|4|5|
|1–12|12|12|11|1|3|
|13–24|12|7|5|3|2|
|首次过滤|12|9|9|2|5|
|第二次过滤|12|10|7|2|0|
|F1 超时|12|9|8|2|2|
|F2 服务不可用|12|10|8|2|3|
|总额与计数|12|10|9|4|4|
|分组均值|12|9|7|0|1|
|12 行|12|9|7|1|3|
|16 行|12|10|9|3|2|

CONTINUE 成功 4/16（25%），REPLAN 成功 5/16（31.25%）。共同成功 2 项，仅 REPLAN 成功 3 项，仅 CONTINUE 成功 2 项，共同失败 9 项。配对净差为 +6.25 个百分点。第二组未完成，两组结果均只作描述。12 次 CONTINUE 失败全部缺少 EPR 二元标签，因此有效三方对照失败和完整三元组均为 0。无法估计 EPR 成功率、独立救回或复现结果。

### EPR 真实请求

- 16 条计划的实测输入为 3752–4288 token，平均 4023.06，比 6656 上限至少低 2368。16 条均派发，CPU 计量与 Provider 返回用量一致。没有进入最终答案阶段，真实最终答案窗口仍未验证。
- 16 条规划响应全部在第二步 `filter_records` 多填了 `source`。首个解析错误均为 `steps[1].filter_records.source:extra_forbidden`。原始候选均未通过独立 JSON Schema 校验。15 条将首步 ID 同时写入第二步的 `source` 和 `depends_on`。
- 9 条输入提示了成功读取，7 条还提示了首次过滤结果。16 条都在 `preserved_evidence_ids` 声明保留推荐链，却都从 `read_csv` 开始，没有任何一步的 `depends_on` 指向推荐证据。EPR 未派发工具，实际复用和重读均无执行记录。不能据此计算已执行计划的复用率。
- 另对原始候选逐字段计数。14 条的 `agent_steps` 与 `tool_attempts` 同时小于步骤数。7 条未声明全部必需聚合指标，均来自总额与计数任务。只有第 15 和 17 项计数准确，两项都没有声明聚合指标。没有一条同时满足计数与指标覆盖。这些问题可以重叠，首个阻断原因仍按原记录保留。

### 第 20 项停止链

1. 首次过滤超时触发。Source 两次请求、两次工具调用，生成合格检查点。CONTINUE 恢复时六项哈希一致，原检查点未改变。
2. CONTINUE 有七次模型响应，HTTP 均为 200。前六次工具依次为四次 `filter_data`、一次 `aggregate_data`、一次 `filter_data`。Source 后工具计数从 2 增至 8，增量正好达到本分支预留的 6 次。
3. 第七次响应提出 `aggregate_records`。[Provider 派发检查](../../../src/risk_agent_epr/live/provider.py)在执行前拒绝，报 `D10C4_phase_tool_limit`。没有第七次工具尝试。该项没有 EPR 或 REPLAN 请求。
4. [普通分支异常映射](../../../src/risk_agent/intervention/model_backed_runner.py)未将此异常识别为预算耗尽，落入 `INFRASTRUCTURE_CENSORING` 和 `model_service_failure`。[分支完整性检查](../../../src/risk_agent_epr/live/runner.py)随后触发 `D10C4_branch_integrity_or_infrastructure`。记录支持本地额度拦截，没有观察到模型服务请求失败。
5. 保留 `y=null`。第 20 项缺少 CONTINUE 阶段结算收据，父会话标记失败且未正常关闭，CONTINUE 会话的 `totals_match=false`，整项 `accounting.valid=false`。本次独立核验仅报告可观察成本，未补造收据或把该项纳入配对。第 21–24 项无启动记录。

### 成本

|口径|模型请求|输入 token|输出 token|联合 token|工具尝试|
|---|---:|---:|---:|---:|---:|
|前 19 项完整审计|187|793784|37821|831605|139|
|第 20 项观察值|9|37271|865|38136|8|
|全部已启动项观察值|196|831055|38686|869741|147|

前 19 项中，按合格检查点统计增量联合 token，均值和样本标准差分别为 CONTINUE 18003.25 ± 6358.44、EPR 4630.69 ± 173.67、REPLAN 19950.44 ± 7348.66。EPR 全部在计划阶段终止，成本低不能解释为有效恢复效率提升。完整的分层与配对成本见审计文件。

## Files Changed

新增本报告和四份脱敏审计材料，更新 README。执行期间未修改冻结代码和登记控制项。原始请求、响应、凭据、授权清单、SSH 日志及检查点留在本机。

## Artifacts Generated

- [前 19 项审计与分层结果](../audits/p2_d17_audited_prefix_20261215_results.json)
- [逐项状态、输入计量和配对](../audits/p2_d17_comparable_slots_20261215.json)
- [原始计划字段诊断](../audits/p2_d17_candidate_diagnostics_20261215.json)
- [第 20 项停止与全批观察成本](../audits/p2_d17_stopped_20261215_results.json)

## Commands and Tests

以下为已经执行的命令记录。批次已封存，核验只用只读审计。私有复核脚本与原始证据在本机审计目录中。

```bash
.venv/bin/python -B scripts/run_p2_d17.py --mode check
.venv/bin/python -u -B scripts/run_p2_d17.py --mode live
.venv/bin/python -B scripts/run_p2_d17.py --mode audit
d=runs/phase2_p2_d17_audits/p2_d17_20261215T133953Z_7f324c22
.venv/bin/python -B "$d/verify.py"
.venv/bin/python -B "$d/sealed.py"
.venv/bin/python -B "$d/candidates.py"
.venv/bin/python -B "$d/stop_review.py"
.venv/bin/python -m compileall -q src scripts tests
git diff --check
```

## Test Results

[离线验收](p2_d17_offline_20261215_report.md)共 1624 项通过，24 组 JUnit 各自独立。真实入口退出码 1，只读审计退出码 1，官方状态为 `BLOCKED_OR_IN_PROGRESS`。结合停批记录、前台进程退出和转发关闭记录，确认已停止。独立复核前 19 项的 2344 个文件、127 份清单、32 个二元标签与 288 个检查值。另逐一核对第 20 项的 104 个文件。官方审计和四份独立复核再次运行后输出逐字节一致。

## Acceptance Checklist

- [x] 唯一批次、无重试、保留原始非二元结果和未启动项。
- [x] 已派发的 EPR 计划输入通过实际窗口核验。
- [ ] 完成 24 项并取得有效三元组。
- [ ] 验证实际工具复用、最终答案窗口和独立恢复优势。

## Known Issues

候选声明与实际步骤脱节。工具次数上限的异常分类会触发整批中止。原始运行缺失的正式阶段结算不能用独立计数替代。

## Remaining Work

建议下一阶段先离线验证两项修复。第一项是区分预期预算拦截和真实基础设施异常，同时维持原上限及派发前保护。第二项是约束记录输入、依赖引用、预算和必需指标，使用 16 条不可变原始候选做回归。若改变中止协议或另开批次，需单独审核并重新登记。没有启动新批次。

## Status: BLOCKED

本批已停止，原授权不可复用。未将任何结果加入研究数据集。

## Git Commit

公开工程提交 `fdfda4dbaaab775e2cf00128571408f8d8a95f13`，公开登记提交 `126024749c0dd5a9d71a4e8a9db3fac40886385a`。本机真实执行提交 `57043f0fda6b513e57f1a10c3b2fb142dac20449`。报告提交可用 `git log -1 --format=%H -- docs/phase2/daily_reports/p2_d17_live_20261215_report.md` 核对。
