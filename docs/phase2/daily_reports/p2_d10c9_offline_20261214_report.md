# P2-D10-C9 离线工程验收报告

2026-12-14。**离线验收 PASS，真实 Gate 在本次冻结时仍为 BLOCKED。** 本报告记录真实派发前的证据。模拟结果不作为研究数据。

## Objectives

按照[执行计划](../p2_d10c9_execution_plan.md)验证连续筛选的实际依赖以及同范围多指标的覆盖。原任务、故障、分支顺序、计量限额、语义 Validator、九项 Verifier 和研究定义保持不变。

## Local Environment Work

从交付版本 `234dcce6d1115078096bae836da4df1818e12bed` 复核 C8 原始响应。根清单 SHA-256 为 `7a377ad710164ee962c34cf842011060683e97bec594c6b4fc7a61e5faabf58a`。136 个文件、7 份清单、11 个请求和 37134 合计 Token 保持一致。原始 CONTINUE、EPR、REPLAN 标签为 1、null、1。双输入触发的解析错误可独立复现，旧判定保持 BLOCKED。

## Remote Environment Work

本阶段在本地 WSL 离线执行，未使用 Docker、服务器 SSH、HTTP、Qwen、生产 Nonce 或真实 Run。现有 CPU 计量证据和历史 17 次校准重新核验通过。历史 SSH 观测没有独立服务器签名。当前 Worker 的预检和真实新输入计量须在本轮运行时完成。

项目内自部署 Qwen 日常推理沿用长期授权。共享服务器的高资源操作需单独确认。临时转发 1 次，身份校验 SSH 2 次（只读 16381550382 字节权重），GET 1 次，持久 CPU 计量 SSH 1 次。单任务最多 19 次生成、118432 合计 Token 和 900 秒，不重试。

## Work Completed / Files Changed

- `integration/c9_planner.py` 复用 C8 的公开来源、筛选前缀、指标与步数下界证明。在同一来源、同一范围、无可复用结果且必要步数达到上限时，将筛选条件及不同指标的覆盖要求加入工具声明。保留首次完整读取后的路径筛选或记录筛选，保留指标顺序选择。条件不充分时沿用 C8 声明。
- 单次模型生成必须自行指定步骤 ID 和依赖。Draft 2020-12 校验字段、筛选次序及指标集合。本地再按返回的实际 ID 检查唯一性、前一步输入和共同的最终筛选结果。不填充或改写候选，不增加修复轮次。
- `live/contracts.py`、`provider.py`、`c6_remote_proposal.py`、`c6_remote_host.py`、`c6_audit.py`、`c7_audit.py` 注册 C9 的独立范围。准备、发送和审计使用统一规划器选择逻辑。审计复建公开输入、动态工具声明、事件顺序和摘要。原始候选解析失败时，独立复现失败并核对原因。
- `live/c6_remote_tests.py`、三个 C9 入口和 `tests/test_p2_d10c9.py` 扩展历史收据校验和模拟分支复核。逐文件摘要见[交付清单](../audits/p2_d10c9_delivery_manifest.json)。

## Artifacts Generated

[冻结清单](../audits/p2_d10c9_test_freeze.json) · [测试结果和哈希](../audits/p2_d10c9_test_results.json) · [Manifest](../audits/p2_d10c9_manifest_v1.json) · [离线 Acceptance](../audits/p2_d10c9_acceptance_v1.json)

私有目录 `runs/phase2_p2_d10c9_offline/20261214_01` 保留独立 JUnit、收据、控制台和分支证据。公开收据和冻结清单逐字节复制。完整复核依赖本机留存的历史样本。本报告不包含原始请求、鉴权材料或模型文件。

## Commands and Tests

冻结八组 node ID 和源码，逐项核对 C8 的七组历史集合。各组使用本机已有依赖及离线网络保护。C5 回归绑定本轮已完成的主套件收据。冻结、逐组测试、校验和构建命令见[机器摘要](../audits/p2_d10c9_test_results.json)。

```bash
.venv/bin/python -B scripts/prepare_p2_d10c9.py validate --tests runs/phase2_p2_d10c9_offline/20261214_01 --freeze runs/phase2_p2_d10c9_offline/20261214_01/freeze/freeze.json
.venv/bin/python -B scripts/run_p2_d10c9.py
.venv/bin/python -m compileall -q src scripts tests
git diff --check
git diff --cached --check
```

## Test Results

|独立套件与收据|通过|失败|错误|跳过|
|---|---:|---:|---:|---:|
|[主套件](../audits/p2_d10c9_main_test_receipt.json)|481|0|0|0|
|[Provider Audit](../audits/p2_d10c9_provider_test_receipt.json)|16|0|0|0|
|[C5 Regression](../audits/p2_d10c9_c5_regression_test_receipt.json)|141|0|0|0|
|[C6](../audits/p2_d10c9_c6_new_test_receipt.json)|91|0|0|0|
|[Remote R1](../audits/p2_d10c9_remote_new_test_receipt.json)|71|0|0|0|
|[C7](../audits/p2_d10c9_c7_new_test_receipt.json)|46|0|0|0|
|[C8](../audits/p2_d10c9_c8_new_test_receipt.json)|34|0|0|0|
|[C9](../audits/p2_d10c9_c9_new_test_receipt.json)|40|0|0|0|

共 920 项，八份 JUnit 分别核验。pytest 对预先导入的 anyio 给出断言重写警告。七个历史端到端场景的状态及关键计数均符合预期。

|C9 原生模拟用例|EPR 状态|候选 / 最终请求|工具 / 步数|y|
|---|---|---:|---:|---:|
|完整读取后按记录筛选|VERIFIED，9/9|1 / 1|5 / 7|1|
|完整读取后按路径筛选|VERIFIED，9/9|1 / 1|5 / 7|1|
|合法调换指标顺序，模拟客户端按错误位置填入答案|VERIFICATION_FAILURE|1 / 1|5 / 7|0|
|双输入、重读分流、跳过筛选、重复指标、串联聚合、引用部分范围，分别执行|CANDIDATE_PARSE_FAILURE|1 / 0|0 / 1|null|
|截断|TRUNCATED_OUTPUT|1 / 0|0 / 1|null|
|发送前超窗|BLOCKED_CONTEXT_BUDGET|0 / 0|0 / 0|null|

模拟成功样本的规划输入为 4897，最终输入分别为 6512 和 6314。较长样本距上限 6656 余 144。使用合成计量，全部 11 个模拟场景的 real_gate_pass 均为 false。

## Acceptance Checklist

- [x] C8 原始故障、历史交付、七个历史场景和八组 JUnit 复核通过。
- [x] 两种合法首筛路径、不同字段、乱序义务和自选步骤 ID 均可用。错链、漏算、错误回答、伪造错误原因和超窗均按预期处理。
- [x] 编译、差异检查和交付清单校验通过。
- [ ] 当前 Worker 身份、真实窗口、真实模型、九项验证和资源清理。

## Known Issues / Remaining Work

工具声明无法保证模型一定遵守约束，跨步骤 ID 的相等关系由本地检查。真实单任务须满足合格 Source、三个二元标签、EPR 最终派发与全部九项检查、计量、隔离和清理完整。未取得合格观测时保留 null。

## Status

离线 PASS。真实 Gate 在本报告生成时为 BLOCKED，研究数据资格为 false。

## Git Commit

源码冻结 `dda505a70ac7789f06968cbb6b44c286631236eb`。验收材料由独立后续提交封存。
