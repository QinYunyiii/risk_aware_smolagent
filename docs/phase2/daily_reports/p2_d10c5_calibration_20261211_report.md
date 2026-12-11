# P2-D10-C5 Historical Calibration Preparation Report

日期为 2026-12-11，Asia/Shanghai。基线为 `57dbb7924035003111d918daa13f422c1cf27310`。本轮完成身份补充证据接线与离线工程验收，实际 Token 校准等待环境补齐授权，C5 保持 BLOCKED。

## Objectives

继续完成 C5，解除 BLOCKED 必须以真实 Tokenizer 身份、十二条历史请求精确校准和实际窗口计量通过为依据。禁止通过修改状态字段、替代计数器或放宽验收条件达成表面通过。

## Local Environment Work

检查当前项目、相邻已有环境和本地 pip 离线缓存。发现 Tokenizers 0.23.3 的缓存，其 METADATA SHA 与已审计 worker-0 完全一致。已将该缓存解包到本轮私有隔离目录，未安装到项目或系统环境，没有网络下载。

相邻已有 Python 环境同时具有 Tokenizers 0.23.3、Jinja2 3.1.6 和 huggingface_hub 2.2.0。两个项目环境及缓存均未发现 Transformers 5.22.2。真实 tokenizer.json、vocab.json 和 merges.txt 也未在本地找到。已从原始身份观测中保存并核验现有 tokenizer_config.json，无须另行转存该文件。

## Remote Environment Work

本轮新增 SSH、HTTP、模型生成、真实 Agent Run、GPU 操作、生产 Nonce、依赖下载和自动重试均为零。此前两次已完成的只读身份观测保持原样。

已准备只读转存程序 `runs/phase2_p2_d10c5_offline/calibration_20261211_d055ec65/prepared_export.py`，尚未执行。该程序仅可读取登记 worker-0、核对同一进程身份，并转存既有 Tokenizer 资产和 Transformers 源码/包元数据。禁止权重文件、限制文件数量与总量，不修改服务器文件、不导入模型或操作 GPU。

原 C5 要求明确禁止下载依赖。已通过会话的异步确认请求询问用户是否允许从既有服务器导出所需文件到本地隔离目录，或改为服务器 CPU 离线复算；在用户答复前不执行相关操作。

## Work Completed

- 新增 identity_observation 模块，将已审计身份补充材料的 SHA 固定在代码中。CLI 只能显式选择这一固定材料；调用者自填 profile SHA 仍仅可校验传输完整性。
- 验证该材料绑定的原始 SSH 程序、stdout/stderr、独立收据和证据 Manifest。核对 C4 prepare/refresh 的 Worker、PID、启动 tick、部署、模型和进程身份 Hash。
- 核对实际模板、内容格式日志、文件时间、包元数据和启动日志版本。拒绝模板覆盖、版本不符、重复 distribution、资产晚于进程或证据内容/Hash 不一致。
- 原始 C4 没有 tokenizer_identity 时，必须显式提供这份固定补充材料才能使用连续性证据。未提供时原拒绝行为保留，没有回填原始文件。
- Token 校准收据开始保存十二条请求各自的完整 wire Hash、历史目标计数及实际计数。审计器独立将每条收据与 C4 重建请求比较，缺失、重复、错配或任意计数不一致均为 BLOCKED。
- 在真实渲染执行前，已重建十二条请求及 A/B 方案，并保存有 Hash 的输入和 profile。目标输入 Tokens 依次为 2581、7232、2738、2960、3316、3553、3715、2822、3044、3402、3638、3800。这些是历史记录值，本轮没有声称已复算。

上述证据仍属于经审计 SSH 观测与进程连续性支持，不是独立签名的 Server Attestation。未来真实 Gate 必须重新执行当时 Worker 身份预检。

## Files Changed

- `src/risk_agent_epr/integration/identity_observation.py`：独立补充证据及历史 Worker 绑定。
- `src/risk_agent_epr/integration/c4_replay.py`：显式接入固定的连续性观测。
- `src/risk_agent_epr/integration/context_budget.py`：保存十二条校准收据，校准后重验身份。
- `scripts/audit_p2_d10c5_offline.py`：新增观测参数、完整校准逐项绑定和新测试文件冻结。
- `tests/test_p2_d10c5_identity_observation.py`：新增 25 个身份和逐条校准篡改用例。
- `tests/test_p2_d10c5_followup.py`：为原合成渲染 fixture 补齐完整请求字段，保留既有 node ID 和断言。
- 新增本报告、当前测试冻结清单、三组独立收据、机器结果和 Manifest。

上一轮未提交修改均保留。原 C4 证据、旧报告、旧冻结材料和旧失败记录没有覆盖。

## Artifacts Generated

- [机器结果](../audits/p2_d10c5_calibration_results.json)
- [执行前冻结清单](../audits/p2_d10c5_calibration_test_freeze.json)
- [主套件收据](../audits/p2_d10c5_calibration_main_receipt.json)
- [Provider Audit 收据](../audits/p2_d10c5_calibration_provider_receipt.json)
- [新增回归收据](../audits/p2_d10c5_calibration_new_receipt.json)
- [本轮 Manifest](../audits/p2_d10c5_calibration_manifest.json)

私有工作目录为 `runs/phase2_p2_d10c5_offline/calibration_20261211_d055ec65/`。`inputs/historical_packets.json` 保存真实历史输入及候选方案，`inputs/profile.json` 由固定身份材料验证后生成。renderer_packages 只保存已有本地 Tokenizers 缓存，bundle 目前只有已核验的 tokenizer_config.json。

## Commands and Tests

```bash
.venv/bin/python scripts/run_p2_d10c5_offline_tests.py freeze \
  --output runs/phase2_p2_d10c5_offline/calibration_20261211_d055ec65/freeze_02 \
  --baseline-collection docs/phase2/audits/p2_d10c5_followup_baseline_tests.json
.venv/bin/python scripts/run_p2_d10c5_offline_tests.py run \
  --freeze runs/phase2_p2_d10c5_offline/calibration_20261211_d055ec65/freeze_02/freeze.json \
  --suite main --output runs/phase2_p2_d10c5_offline/calibration_20261211_d055ec65/attempt_02/main
.venv/bin/python scripts/run_p2_d10c5_offline_tests.py run \
  --freeze runs/phase2_p2_d10c5_offline/calibration_20261211_d055ec65/freeze_02/freeze.json \
  --suite provider --output runs/phase2_p2_d10c5_offline/calibration_20261211_d055ec65/attempt_02/provider
.venv/bin/python scripts/run_p2_d10c5_offline_tests.py run \
  --freeze runs/phase2_p2_d10c5_offline/calibration_20261211_d055ec65/freeze_02/freeze.json \
  --suite new --output runs/phase2_p2_d10c5_offline/calibration_20261211_d055ec65/attempt_02/new
.venv/bin/python -m compileall -q src scripts tests
git diff --check
```

带部分 bundle 的实际验收命令及输出保存在同目录 offline_audit.json 和机器结果中。程序实际拒绝不完整 bundle，没有加载替代分词器或生成实际计量值。

## Test Results

三次运行分别保存 JUnit、收据和 Hash，没有合并成单一 JUnit。最终冻结 SHA 为 `5e7327bdf02dabcb8682594f9f45935849623ec89a986eaea0368c3c720418b0`。

| 测试组 | Tests | Failures | Errors | Skipped | JUnit SHA-256 |
|---|---:|---:|---:|---:|---|
| main | 481 | 0 | 0 | 0 | `93c8b275c6bbf144eb97b56aeffbfc7c470ce2daeb34722bad35304127e02326` |
| provider | 16 | 0 | 0 | 0 | `f5d3daa8fef92a7c2cab8b6cda0c9b5fe4c8dc215d9e73f7a78db8c8d5aa737c` |
| new | 111 | 0 | 0 | 0 | `60b97c060d420c24763a1f2cee456639c4a89738fcac6d066f7b69245c2a22cc` |

审计器复核七个 E2E 场景、独立收据、JUnit 计数和 Hash，engineering_checks=PASS。编译、差异检查通过。每组原有 anyio PytestAssertRewriteWarning 不计作 errors。

首次冻结新增组为 105 项，实际 103 passed、2 failed。新增 19 个身份测试均通过；两项失败是旧合成 fixture 缺少完整 wire Hash 所需字段。补齐 fixture 并新增 6 个校准收据测试后，执行前重新冻结为 111 项，再分别重跑上述三组。旧 JUnit 和失败输出保留，没有拼接、隐藏或改写。

## Acceptance Checklist

- [x] 固定身份补充材料及原始观测证据链校验。
- [x] C4 Worker 连续性和模板/版本/Hash 校验。
- [x] 新增 node ID 执行前冻结。
- [x] 481/16/111 分别通过，独立 JUnit、收据和 Hash。
- [x] 七场景证据完整核验。
- [x] 十二条历史请求与逐条计数收据的绑定检查已实现并测试。
- [ ] 完整的真实 Tokenizer 本地资产。
- [ ] Transformers 5.22.2 的获准离线渲染环境。
- [ ] 十二条历史请求的实际复算全部一致。
- [ ] 压缩方案实际输入不超过 6656 Tokens。

## Known Issues

计量器仍拒绝当前不完整 bundle。当前 option_a、option_b 和真实窗口计数保持 null，不以合成测试的固定计数替代实际结果。机器结果中的 tokenizer_identity_unavailable 指计量器未能完成资产及渲染环境加载；已核验的补充身份材料独立保存。

## Remaining Work

等待用户对环境补齐范围的答复。若批准既有文件转存，则核验转存 Hash，在隔离环境中复现全部十二条请求，再进行 A/B 方案与 8192 窗口、1024 输出预算、512 余量的实际验收。若计数不一致，保留差异并修复真实渲染路径，不调整历史目标值或放宽 Gate。

## Status: BLOCKED

离线工程检查通过。真实校准和窗口验收尚未执行，C5 仍保持 BLOCKED，没有申请或启动真实 Gate。

## Git Commit

未 Commit、未 Push。
