# P2-D12-R1 计时保护与独立离线验收

2026-12-14。**离线 PASS**。真实批次需独立终端确认和现场验收。

## Objectives

[首批 D12](p2_d12_live_20261214_report.md) 在进入任务前中止，保留原始 BLOCKED。根据[独立预注册](../p2_d12r1_pilot.md)保护新批次签发后、临时转发前的时间区间，保持相同的 8 个未执行任务和评估方法。

## Local Environment Work / Files Changed

- live/pilot_clock.py 采集一次本机原始 UTC 和单调时间，执行与复核共用同一组判定。pilot_host.py 在授权登记后、本地转发前等待 8 秒，保存采样并验证至少 4 秒 UTC 年龄、原始失效时间和单调耗时上限。通过的观测绑定到本机账本。失败不打开连接。
- live/pilot.py 和 pilot_analysis.py 复核原始 8 个文件与中止清单、用户确认范围、0 个进入任务的事实。逐项确认新清单除 Run ID 外的成员字段与原清单一致。沿用原分析方案、模型、F2_API_503、分支和工具。任务仍取自原来的两个 Train 模板，按 12 行和 16 行平衡分组。
- live/contracts.py、c6_audit.py、c6_remote_proposal.py、c6_remote_tests.py 登记独立范围、历史摘要和新增套件。scripts/prepare_p2_d12r1.py 与 scripts/run_p2_d12r1.py 复用现有入口。
- tests/test_p2_d12r1.py 新增 28 项。两个 C6 离线模拟授权的起点与终点一起前移 6 秒，模拟已签发 8 秒的票据并保持 14,402 秒寿命。真实授权仍取终端事件的实际时间，原授权有效期、验证逻辑和测试断言均未放宽。

## Remote Environment Work

本轮离线验收的实际 SSH、HTTP、模型请求和生产授权消费均为零。未调整系统时钟、GPU、Docker 或 vLLM。真实每项仍须检查当前 Worker 及上下文。历史 SSH 观测未获独立签名。

## Artifacts Generated

[登记摘要](../audits/p2_d12r1_public_registration.json) · [测试总账和模拟场景](../audits/p2_d12r1_test_results.json) · [原批次中止摘要](../audits/p2_d12_stopped_20261214_results.json)

冻结摘要 `49d79c6fbb8fa3052b489f52195068c0deb7a58fe8e8395bbfa5ed99b71f620a`。原始清单、Acceptance、node ID、JUnit 和现场材料只留在本机。

## Commands and Tests

运行前冻结 13 个独立套件，前 12 组节点与 D12 的验收轮一致。并行分组为 d12r1_new → c7_new → c8_new，main → c5_regression → c10_new，provider → c6_new → remote_new，d11_new → c9_new，d11b_new → d12_new。

```bash
.venv/bin/python -B scripts/prepare_p2_d12r1.py freeze --output runs/phase2_p2_d12r1_offline/20261214_01/freeze
.venv/bin/python -B scripts/prepare_p2_d12r1.py test --suite main --output runs/phase2_p2_d12r1_offline/20261214_01/main --freeze runs/phase2_p2_d12r1_offline/20261214_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d12r1.py test --suite provider --output runs/phase2_p2_d12r1_offline/20261214_01/provider --freeze runs/phase2_p2_d12r1_offline/20261214_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d12r1.py test --suite c5_regression --output runs/phase2_p2_d12r1_offline/20261214_01/c5_regression --freeze runs/phase2_p2_d12r1_offline/20261214_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d12r1.py test --suite c6_new --output runs/phase2_p2_d12r1_offline/20261214_01/c6_new --freeze runs/phase2_p2_d12r1_offline/20261214_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d12r1.py test --suite remote_new --output runs/phase2_p2_d12r1_offline/20261214_01/remote_new --freeze runs/phase2_p2_d12r1_offline/20261214_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d12r1.py test --suite c7_new --output runs/phase2_p2_d12r1_offline/20261214_01/c7_new --freeze runs/phase2_p2_d12r1_offline/20261214_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d12r1.py test --suite c8_new --output runs/phase2_p2_d12r1_offline/20261214_01/c8_new --freeze runs/phase2_p2_d12r1_offline/20261214_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d12r1.py test --suite c9_new --output runs/phase2_p2_d12r1_offline/20261214_01/c9_new --freeze runs/phase2_p2_d12r1_offline/20261214_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d12r1.py test --suite c10_new --output runs/phase2_p2_d12r1_offline/20261214_01/c10_new --freeze runs/phase2_p2_d12r1_offline/20261214_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d12r1.py test --suite d11_new --output runs/phase2_p2_d12r1_offline/20261214_01/d11_new --freeze runs/phase2_p2_d12r1_offline/20261214_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d12r1.py test --suite d11b_new --output runs/phase2_p2_d12r1_offline/20261214_01/d11b_new --freeze runs/phase2_p2_d12r1_offline/20261214_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d12r1.py test --suite d12_new --output runs/phase2_p2_d12r1_offline/20261214_01/d12_new --freeze runs/phase2_p2_d12r1_offline/20261214_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d12r1.py test --suite d12r1_new --output runs/phase2_p2_d12r1_offline/20261214_01/d12r1_new --freeze runs/phase2_p2_d12r1_offline/20261214_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d12r1.py validate --tests runs/phase2_p2_d12r1_offline/20261214_01 --freeze runs/phase2_p2_d12r1_offline/20261214_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d12r1.py build --tests runs/phase2_p2_d12r1_offline/20261214_01 --freeze runs/phase2_p2_d12r1_offline/20261214_01/freeze/freeze.json --code-freeze-commit f33ab0a952c4aec7817fa91b2a92b342c05a3b38 --cpu-receipt runs/phase2_p2_d10c6_remote_r1_CPU/20261212T144539Z_7abd2234/cpu_audit.json
.venv/bin/python -B scripts/run_p2_d12r1.py --mode plan
.venv/bin/python -B scripts/run_p2_d12.py --mode audit
.venv/bin/python -m compileall -q src scripts tests
git diff --check
git diff --cached --check
```

原 D12 只读审计退出 1，符合已中止批次的预期，输出与封存时逐字节一致。

## Test Results

|独立收据|通过|
|---|---:|
|[main](../audits/p2_d12r1_main_test_receipt.json)|481|
|[provider](../audits/p2_d12r1_provider_test_receipt.json)|16|
|[c5_regression](../audits/p2_d12r1_c5_regression_test_receipt.json)|141|
|[c6_new](../audits/p2_d12r1_c6_new_test_receipt.json)|91|
|[remote_new](../audits/p2_d12r1_remote_new_test_receipt.json)|71|
|[c7_new](../audits/p2_d12r1_c7_new_test_receipt.json)|46|
|[c8_new](../audits/p2_d12r1_c8_new_test_receipt.json)|34|
|[c9_new](../audits/p2_d12r1_c9_new_test_receipt.json)|40|
|[c10_new](../audits/p2_d12r1_c10_new_test_receipt.json)|43|
|[d11_new](../audits/p2_d12r1_d11_new_test_receipt.json)|41|
|[d11b_new](../audits/p2_d12r1_d11b_new_test_receipt.json)|67|
|[d12_new](../audits/p2_d12r1_d12_new_test_receipt.json)|30|
|[d12r1_new](../audits/p2_d12r1_d12r1_new_test_receipt.json)|28|

共 1,129 项，失败、错误和跳过均为零。13 份 JUnit 的节点、数量及 SHA-256 分开验证。原 C5 的七个场景逐项通过。pytest 提示已加载的 anyio 无法重写断言。

- 新增检查复现原批次约 −0.505 秒年龄，验证不创建临时转发或启动任务。覆盖未等待满、过期、单调时间倒退、UTC 前跳、错误时区、范围或字段改动、原始承诺和不同协议之间的隔离。
- 独立复核 D12 的 8 个完整场景与 4 个负例，另用 R1 协议演练 8 个三分支实例。模拟窗口为 6,656 Token，超窗样例为 6,657。合成传输不能预测真实输入长度或恢复表现。

## Acceptance Checklist

- [x] 原 D12 中止证据、D11 与 D11-B 的全部结果保持一致
- [x] 原抽样和预算不变，新授权与运行空间隔离
- [x] 13 份独立收据、异常保护和模拟烟测
- [ ] 当前 Worker、实际窗口及真实任务另行验收

## Known Issues / Remaining Work

本机系统时间仍可能回拨。一次等待只能降低刚签发时的回拨风险，不能保证未来时间稳定。任何现场校验失败都停止，不自动重试。沿用原工程分析范围，不新增训练、验证或测试集结论。

## Status / Git Commit

离线 PASS。执行机源码 `f33ab0a952c4aec7817fa91b2a92b342c05a3b38`，公开源码 `cae9ce3a753be062694c86f2dfdb61c0c3012fdb`。公开分支仅包含已核对的变更和脱敏收据。
