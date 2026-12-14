# P2-D12 高难度多任务预注册及离线验收

2026-12-14。本文只记录真实执行前的验收。[预注册方案](../p2_d12_pilot.md) 固定实例、故障、资源和比较口径。

## Objectives

[D11-B](p2_d11b_live_20261214_report.md) 的 8 个 CONTINUE 都成功，无法估算在对照失败时 EPR 能挽救多少任务。本批次在相同恢复路径中增加筛选和聚合难度。8 个全新 Train 实例覆盖 2 个旧模板与 2 种输入规模，每格 2 项。每个输入有两条完全相同且刚好达标的记录，二者均须计入。

## Local Environment Work

WSL 上核对 D11、D11-B 各 8 个封存结果与历史报告的摘要及原始标签。新任务在旧模板上增加边界值、相邻整数、相似列与跨区域干扰行。原始数据、故障类型、Checkpoint 协议、推理参数、D11-B 规划器及九项检查均保留。未使用 Validation 或 Test。批次准备时可用磁盘约 925 GiB。

## Remote Environment Work

离线验收的远程 SSH、模型及 HTTP 操作、生产授权消费均为零。无 Docker、GPU 或 vLLM 操作。构建时核验历史 CPU 校准，仅作历史环境依据。没有独立服务器签名。实际 Worker 身份、当前校准和上下文适配仍需按任务现场检查。

## Work Completed / Files Changed

- live/d12_tasks.py 只构造评估端输入和期望值。pilot.py 登记新参数并排除历史冲突，pilot_analysis.py 增加按行数分层、有效配对内的对照失败数与挽救率。分母为零返回 null。
- live/contracts.py、c6_remote_proposal.py、c6_remote_tests.py 和 c6_audit.py 接入 D12。D11-B 的回放绑定旧清单和结果摘要，结合原始账本复核。真实入口仍重新验证完整清单。
- scripts/prepare_p2_d12.py、scripts/run_p2_d12.py 复用原入口，tests/test_p2_d12.py 增加 30 项。没有修改真实时间校验、授权有效期、模型提示、分支预算或重试行为。

## Artifacts Generated

[登记摘要](../audits/p2_d12_public_registration.json) · [独立测试收据索引与首轮异常](../audits/p2_d12_test_results.json)

完整清单、Acceptance、冻结的 node ID、JUnit 和逐步证据留在本机。公开材料只含可复核的摘要和独立收据。两轮共用同一个冻结摘要 `333a4306c9c421d520b836e2c842832dea454432262386f5b2f1058a7574e487`。

## Commands and Tests

首轮目录为 `runs/phase2_p2_d12_offline/20261214_01`，按下列相同命令运行 freeze、12 个 test 及 validate，使用首轮目录。C7 失败后单独启动 C8，首轮 validate 以 `remote_test_receipt_binding` 拒绝该批。首轮未进入 build。经确认后在新目录重新冻结，逐字节比较两轮 freeze.json，再将并发从六组降为三组。验收轮按 c7_new → c9_new → d11_new → c8_new，main → c5_regression → c6_new → c10_new，provider → remote_new → d11b_new → d12_new 运行，所有套件重新执行。

```bash
.venv/bin/python -B scripts/prepare_p2_d12.py freeze --output runs/phase2_p2_d12_offline/20261214_02/freeze
cmp runs/phase2_p2_d12_offline/20261214_02/freeze/freeze.json runs/phase2_p2_d12_offline/20261214_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d12.py test --suite main --output runs/phase2_p2_d12_offline/20261214_02/main --freeze runs/phase2_p2_d12_offline/20261214_02/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d12.py test --suite provider --output runs/phase2_p2_d12_offline/20261214_02/provider --freeze runs/phase2_p2_d12_offline/20261214_02/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d12.py test --suite c5_regression --output runs/phase2_p2_d12_offline/20261214_02/c5_regression --freeze runs/phase2_p2_d12_offline/20261214_02/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d12.py test --suite c6_new --output runs/phase2_p2_d12_offline/20261214_02/c6_new --freeze runs/phase2_p2_d12_offline/20261214_02/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d12.py test --suite remote_new --output runs/phase2_p2_d12_offline/20261214_02/remote_new --freeze runs/phase2_p2_d12_offline/20261214_02/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d12.py test --suite c7_new --output runs/phase2_p2_d12_offline/20261214_02/c7_new --freeze runs/phase2_p2_d12_offline/20261214_02/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d12.py test --suite c8_new --output runs/phase2_p2_d12_offline/20261214_02/c8_new --freeze runs/phase2_p2_d12_offline/20261214_02/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d12.py test --suite c9_new --output runs/phase2_p2_d12_offline/20261214_02/c9_new --freeze runs/phase2_p2_d12_offline/20261214_02/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d12.py test --suite c10_new --output runs/phase2_p2_d12_offline/20261214_02/c10_new --freeze runs/phase2_p2_d12_offline/20261214_02/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d12.py test --suite d11_new --output runs/phase2_p2_d12_offline/20261214_02/d11_new --freeze runs/phase2_p2_d12_offline/20261214_02/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d12.py test --suite d11b_new --output runs/phase2_p2_d12_offline/20261214_02/d11b_new --freeze runs/phase2_p2_d12_offline/20261214_02/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d12.py test --suite d12_new --output runs/phase2_p2_d12_offline/20261214_02/d12_new --freeze runs/phase2_p2_d12_offline/20261214_02/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d12.py validate --tests runs/phase2_p2_d12_offline/20261214_02 --freeze runs/phase2_p2_d12_offline/20261214_02/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d12.py build --tests runs/phase2_p2_d12_offline/20261214_02 --freeze runs/phase2_p2_d12_offline/20261214_02/freeze/freeze.json --code-freeze-commit c4503669006044ba3a26489d5fa501c784447620 --cpu-receipt runs/phase2_p2_d10c6_remote_r1_CPU/20261212T144539Z_7abd2234/cpu_audit.json
.venv/bin/python -B scripts/run_p2_d12.py --mode plan
.venv/bin/python -m compileall -q src scripts tests
git diff --check
git diff --cached --check
```

## Test Results

首轮 1,100 项通过，1 项失败。C7 的 `missing_metric-REJECT-1` 在离线授权校验返回 `D10C4_grant_expired`，候选检查尚未执行。同一时段主套件时钟日志第 174、175 行间的单调时间增加 5.301349 毫秒，系统 UTC 回退 2.704153 秒，超过模拟授权 2 秒的预留量。这与失败表现一致。原始失败收据、JUnit 和同期时钟证据独立记录，未纳入通过数。未修改系统时钟。

|验收轮独立收据|通过|
|---|---:|
|[main](../audits/p2_d12_main_test_receipt.json)|481|
|[provider](../audits/p2_d12_provider_test_receipt.json)|16|
|[c5_regression](../audits/p2_d12_c5_regression_test_receipt.json)|141|
|[c6_new](../audits/p2_d12_c6_new_test_receipt.json)|91|
|[remote_new](../audits/p2_d12_remote_new_test_receipt.json)|71|
|[c7_new](../audits/p2_d12_c7_new_test_receipt.json)|46|
|[c8_new](../audits/p2_d12_c8_new_test_receipt.json)|34|
|[c9_new](../audits/p2_d12_c9_new_test_receipt.json)|40|
|[c10_new](../audits/p2_d12_c10_new_test_receipt.json)|43|
|[d11_new](../audits/p2_d12_d11_new_test_receipt.json)|41|
|[d11b_new](../audits/p2_d12_d11b_new_test_receipt.json)|67|
|[d12_new](../audits/p2_d12_d12_new_test_receipt.json)|30|

本轮共 1,101 项，失败、错误、跳过均为零。每份 JUnit 分开核验数量、用例集合及 Hash。主套件与 Provider 独立，未合并 JUnit。逐项复核 C5 七个场景及其状态和计数。pytest 对预载的 anyio 给出断言重写警告。

- 8 个实例依次通过原始参考工具、独立算术计算及原验证器。错误去重、漏掉阈值等值行、漏筛阈值、误用 units、混入其他区域各 8 个反例全部被拒绝。
- 合成 SDK 演练覆盖 8 个完整三分支实例以及计数不符、重复聚合、截断、超窗 4 种保护路径。保护路径无工具或最终回答派发，标签均为 null。
- 模拟计量固定在 6,656 Token 的准入边界，超窗测试用 6,657 验证发送前阻断。完整样例通过只说明执行路径符合预期，实际输入长度必须由当前服务端渲染器逐条测量。

## Acceptance Checklist

- [x] 历史结果、任务互斥、分层和原验证器复核
- [x] 运行前冻结、12 份独立收据、7 个回归场景及 12 个合成场景
- [x] 生成独立批次清单及 Acceptance，默认仅计划，不消费授权
- [ ] 共享资源确认与真实执行的现场证据另行验收

## Known Issues / Remaining Work

本机 UTC 曾回拨，实际执行仍按原时间约束阻断异常。每个单元仅 2 项。若对照继续全部成功，挽救率仍不可估。新任务仅限工程分析。真实批次须使用新目录及一次终端事件，异常即停，禁止补抽或重跑。

## Status

离线 PASS。此时尚无本批真实任务结论。

## Git Commit

源码冻结于本机 `c4503669006044ba3a26489d5fa501c784447620`，独立发布分支 `e655222924b4a6fd0bc3d95052bd2b7dd0264053`。两处新增和修改的文件按内容核对，私有清单及原始轨迹不进入发布历史。
