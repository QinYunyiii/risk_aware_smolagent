# P2-D13-C-R1 真实批次中止审计

2026-12-15，上海时间。**BLOCKED**。第 1 项生成并封存完成，在批次审计时停止。有效入组 0 项，18 项从未启动。

## Objectives

执行[预注册的 19 项](../p2_d13cr1_pilot.md)并逐项验证。原 D13-C 状态保持不变。

## Local Environment Work / Remote Environment Work

冻结源代码 `8e6a47c43be645e0eb33a880c867f5cf53af611f`，实际执行版本 `0488897b875ebb816881d93b260f33593c5bb277`。本机委托已通过，组内第 1 项对应原 D13-C 第 2 项和 D13-B 第 6 项。原 503 触发一次，从同一检查点分别恢复三个动作。2 次严格身份 SSH、1 次认证 GET、1 条 CPU 计量 SSH。17 次校准、14 次动态计量、12 次真实 Qwen 生成。客户端、CPU 计量和临时转发全部正常关闭。无自动重试。

## Work Completed / Files Changed / Artifacts Generated

已核对 146 个文件及账本，保留[封存摘要](../audits/p2_d13cr1_stopped_20261215_results.json)。Source 和三个动作共使用 44349 个联合 Token、12 次工具尝试、16 步。三分支的九个验证项均为真。原始标签各为 1，但本批次独立审计未通过，禁止纳入恢复率。摘要中的 totals 只对合格前缀求和，实际消耗保存在 incident.actual_cost。

## Commands and Tests

已在原执行版本按顺序运行 `scripts/run_p2_d13cr1.py` 的 `--mode check`、`--mode live`、`--mode audit`。真实命令仅执行一次，后两项均返回 1。原执行版本下使用本机只读脚本 `.venv/bin/python -B runs/phase2_p2_d13cr1_audits/p2_d13cr1_20261214T195818Z_beb2f587/verify_stop.py` 交叉核验。该脚本要求原版本依赖与原错误重现。修复后使用历史清单与完整目录摘要回放。测试节点和分组见[离线记录](p2_d13cr1_offline_20261215_report.md)。

## Test Results / Acceptance Checklist

原始 `accounting.json` 的 `valid=false`。内层记录 `C7_parent_provenance`，批次记录 `C7_accounting_disagreement`。每阶段请求、Token、配额、隔离、检查点和清理分别核对一致。C7 在真实路径仍固定要求人工确认，拒绝了合法委托。此前模拟 SDK 只验证了模拟凭据，未覆盖真实父收据与计量账本的联合核验。

## Known Issues / Remaining Work

修复 C7 对委托来源的校验，保留人工确认和模拟凭据的独立约束。追加真实封存收据只读回归与篡改拒绝测试。不得更改本批次的收据、判定、标签或重跑第 1 项。剩余 18 项独立登记。

## Status / Git Commit

本批次 BLOCKED。执行时公开登记提交 `5c0436bb8374a8546cc6e0a0a8744c67f8a2762c`。
