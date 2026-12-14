# P2-D10-C8 离线工程验收报告

2026-12-14。**离线验收 PASS，真实 Gate BLOCKED。** 研究数据资格为 false。两条脚本化成功路径均通过九项验证，Qwen 的实际生成能力和本轮真实窗口仍待验证。

## Objectives

按[执行计划](../p2_d10c8_execution_plan.md)处理 C7 候选计划中新增步数低估、计数列选错两个问题。保持原任务、故障、分支、工具、预算定义、语义 Validator、九项 Verifier 及原始标签。仅复验同一任务的工程行为。

## Local Environment Work

本地 WSL 复核了 C7 的 136 个文件和 7 份 Manifest。根清单 SHA-256 为 `66b54cc1ac6b84d9a5ef70298c5ddba6439a02b816a83cc93c7635ad2772edf8`。原始 11 个请求合计 37281 Token，CONTINUE、EPR、REPLAN 的标签为 1、null、0。原判定仍为 BLOCKED。

C7 候选返回 HTTP 200，正常停止。模型给出的五步计划把 tool_attempts 和 agent_steps 都写成了 1，最后的 row_count 把分组列用作数值列。原流程在步数检查停止，并未派发 EPR 工具。C8 使用原始响应验证拦截，另用测试专用样本分别隔离这两个错误。

## Remote Environment Work

本轮离线阶段的实验服务器 SSH、HTTP、Qwen、生产 Nonce 和真实 Run 均为零。没有下载依赖或操作 GPU、vLLM。离线复核既有 CPU 计量程序、原始帧、17 次校准和历史 SSH 身份观测。该观测不具备独立服务器签名。当前 Worker 尚未预检。本地监听表未发现 worker-0 回环转发。

用户已授权本项目日常调用现有自部署 Qwen，无需逐次询问。C8 清单、授权范围检查和审计均区分推理授权与共享基础设施使用。单任务限 19 次生成、118432 合计 Token 和 900 秒。基础设施包括额外临时回环转发 1 次、身份 SSH 2 次（只读校验 16381550382 字节）、GET 1 次、单线程 CPU 计量 SSH 1 次。禁用自动重连和重试。

## Work Completed / Files Changed

- `integration/c8_planner.py` 复用 C7 的操作声明和严格解析。针对同一来源、筛选范围和分组且具有唯一明确数值列的指标，分别绑定数值列和分组列。嵌套筛选条件保留自身的列名。
- 当前任务没有可用数据，证据完整性要求先读取完整来源。公开条件依次要求两个筛选范围和两个不同指标。最少 1 + 2 + 2 步等于工具上限 5，故绑定步数和新增预算。条件不充分时保留可变长度。没有推断隐藏答案、替换返回值、增加纠错轮次或改动语义验证。
- `live/provider.py`、`contracts.py`、`c6_remote_host.py`、`c6_remote_proposal.py` 为 C8 注册独立输入、收据和一次性范围，拒绝跨阶段复用。预检、计量与执行沿用原链路。
- `live/c6_audit.py`、`c7_audit.py` 从实际公开上下文重新生成声明，核对规划消息、发送记录、原始参数、候选哈希及内外层结果。使用两份独立篡改副本，重算文件哈希仍被拒绝。
- `live/c6_remote_tests.py`、准备脚本、C8 运行与审计入口，以及两份测试文件复用既有离线收据和模拟 Parent。历史六组 node ID 保持一致。完整清单见[交付清单](../audits/p2_d10c8_delivery_manifest.json)。

## Artifacts Generated

[冻结清单](../audits/p2_d10c8_test_freeze.json) · [测试结果与哈希](../audits/p2_d10c8_test_results.json) · [Manifest](../audits/p2_d10c8_manifest_v1.json) · [离线 Acceptance](../audits/p2_d10c8_acceptance_v1.json)

私有验收目录为 `runs/phase2_p2_d10c8_offline/20261214_03`。各组保留独立 JUnit、收据、控制台输出和用例目录。公开收据与冻结清单逐字节复制，原始日志、运行目录、模型及密钥不入库。完整复核依赖本机保留的历史证据。

## Commands and Tests

[测试结果](../audits/p2_d10c8_test_results.json)列出冻结、各组测试、校验、构建命令及七个历史场景的状态、关键计数和摘要。先冻结 node ID 和源文件，再运行各组。C5 回归绑定本次主套件收据。以下命令可复核本机验收材料。

```bash
.venv/bin/python -B scripts/prepare_p2_d10c8.py validate --tests runs/phase2_p2_d10c8_offline/20261214_03 --freeze runs/phase2_p2_d10c8_offline/20261214_03/freeze/freeze.json
.venv/bin/python -B scripts/run_p2_d10c8.py
.venv/bin/python -m compileall -q src scripts tests
git diff --check
git diff --cached --check
```

开发轮次 01 通过 880 项，但篡改测试会改动成功的模拟样本。轮次 02 改用副本，两个负例因副本仍引用原目录被路径隔离检查提前拦截，验收程序按预期拒绝该轮。轮次 03 只在测试副本中重绑定 Source 目录，先完整审计副本，再篡改目标字段，最后重验原件。前两轮单独保留，均未计入本轮验收。

## Test Results

|独立套件与收据|通过|失败|错误|跳过|
|---|---:|---:|---:|---:|
|[主套件](../audits/p2_d10c8_main_test_receipt.json)|481|0|0|0|
|[Provider Audit](../audits/p2_d10c8_provider_test_receipt.json)|16|0|0|0|
|[C5 Regression](../audits/p2_d10c8_c5_regression_test_receipt.json)|141|0|0|0|
|[C6](../audits/p2_d10c8_c6_new_test_receipt.json)|91|0|0|0|
|[Remote R1](../audits/p2_d10c8_remote_new_test_receipt.json)|71|0|0|0|
|[C7](../audits/p2_d10c8_c7_new_test_receipt.json)|46|0|0|0|
|[C8](../audits/p2_d10c8_c8_new_test_receipt.json)|34|0|0|0|

合计 880 项，七份 JUnit 分别核验。pytest 对预先导入的 anyio 给出断言重写警告。历史七个端到端场景全部符合预期。

|C8 模拟场景|EPR 状态|候选 / 最终请求|工具 / 步数|y|
|---|---|---:|---:|---:|
|完整读取后按记录筛选|VERIFIED，9/9|1 / 1|5 / 7|1|
|完整读取后按路径筛选|VERIFIED，9/9|1 / 1|5 / 7|1|
|复制已用成本、错误计数列、漏指标、非法谓词，各自执行|CANDIDATE_PARSE_FAILURE|1 / 0|0 / 1|null|
|引用不足的筛选范围、引用失败证据，各自执行|REJECT|1 / 0|0 / 1|null|
|输出截断|TRUNCATED_OUTPUT|1 / 0|0 / 1|null|
|发送前超窗|BLOCKED_CONTEXT_BUDGET|0 / 0|0 / 0|null|

两个模拟成功样本的规划输入均为 4903，最终输入分别为 6529 和 6331。较长样本距模拟上限 6656 仅余 127。十个模拟场景均采用脚本化回答和合成计量，real_gate_pass 均为 false。

## Acceptance Checklist

- [x] 历史收据、节点集合、七份独立 JUnit、七个历史场景和十个 C8 模拟场景核验通过。
- [x] 两类原始错误分别拦截，失败不派发最终回答，不重试，不修改历史标签。
- [x] 模拟成功样本原件可复核，篡改副本均被识别。源码编译和差异检查通过。
- [ ] 真实预检、当前身份绑定、实际窗口、真实响应、资源清理和独立复核。

## Known Issues / Remaining Work

真实输入、实际 Token 余量和模型能否一次生成有效候选仍未知。默认运行入口仅打印计划。共享服务器的高资源操作需要独立确认。历史 C7 授权已消费，不可复用。真实 Gate 必须按序得到三个有效原始二元标签，EPR 须完成最终派发并通过全部九项检查，计量、隔离、结算和清理须一致。

## Status

离线 PASS。真实 Gate BLOCKED。研究数据资格为 false。

## Git Commit

基线 `751bcfc758928887c6b9bf6d4d2217ea00a13d7a`。源码冻结 `d03c7286d33079aaffa5ae2616ef8a49cad6bfac`。本报告和收据由后续独立交付提交封存。
