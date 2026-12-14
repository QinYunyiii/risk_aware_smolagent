# P2-D11 多任务工程 Pilot 离线验收

2026-12-14。离线 PASS。真实多任务执行须以独立的控制终端确认和本批次的实际收据为准。本报告记录执行前状态。

## Objectives

把 C10 的单个真实任务扩展到两个已见 Train 模板、各四个不同的新实例。预先固定[抽样与分析计划](../p2_d11_pilot.md)，不沿用 C10 的样本或授权。未更改任务生成规则、动作、故障类型、检查点协议、基础提示或验证器。

## Local Environment Work

WSL 已重新审计 C10 的 137 个文件和 7 份清单，根摘要与[原记录](../audits/p2_d10c10_live_20261214_results.json)相符。已核对空闲磁盘约 926 GiB、转发策略与回环端口状态。真实入口先复查工作区、版本、历史证据、测试、资源和本地身份配置。每个实例独立登记开始、执行、封存和只读审计。发生基础设施错误即停批。中断后的 audit 模式只读复核连续前缀，禁止重启原批次。

## Remote Environment Work

本次离线测试未执行真实 SSH、GET、Qwen 或生产授权领取。未操作 Docker、GPU 或 vLLM。使用原有独立 CPU 收据作历史校准证据。当前 Worker 每个实例仍须重新预检。SSH 身份观测没有独立服务器签名。

## Work Completed / Files Changed

- 外层批次控制、清单和配对统计分别位于 pilot_host.py、pilot.py、pilot_analysis.py。每个成员保留独立的原生 Parent 和预算。终端事件绑定整个清单，分项派发必须与当前槽位一致。
- 在 live 的 contracts、admission、c6_remote_proposal、c6_remote_tests、c6_audit 中接入 D11。未触发目标故障或提前终止的 Source 单独审计，零动作、零标签。C10 单任务要求保持原样。
- 新增准备和执行入口、tests/test_p2_d11.py 与预注册文档。未修改历史日报、Checkpoint 或标签。

## Artifacts Generated

[预注册摘要](../audits/p2_d11_public_registration.json) · [测试总账](../audits/p2_d11_test_results.json)

本机封存完整的 Manifest、Acceptance、测试 node ID 清单与十份 JUnit。公开资料保留其 SHA-256、实例顺序、预算和独立收据。实际执行所需的机器配置和证据保留在本地。仅凭本仓库公开摘要无法启动实验。

## Commands and Tests

在本机执行 `scripts/prepare_p2_d11.py` 的 freeze、十次分组 test、validate 和 build，随后执行 `scripts/run_p2_d11.py` 的 plan、check 模式。预检输入校验通过，未产生 SSH 或 HTTP 请求。使用 `.venv/bin/python -m compileall -q src scripts tests` 和 `git diff --check` 检查代码。

## Test Results

|独立测试收据|通过|
|---|---:|
|[main](../audits/p2_d11_main_test_receipt.json)|481|
|[provider](../audits/p2_d11_provider_test_receipt.json)|16|
|[c5_regression](../audits/p2_d11_c5_regression_test_receipt.json)|141|
|[c6_new](../audits/p2_d11_c6_new_test_receipt.json)|91|
|[remote_new](../audits/p2_d11_remote_new_test_receipt.json)|71|
|[c7_new](../audits/p2_d11_c7_new_test_receipt.json)|46|
|[c8_new](../audits/p2_d11_c8_new_test_receipt.json)|34|
|[c9_new](../audits/p2_d11_c9_new_test_receipt.json)|40|
|[c10_new](../audits/p2_d11_c10_new_test_receipt.json)|43|
|[d11_new](../audits/p2_d11_d11_new_test_receipt.json)|41|

共 1004 项，失败、错误和跳过均为零。pytest 提示预加载的 anyio 无法重写断言。各组先冻结 node ID，未合并 JUnit。保留历史七场景断言。D11 原生合成演练覆盖了八个槽位、非法依赖、候选截断、首步绕过目标故障和直接终止。两类合法候选分别完成五步和四步工具操作。合成响应仅用于验证接线。

## Acceptance Checklist

- [x] C10 独立审计通过，八个实例按既定顺序冻结。
- [x] 十套收据、测试名单和历史场景复核通过。
- [x] 无有效结果保留空值，索引倒序、重复、篡改或配额异常阻断。
- [x] 编译及 Git 差异检查通过。

## Known Issues / Remaining Work

仅覆盖同一只读故障下的两个相关模板。样本只用于工程分析，研究资格为 false。真实结果将在批次执行后另行记录。

## Status

离线 PASS。这里没有新增真实样本。

## Git Commit

源码冻结于 `251b69ee32c1836289cdc08000d983e8455e4d84`。本机完整验收材料绑定 `2487c577d8e8d9488cd5130d8e5f05eb68db84bf`。公开交付从同一源码版本单独生成，省略远端目录和本地测试地址。
