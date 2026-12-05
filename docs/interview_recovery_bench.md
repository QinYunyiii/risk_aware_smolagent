# Recovery-Bench 技术面试说明

证据基准：2026-12-05；[结果报告](phase2/recovery_bench_results_20261205.md)。

## 研究问题

在执行中预测“按原计划继续会失败”的风险，再比较同一状态的 RETRY/REPLAN 与 CONTINUE。
特征必须来自决策时刻已知信息，不能把最终失败信息包装成风险预测。

## 工程实现

远端现有 Qwen3-8B/vLLM 负责推理，本地执行 Agent、工具、故障、数据库与 Verifier。
Checkpoint v2 保存 Agent/Environment/Runtime；各分支独立 Restore、校验六类 Hash、
原始 next-input 与实际首次输入，并隔离 SQLite/工作目录。REPLAN 只用公开上下文；
RETRY 绑定失败调用、保留参数、生成新身份，保留安全门禁与 ReplayGuard。

生产准入有批次、逐 CP 单次 Session、持久 Nonce、累计预算和资源释放审计。
网络/身份/安全异常停批，普通任务失败由确定性 Verifier 判定。UNKNOWN 仅允许工程降级。

## 模型与泄漏控制

95 历史 Train 主 CP、48 模板、10 失败、18 公开特征，三折模板 OOF；预处理只拟合训练折。
固定四模型，不搜索超参或阈值。本轮不用 Validation/Test 标签；保留历史 Validation 汇总
意外暴露披露，不能声称项目从未访问过 Validation 信息。

LR AUROC/AUPRC .6659/.5367，RF .8400/.5502，GB .9276/.7355，均为历史 Train OOF。
旧特征捷径、小失败样本和较宽区间仍限制结果。LR 固定 .5 阈值失败召回为 0；排序能力
不等于策略有用。RF 召回 .8，但误报 14、Brier .1299。GB 更高排名仍需独立数据验证。

## 干预与成本证据

本轮真实 B2 只完成 1 CP 三动作，均成功：11 请求、23,240 Tokens。
REPLAN 相比 CONTINUE +335 Tokens，RETRY -1,860；Rescue/Harm 都为 0。
单 CP 不足以估计总体干预收益或速度优势。五策略共同观测仅 1/12 CP，未执行动作保持空值，
不填造反事实。Oracle 只是已观测动作的成功上界，不是可部署策略。
没有足够数据训练可靠的动作效用模型；Day9 确定性参考结果不能混入真实干预研究。

## 具体失败与改进

新增预检把首候选约 2,695 秒误写成全局上限，拒绝第二候选合法的 2695.7347 秒。
修复使用证据原有 3,600 秒有效期及完整 CP 预算，新增全 12 候选边界和生产入口 Fake E2E。
真实批次在第二 CP 前停止，历史结果与消费过的授权保留；不能把接线缺陷归咎模型或网络。

尚不能回答跨模板泛化、总体 Rescue/Harm、风险策略是否提高可靠性或成本最优动作。
下一步为经新尝试授权完成 B2，接通并验收原 48 实例的 Source/CONTINUE 采集，建立
独立 old+new exploratory 轨道，不按标签补样本或放宽 RETRY 安全。
