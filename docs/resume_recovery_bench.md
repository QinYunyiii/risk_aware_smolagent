# Recovery-Bench 简历表述（2026-12-07 证据版）

仅写已实现且可追溯的部分。27 分支真实工程实验已完成，但不得写成“完成正式研究数据准入”“新增 48 个有效独立训练样本”
或“自适应干预显著提高成功率”。

最新 v3 采集已完成 **48 次 Source、48 次独立 CONTINUE、113 CP / 24 模板**，
300 请求、663,906 Joint Tokens。45 条完成 Verifier 均失败，另 3 条 Safety Veto；
工程 PASS，研究资格 false。113 CP 含 65 个共享后缀，不是 113 个独立任务。
新 Schema 已真实接收原生对象，但 36 个最终答案仍为字符串，不能据此宣传恢复率或训练收益。
详见[完整真实采集报告](phase2/daily_reports/exploratory_expansion48_20261207_001_report.md)。

旧 v2 历史记录：26/48 次真实 Source、65 个 CP / 13 模板，25 次独立 CONTINUE，
169 请求、405,060 Joint Tokens；第 26 任务授权时间门禁异常后停批。
25 个冻结 Verifier 结果为失败；SDK 把 final_answer 的 any 映射为 string，与任务要求
原生 JSON 对象冲突，故不宣称 25 次语义求解失败，也不把这些标签自动用于训练。
65 CP 包含 39 个共享后缀状态，不能写成 65 个独立任务或完成 48 条轨迹。

## 版本 A：算法研究型

**Recovery-Bench：工具调用 Agent 失败风险与配对干预研究**

- 基于真实 Qwen3-8B 轨迹构建决策时刻风险流程，使用 95 个历史 Train 主 Checkpoint、
  48 模板和 18 公开特征；按模板三折 OOF，控制未来信息与同模板实例泄漏。
- 比较固定 Logistic、Random Forest、Gradient Boosting 与多数类基线，报告失败正类
  AUROC/AUPRC、校准、Brier/Log Loss、分领域及 2,000 次模板 Bootstrap；LR OOF
  AUROC/AUPRC .666/.537，明确少样本、特征捷径和固定阈值失败召回为 0 的限制。
- 完成 12 CP / 8 模板 / 27 分支的真实工程配对实验，区分 Rescue/Harm、NA、安全否决和
  基础设施删失；C/RP 均 11/12 成功、RT 3/3，未观察到 Rescue/Harm；3 个安全只读 RT
  案例各减少一次模型请求，不宣称总体成功率提升或独立泛化。

篇幅不足可删除第三条；不宜只突出 GB .928 AUROC 而省略 Train-only 和捷径限制。

## 版本 B：Agent 工程型

**Recovery-Bench：可审计工具 Agent Harness 与安全恢复执行**

- 基于 smolagents 实现本地工具、Checkpoint v2、隔离 Restore 与三动作实验，校验六类
  Hash、首次模型输入及 SQLite/工作目录隔离，采用确定性 Verifier。
- 接入两个现有 Qwen3-8B HTTPS Worker，复用严格 TLS/鉴权、只读进程和权重身份核验、
  Provider Usage/异常持久化；实现批次与逐 CP 授权、防重放、累计预算和资源释放审计。
- 实现四类公开触发的 Source/CONTINUE 采集，真实执行 48 任务、保存 113 状态，
  核对 300 次 Provider/Parsing/Wire 记录；完成 113 次本地 Restore 探针及 45 条完整续跑验证，
  保留 3 次安全否决与输出格式局限，区分共享后缀和独立样本。
- 完成真实 12 CP / 27 分支：98 模型请求、242,303 Tokens；保留 25 通过、2 验证失败及
  9 RETRY NA，核对 98 条 Provider/Parsing 记录、27 组状态 Hash/隔离工作目录和资源释放；
  保留 ReplayGuard 与写状态未知的保守门禁，区分任务与基础设施失败。

## 面试必须说明

前次本地预检边界缺陷导致停批，其历史结果保留。经明确的新尝试授权，本次完整重新执行，
没有自动重放旧授权。vLLM runtime UNKNOWN，新记录无正式研究数据资格。
成功率维度没有观察到动作差异，不能声称自适应干预提高可靠性；Day9 确定性参考实验不属于真实
Qwen 干预收益证据。[技术说明](interview_recovery_bench.md)与
[结果报告](phase2/daily_reports/p2_d6_b2_retry_20261205_01_report.md)包含实际证据和下一步。

最初失败启动证据见[48 任务执行报告](phase2/daily_reports/exploratory_expansion48_20261206_001_report.md)。
它验证了该次真实预检的停批、授权消费和连接资源释放，没有证明真实多点 CP 已采集成功。
Rescue/Harm 对这一未进入 Source、未执行干预的批次均不适用，不能报告为 0。

通信修复后的新批次见[部分采集与合同审计](phase2/daily_reports/exploratory_expansion48_20261206_002_report.md)。
它证明真实模型下多决策点捕获、Restore 和审计链路已运行，未证明新标签可用于风险研究。
五个响应存在 UTC 结束早于开始、单调耗时为正的记录；在不放宽授权期限的前提下需审查时间来源。
169 条实际 wire 工具 Schema Hash 与 SDK any→string 转换重建一致，22 次最终工具答案均为字符串。
没有修改冻结 Verifier 或解码后重标，也没有 REPLAN/RETRY，因此仍不报告新增恢复率收益。

新版真实采集已完成，不再处于连接阻塞；48 个任务簇仅来自 24 个模板。
2 次 raw UTC 相邻回退期间，授权 effective UTC 仍连续；预算与 Nonce 没有放宽。
45 个严格失败中含 8 个预算终止，36 个最终工具答案为字符串，1 个对象答案也未通过结果比较。
它证明工程采集和证据链运行，不证明 48 个研究样本已准入，也没有新 Rescue/Harm 配对结果。
