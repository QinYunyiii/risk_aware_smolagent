# P2-D11-B 离线修复与新实例预注册

2026-12-14。离线 PASS。这里记录真实执行前的工程验收。真实批次须以独立的终端事件和运行收据核验。

## Objectives

复核[上一批均值任务](p2_d11_live_20261214_report.md)的计数冲突和重复聚合，验证[预注册方案](../p2_d11b_pilot.md)中的 8 个新 Train 实例能接入原执行和审计流程。

## Local Environment Work

本机 WSL 在修改前运行 D11 只读审计并独立回放，结果逐字节符合原始派生报告。新代码按原清单 SHA、原 C10 规则和账本重新审计八个任务，全部原始标签保持不变。八项新任务的任务标识、参数、文件摘要和任务摘要均与 D11 无交叉。可用磁盘约 926 GiB。新运行独立目录，前缀封存后只读复核，不自动续批。

## Remote Environment Work

本次验收无真实 SSH、HTTP、模型调用或生产授权消费。没有操作 Docker、共享 GPU 或 vLLM。历史校准依赖已核对，实际窗口和当前身份仍由每个任务的在线预检和逐请求计量确定。历史 SSH 观测没有独立服务器签名。

## Work Completed / Files Changed

- integration 的 c8_planner.py 增加显式启用的公开步数下界。d11b_planner.py 继承 C10，在声明中按长度绑定两项计数，静态约束单一指标的聚合次数，并在本地拒绝重复聚合。保持语义验证、工具、验证器和成本口径不变。
- live 的 contracts、admission、c6_remote_proposal、c6_remote_tests 和 c6_audit 注册独立 D11-B 协议。pilot、pilot_host、pilot_analysis 复用原批次执行和审计，D11 只读回放按归档清单核验，真实入口仍须重新生成完整清单。
- scripts/run_p2_d11.py 共享入口，新增 prepare_p2_d11b.py、run_p2_d11b.py 与 tests/test_p2_d11b.py。新增 Git 忽略规则保护本地详细资料。

## Artifacts Generated

[实例与预算摘要](../audits/p2_d11b_public_registration.json) · [测试总账](../audits/p2_d11b_test_results.json)

清单、Acceptance、完整 node ID、11 份 JUnit 和原始运行证据仅留执行机。公开材料保留各自 SHA-256。仅凭公开摘要不能执行真实批次。

## Commands and Tests

各组独立运行。旧目录只读。并行执行顺序为 d11b_new 单独一组，main → c5_regression → c10_new，provider → c6_new → remote_new，d11_new → c9_new，c7_new → c8_new。以下命令按套件列出，均使用同一份冻结清单。

```bash
.venv/bin/python -B scripts/run_p2_d11.py --mode audit
.venv/bin/python -B scripts/prepare_p2_d11b.py freeze --output runs/phase2_p2_d11b_offline/20261214_01/freeze
.venv/bin/python -B scripts/prepare_p2_d11b.py test --suite main --output runs/phase2_p2_d11b_offline/20261214_01/main --freeze runs/phase2_p2_d11b_offline/20261214_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d11b.py test --suite provider --output runs/phase2_p2_d11b_offline/20261214_01/provider --freeze runs/phase2_p2_d11b_offline/20261214_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d11b.py test --suite c5_regression --output runs/phase2_p2_d11b_offline/20261214_01/c5_regression --freeze runs/phase2_p2_d11b_offline/20261214_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d11b.py test --suite c6_new --output runs/phase2_p2_d11b_offline/20261214_01/c6_new --freeze runs/phase2_p2_d11b_offline/20261214_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d11b.py test --suite remote_new --output runs/phase2_p2_d11b_offline/20261214_01/remote_new --freeze runs/phase2_p2_d11b_offline/20261214_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d11b.py test --suite c7_new --output runs/phase2_p2_d11b_offline/20261214_01/c7_new --freeze runs/phase2_p2_d11b_offline/20261214_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d11b.py test --suite c8_new --output runs/phase2_p2_d11b_offline/20261214_01/c8_new --freeze runs/phase2_p2_d11b_offline/20261214_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d11b.py test --suite c9_new --output runs/phase2_p2_d11b_offline/20261214_01/c9_new --freeze runs/phase2_p2_d11b_offline/20261214_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d11b.py test --suite c10_new --output runs/phase2_p2_d11b_offline/20261214_01/c10_new --freeze runs/phase2_p2_d11b_offline/20261214_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d11b.py test --suite d11_new --output runs/phase2_p2_d11b_offline/20261214_01/d11_new --freeze runs/phase2_p2_d11b_offline/20261214_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d11b.py test --suite d11b_new --output runs/phase2_p2_d11b_offline/20261214_01/d11b_new --freeze runs/phase2_p2_d11b_offline/20261214_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d11b.py validate --tests runs/phase2_p2_d11b_offline/20261214_01 --freeze runs/phase2_p2_d11b_offline/20261214_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d11b.py build --tests runs/phase2_p2_d11b_offline/20261214_01 --freeze runs/phase2_p2_d11b_offline/20261214_01/freeze/freeze.json --code-freeze-commit 75def4e49ebe61ba84c13aa2314a1675f8dde862 --cpu-receipt runs/phase2_p2_d10c6_remote_r1_CPU/20261212T144539Z_7abd2234/cpu_audit.json
.venv/bin/python -B scripts/run_p2_d11b.py --mode plan
.venv/bin/python -m compileall -q src scripts tests
git diff --check
git diff --cached --check
```

## Test Results

|独立收据|通过|
|---|---:|
|[main](../audits/p2_d11b_main_test_receipt.json)|481|
|[provider](../audits/p2_d11b_provider_test_receipt.json)|16|
|[c5_regression](../audits/p2_d11b_c5_regression_test_receipt.json)|141|
|[c6_new](../audits/p2_d11b_c6_new_test_receipt.json)|91|
|[remote_new](../audits/p2_d11b_remote_new_test_receipt.json)|71|
|[c7_new](../audits/p2_d11b_c7_new_test_receipt.json)|46|
|[c8_new](../audits/p2_d11b_c8_new_test_receipt.json)|34|
|[c9_new](../audits/p2_d11b_c9_new_test_receipt.json)|40|
|[c10_new](../audits/p2_d11b_c10_new_test_receipt.json)|43|
|[d11_new](../audits/p2_d11b_d11_new_test_receipt.json)|41|
|[d11b_new](../audits/p2_d11b_d11b_new_test_receipt.json)|67|

共 1071 项。失败、错误、跳过均为零。11 份 JUnit 分别复核 Hash、数量、用例集合及状态，C5 七个场景逐一复核。pytest 提示预加载的 anyio 无法重写断言。

- D11 原样回放中，四个总额与计数候选通过两版检查。四个均值候选符合旧声明，在旧本地检查和新声明、新本地检查均被拒绝。原始步数 / 工具尝试估计 / Agent 步数估计分别为 4/1/1、4/1/1、5/1/1、4/1/1。
- 仅在合成副本中把两个计数改为实际长度，三份四步候选通过声明与本地结构校验。第 6 项仍因两次相同聚合被拒绝。未改写真实响应或补判。
- 8 个新实例经原生 SDK 模拟传输演练，四个总额与计数计划各执行五个工具，四个均值计划各执行四个工具。每个计划单独计一次规划和一次最终回答。计数错误、重复聚合、截断均无工具或最终回答派发。另验证首次读取后按文件筛选的合法路径。合成数据仅验证工程流程。

## Acceptance Checklist

- [x] 原批次 8 项复核通过，原有四个空标签保留。
- [x] 11 套名单预冻结，收据与独立 JUnit 复核，源码编译与差异检查通过。
- [x] 新实例、预算、协议身份及合成烟测通过，旧授权不可复用。

## Known Issues / Remaining Work

工具声明不能保证模型始终遵守约束。真实响应、实际 Token 窗口以及三分支标签须单列。两模板同属 Train 且共享结构，仅验证一种故障。研究数据资格为 false。

## Status

离线 PASS。真实验证待独立终端确认。

## Git Commit

执行机源码 `75def4e49ebe61ba84c13aa2314a1675f8dde862`，对应公开源码 `5ed2e6da99022dc1a458ec024b6eb6d3864ae1ff`。两份代码与测试一致，历史本机证据隔离保存。
