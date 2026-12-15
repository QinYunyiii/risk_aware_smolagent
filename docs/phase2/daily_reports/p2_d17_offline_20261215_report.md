# P2-D17 真实多任务验证登记报告

2026-12-15，上海时间。批次 `p2_d17_20261215T133953Z_7f324c22`。

## Objectives

为 [D17 预注册](../p2_d17_pilot.md)建立独立的 24 项清单、验收收据和执行前校验。保持 [D15 历史结果](p2_d15_live_20261215_report.md)不变。

## Local Environment Work

逐项校验 Train 输入与[固定任务索引](../audits/p2_d17_inputs_20261215.json)。绑定新任务与 D16 请求格式。复核本机项目委托与专项、历史工件、旧批次清单和 24 个独立套件。旧专项和历史计量记录均不提供本批执行权限。

## Remote Environment Work

登记期间没有真实 SSH、GET、模型生成和生产授权消费。后续限定现有 worker-0。最多一条临时转发、48 次身份 SSH、24 次计量 SSH、24 次 GET、456 次生成。当前身份逐项复核，严格主机密钥和 TLS 校验。没有自动重试和服务变更。

## Work Completed

实际执行只使用登记的 24 项顺序，每项一次。整批 18000 秒含预检。两组各 12 项，第一次及第二次过滤的超时和 503 各 6 项。EPR 使用独立的计划和最终答案提示。双重计量与 Provider 原始用量应一致。

## Files Changed

新增 [公开登记表](../audits/p2_d17_public_registration.json)、[测试总账](../audits/p2_d17_test_results.json)、24 份独立测试收据与本报告。私有执行清单、凭据和授权记录保存在本机。

## Artifacts Generated

|材料|SHA-256|
|---|---|
|Manifest|`8add2ded0c0ff78f490ec0cf1135ead2a1202286955a20f4758268eee53addc4`|
|Acceptance|`f465366d40b1561fface682d2fc6d8a2fe35d75344a7f5d918c205a5b2814d33`|
|测试冻结|`b24237fe34307994ff34edac00944d88811914e2d1a5550e609d65e3b3bc67fe`|
|预注册文件|`8fd4d405f938ea975dbb8469a49d61cb5ea42a8a0b0be1cfc24584bafd01c903`|

## Commands and Tests

```bash
.venv/bin/python -B scripts/prepare_p2_d17.py validate --tests runs/phase2_p2_d17_offline/20261215_01 --freeze runs/phase2_p2_d17_offline/20261215_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d17.py build --tests runs/phase2_p2_d17_offline/20261215_01 --freeze runs/phase2_p2_d17_offline/20261215_01/freeze/freeze.json --code-freeze-commit 2c101278f860fe3b871e3849e1a01d485a7a6be0 --cpu-receipt runs/phase2_p2_d13cr1_readiness/20261215_01/20261214T194542Z_6c794723/cpu_audit.json
.venv/bin/python -m compileall -q src scripts tests
git diff --check
```

## Test Results

[工程报告](p2_d17_engineering_20261215_report.md)记录了 1624 项离线验收和复核。单独保存[主套件](../audits/p2_d17_main_test_receipt.json)、[Provider Audit](../audits/p2_d17_provider_test_receipt.json)和[D17 专项](../audits/p2_d17_d17_new_test_receipt.json)。重新核验清单、历史来源和全部测试哈希后登记。

## Acceptance Checklist

- [x] 24 项输入、故障与提示绑定一致。
- [x] 24 组独立收据与冻结节点一致，失败、错误、跳过为零。
- [x] 专项有效，新输出目录尚未使用。

## Known Issues

登记阶段无法获知实际命中率和复用率。历史观测没有独立签名。

## Remaining Work

在最终交付提交上进行 `--mode check`。只有检查通过且确认来源为本机项目委托，才进行一次 `--mode live` 和独立复核。

## Status: PASS

登记通过。真实实验结果单独报告。

## Git Commit

公开工程提交 `fdfda4dbaaab775e2cf00128571408f8d8a95f13`，本机冻结提交 `2c101278f860fe3b871e3849e1a01d485a7a6be0`。用 `git log -1 --format=%H -- docs/phase2/daily_reports/p2_d17_offline_20261215_report.md` 核对登记提交。
