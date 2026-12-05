# Recovery-Bench / Risk-Aware smolagents

研究工具调用 Agent 在执行中的失败风险，以及同一状态下 CONTINUE、REPLAN、RETRY
的成功率与成本。代号 MiniToolBench-R，真实模型 Qwen3-8B；本地执行 Agent 与工具，
远端现有 vLLM Worker 只负责推理。

**2026-12-05：真实 B2 批次 BLOCKED；离线四模型评估完成。**
工程 Pilot、历史确定性参考实验与 Train OOF 均不能当作独立 Test 结论。

## 当前可核查进度

| 项目 | 进度 |
|---|---|
| 历史正式 Train | 95 有效主 Checkpoint、48 模板；CONTINUE 成功 85、失败 10 |
| 风险特征 | 原有 18 个公开决策时刻特征，不含隐藏故障、未来或最终状态 |
| 模型比较 | 3 折 template OOF：Majority、LR、Random Forest、Gradient Boosting |
| 最新真实三动作 | 1 CP 独立恢复 3 分支，均通过 Verifier；11 请求、23,240 Tokens |
| 冻结 B2 | 12 CP、27 适用分支、9 RETRY NA；本轮仅完成首个 CP |
| 轨迹扩充 | 原 24 模板 / 48 实例已校验保存内容和预算；真实 Source attempts 为 0 |
| 风险策略 | 固定规则与 OOF 风险的离线观测回放已实现，尚无有效收益结论 |

本轮第二个候选前被新增预检的错误整数时限拦截，没有第二 CP 的模型请求。
修复已增加全部冻结时限和生产入口 Fake E2E 测试，未重跑已消耗的真实授权。
两 Worker 身份、权重和 TLS 通过；vLLM 版本 UNKNOWN，新结果仅为
Engineering/Exploratory，`research_dataset_eligible=false`。
详见[结果与限制](docs/phase2/recovery_bench_results_20261205.md)和
[机器可读状态](docs/phase2/audits/recovery_bench_execution_state_v1.json)。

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
Oracle 上界。没有填造未观测反事实。本轮共同支持仅 1/12 CP，Rescue/Harm 均为 0，
不能声称自适应干预提高可靠性或节省成本。

## 复现

Python 3.12，现有固定项目依赖；可选绘图依赖见
[requirements-plotting.lock](requirements-plotting.lock)。

```bash
# 默认离线，不产生网络请求
.venv/bin/python scripts/run_recovery_bench_autonomous.py --mode plan --output runs/phase2_autonomous/my_unique_plan

# 仅离线，读取已经存在的私有真实证据
.venv/bin/python scripts/analyze_recovery_bench.py --output runs/phase2_autonomous/my_unique_analysis --batch <private-b2-directory>/batch_results.json --plots
```

真实入口有有限授权、持久 Nonce 和累计预算。当前失败的父 Session 不能续接或换 Run 自动重试。
48 实例的保存内容读取已实现，Source→CONTINUE 生产接线尚未完成，没有绕过验收的批量入口。
原始轨迹、CP、模型和逐样本预测留在忽略的私有 `runs/`；Git 发布代码、脱敏汇总与图表。

- [执行依赖和预算](docs/phase2/recovery_bench_autonomous_v1.md)
- [复现详情](docs/phase2/recovery_bench_reproducibility.md)
- [真实结果、统计限制和剩余问题](docs/phase2/recovery_bench_results_20261205.md)
- [技术面试说明](docs/interview_recovery_bench.md)
- [两版简历表述](docs/resume_recovery_bench.md)
- [开发规范](AGENTS.md) / [长期指南](PROJECT_GUIDE.md)

## 结果边界与下一步

Day 1–14 确定性参考实验、旧 B1、正式 Train、最新部分 B2 和未来扩充分别保存。
历史 Day 1 意外读取 Validation 汇总的披露保留；本轮未使用 Validation/Test 标签选模型或策略。
下一步是经新的明确尝试授权完成 B2，再接通并验收原 48 实例的共享预算采集，建立
独立 old+new exploratory 模型轨道。不能用计划 48 次替代实际有效 CP 数量。
