# P2-D18 真实多任务验证登记报告

2026-12-16，上海时间。批次 `p2_d18_20261215T171552Z_7f2f8c6c`。

## Objectives

为 [D18 预注册](../p2_d18_pilot.md)建立独立的 24 项清单、验收收据和执行前校验。保持 [D17 历史结果](p2_d17_live_20261215_report.md)不变。

## Local Environment Work

逐项校验 Train 输入与[固定任务索引](../audits/p2_d18_inputs_20261216.json)。绑定新任务与 D18 的计划约束和 D16 的最终答案格式。复核本机项目委托与专项、历史工件、旧批次清单和 25 个独立套件。旧专项和历史计量记录均不提供本批执行权限。

## Remote Environment Work

登记期间没有真实 SSH、GET、模型生成和生产授权消费。后续限定现有 worker-0。最多一条临时转发、48 次身份 SSH、24 次计量 SSH、24 次 GET、456 次生成。当前身份逐项复核，严格主机密钥和 TLS 校验。没有自动重试和服务变更。

## Work Completed

实际执行只使用登记的 24 项顺序，每项一次。整批 18000 秒含预检。两组各 12 项，第一次及第二次过滤的超时和 503 各 6 项。EPR 使用独立的计划和最终答案提示。双重计量与 Provider 原始用量应一致。

## Files Changed

新增 [公开登记表](../audits/p2_d18_public_registration.json)、[测试总账](../audits/p2_d18_test_results.json)、25 份独立测试收据与本报告。私有执行清单、凭据和授权记录保存在本机。

## Artifacts Generated

|材料|SHA-256|
|---|---|
|Manifest|`347a7f85ca4b81c062119b48a97952560d3babcfcc234d6c2249ab8b7e477f10`|
|Acceptance|`32253cb80aa814b0053a9ab87f077c0fcf2b6fa4f085eba040453d8bc419779b`|
|测试冻结|`b07e4378cc7c57bd211ade8087a505788993a4e587d2bb4ff37704e7fc05ccac`|
|预注册文件|`c973719f8d6687dd254c84f92b8bf9c005fb01265e46a37a0bac6bdad91ce13c`|

## Commands and Tests

```bash
.venv/bin/python -B scripts/prepare_p2_d18.py validate --tests runs/phase2_p2_d18_offline/20261216_01 --freeze runs/phase2_p2_d18_offline/20261216_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d18.py build --tests runs/phase2_p2_d18_offline/20261216_01 --freeze runs/phase2_p2_d18_offline/20261216_01/freeze/freeze.json --code-freeze-commit 2f36e247f20583d4af506d11db23d711614a8432 --cpu-receipt runs/phase2_p2_d13cr1_readiness/20261215_01/20261214T194542Z_6c794723/cpu_audit.json
.venv/bin/python -m compileall -q src scripts tests
git diff --check
```

## Test Results

[工程报告](p2_d18_engineering_20261216_report.md)记录了 1707 项离线验收和复核。单独保存[主套件](../audits/p2_d18_main_test_receipt.json)、[Provider Audit](../audits/p2_d18_provider_test_receipt.json)和[D18 专项](../audits/p2_d18_d18_new_test_receipt.json)。重新核验清单、历史来源和全部测试哈希后登记。

## Acceptance Checklist

- [x] 24 项输入、故障与提示绑定一致。
- [x] 25 组独立收据与冻结节点一致，失败、错误、跳过为零。
- [x] 专项有效，新输出目录尚未使用。

## Known Issues

登记阶段无法获知实际命中率和复用率。历史观测没有独立签名。

## Remaining Work

在最终交付提交上进行 `--mode check`。只有检查通过且确认来源为本机项目委托，才进行一次 `--mode live` 和独立复核。

## Status: PASS

登记通过。真实实验结果单独报告。

## Git Commit

公开工程提交 `5b8bda4024d33be0dd2e3adf21d89430b29241d1`，本机冻结提交 `2f36e247f20583d4af506d11db23d711614a8432`。用 `git log -1 --format=%H -- docs/phase2/daily_reports/p2_d18_offline_20261216_report.md` 核对登记提交。
