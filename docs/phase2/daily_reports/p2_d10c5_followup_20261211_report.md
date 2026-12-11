# P2-D10-C5 Follow-up Report

日期为 2026-12-11，Asia/Shanghai。基线为 `57dbb7924035003111d918daa13f422c1cf27310`。

## Objectives

落实已审核的 C5 修订计划，补齐完整验收器、组合收尾保护、历史 Tokenizer 身份约束、复杂 Evidence 引用恢复和最终回答步骤核对。

## Local Environment Work

使用 WSL 和已有 Python 3.12 项目环境。实施前工作区干净。原主套件 481 个 node ID 与独立 Provider Audit 16 个 node ID 在修改前收集并保存，新增用例在执行前单独冻结。

最终代码、配置、Schema、脚本、fixture 和三组 node ID 绑定于 [测试冻结清单](../audits/p2_d10c5_followup_test_freeze.json)。其 SHA-256 为 `648b5f6d2438979017ae9853f6311b025a2ef11b6efd580752bf6da84195891f`。

## Remote Environment Work

真实 SSH、GET/POST、Qwen、生产 Nonce、生产 Parent、真实 Run、下载依赖、GPU/vLLM 操作和自动重试均为零。测试运行器阻断网络连接、DNS、远端 Git 操作及 SSH 等外部命令。模型交互通过进程内脚本或 MockTransport 完成。测试使用的 fixture Nonce、Parent 和 Source/Checkpoint 具有合成标记。

## Work Completed

- 复用 CandidateAuditFailure，固定首因，保存阶段化次级异常及因果链。逐项保护预算和释放收据、Checkpoint 清单、状态产物及 result.json。
- final_answer 与 executor.dispatch 共享动作收尾，保护 stream.close、步骤终结、Memory 追加和快照。依赖无法满足的快照标为 unavailable，其他安全收尾继续执行。
- 加强 Final Answer 请求、步骤事件和成功 ActionStep 的同编号、唯一性及实际 final_answer 调用核对。Native 与 Parent 使用相同关系。
- 使用 epr-planning-v3 表示引用。重复载荷与 records 参数可复用完整公开值，各来源的状态、修订和依赖分别保存。构造时即展开并与原账本做 canonical 往返比较。
- 验收器检查完整测试集合、数量、JUnit 统计和 Hash、冻结代码及输入绑定。七场景计数从请求、Runtime、Memory、阶段收据和传输记录重算，并核对原分支结果、隔离与配对。
- 自填 profile SHA 仅作传输完整性检查。真实计量加载器要求绑定归档的 worker-0 历史 SSH 身份观测，核对资产、实际模板、content_format、渲染库版本和全部 12 条历史请求。
- 所有必需检查共同决定整体状态。工程 PASS 无法覆盖 Tokenizer 或窗口检查的缺失。

## Files Changed

[设计说明](../p2_d10c5_followup_design.md) 描述协议与边界。[补修 Manifest](../audits/p2_d10c5_followup_manifest.json) 列出每个变更文件的用途、Hash 和大小。主要修改位于 EPR integration、live admission/runner、验收脚本和测试运行器。原 Candidate Schema、Validator、Updater、Safety、Replay、ExpansionVerifier、Checkpoint 和原 CONTINUE/REPLAN 动作实现经基线 Hash 复核一致。

D10-C 报告 Schema 仅增加可选 final_dispatch_completed 字段，以兼容原收据。原 481 个测试断言继续通过，未通过删除用例或放宽原安全裁决改变数量。

## Artifacts Generated

- [机器审计](../audits/p2_d10c5_followup_results.json)
- [基线 481/16 node ID 清单](../audits/p2_d10c5_followup_baseline_tests.json)
- [最终冻结清单](../audits/p2_d10c5_followup_test_freeze.json)
- [主套件收据](../audits/p2_d10c5_followup_main_receipt.json)
- [Provider Audit 收据](../audits/p2_d10c5_followup_provider_receipt.json)
- [新增回归收据](../audits/p2_d10c5_followup_new_receipt.json)
- [文件和证据 Manifest](../audits/p2_d10c5_followup_manifest.json)

私有测试目录为 `runs/phase2_p2_d10c5_offline/followup_20261211_842c6c14/`。final/main、final/provider、final/new 各自保存 console.txt、junit.xml、test_receipt.json 和测试产物。main 保存七场景的原始关联材料。new 在隔离副本中验证篡改拒绝，并将所使用的 main 收据 Hash 写入自己的收据。

## Commands and Tests

以下为本次最终执行命令。复跑时选择新的唯一输出目录，保留本次记录。

```bash
.venv/bin/python scripts/run_p2_d10c5_offline_tests.py freeze \
  --output runs/phase2_p2_d10c5_offline/followup_20261211_842c6c14/freeze_06 \
  --baseline-collection runs/phase2_p2_d10c5_offline/followup_20261211_842c6c14/baseline_collection.json
.venv/bin/python scripts/run_p2_d10c5_offline_tests.py run \
  --freeze runs/phase2_p2_d10c5_offline/followup_20261211_842c6c14/freeze_06/freeze.json \
  --suite main --output runs/phase2_p2_d10c5_offline/followup_20261211_842c6c14/final/main
.venv/bin/python scripts/run_p2_d10c5_offline_tests.py run \
  --freeze runs/phase2_p2_d10c5_offline/followup_20261211_842c6c14/freeze_06/freeze.json \
  --suite provider --output runs/phase2_p2_d10c5_offline/followup_20261211_842c6c14/final/provider
.venv/bin/python scripts/run_p2_d10c5_offline_tests.py run \
  --freeze runs/phase2_p2_d10c5_offline/followup_20261211_842c6c14/freeze_06/freeze.json \
  --suite new --output runs/phase2_p2_d10c5_offline/followup_20261211_842c6c14/final/new
.venv/bin/python scripts/audit_p2_d10c5_offline.py \
  --tests runs/phase2_p2_d10c5_offline/followup_20261211_842c6c14/final \
  --freeze docs/phase2/audits/p2_d10c5_followup_test_freeze.json
.venv/bin/python -m compileall -q src scripts tests
git diff --check
```

## Test Results

三次最终测试执行各有独立 JUnit。没有合并或改写成单一测试运行。

| 单元 | Tests | Failures | Errors | Skipped | JUnit 秒 |
|---|---:|---:|---:|---:|---:|
| main | 481 | 0 | 0 | 0 | 121.809 |
| provider | 16 | 0 | 0 | 0 | 0.191 |
| new | 86 | 0 | 0 | 0 | 2.070 |

| 单元 | JUnit SHA-256 |
|---|---|
| main | `e1c32622149def6518da623ce17c0942028658d4fc512cf09f154d1dc4f4992a` |
| provider | `4d343a4b9b75397733860f78f3cef0cae781b2e4f9f35cfceb52bddffa47130c` |
| new | `4bea0ad61a1a0d5df2d743b6530455ee06c1d6eaba694ab9e41abede3e3f5843` |

各组有一条 anyio 已导入导致的 PytestAssertRewriteWarning，收据统计的 errors、failures、skipped 均为零。编译与差异检查通过。

| 七场景 | 候选/最终请求/工具 | Native / Parent 步数 | 独立 REPLAN | Gate |
|---|---|---|---|---|
| 合法候选 | 1/1/5 | 7/7 | 完成 | 有效配对 |
| Validator 拒绝 | 1/0/0 | 1/1 | 完成 | BLOCKED |
| C4 截断回放 | 1/0/0 | 1/1 | 完成 | BLOCKED |
| 候选发送前超限 | 0/0/0 | 0/0 | 完成 | BLOCKED |
| 失败审计写入异常 | 1/0/0 | 1/未结算 | 停止 | BLOCKED |
| 资源释放异常 | 1/0/0 | 1/未结算 | 停止 | BLOCKED |
| 故意漏记规划步 | 1/0/0 | 损坏原值0，独立观测1/未结算 | 停止 | BLOCKED |

新增回归覆盖以下组合与篡改。

- 截断叠加预算收据、释放收据、前后清单、状态快照和结果写入故障，包含多项同时失败。
- 受控执行及最终执行的首因叠加 stream.close、步骤终结和快照问题。
- Final ActionStep 缺失、重复、错号、工具错误或最终标志错误。
- 重复载荷、多来源同值、部分结果、冲突、失效、多级依赖、复杂 records，以及悬空、循环和错误 Hash 引用。
- JUnit 错误计数、失败、跳过、缺 suite、测试集合变动、Hash 不一致和缺收据。
- 七场景的原始状态、步骤、Runtime 工具数、传输数、Source 次数、最终 Memory 和 usage 被修改，即使重新计算局部 Hash 也应拒绝。
- 自填 profile SHA、缺历史身份、渲染版本或模板不符、少于 12 请求或任一计数不符。
- 工程检查通过但真实历史身份缺失时，整体仍为 BLOCKED。

### 迭代记录

初次收集遇到运行器缺少仓库根导入路径，已修复。随后发现审批 JSON 读取器的 64 KiB 限额不适用于本地测试清单，改为复用其重复键检查并采用审计 JSON 读取入口，原审批策略保持原样。

attempt_02 的主套件为 479 passed、2 failed。两处兼容问题分别涉及 Evidence 摘要字段和旧 artifact 错误字段，修复后原断言通过。attempt_03 的 main/provider 分别通过 481/16，新增 80 项中 73 passed、7 failed，定位到请求列表 JSON 被误当作只允许 object。修复后 attempt_04 的 main/provider/new 分别通过 481/16/85。

最终补齐 fixture、配置和脚本冻结范围及缺 suite 测试后，重新冻结并执行上述最终三组。旧目录、失败收据和对应冻结文件继续保留，不并入最终通过的 JUnit。

## Acceptance Checklist

- [x] main 481 与 provider 16 独立运行、独立收据及 Hash。
- [x] 新增 86 项在执行前冻结 node ID。
- [x] JUnit 计数、测试集合、Hash、源代码和 fixture 绑定检查通过。
- [x] 七场景状态和关键计数经底层收据复核。
- [x] 指定收尾操作和组合故障保留首因及可获得的次级异常。
- [x] Evidence 引用准确恢复，来源、状态、修订和依赖保持一致。
- [x] Final Answer 成功派发同编号且只计一次，截断与发送前阻断计数正确。
- [x] C4 原始目录、Manifest、Checkpoint、历史标签和已发布 C4/C5 报告 Hash 一致。
- [x] 未发生真实网络、模型、生产授权或远程资源操作。
- [ ] 可信的完整 Tokenizer 和实际模板身份与历史 worker-0 证据建立关联。
- [ ] 使用该身份下的渲染环境精确复现 12 条历史 Token 计数。
- [ ] 证明紧凑完整请求通过真实窗口检查。

## Known Issues

C4 证据属于经审计的历史 SSH 身份观测，independent_server_attestation=false。其准备和刷新记录的 file_snapshot 没有完整 Tokenizer、实际 Chat Template 和渲染身份。当前项目环境也没有 Transformers、Tokenizers。现有证据无法支持真实计量的身份链。

全部 12 个历史请求已可重建并关联输入和 usage。真实 Tokenizer 重算和 A/B Token 总数本轮未运行，结果为 null。合成渲染器用例仅证明校验分支的工程行为。历史 Provider usage 不作为紧凑请求的计数。

## Remaining Work

取得经过核验且能够关联到对应历史 worker-0 部署的离线身份材料，并在获准的本地渲染环境完成校准和窗口检查。新增可信输入需要按其来源单独审查。任何未来真实 Gate 还必须重新进行当时 Worker 的身份预检。本轮未申请或启动新 Gate。

## Status: BLOCKED

工程检查 PASS。真实 Tokenizer 身份、12 请求计数复现及窗口计量尚未通过，因此不签发 C5_OFFLINE_REPAIR_PASS_AWAITING_NEW_LIVE_AUTHORIZATION。research_dataset_eligible=false。

## Git Commit

本轮修改保留在工作区，基线 HEAD 继续为 57dbb7924035003111d918daa13f422c1cf27310。未 Commit 或 Push。
