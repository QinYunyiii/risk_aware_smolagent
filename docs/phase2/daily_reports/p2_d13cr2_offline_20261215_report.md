# P2-D13-C-R2 预注册与离线验收

2026-12-15，上海时间。**离线 PASS**。历史 D13-C 保持 BLOCKED。此文仅记录新批次准备，不能据此推断恢复效果。

## Objectives

继续 [D13-C-R1](p2_d13cr1_stopped_20261215_report.md) 中尚未启动的 18 项。保持原分组、输入和协议，在新批次独立执行。见[预注册方案](../p2_d13cr2_pilot.md)。

## Local Environment Work

已复核历史账本、清单和封存文件摘要。D13-C-R1 首项的原 C7 授权来源错误在只读回放中得到定位和验证。修复要求真实来源、收据、授权事件、提交、授权窗口、批次顺序及一次性账本全部匹配。保留原始 BLOCKED 判定。新名单固定为 D13-B 第 7–24 项，分组 2、8、8。

## Remote Environment Work

复用本次继续 D13-C 时已完成的独立 CPU-only SSH 就绪检查，无新增 SSH 诊断，17 项校准全部通过。握手 57.32 秒，校准累计 60.85 秒，含清理 61.46 秒。传输、身份、资产、计量和关闭凭据已核验。保留 150 秒上限，没有自动重试。没有为这次检查启动实验、请求模型、修改 GPU 或 vLLM。该观测只说明校准时刻就绪。

## Work Completed / Files Changed

新增准备、运行入口和 37 项专项测试。扩展现有协议登记、任务生成、历史回放、分组统计与计量凭据绑定。冻结代码提交为 `b37016314d550dfad82260b65cf520c75bdf327e`。独立发布分支对应 `9b63d76995ae83850930369add2050f54afd47d7`。

## Artifacts Generated

[CPU 就绪记录](../audits/p2_d13cr1_cpu_readiness_20261215.json)、[公开登记](../audits/p2_d13cr2_public_registration.json)、[离线收据索引和模拟分支摘要](../audits/p2_d13cr2_test_results.json)。[主套件](../audits/p2_d13cr2_main_test_receipt.json)与[Provider Audit](../audits/p2_d13cr2_provider_test_receipt.json)独立运行。所有 20 份测试收据逐组保留。原始受限清单、账户配置和未脱敏日志只保存在本机。

## Commands and Tests

先冻结全部测试节点。下列为离线命令，测试循环列出各独立调用，实际组间并行，C5 回归依赖已通过的主套件。输出目录不可重用。

```bash
umask 077
d=runs/phase2_p2_d13cr2_offline/20261215_01
entry=scripts/prepare_p2_d13cr2.py
.venv/bin/python -B "$entry" freeze --output "$d/freeze"
for suite in main provider c5_regression c6_new remote_new c7_new c8_new c9_new c10_new d11_new d11b_new d12_new d12r1_new d13_new d13b_new d13b_repair d13c_new pilot_delegation d13cr1_new d13cr2_new
do
  .venv/bin/python -B "$entry" test --suite "$suite" --output "$d/$suite" --freeze "$d/freeze/freeze.json"
done
.venv/bin/python -B "$entry" validate --tests "$d" --freeze "$d/freeze/freeze.json"
.venv/bin/python -B scripts/prepare_p2_d13cr2.py build --tests runs/phase2_p2_d13cr2_offline/20261215_01 --freeze runs/phase2_p2_d13cr2_offline/20261215_01/freeze/freeze.json --code-freeze-commit b37016314d550dfad82260b65cf520c75bdf327e --cpu-receipt runs/phase2_p2_d13cr1_readiness/20261215_01/20261214T194542Z_6c794723/cpu_audit.json
.venv/bin/python -B scripts/run_p2_d13cr2.py --mode plan
.venv/bin/python -m compileall -q src scripts tests
git diff --check
```

## Test Results / Acceptance Checklist

- 原有 19 组 1368 个节点和新增的 37 项全部通过。20 份 JUnit 分别验证，失败、错误、跳过均为零，C5 七个场景齐全。每组有一条 anyio 已加载导致的 pytest 断言重写警告。冻结摘要 `5bd5c1bb30e0bd5eb765fec202b52a29073de0972e74edf4cadf79b97b300fe8`。
- 18 项模拟 SDK 烟测分别走完 Source 和三个分支。零真实网络和生产授权消费。已覆盖真实委托与旧人工凭据、13 种来源或绑定篡改，以及旧任务混入。原始 C7 错误批次未计入恢复收益。
- 真实 CPU 就绪收据摘要 `973b6fc926c068fcb491089deece8fe88a66535630f5c4a21e8cd0087edb9ea5`，独立于上述模拟测试。该记录没有独立服务器签名。

## Known Issues / Remaining Work

共享环境读取延迟存在波动，子进程历史超时原因尚未定位到具体文件。第一组不平衡，均值专项按历史错误选取，不能合并推断。执行前还须单独通过本机检查和真实逐项预检。

## Status / Git Commit

离线验收 PASS。真实验收另行记录。用 `git log -1 --format=%H -- docs/phase2/daily_reports/p2_d13cr2_offline_20261215_report.md` 定位本分支的登记提交。
