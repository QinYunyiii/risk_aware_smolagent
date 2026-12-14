# P2-D10-C10 离线工程验收报告

2026-12-14。**离线验收 PASS，真实单任务尚待本次运行验证。** 本报告绑定真实派发前的代码和离线测试。研究数据资格为 false。

## Objectives

按[执行计划](../p2_d10c10_execution_plan.md)处理 C9 中 read_csv 的空依赖。保留原始模型响应、阶段隔离、C9 提示、完整筛选与指标覆盖检查。复验同一任务的工程链路。

## Local Environment Work

本地 WSL 只读复核 C9 的 136 个文件、7 份清单和 12 个请求。原始标签为 1、null、1，历史判定仍为 BLOCKED。C9 根清单 SHA-256 为 `fda8b833dc220cade8d7bc8a86795576791b9db5b0e87a154f9c74348bf75e76`。原始候选 SHA-256 为 `d931fcc06f7d258cc52e8a51f10e770d04c6d90819665de3f8433e8db9c86f9e`。同一候选在 C9 的 Draft 2020-12 声明和本地严格校验下均被拒绝，在 C10 两处均通过。校验前后的原始摘要一致。

## Remote Environment Work

离线测试未连接实验服务器，未触发真实 HTTP、Qwen、生产 Nonce 或真实 Run。未改动 Docker、GPU 或 vLLM，也未下载依赖。复核原有 CPU 通道原始帧和 17 项校准，历史身份观测没有独立服务器签名。真实运行需重新检查当前身份和实际输入窗口。

日常自部署 Qwen 调用沿用项目授权。共享服务器操作需在实际控制终端独立确认。临时回环转发 1 次、身份 SSH 2 次（只读 16381550382 字节）、GET 1 次、持久 CPU 计量 SSH 1 次。一次单任务最多 19 次推理、118432 合计 Token 和 900 秒。无自动重试、重连和授权复用。

## Work Completed / Files Changed

- `integration/c7_planner.py` 允许不同阶段选择步骤类型和按操作校验的字段。C7 至 C9 沿用原有类型和声明。
- `integration/c10_planner.py` 让 read_csv 与 list_files 分别声明字段。read_csv 允许省略依赖或显式空数组。记录筛选及聚合须指定一个非空引用。其他文件操作仍禁止依赖字段。工具声明和本地严格校验使用同一组类型。
- 原模型参数在解析和审计中保留原样。两个合法写法具有不同原始摘要，得到等价的步骤语义。受控派发到 read_csv 的参数仅含 path。原执行器、语义 Validator、最终回答及九项 Verifier 没有修改。
- `live/contracts.py`、`c6_audit.py`、`c7_audit.py`、`c6_remote_proposal.py`、`c6_remote_tests.py` 和三个 C10 脚本接入独立版本、历史绑定及收据审计。`tests/test_p2_d10c10.py` 新增回放、双重校验、正反例和受控模拟执行。完整文件及摘要见[交付清单](../audits/p2_d10c10_delivery_manifest.json)。

## Artifacts Generated

[冻结清单](../audits/p2_d10c10_test_freeze.json) · [测试结果及 Hash](../audits/p2_d10c10_test_results.json) · [Manifest](../audits/p2_d10c10_manifest_v1.json) · [离线 Acceptance](../audits/p2_d10c10_acceptance_v1.json)

本机目录 `runs/phase2_p2_d10c10_offline/20261214_01` 保留独立 JUnit、收据、控制台输出和模拟分支。公开冻结清单和各组收据逐字节复制。原始运行证据、认证材料和模型不入库，完整复核需要本机历史证据。

## Commands and Tests

先冻结源码和九组 node ID，原八组与 C9 逐项相同。C5 回归绑定本轮主套件收据。详细命令、每组 JUnit 和收据摘要以及历史七场景的状态和计数见[机器结果](../audits/p2_d10c10_test_results.json)。

```bash
.venv/bin/python -B scripts/prepare_p2_d10c10.py validate --tests runs/phase2_p2_d10c10_offline/20261214_01 --freeze runs/phase2_p2_d10c10_offline/20261214_01/freeze/freeze.json
.venv/bin/python -B scripts/run_p2_d10c10.py
.venv/bin/python -m compileall -q src scripts tests
git diff --check
git diff --cached --check
```

## Test Results

|独立测试及收据|通过|失败|错误|跳过|
|---|---:|---:|---:|---:|
|[主套件](../audits/p2_d10c10_main_test_receipt.json)|481|0|0|0|
|[Provider Audit](../audits/p2_d10c10_provider_test_receipt.json)|16|0|0|0|
|[C5 Regression](../audits/p2_d10c10_c5_regression_test_receipt.json)|141|0|0|0|
|[C6](../audits/p2_d10c10_c6_new_test_receipt.json)|91|0|0|0|
|[Remote R1](../audits/p2_d10c10_remote_new_test_receipt.json)|71|0|0|0|
|[C7](../audits/p2_d10c10_c7_new_test_receipt.json)|46|0|0|0|
|[C8](../audits/p2_d10c10_c8_new_test_receipt.json)|34|0|0|0|
|[C9](../audits/p2_d10c10_c9_new_test_receipt.json)|40|0|0|0|
|[C10](../audits/p2_d10c10_c10_new_test_receipt.json)|43|0|0|0|

九份 JUnit 共 963 项，分别验收。pytest 对预先导入的 anyio 给出断言重写警告。历史七个场景均符合预期。

|C10 原生模拟场景|EPR 状态|候选 / 最终请求|工具 / 步数|y|
|---|---|---:|---:|---:|
|显式空依赖，记录筛选|VERIFIED，9/9|1 / 1|5 / 7|1|
|省略依赖，记录筛选|VERIFIED，9/9|1 / 1|5 / 7|1|
|显式空依赖，先按路径筛选|VERIFIED，9/9|1 / 1|5 / 7|1|
|非空 CSV 依赖、null、记录筛选空依赖、聚合空依赖，各自执行|CANDIDATE_PARSE_FAILURE|1 / 0|0 / 1|null|
|截断|TRUNCATED_OUTPUT|1 / 0|0 / 1|null|
|发送前超窗|BLOCKED_CONTEXT_BUDGET|0 / 0|0 / 0|null|

成功样本的模拟规划输入为 4963，最终输入为 6578 或 6380。最大样本距模拟上限 6656 余 78。模拟采用合成计量和脚本化响应，真实通过标记均为 false。

## Acceptance Checklist

- [x] 原始 C9 候选、历史交付和旧标签保持一致。
- [x] 同一声明与本地严格校验均覆盖两种合法写法及非法值。
- [x] 九份独立 JUnit、七个历史场景、九个原生模拟场景、编译与差异检查通过。
- [ ] 当次身份、实际 Token、真实工具、最终回答、三分支结果及资源清理。

## Known Issues / Remaining Work

真实模型可能生成不同的计划或答案。以独立审计结果为准。没有真实二元标签时保留 null。即使完成本次工程验证，也不能从单一历史任务推断恢复率收益。

## Status

离线 PASS。真实 Gate 在本报告出具时仍为 BLOCKED，研究数据资格为 false。

## Git Commit

源码冻结 `96345623325e623e72ce199919ad53a9a2813406`，验收材料由单独提交封存。
