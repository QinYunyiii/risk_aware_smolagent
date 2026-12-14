# P2-D10-C7 离线工程验收报告

2026-12-14。**离线验收 PASS，真实 Gate BLOCKED，研究数据资格为 false。** 本轮没有真实模型调用。现有证据只能说明给定计划在工程链路上的行为，无法判定 Qwen 能否一次生成合格计划。

## Objectives

依据[执行计划](../p2_d10c7_execution_plan.md)，处理 C6 Remote R1 真实单任务中的候选解析失败和内层来源记录错误。保留原始控制分支、研究定义、标签、预算、Validator、Updater 和九项 Verifier。

## Local Environment Work

本地 WSL 只读复核了 C6 的 136 个文件、7 份 Manifest、12 个请求和 41402 个合计 Token。根清单 SHA-256 为 `1ee55db9a01cb62a00f089f03c35237e28f30ed68edf205bbd1771e10f4f6a1a`。原响应只包含读取步骤，嵌套谓词 column 为空，原解析器重现 Invalid predicate，未执行 EPR 工具。内层曾记录 0 次真实调用，外层及 Provider 为 1 次。原始结果按 CONTINUE、EPR、REPLAN 顺序为 1、null、1，旧审计仍以退出码 1 给出 BLOCKED。历史标签和收据均未改写。

使用仓库现有 .venv 和 requirements.lock 中的 Pydantic 2.14.3 生成和检查操作字段。测试还用系统已有 JSON Schema Draft 2020-12 校验器独立验证请求样例。没有安装依赖。模拟测试采用本地工具、独立临时目录、模拟身份与 MockTransport，启用离线网络保护。

## Remote Environment Work

本次实验服务器 SSH、HTTP、Qwen、生产 Nonce 和真实 Run 均为 0。未动 GPU、vLLM、转发、模型或服务。离线核验了历史 CPU 收据、程序、原始帧及 17 项校准，包含 12 条历史请求。历史 SSH 证据没有独立签名，当前 Worker 身份及 C7 真正的输入 Token 数仍待测。只读查询本地监听表时，worker-0 的回环转发缺失。

## Work Completed / Files Changed

- `integration/c7_planner.py`、`integration/planner.py` 增加 C7 专用提示和按操作区分的候选结构。只用公开任务、义务、证据和可用操作。固定上下文身份与已用预算，要求步骤与工具成本一一对应。先原样解析并检查字段，再交原 Validator 判断覆盖与数据来源。没有自动代填、改写候选、重试或回退。
- `integration/branch.py`、`live/provider.py`、`live/runner.py` 在内层结果落盘前绑定受控 Provider 的来源及请求数。候选和最终回答保持相同工具定义，各自强制对应的调用目标和独立计量。
- `live/c7_audit.py`、`live/c6_audit.py` 核对内外层、最终结果、Parent、SDK、发送记录、动态定义、计量和判定。篡改模拟结果并重算封存摘要后仍须阻断。旧 Gate 按历史协议复核。
- `live/contracts.py`、`admission.py`、`preflight.py`、`c6_remote_host.py`、`c6_remote_proposal.py`、`user_confirmed_admission.py` 扩展独立 C7 身份和授权作用域，复用原远程计量及控制终端确认。新协议没有继承旧授权。
- `live/c6_remote_tests.py`、准备及审计脚本、三个 C7 入口和两份测试文件支持六组独立验收。R1 测试只扩展共用模拟 Parent 的协议参数，五个历史套件的 node ID 全部保留。

## Artifacts Generated

[冻结 node ID](../audits/p2_d10c7_test_freeze.json) · [测试与证据摘要](../audits/p2_d10c7_test_results.json) · [待审核 Manifest](../audits/p2_d10c7_manifest_v1.json) · [离线 Acceptance](../audits/p2_d10c7_acceptance_v1.json) · [交付清单](../audits/p2_d10c7_delivery_manifest.json)

本轮私有证据位于 `runs/phase2_p2_d10c7_offline/20261214_04`。每组各有 junit.xml、test_receipt.json、控制台记录与测试目录。公开收据为逐字节副本。原始消息、鉴权材料、JUnit、模型和运行目录均未纳入提交。完整重验需要本地留存的私有证据。

## Commands and Tests

逐条命令、独立 JUnit 与收据 SHA-256、七个历史场景的状态和计数、九个 C7 原生模拟场景的摘要均见[测试与证据摘要](../audits/p2_d10c7_test_results.json)。按 freeze、各组 test、validate、源码提交、build 顺序执行。C5 回归引用本次主套件的完成收据。离线复核可执行以下命令。

```bash
.venv/bin/python -B scripts/prepare_p2_d10c7.py validate --tests runs/phase2_p2_d10c7_offline/20261214_04 --freeze runs/phase2_p2_d10c7_offline/20261214_04/freeze/freeze.json
.venv/bin/python -B scripts/run_p2_d10c7.py
.venv/bin/python -m compileall -q src tests scripts
git diff --check
git diff --cached --check
```

默认入口返回 PLAN_ONLY_NO_AUTHORIZATION。开发阶段前三次冻结的 C7 新组分别有 8、2、2 项失败，保留在同级 01 至 03 目录。第一轮缺少模拟环境夹具，第二轮发现工具定义过长和未经完整读取的路径证据不足，第三轮证实移除最终请求的候选工具会违反 RecordingModel 的一致性检查。最终版本保留该检查，通过合并重复的 Schema 约束减小请求，并单列无完整来源的拒绝执行用例。前三轮均未计入验收。

## Test Results

|独立套件及收据|通过|失败|错误|跳过|
|---|---:|---:|---:|---:|
|[主套件](../audits/p2_d10c7_main_test_receipt.json)|481|0|0|0|
|[Provider Audit](../audits/p2_d10c7_provider_test_receipt.json)|16|0|0|0|
|[C5 Regression](../audits/p2_d10c7_c5_regression_test_receipt.json)|141|0|0|0|
|[C6](../audits/p2_d10c7_c6_new_test_receipt.json)|91|0|0|0|
|[Remote R1](../audits/p2_d10c7_remote_new_test_receipt.json)|71|0|0|0|
|[C7](../audits/p2_d10c7_c7_new_test_receipt.json)|46|0|0|0|

合计 846 项。六份 JUnit 分别验证。pytest 对预先导入的 anyio 给出断言重写警告。历史七个 E2E 场景均符合预期，包括三类基础设施故障。

|C7 原生模拟输入|EPR 状态|候选 / 最终请求|工具 / 步数|y|
|---|---|---|---|---|
|完整读取后按记录筛选|VERIFIED，9/9|1 / 1|5 / 7|1|
|完整读取后按路径筛选|VERIFIED，9/9|1 / 1|5 / 7|1|
|漏指标、退回部分筛选范围、引用失败证据，分别执行|REJECT|1 / 0|0 / 1|null|
|读取附带非法谓词|CANDIDATE_PARSE_FAILURE|1 / 0|0 / 1|null|
|候选截断|TRUNCATED_OUTPUT|1 / 0|0 / 1|null|
|候选发送前超窗|BLOCKED_CONTEXT_BUDGET|0 / 0|0 / 0|null|
|未见完整来源直接按路径筛选|UNKNOWN|1 / 0|1 / 2|null|

两条成功路径的模拟规划输入均为 5026，最终输入分别为 6573 和 6375。前者在模拟上限 6656 下只余 83。两个阶段分别计量。测试使用合成分词器和脚本化回答，所有模拟结果的 real_gate_pass 均为 false。

## Acceptance Checklist

- [x] 五组历史集合和 C7 新组预先冻结，源码、收据、JUnit、场景和计数复核通过。
- [x] 两条有完整来源的模拟路径通过，异常路径拒绝、截断、超窗与 UNKNOWN 均按原语义结算。
- [x] 历史报告、证据和校准完整，源码编译与差异检查通过。
- [ ] 当前 Worker 预检、C7 实际窗口、真实响应、完整九项验证和真实 Gate 审计。

## Known Issues / Remaining Work

当前仅生成未授权的运行提案。真实实验需要单独审核、可用的本地转发和用户实际终端确认，之后才能由新 Parent 一次性消费授权。保留身份 SSH 2 次、GET 1 次、持久 CPU SSH 1 次的上限。须绑定当前身份并完成校准，按 Source → CONTINUE → EPR → REPLAN 单次执行，关闭所有资源并独立审计。若窗口超限、模型候选不合格或证据不一致，按原协议阻断。不得把同一实例上的模拟成功解释为模型真实恢复效果。

## Status

离线工程 PASS。真实 Gate BLOCKED。

## Git Commit

源码冻结提交 `3b149168388e193258f287db8c52db2b5b73b999`。验收材料另行提交，交付清单记录源码和文档摘要，排除清单自身。
