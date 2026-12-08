# P2-D9 paired analysis — incomplete exploratory batch

Run `p2_d9_expansion48_20261208_001`；执行冻结 Commit `b44bb9fecf6b0bf1b3b4bfc58a9f74354bcce51c`。
Manifest SHA-256 `881abd1484277fa6c1c6493afd8f32382ab3130120cd69dfdbca47faf98ebce1`。
日期：2026-12-08（Asia/Shanghai）；下列取证时间明确使用 UTC。

整体BLOCKED，以下仅描述已完成20CP，不能外推至48任务。
20个CP来自20个模板，伙伴实例尚未执行；不能声称已估计模板内实例变异。
时钟预检停止使缺失不满足已知随机缺失假设，不用补0、插补或历史结果完成配对。

| Domain | CP | CONTINUE | REPLAN | RETRY（有Y） |
| --- | --- | --- | --- | --- |
| Data | 5 | 5/5 | 3/5 | 1/1 |
| File | 5 | 5/5 | 4/5 | — |
| Logic | 6 | 3/6 | 3/6 | 1/3 |
| API | 4 | 1/3，1 Veto | 1/3，1 Veto | — |

## Paired outcomes

REPLAN-C：19对，11共同成功、5共同失败、0 Rescue、3 Harm；差-3/19。
McNemar双侧精确p=.25，Holm调整=.50，不拒绝零差异。
10,000次seed20261208、Domain内整Template重采样的描述性95%百分位区间
[-.315789,-.052632]。只有3个负向discordance、无正向discordance，
该条件经验分布区间可能过于乐观；它与有限样本精确检验不是同一推断，不能挑选较好看的结论。

RETRY-C：4对，2共同成功、2共同失败，无Rescue/Harm。p及Holm p均1。
Domain内有仅1个模板的层，成功率/成本CI为UNKNOWN；0 discordance不是等效证明。
未按结果挑RETRY样本，遵守公开Timeout/503适用性与原安全门禁；16NA不可当作失败。

## Incremental costs

| 动作 | 所有有Y分支平均Joint Tokens | 所有有Y分支平均Agent秒 | 仅成功分支平均Tokens |
| --- | --- | --- | --- |
| C | 9,901.84 | 7.532 | 9,636.71 |
| RP | 11,000.89 | 8.292 | 9,815.27 |
| R | 12,305.00 | 10.371 | 11,336.50 |

此表不同动作的可判定子集不同，不用非配对均值证明优劣。配对成本才可比较：
REPLAN-C平均+1,099.05 Tokens（描述CI[-186.68,2483.58]），+0.2105工具，+0.760秒；
RETRY-C平均-2,097.5 Tokens、+0.25工具、-0.631秒（仅4对，CI无法可靠估计）。
Source成本单列，不为每条分支重复计费。

实际Source+分支206请求/524,258 Tokens/167工具/409.502 Agent秒，整批625.496秒。
源Source32请求/67,642 Tokens/32工具；Veto花费也保留。
执行成本与未使用完整组预留分开，详见独立执行审计；没有未知Provider Usage。

## Observed failure regions

三项Harm任务：`d9e_file_casefold_reference_verify_004`（工具错误/终答不符）、
`d9e_data_dualpredicate_groupmean_004`（Verifier数值/类型结果不符）、
`d9e_data_groupmean_count_gate_004`（工具错误/终答不符）。
不依此事后修改Prompt、Verifier、采样或挑选新实例。

Logic scaled-piecewise任务三动作均失败：C/RP各累计10请求但Joint未达50,000，
R在累计9请求时耗尽Agent步数。请求上限与Token/步数上限分别解释。
API F3的公开工具替代路径不等于控制器允许写入；两个Safety Veto作为空标签保留。

## Research answers

- 当前没有观察到REPLAN挽救C失败的案例；观察到3个相反案例，尚无总体显著性结论。
- RETRY有成本下降观测，未观察到成功率提升，且只有4个适用配对，值得进一步验证。
- Domain差异与具体工具路径、样本覆盖及适用性混杂，不能下跨域泛化结论。
- 哪些前缀预测最佳动作仍未验证；未训练/调参，不从Y反推特征。
- 本Cohort不能作为正式风险模型Train/Test。先修复严格时钟证据绑定、独立核定续批预算，
  再在新授权下补充数据和前瞻性评估，不能把已经失败的Run当新样本。

可用于简历的事实：完成真实Qwen三动作配对管线、60次独立恢复、完整预算和审计；
诚实记录20CP工程数据、3个Harm案例及小样本RETRY成本节省。不可写恢复率提升。
