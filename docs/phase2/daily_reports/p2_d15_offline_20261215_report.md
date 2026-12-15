# P2-D15 方案 A 登记报告

2026-12-15，上海时间。用户确认恢复交付后完成单批登记。批次为 `p2_d15_20261215T114259Z_756106b1`。

## Objectives

将[方案 A](../p2_d15_pilot.md)冻结为可核对的[24 项分配表](../audits/p2_d15_public_registration.json)，绑定任务、故障、输入、答案合同、代码和预算。

## Local Environment Work

逐项核对 24 个 Train 输入与原候选索引，每组 12 项。第一次和第二次 filter_records 分别在超时和 503 条件下各有 6 项。保留首次公开工具错误之前的成功记录，事后独立校验依赖链。实际合格率由自然 Source 决定。

## Remote Environment Work

本次登记只向 GitHub 发布脱敏材料。未连接模型服务，未消耗生产授权。真实批次将逐项核查当前 worker-0、校准 CPU 计量并检查通道清理。历史身份观测无独立签名。

## Work Completed

重新核验离线结果、专项委托、冻结提交、D14 的 24 条历史结果及全部新场景。单批预检包含在 18000 秒内。仅允许 1 条临时转发、最多 48 次身份 SSH、24 次 CPU SSH、24 次 GET 和 456 次生成。每项一次，不补抽、不自动重试、不改共享服务。

## Files Changed

新增本报告、公开登记摘要、测试总账和 22 份独立套件收据。私有清单、授权、日志、检查点和原始模型输出留在本地。

## Artifacts Generated

|材料|SHA-256|
|---|---|
|Manifest|`e6a067e698a4a1e7a85805ef47a94a010c2d0f4453a55fe6a58976f3e0f236a3`|
|Acceptance|`a845ef0b6b3e8e0979d5749a2fdcff067768491f966f91c6470005d02e4f07d6`|
|节点及源码冻结|`91b764b4a7ee99209fdbf03e1c375edeacb3e30b27010d44aa710582378a5c6a`|
|方案 A|`3399fc1aa8712911bd3884dbd8bffbef6ce9f9b9d2110cf5281833c9f86fcdb1`|

## Commands and Tests

```bash
.venv/bin/python -B scripts/prepare_p2_d15.py validate --tests runs/phase2_p2_d15_offline/20261215_02 --freeze runs/phase2_p2_d15_offline/20261215_02/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d15.py build --tests runs/phase2_p2_d15_offline/20261215_02 --freeze runs/phase2_p2_d15_offline/20261215_02/freeze/freeze.json --code-freeze-commit 195e8e9f75549b5e361d026bc0cc000d3fe4419f --cpu-receipt runs/phase2_p2_d13cr1_readiness/20261215_01/20261214T194542Z_6c794723/cpu_audit.json
```

## Test Results

[工程验收报告](p2_d15_engineering_20261215_report.md)保留首轮超时及第二轮完整复核。共 1533 项通过，失败、错误和跳过均为 0。核对了[总账](../audits/p2_d15_test_results.json)、[主套件 481 项](../audits/p2_d15_main_test_receipt.json)、[Provider Audit 16 项](../audits/p2_d15_provider_test_receipt.json)和[D15 专项 58 项](../audits/p2_d15_d15_new_test_receipt.json)。逐条复核了 24 条完整模拟轨迹及 6 条边界轨迹。

## Acceptance Checklist

- [x] 每项分配与已批准的索引一致，旧批次未修改。
- [x] 独立测试、场景和哈希全部匹配。
- [x] 专项委托、清单与历史 CPU 准备证据已绑定。
- [ ] 当前身份、真实窗口、分支结果及清理须由真实执行另行证明。

## Known Issues

两种模板均已使用过。第二次过滤有可能在 Source 限额内未出现。未命中和非二元分支按实际状态保留。

## Remaining Work

按登记顺序串行执行，随后核验命中、合格、完整三元组、独立救回、已派发工具的证据依赖及成本。

## Status: PASS

离线登记核验通过。真实结果单列。

## Git Commit

执行树代码提交 `195e8e9f75549b5e361d026bc0cc000d3fe4419f`，公开代码提交 `1f601ddd4a5dacbf7f5ffa058cbd90c94e0974b6`。本报告与登记材料一同提交。
