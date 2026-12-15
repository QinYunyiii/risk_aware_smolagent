# P2-D18 计划约束与预算异常分类工程报告

2026-12-16，上海时间。阶段范围为离线工程验收。

## Objectives

[D17](p2_d17_live_20261215_report.md) 的 16 条原始候选全部重读，14 条同时少报步骤和工具次数，7 条遗漏指标。第 20 项的 CONTINUE 已用完 6 次工具额度，下一次提议在派发前被拒绝，原记录为基础设施删失。按 [D18 预注册](../p2_d18_pilot.md)分别处理这两类问题，保留旧结果。

## Local Environment Work

本地构造并冻结 24 个新 Train 实例，排除 D17 全部 24 项和更早历史重复。核验原本机委托、SSH 转发参数、空闲端口、TLS 文件和工作盘空间。使用既有虚拟环境、系统 Draft 2020-12 校验器和本地业务工具。未下载依赖或改变容器。

## Remote Environment Work

本阶段未连接远程。模拟 SDK 和 CPU 计量仅用于行为与收据验收。真实请求仍须在既有 worker-0 上完成身份预检、校准和逐次窗口检查。

## Work Completed

- 从 D16 可逆投影中选择已证明的完整读取与匹配的过滤链。公开目标决定剩余谓词、聚合指标、数值列和分组列。只允许单一依赖。所有指标共享最后的过滤结果，每种指标一次，可交换顺序。
- 发送前绑定逐位置的封闭 JSON Schema，独立校验未经修改的原始响应。两项受控计数都等于计划长度。规划与最终答案分别入账。保留原验证器、工具执行、最终答案格式及窗口限制。
- 仅对 CONTINUE 和 REPLAN 的已结算请求，在派发前核对现存工具计数与将要执行的整组调用。超出剩余额度时留下拒绝收据，使用既有预算耗尽路径。复核原始响应、实际工具历史、步骤、额度和验证器输出。凭据、传输、未结算或已超支问题仍会中止。
- 钉住 D17 的清单、验收、原始候选诊断、对照审计和停批材料，重放 19 条完整记录，逐项核对第 20 项 104 个文件。保留原始空标签。

## Files Changed

新增 `integration/d18_planner.py`、`live/d18.py`、准备与运行入口及 `tests/test_p2_d18.py`。扩展协议、请求绑定、登记、独立审计和委托检查。任务生成沿用 D15 的工具故障和采样规则。无 D16 投影、预算上限或历史原件改动。

## Artifacts Generated

[输入索引](../audits/p2_d18_inputs_20261216.json) SHA-256 为 `fd3bde547d6aa546c579acf952e18627cd5835ca5691926c96cc9bb08c7dc6fb`。[工程审计](../audits/p2_d18_engineering_review.json)保留模拟轨迹和收据摘要。冻结 SHA-256 为 `b07e4378cc7c57bd211ade8087a505788993a4e587d2bb4ff37704e7fc05ccac`。

## Commands and Tests

按冻结清单分六组并行，每组内依次运行独立套件。原目录只读，复核时仅运行 validate。

```bash
.venv/bin/python -B scripts/prepare_p2_d18.py freeze --output runs/phase2_p2_d18_offline/20261216_01/freeze
.venv/bin/python -B scripts/prepare_p2_d18.py test --suite "$suite" --output runs/phase2_p2_d18_offline/20261216_01/"$suite" --freeze runs/phase2_p2_d18_offline/20261216_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d18.py validate --tests runs/phase2_p2_d18_offline/20261216_01 --freeze runs/phase2_p2_d18_offline/20261216_01/freeze/freeze.json
.venv/bin/python -m compileall -q src scripts tests
git diff --check
```

## Test Results

25 个独立套件共 1707 项通过。失败、错误、跳过均为零。主套件 481 项与 Provider Audit 16 项分开保存。7 个历史 E2E 场景的状态和关键计数均通过。D18 新增 83 项。

- D17 的 16 条原始候选均被新声明和独立校验拒绝。每条另造的模拟候选均通过两项检查。历史候选没有被修补或重标。
- 24 条完整模拟轨迹执行 36 次过滤、36 次聚合、0 次重读，三个分支均通过原验证器。
- 4 项声明违规、2 项超窗和 1 项截断均保留空标签。未发送纠正请求。
- CONTINUE 模拟 7 次请求、7 步、6 次实际工具，REPLAN 模拟 6 次请求、6 步、5 次实际工具。各有一次派发前拦截，原验证器均输出预算耗尽和 0。另测整组拦截、额度用完后的最终回答、已超支、未结算和真实服务异常隔离。
- D17、D15、D14、D13-C-R2、D13-C-R1、D13-C、D13-B、D13、D12-R1 的审计输出与原存档一致。

## Acceptance Checklist

- [x] 新实例、声明和历史证据已绑定。
- [x] 独立 JUnit、节点、测试收据、七个场景和源码摘要一致。
- [x] 模拟分支、负例、历史审计、编译和差异检查通过。

## Known Issues

结构化工具声明无法保证服务端逐项强制解码，响应进入执行前仍要通过本地检查。模拟结果无法预测真实合格率。复用受约束，不能解释为模型自主选择。

## Remaining Work

独立登记，核验一次性本机委托并执行新实例，复核原始响应和实测计量。

## Status: PASS

仅离线工程验收通过。此时尚未消费真实批次授权。

## Git Commit

公开基线 `39287ae81e8c8cf55e00d306d5ddce73a0c59479`。工程提交可用 `git log -1 --format=%H -- docs/phase2/daily_reports/p2_d18_engineering_20261216_report.md` 核对。
