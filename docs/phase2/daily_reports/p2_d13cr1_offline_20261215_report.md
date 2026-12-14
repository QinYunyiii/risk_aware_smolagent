# P2-D13-C-R1 预注册与离线验收

2026-12-15，上海时间。**离线 PASS**。历史 D13-C 保持 BLOCKED。此文仅记录新批次准备，不能据此推断恢复效果。

## Objectives

继续 [D13-C](p2_d13c_stopped_20261215_report.md) 中尚未启动的 19 项。保持原分组、输入和协议，在新批次独立执行。见[预注册方案](../p2_d13cr1_pilot.md)。

## Local Environment Work

回放历史中止记录，复核原首项无标签、无模型请求，检查旧账本与私有目录摘要。对照 D13-B 的第 6–24 项和 D13-C 第 2–20 项，验证 19 份原任务和来源完全一致，排除已启动任务。原第一组保留三项，其余两组各八项。批次授权来自本机委托，沿用原预算和时间设置。

## Remote Environment Work

单独进行一次 CPU-only SSH 就绪检查，17 项校准全部通过。握手 57.32 秒，校准累计 60.85 秒，含清理 61.46 秒。传输、身份、资产、计量和关闭凭据已核验。保留 150 秒上限，没有自动重试。没有为这次检查启动实验、请求模型、修改 GPU 或 vLLM。该观测只说明校准时刻就绪。

## Work Completed / Files Changed

新增准备、运行入口和 34 项专项测试。扩展现有协议登记、任务生成、历史回放、分组统计与计量凭据绑定。冻结代码提交为 `8e6a47c43be645e0eb33a880c867f5cf53af611f`。独立发布分支对应 `da02511fe94e7b176c90630f6856e90d0679f63a`。

## Artifacts Generated

[CPU 就绪记录](../audits/p2_d13cr1_cpu_readiness_20261215.json)、[公开登记](../audits/p2_d13cr1_public_registration.json)、[离线收据索引和模拟分支摘要](../audits/p2_d13cr1_test_results.json)。[主套件](../audits/p2_d13cr1_main_test_receipt.json)与[Provider Audit](../audits/p2_d13cr1_provider_test_receipt.json)独立运行。所有 19 份测试收据逐组保留。原始受限清单、账户配置和未脱敏日志只保存在本机。

## Commands and Tests

先在本机独占目录执行 `.venv/bin/python -B runs/phase2_p2_d13cr1_readiness/20261215_01/readiness.py check`，然后仅执行一次 `once`，额度已消费。之后冻结全部测试节点。下列为离线命令，测试循环列出各独立调用，实际组间并行，C5 回归依赖已通过的主套件。输出目录均不可重用。

```bash
umask 077
d=runs/phase2_p2_d13cr1_offline/20261215_01
entry=scripts/prepare_p2_d13cr1.py
.venv/bin/python -B "$entry" freeze --output "$d/freeze"
for suite in main provider c5_regression c6_new remote_new c7_new c8_new c9_new c10_new d11_new d11b_new d12_new d12r1_new d13_new d13b_new d13b_repair d13c_new pilot_delegation d13cr1_new
do
  .venv/bin/python -B "$entry" test --suite "$suite" --output "$d/$suite" --freeze "$d/freeze/freeze.json"
done
.venv/bin/python -B "$entry" validate --tests "$d" --freeze "$d/freeze/freeze.json"
.venv/bin/python -B scripts/prepare_p2_d13cr1.py build --tests runs/phase2_p2_d13cr1_offline/20261215_01 --freeze runs/phase2_p2_d13cr1_offline/20261215_01/freeze/freeze.json --code-freeze-commit 8e6a47c43be645e0eb33a880c867f5cf53af611f --cpu-receipt runs/phase2_p2_d13cr1_readiness/20261215_01/20261214T194542Z_6c794723/cpu_audit.json
.venv/bin/python -B scripts/run_p2_d13cr1.py --mode plan
.venv/bin/python -m compileall -q src scripts tests
git diff --check
```

## Test Results / Acceptance Checklist

- 原有 18 组 1334 个节点和新增的 34 项全部通过。19 份 JUnit 分别验证，失败、错误、跳过均为零，C5 七个场景齐全。每组有一条 anyio 已加载导致的 pytest 断言重写警告。冻结摘要 `3ddf3de11cc367c0922b08d34282a7f574c65199ae73246c8a2483f2fe918fcd`。
- 19 项模拟 SDK 烟测分别走完 Source 和三个分支。零真实网络和生产授权消费。旧就绪收据、顺序或任务篡改、重复标识和预算扩大均被拒绝。
- 真实 CPU 就绪收据摘要 `973b6fc926c068fcb491089deece8fe88a66535630f5c4a21e8cd0087edb9ea5`，独立于上述模拟测试。该记录没有独立服务器签名。

## Known Issues / Remaining Work

共享环境读取延迟存在波动，子进程历史超时原因尚未定位到具体文件。第一组不平衡，均值专项按历史错误选取，不能合并推断。执行前还须单独通过本机检查和真实逐项预检。

## Status / Git Commit

离线验收 PASS。真实验收另行记录。用 `git log -1 --format=%H -- docs/phase2/daily_reports/p2_d13cr1_offline_20261215_report.md` 定位本分支的登记提交。
