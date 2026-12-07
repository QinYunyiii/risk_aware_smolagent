# P2-D7 Stage 3 — Single-Task Authorization Request

日期：2026-12-07（Asia/Shanghai）。状态：**AWAITING_STAGE3_APPROVAL**。
**本文件是申请，不是授权；真实执行尚未开始。**

## 前置验收与冻结引用

- [Stage 1 公开合同审计](daily_reports/p2_d7_stage1_answer_contract_audit.md)：PASS。
- [Stage 2 离线验收](daily_reports/p2_d7_stage2_offline_acceptance.md)：PASS；145 新增 + 391 相关回归通过。
- 代码冻结 Commit：`1cf9796cecc06ec482b1d56b8b22f5f580e9cfc3`。
- [独立 Stage 3 Manifest](audits/p2_d7_single_positive_manifest.json)：
  SHA-256 `6db6ad54f330376398351d1503fcab3f98b0da7282094a446312bb514dacc4de`。
- Manifest 的 dependency map 与 Stage 2 验收收据相符；本申请和 README 属于随后文档提交。
  新授权必须同时绑定 **交付后的实际 HEAD** 和上述 Manifest SHA，不能仅引用旧历史授权。
- 默认入口 `.venv/bin/python scripts/run_p2_d7_single_positive.py --mode plan` 仅输出计划，
  不初始化生产授权、不创建真实 Run、不发请求。

## 候选比较与唯一主选

只比较原 Train 任务的公开目标、读取路径和必要运算，不按历史成功标签或后续可挽救性选择。
四项都来自已保存的原始任务，不生成新 TaskSpec、不变更 Fault Fixture 或 Verifier。

| 公开 F0 候选 | 原绑定 | 公开任务结构 | 本次角色 |
|---|---|---|---|
| `iexp_data_crossledger_balance_001` | worker-0 | 读取两份 ledger、按 group 聚合并计算差额，动态 number 映射 | **唯一主选** |
| `iexp_data_groupmean_count_gate_001` | worker-1 | 分组统计后再按 count 过滤，额外条件 | 比较候选，不授权 |
| `iexp_file_manifest_report_crosscheck_001` | worker-0 | manifest/report 交叉读取并建立 record→path 映射 | 仅登记备选，不授权 |
| `iexp_file_version_conflict_evidence_001` | worker-1 | 版本选择与证据读取 | 比较候选，不授权 |

主选理由：公开操作均为只读，双文件聚合依赖清楚，能覆盖非枚举动态键的 number Schema，
不涉及写提交状态或故障恢复，可直接检验本次合同接线。
本轮成功只能证明该 F0 路径，不能推广四领域或故障恢复能力。
主选失败、无合格 CP、通信不可用或安全否决时停止；不自动切换任何备选或 Worker。

## 请求授权的唯一范围

建议新 Run ID：`p2_d7_single_positive_20261207_001`，**尚未创建**。
未来输出必须在全新私有 `runs/` 目录中，独立 Nonce/父 Session，不能复用旧授权。

1. 使用现有 `worker-0`、`Qwen/Qwen3-8B`；只读身份 SSH 至多一次，认证 GET `/v1/models` 至多一次。
   模型身份、权重和严格 TLS 必须通过。复用已存在且能证明所有权的转发，不创建或重连隧道。
   SSH 身份检查不建立任何转发。连接缺失、归属不匹配或预检失败立即停止。
2. 唯一主选一次 Source attempt。首次合格的公开决策点捕获一个 CP 后停止 Source，
   不要求等到第二次 Observation，不采集共享后缀、不增加 rollout。
3. 从该 CP 独立 Restore 一次，核验六 Hash、环境/工具/故障/Runtime 恢复与首次模型输入，
   调用真实 `resume(stream=True)` 自然完成 CONTINUE，再由原 Verifier 逐项判定。
4. Source/探针/CONTINUE 使用相同模板合同和工具 Schema；只有已批准的实例级 System Prompt
   及 typed final_answer 描述修复，原 Task Prompt 和任务内容不变。
5. 首次 final_answer 非法立即结束，不进行纠错回合、不解析字符串再改判。
   缺少 final_answer、合法结构错误值、无 CP、Provider 失败、安全否决等均保留真实结果。
6. 保存完整 Provider Response/Usage/finish reason/延迟、轨迹、CP、输入与 Wire Hash、
   Verifier 检查、累计账本、资源释放和 Manifest。敏感原始证据仅留本地私有目录。

## 硬预算与共享账本

| 项目 | Source 上限 | CONTINUE 交接最低预留 | 整任务上限 |
|---|---:|---:|---:|
| 模型请求 | 1 | 9 | 10 |
| Joint Tokens | 9,216 | 40,784 | 50,000 |
| 工具尝试 | 2 | 10 | 12 |
| 顺序壁钟秒 | 180 | 720 | 900 |

Prompt/Completion 均计入 Joint Tokens；总 Completion 另受 10×1,024=10,240 上限约束。
各维度独立，最多 9 个剩余请求槽不保证容纳 9 次最大上下文。
Source 若需第二次请求、超过两次工具尝试或无法留下最低余量，即停止，不扩大预算。
整个 Source/Restore/CONTINUE 使用同一累计授权账本与原始任务预算；Restore 不清零。

预检至多 1 SSH / 120 秒 + 1 GET / 30 秒，合计 150 秒；整次授权总壁钟上限 **1,050 秒**。
不以预检未用时长增加任务时限，不自动重试、Failover 或重复 Source。

原参数保持：Seed `20261118`、Temperature `0`、每请求 Completion `1024`、
上下文上限 `8192`、`enable_thinking=false`、请求超时 `120` 秒。
不修改模型权重、vLLM 参数、GPU、TLS 策略、故障、预算或原 Verifier。

## 证据合同与尚未产生的字段

- Answer contract Hash：`7fe5e60c0baad2d6aaa9f1a07ff3ad3258b4ee2650a9593670994195c6bee8f0`。
- 预期完整 SDK Wire 工具 Schema Hash：
  `97fe498136474b06ec3e1a23ea82fdbc152f94c6c7c95aa9abd221c6436da5e0`。
  已与离线 E2E 的 Source/恢复探针/CONTINUE 三处匹配；**实际真实请求的 Hash 尚待采集**。
- 原始 Task Prompt Hash、控制器模板 Hash、完整依赖表见独立 Manifest。
- 真实 CP ID/六 Hash、TLS 证据、运行时 Nonce：**PENDING / NOT_CAPTURED_YET**。
  获授权后写入新 Run 的追加收据，不回填伪造值或改写此计划冒充历史证据。
- vLLM 版本仍 UNKNOWN。即使真实正例成功，`research_dataset_eligible=false` 必须保持；
  不合入 Train95、不训练模型、不作为 Test 或独立恢复率提升结论。

## 停止与结果

失败不自动重试或更换候选；身份、安全、授权、预算、证据完整性、资源释放异常立即停止。
正常完成后只报告该次真实 Source/CP/CONTINUE、答案类型、Schema、原 Verifier、费用和资源释放。
只有完整证据链及真实原 Verifier 通过，才可依据原 P2-D7 规则判断真实正例。
本次离线 Fixture 的 `OFFLINE_FIXTURE_POSITIVE` 不算真实正例。

不授权 RETRY/REPLAN、B2、48 任务重采、服务重启、GPU 操作、连接修复或下一阶段采集。
普通“继续”或历史批次授权不替代本次新的明确单任务授权。

## 待用户批准的表述

审核本申请和交付 Commit 后，可明确批准：

> 授权执行 P2-D7 Stage 3 单任务真实 Gate。绑定交付后的实际 HEAD 和本申请的 Manifest SHA。
> 仅 `iexp_data_crossledger_balance_001` / worker-0，一次 Source、一个主 CP、一次独立 CONTINUE。
> 沿用本申请全部分阶段预留与共享硬预算，预检最多一次 SSH 和一次认证 GET；
> 零自动重试、零 Worker/任务替换，不调整远程服务，研究数据资格保持 false。

授权引用必须为新的 `USER_CONFIRMED_P2_D7_STAGE3_...`；收到批准之前不执行真实入口。
