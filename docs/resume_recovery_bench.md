# Recovery-Bench 简历表述（2026-12-06 证据版）

仅写已实现且可追溯的部分。27 分支真实工程实验已完成，但不得写成“完成正式研究数据准入”“新增 48 条有效轨迹”
或“自适应干预显著提高成功率”。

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
- 完成真实 12 CP / 27 分支：98 模型请求、242,303 Tokens；保留 25 通过、2 验证失败及
  9 RETRY NA，核对 98 条 Provider/Parsing 记录、27 组状态 Hash/隔离工作目录和资源释放；
  保留 ReplayGuard 与写状态未知的保守门禁，区分任务与基础设施失败。

## 面试必须说明

前次本地预检边界缺陷导致停批，其历史结果保留。经明确的新尝试授权，本次完整重新执行，
没有自动重放旧授权。vLLM runtime UNKNOWN，新记录无正式研究数据资格。
成功率维度没有观察到动作差异，不能声称自适应干预提高可靠性；Day9 确定性参考实验不属于真实
Qwen 干预收益证据。[技术说明](interview_recovery_bench.md)与
[结果报告](phase2/daily_reports/p2_d6_b2_retry_20261205_01_report.md)包含实际证据和下一步。
