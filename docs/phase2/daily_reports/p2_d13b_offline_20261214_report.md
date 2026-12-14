# P2-D13-B 平衡复现与均值专项离线验收

2026-12-14。**离线 PASS**。本报告对应[预注册方案](../p2_d13b_pilot.md)，真实批次另行确认与审计。

## Objectives

沿用 [D13](p2_d13_live_20261214_report.md) 的故障恢复流程。前 16 个新实例按原构成分两组复现。后 8 项针对历史对照失败集中的均值任务单列，评估两种策略是否挽救同一失败。任务总数提前固定。

## Local Environment Work

执行前本机磁盘可用约 922 GiB。用原入口及独立脚本只读回放 D13 和 D12-R1，与前次报告逐字节核对。新代码复核 D11、D11-B、D12 的中止证据、D12-R1 和 D13 的原始任务。历史完成的 40 个任务与新增 24 项之间的 ID、参数、任务摘要和文件摘要逐项排重。只用原来的两个 Train 模板，没有 Validation 或 Test 数据。

## Remote Environment Work

离线验收未进行真实 SSH、HTTP、Qwen 请求或生产授权消费。无 Docker、GPU、vLLM 操作。历史 CPU 校准资料只说明历史环境。真实运行仍需每项核验当前身份、服务和窗口，SSH 身份观测没有独立签名。

## Work Completed / Files Changed

- live/contracts.py、c6_remote_proposal.py、c6_remote_tests.py、c6_audit.py 增加 D13-B 独立注册、D13 摘要与前序审计绑定。沿用原计时保护与 D11-B 规划器。
- live/pilot.py 根据预注册阶段核验名单、资源和顺序。pilot_host.py 使用实际登记值展示资源，严格串行，首个未审计任务后不继续。pilot_analysis.py 保留原配对方法，对连续 8 项分组并单列平衡复现和均值专项，历史报告按原始名单复核。
- scripts/prepare_p2_d13b.py、scripts/run_p2_d13b.py 复用现有入口。tests/test_p2_d13b.py 增加 76 项。原始任务构造、Checkpoint、注入器、指标、验证器、单任务预算和结果标签规则未改动。

## Artifacts Generated

[批次与预算摘要](../audits/p2_d13b_public_registration.json) · [测试总账与模拟结果](../audits/p2_d13b_test_results.json)

冻结清单 SHA-256 为 `6b23c12552a1c410a3d117c79af7f63e9b696ea1ad34bb27c33be56355a5391e`。完整 node ID、15 份 JUnit、原始清单、Acceptance 和运行轨迹保存在执行机。公有分支保留源码、脱敏报告和独立收据。

## Commands and Tests

先冻结，后按组运行。前 14 组 node ID 与 D13 完全一致。并行分组为 d13b_new，d13_new → remote_new → provider，main → c5_regression → c10_new，c6_new → c9_new，d11_new → d12r1_new，d11b_new → d12_new，c7_new → c8_new。

```bash
.venv/bin/python -B scripts/run_p2_d13.py --mode audit
.venv/bin/python -B runs/phase2_p2_d13_audits/p2_d13_20261214T124918Z_2af92882/verify.py
.venv/bin/python -B runs/phase2_p2_d13_audits/p2_d13_20261214T124918Z_2af92882/compare.py
.venv/bin/python -B runs/phase2_p2_d13_audits/p2_d13_20261214T124918Z_2af92882/cases_v2.py
.venv/bin/python -B scripts/run_p2_d12r1.py --mode audit
.venv/bin/python -B scripts/prepare_p2_d13b.py freeze --output runs/phase2_p2_d13b_offline/20261214_01/freeze
.venv/bin/python -B scripts/prepare_p2_d13b.py test --suite main --output runs/phase2_p2_d13b_offline/20261214_01/main --freeze runs/phase2_p2_d13b_offline/20261214_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d13b.py test --suite provider --output runs/phase2_p2_d13b_offline/20261214_01/provider --freeze runs/phase2_p2_d13b_offline/20261214_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d13b.py test --suite c5_regression --output runs/phase2_p2_d13b_offline/20261214_01/c5_regression --freeze runs/phase2_p2_d13b_offline/20261214_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d13b.py test --suite c6_new --output runs/phase2_p2_d13b_offline/20261214_01/c6_new --freeze runs/phase2_p2_d13b_offline/20261214_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d13b.py test --suite remote_new --output runs/phase2_p2_d13b_offline/20261214_01/remote_new --freeze runs/phase2_p2_d13b_offline/20261214_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d13b.py test --suite c7_new --output runs/phase2_p2_d13b_offline/20261214_01/c7_new --freeze runs/phase2_p2_d13b_offline/20261214_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d13b.py test --suite c8_new --output runs/phase2_p2_d13b_offline/20261214_01/c8_new --freeze runs/phase2_p2_d13b_offline/20261214_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d13b.py test --suite c9_new --output runs/phase2_p2_d13b_offline/20261214_01/c9_new --freeze runs/phase2_p2_d13b_offline/20261214_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d13b.py test --suite c10_new --output runs/phase2_p2_d13b_offline/20261214_01/c10_new --freeze runs/phase2_p2_d13b_offline/20261214_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d13b.py test --suite d11_new --output runs/phase2_p2_d13b_offline/20261214_01/d11_new --freeze runs/phase2_p2_d13b_offline/20261214_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d13b.py test --suite d11b_new --output runs/phase2_p2_d13b_offline/20261214_01/d11b_new --freeze runs/phase2_p2_d13b_offline/20261214_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d13b.py test --suite d12_new --output runs/phase2_p2_d13b_offline/20261214_01/d12_new --freeze runs/phase2_p2_d13b_offline/20261214_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d13b.py test --suite d12r1_new --output runs/phase2_p2_d13b_offline/20261214_01/d12r1_new --freeze runs/phase2_p2_d13b_offline/20261214_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d13b.py test --suite d13_new --output runs/phase2_p2_d13b_offline/20261214_01/d13_new --freeze runs/phase2_p2_d13b_offline/20261214_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d13b.py test --suite d13b_new --output runs/phase2_p2_d13b_offline/20261214_01/d13b_new --freeze runs/phase2_p2_d13b_offline/20261214_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d13b.py validate --tests runs/phase2_p2_d13b_offline/20261214_01 --freeze runs/phase2_p2_d13b_offline/20261214_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d13b.py build --tests runs/phase2_p2_d13b_offline/20261214_01 --freeze runs/phase2_p2_d13b_offline/20261214_01/freeze/freeze.json --code-freeze-commit e2445927c35d583c24f256e35e827adf405bbd3e --cpu-receipt runs/phase2_p2_d10c6_remote_r1_CPU/20261212T144539Z_7abd2234/cpu_audit.json
.venv/bin/python -B scripts/run_p2_d13b.py --mode plan
.venv/bin/python -m compileall -q src scripts tests
git diff --check
git diff --cached --check
```

## Test Results

|独立测试收据|通过|
|---|---:|
|[main](../audits/p2_d13b_main_test_receipt.json)|481|
|[provider](../audits/p2_d13b_provider_test_receipt.json)|16|
|[c5_regression](../audits/p2_d13b_c5_regression_test_receipt.json)|141|
|[c6_new](../audits/p2_d13b_c6_new_test_receipt.json)|91|
|[remote_new](../audits/p2_d13b_remote_new_test_receipt.json)|71|
|[c7_new](../audits/p2_d13b_c7_new_test_receipt.json)|46|
|[c8_new](../audits/p2_d13b_c8_new_test_receipt.json)|34|
|[c9_new](../audits/p2_d13b_c9_new_test_receipt.json)|40|
|[c10_new](../audits/p2_d13b_c10_new_test_receipt.json)|43|
|[d11_new](../audits/p2_d13b_d11_new_test_receipt.json)|41|
|[d11b_new](../audits/p2_d13b_d11b_new_test_receipt.json)|67|
|[d12_new](../audits/p2_d13b_d12_new_test_receipt.json)|30|
|[d12r1_new](../audits/p2_d13b_d12r1_new_test_receipt.json)|28|
|[d13_new](../audits/p2_d13b_d13_new_test_receipt.json)|55|
|[d13b_new](../audits/p2_d13b_d13b_new_test_receipt.json)|76|

共 1,260 项，失败、错误、跳过均为 0。逐套核对用例集合、数量、状态、JUnit 和收据 SHA-256，未合并运行结果。C5 的 7 个场景与计数全部通过。pytest 针对预载的 anyio 给出断言重写警告。

- 新增 24 个实例的参考工具、独立算术与原验证器相符。漏掉阈值条件、漏掉等值记录、错误去重三类共 72 个反例均被原验证器拒绝。
- 24 个独立 SDK 模拟实例均完成三个分支。EPR 在 8 项总额与计数任务各执行 5 个工具，在 16 项均值任务各执行 4 个工具，每项一次最终回答。模拟渲染为 6,656 Token 的边界值。真实输入以服务端逐请求计量为准。
- 名单截断、调序、重复 Run ID、扩大预算、分组与行数篡改都在派发前被拒绝。模拟第 17 项审计失败时仅保留前 16 项审计，不重复派发。另验证实际终端提示中的资源上限、缺失标签、分母为零及按对照配对统计。

## Acceptance Checklist

- [x] 全部历史审计和 24 个新实例的排重与算术复核
- [x] 运行前冻结及 15 份独立收据，历史场景与新协议烟测通过
- [x] 生成独立清单与 Acceptance，默认计划模式不消费真实授权
- [ ] 实时身份、模型响应、窗口、故障恢复和清理另行验收

## Known Issues / Remaining Work

本机曾有 UTC 回拨。沿用连接前 8 秒等待与原 UTC、单调时间检查，不改变授权期限。三个连续组共享模型和模板，样本量有限。若没有对照失败，则不能估计挽救率。仅限工程分析，禁止并入旧训练标签。

## Status / Git Commit

离线 PASS。本机源码冻结 `e2445927c35d583c24f256e35e827adf405bbd3e`，公开分支源码 `d05bef22ce8efcfb750e93d5b4f388381267b443`。私有历史与脱敏发布历史分别保存。
