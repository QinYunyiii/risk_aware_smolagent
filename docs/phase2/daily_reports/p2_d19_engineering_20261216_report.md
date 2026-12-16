# P2-D19-A 工程验收日报

## Objectives

独立完成[离线协议](../p2_d19_offline.md)各项验收，保护历史审计，检验确定性规划、两模板的可达性及证据复用权限。

## Local Environment Work

在本机独立执行树完成冻结、隔离回放、工具执行、测试与复核。保留用户原始轨迹与全部历史期望哈希。历史细节见 [A0](p2_d19_a0_20261216_report.md) 与 [A1](p2_d19_a1_20261216_report.md)。

## Remote Environment Work

本阶段没有 SSH、真实模型请求、生产授权或网络操作。

## Work Completed

D18 的 24 个 Source 和 20 个合格 CP 复核一致。G1、G2 分别在 20/20 个历史 CP 上完成计划验证、执行和交付。新任务完成 216 条路线验证，合成矩阵中 80 个 A 至 F 分支和 48 个 G 恢复均通过。24 个合成 CP 有载荷机会，12 个有抵扣机会。此处未测量新任务上的真实模型成功率。

## Files Changed

新增 D19 专用历史恢复、规划、任务、分支、事件权限、统计、命令、设计与测试。仅调整 pilot_analysis 中 D18 封存批次的只读入口。真实清单的动态校验不变。

## Artifacts Generated

[工程收据](../audits/p2_d19_offline_review.json)、[31 组结果与独立收据哈希](../audits/p2_d19_test_results.json)、[输入](../audits/p2_d19_offline_inputs.json)、[合成矩阵](../audits/p2_d19_synthetic_matrix.json)。原始 JUnit、恢复目录和完整冻结保留在本机。最终冻结 SHA-256 为 `d9254152a0a1d95a3f4a048801db80769424b4de7ba767b2ed2f00c44ab5329a`。

## Commands and Tests

- `.venv/bin/python -B scripts/prepare_p2_d19.py freeze final_01`
- 按冻结逐组执行 `.venv/bin/python -B scripts/prepare_p2_d19.py run final_01 --suite NAME`，main 完成后再验收 c5_regression。
- `.venv/bin/python -B scripts/prepare_p2_d19.py validate final_01`
- `.venv/bin/python -B docs/phase2/audits/p2_d19_check_routes.py final_01`
- compileall、git diff --check。

## Test Results

历史 1,707 项，main 481 与 provider 16 分开。新增历史 43、确定性 74、任务 55、权限 61、协议 44、统计 47。合计 2,031 项全部通过，零失败、零错误、零跳过。七场景校验通过。

## Acceptance Checklist

- [x] 测试前冻结 668 个依赖与逐组节点，31 份独立收据全部绑定。
- [x] D18 复核摘要及 40 个历史诊断的对照结果一致。
- [x] 新任务覆盖完整，拒绝未获准的生产事件与义务信用。
- [x] 未消耗真实资源。

## Known Issues

最初汇总命令 audit_p2_d19_offline.py 在读取路线数组时触发对象类型检查。专用复核入口 p2_d19_check_routes.py 只接受该固定冻结与该路径的 216 条数组记录，保留唯一键、大小、有限值、路线摘要和所有其他检查。原冻结文件及收据不改，无实验重跑。历史复核需要本机私有证据与完整 Git 对象。

## Remaining Work

B0 单独冻结和验证批次运行器。B1 的结果与清理须另审。

## Status: PASS

仅限 D19-A。

## Git Commit

私有执行树和独立公开树分别提交，哈希见交付记录。
