# P2-D9 Continuation28 — paired descriptive analysis

日期：2026-12-09（Asia/Shanghai）。来源：执行冻结Commit
`6ff21d108905c4b48114b5ad4e2d5831d72fd4f3`的真实续批及原D9结果。
新批27/28、两Run共47/48任务；最后一任务因完整配对预留不足未启动。
原Run保持BLOCKED，标签不变；vLLM UNKNOWN、研究资格false，未训练风险/效用模型。

## Units and exclusions

同CP独立动作分支构成配对，Template是聚类单位；47 CP来自24模板。
141次Restore/动作检查中有102二元Y、34 RETRY NA、5 Safety Veto，基础设施删失0。
本次63条分支发模型、18 NA不生成；合并107条分支发模型。
每项比较仅纳入CONTINUE和对应干预均有二元Y的CP，不能用NA/Veto填0。
Source成本单独记录，分支均继承原Source剩余预算，Source不在每分支重复计算。

## Outcomes

| 观察范围 | CONTINUE成功/有Y | REPLAN成功/有Y | 安全适用RETRY成功/有Y |
|---|---:|---:|---:|
| 本次27 CP | 19/25 | 15/26 | 5/9 |
| 原20 CP + 本次27 CP | 33/44 | 26/45 | 7/13 |

不同条件分母只是各动作观察；相对效用须使用共同支持配对：

| 范围/动作 | 配对数 | 双成功 | 双失败 | Rescue | Harm | 成功率差 |
|---|---:|---:|---:|---:|---:|---:|
| 本次REPLAN | 25 | 15 | 6 | 0 | 4 | -16.00 pp |
| 本次RETRY | 8 | 5 | 1 | 0 | 2 | -25.00 pp |
| 合并REPLAN | 44 | 26 | 11 | 0 | 7 | -15.91 pp |
| 合并RETRY | 12 | 7 | 3 | 0 | 2 | -16.67 pp |

未观察到Rescue，不能宣称三动作提高恢复率。RETRY安全、只读/幂等不保证任务成功或净效用。

## Cost on identical paired support

差值为干预减CONTINUE，不包含共同Source；延迟是动作恢复延迟。

| 范围/动作 | 平均Joint Tokens差 | 平均工具差 | 平均恢复延迟差（秒） |
|---|---:|---:|---:|
| 本次REPLAN | +774.72 | +0.080 | +1.415 |
| 本次RETRY | -579.75 | +0.625 | +2.116 |
| 合并REPLAN | +914.77 | +0.136 | +1.132 |
| 合并RETRY | -1,085.67 | +0.500 | +1.200 |

平均Token节省伴随Harm，不等于可靠性提升或每个CP都省成本。
历史B2少数安全API的成本收益不能外推到当前跨域RETRY总体。

## Frozen statistical calculations

CP成功/失败配对的双侧精确McNemar；RETRY/REPLAN两对比作Holm校正。
固定seed20261208、10,000次按Domain分层的Template-cluster Bootstrap。

| 范围/动作 | McNemar名义p | Holm p | 描述性聚类95%区间（成功率差） |
|---|---:|---:|---|
| 本次REPLAN | .125 | .25 | [-29.17, -4.00] pp |
| 本次RETRY | .5 | .5 | UNKNOWN（模板簇不足） |
| 合并REPLAN | .015625 | .03125 | [-27.27, -4.55] pp |
| 合并RETRY | .5 | .5 | UNKNOWN（模板簇不足） |

McNemar名义计算未处理同模板依赖，Holm不修复该依赖或预算停止问题。
Bootstrap区间只描述当前工程样本；小p或区间未跨零不能写成正式总体结论。
RETRY区间不足时保留UNKNOWN，没有补选样本或放宽安全门禁。

## Coverage and limits

合并Data12、Calculation12、API12、File11；F0–F6为11/10/7/7/1/8/3。
F4只有1例，覆盖不均衡；RETRY的13个标签只有12个共同支持CP。
两Run执行时段不同、模板历史已接触、预算停止导致最后1任务缺失。
47 CP/24模板不是47个独立模板或独立Test，141检查也不是141个独立任务样本。

Train95、旧OOF、原48任务协议、Verifier和历史标签不变，未按结果选择新样本。
未训练模型、调阈值、改动作Prompt或回填失败。
后续须明确独立评价、研究资格和新授权，不能凭此报告自动启动实验。

逐配对成本、CP/Template身份、完整分母及原始Hash见[机器记录](audits/p2_d93_continuation28_results.json)，
[执行与预算报告](daily_reports/p2_d93_continuation28_final_report.md)。
