# Recovery-Bench 简历表述（2026-12-05 证据版）

仅写已实现且可追溯的部分。不得写成“完成 27 分支正式实验”“新增 48 条有效轨迹”
或“自适应干预显著提高成功率”。

## 版本 A：算法研究型

**Recovery-Bench：工具调用 Agent 失败风险与配对干预研究**

- 基于真实 Qwen3-8B 轨迹构建决策时刻风险流程，使用 95 个历史 Train 主 Checkpoint、
  48 模板和 18 公开特征；按模板三折 OOF，控制未来信息与同模板实例泄漏。
- 比较固定 Logistic、Random Forest、Gradient Boosting 与多数类基线，报告失败正类
  AUROC/AUPRC、校准、Brier/Log Loss、分领域及 2,000 次模板 Bootstrap；LR OOF
  AUROC/AUPRC .666/.537，明确少样本、特征捷径和固定阈值失败召回为 0 的限制。
- 实现同状态 Restore 的三动作配对分析与 OOF 风险策略回放，区分 Rescue/Harm、NA、
  安全否决和基础设施删失；单 CP 真实工程验证三动作成功，尚不宣称干预收益或独立泛化。

篇幅不足可删除第三条；不宜只突出 GB .928 AUROC 而省略 Train-only 和捷径限制。

## 版本 B：Agent 工程型

**Recovery-Bench：可审计工具 Agent Harness 与安全恢复执行**

- 基于 smolagents 实现本地工具、Checkpoint v2、隔离 Restore 与三动作实验，校验六类
  Hash、首次模型输入及 SQLite/工作目录隔离，采用确定性 Verifier。
- 接入两个现有 Qwen3-8B HTTPS Worker，复用严格 TLS/鉴权、只读进程和权重身份核验、
  Provider Usage/异常持久化；实现批次与逐 CP 授权、防重放、累计预算和资源释放审计。
- 真实单 CP 三动作工程执行：11 模型请求、23,240 Tokens，三动作均通过 Verifier；保留
  ReplayGuard 和写状态未知的保守门禁，区分模型/基础设施故障。

## 面试必须说明

最新 12 CP / 27 分支计划仅完成首 CP，本地预检边界缺陷导致停批；修复尚未真实重跑。
vLLM runtime UNKNOWN，新记录无正式研究数据资格。Day9 确定性参考实验不属于真实
Qwen 干预收益证据。[技术说明](interview_recovery_bench.md)与
[结果报告](phase2/recovery_bench_results_20261205.md)包含实际证据和下一步。
