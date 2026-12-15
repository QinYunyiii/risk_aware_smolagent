# P2-D15 方案 A 工程验收日报

2026-12-15，上海时间。本报告记录代码冻结提交前的离线验收。

## Objectives

执行[方案 A](../p2_d15_pilot.md)的实现和离线核验。在已有公开成功记录的首次公开工具错误处只作一次采样决定。故障位置和是否命中均在采样后核实。

## Local Environment Work

在本地 WSL 工作区保留两轮独立的测试目录。两轮源码和测试节点冻结文件逐字节相同，SHA-256 为 `91b764b4a7ee99209fdbf03e1c375edeacb3e30b27010d44aa710582378a5c6a`。复核 D14 原始报告的 24 项，并逐字节对照 D12-R1、D13、D13-B、D13-C、D13-C-R1、D13-C-R2 和 D14 的历史审计输出。

## Remote Environment Work

仅只读检查 GitHub main 基线。D15 工程验收未连接模型服务器，未执行真实 SSH、模型 API 请求、生产授权消费或 GPU 操作。历史 CPU 校准证据仅供离线核验。正式试验仍需逐项进行当前身份检查和实际计量。

## Work Completed

- 固定 24 项新 Train 输入及故障位置，各有 6 项第一次过滤超时、第一次过滤 503、第二次过滤超时和第二次过滤 503。
- 公开采样只看当前可见历史，不跳过较早错误。单独核对注入日志、公开响应、已封存状态、原始文件记录、逐步参数和过滤关系。保留重复行及顺序，保留模型原始谓词。
- 对未命中、缺乏前序记录和载荷不一致保留原因，模型漏行不会触发补抽。封存证据互相矛盾时拒绝。按分配、命中、合格、完整三元组四种口径统计。
- 本机专项委托绑定原项目委托、方案和候选摘要。只限此一批。原委托单独存在时无法登记 D15。生产账本尚未消费。

## Files Changed

新增 `src/risk_agent_epr/live/d15.py`、`scripts/prepare_p2_d15.py`、`scripts/run_p2_d15.py` 和 `tests/test_p2_d15.py`。更新 live 包下的 contracts、pilot、pilot_analysis、pilot_delegation、pilot_host、runner、c6_audit、c6_remote_proposal、c6_remote_tests，复用 d14 的八格统计。同步预注册文档与委托说明。

## Artifacts Generated

- [首轮完整收据索引及失败清单](../audits/p2_d15_offline_attempt_01.json)，SHA-256 为 `9fcfc017cc9d3f843d8e50abca3d13c58dc899abd11312d5db17dc4f1ab4fdfc`。
- [第二轮独立验收及模拟派发核对](../audits/p2_d15_engineering_review.json)，SHA-256 为 `eda5e18d817ca89d55bb4f3458d3d31ac1f6e313ec1e28555ab4825142832bdf`。
- 私有 JUnit、收据、原始控制台和临时模拟产物分别位于 `runs/phase2_p2_d15_offline/20261215_01` 与 `20261215_02`。每组独立保存，未合并两轮结果。

## Commands and Tests

每轮先运行 freeze，再按冻结套件调用 test。下方用第二轮路径展示命令，suite 取冻结索引中的全部 22 个键。主测试完成后运行 c5_regression。

```bash
d=runs/phase2_p2_d15_offline/20261215_02
.venv/bin/python -B scripts/prepare_p2_d15.py freeze --output "$d/freeze"
.venv/bin/python -B scripts/prepare_p2_d15.py test --suite "$suite" --output "$d/$suite" --freeze "$d/freeze/freeze.json"
.venv/bin/python -B scripts/prepare_p2_d15.py validate --tests "$d" --freeze "$d/freeze/freeze.json"
.venv/bin/python -m compileall -q src scripts tests
git diff --check
```

## Test Results

第一轮同时运行 12 组，本机可用 8 个 CPU 核心。执行 20 组 1471 项，其中 4 项触及 pytest 的 30 秒超时。C7 一项、D11 两项、D13-C-R1 一项。C8 和 D12-R1 因前序失败未启动。两项外层异常为 CandidateAuditFailure，内层均有 pytest-timeout。该轮状态保留 BLOCKED。

第二轮只把本地并发降到 6 组，代码、测试清单、超时和生产限制均保持原值。重新执行全部 22 组，共 1533 项通过，失败、错误、跳过均为 0。原超时的 4 项分别耗时 18.097、17.820、17.830 和 17.713 秒。compileall 和差异检查通过。

|独立套件|通过|JUnit SHA-256|收据 SHA-256|
|---|---:|---|---|
|主套件|481|`f03c411ca9a6363b02db4c0982cceef2b7a29df4398600c30a9029054fe11cdf`|`791b0faae6c13a96ef2616d47705c9dc7ddbc8a2fd1d2c97702f05d904665bd3`|
|Provider Audit|16|`1802020562ecc56b1b1ca9bc993031f21ffd59784ec789f865457ef2349559e8`|`48121d20253fb16c30d98a6c785824991c82c399de3804e52c742620ef446103`|

七场景的状态、关键计数和摘要全部通过原审计。正常场景 VERIFIED，拒绝 REJECT，截断 TRUNCATED_OUTPUT，超窗 BLOCKED_CONTEXT_BUDGET。审计失败、清理失败和计量失败各为 INFRASTRUCTURE_CENSORING。

D15 新增 58 项。独立复核 24 条完整模拟执行与 6 条边界轨迹。完整模拟中实际派发 72 次受控工具调用，12 项直接引用读取结果，12 项直接引用过滤结果并传递依赖原始读取。窗口超限分别覆盖计划和最终答案，阻断前不发送相应请求。未触发、早期无成功记录及漏行均无分支标签。模拟轨迹无法回答真实恢复收益问题。

## Acceptance Checklist

- [x] 冻结后独立执行 22 组，收据、节点和 JUnit 摘要逐一核验。
- [x] 首轮失败原因和四项复核耗时可追溯，两轮未混用。
- [x] D14 历史清单、输入、检查点与结果保持原样。
- [x] 公开采样、注入核对、记录依赖、预算、窗口和委托撤销已覆盖。
- [ ] 恢复 Git 交付后绑定真实代码提交，生成单独的 Manifest 与 Acceptance。
- [ ] 完成正式 24 项并核验模型使用、恢复结果和清理凭证。

## Known Issues

首轮失败触发仓库 AGENTS.md 第 15 节，自动提交与推送已暂停。真实入口要求工作树干净且冻结提交与登记一致。没有通过临时提交或放宽校验绕过该约束。

## Remaining Work

恢复交付后按单批委托登记、执行与审计。保持单批一次、原预算、原时限和基础设施异常停批规则。

## Status: PASS

仅第二轮离线工程验收通过。本报告生成时真实实验进度为 0/24，D15 尚未完成。

## Git Commit

本地基线 `908d090cf0ca86c5512f611d1dc8f4f2b904b3d3`，独立发布基线 `cb773ceccef3644fdfb63caa3127082e6ad78f1f`。本报告生成时未提交或推送 D15 实施内容。
