# Exploratory expansion48 — second live batch and offline compatibility audit

日期：2026-12-06（Asia/Shanghai）。**Status: BLOCKED_OR_PARTIAL**。

## Objectives and Authorization

通信恢复后，用户指令“继续任务”被记录为同范围的新批次启动指令，沿用已批准的
48 个原始 Train 任务 / 24 模板和硬预算，未扩大到干预或训练。
本次引用 `USER_CONFIRMED_EXPLORATORY_EXPANSION48_V2_20261206_02`；
Run `exploratory_expansion48_20261206_002`，未复用旧 Run/Nonce。

实际 HEAD：`bbf05a7b854d8e8980ba089d0b6fa67a2c57ee14`。相对冻结实现 b431a98，src/scripts/configs/tests 无差异，
变化仅为报告文档。冻结 Manifest `76791b6d7467ea5a7a001656dde04ce5ebd8995cac460a6d6f5f18d1012ddc8f` 和离线收据匹配。
预算保持 480 模型请求、2,400,000 Joint Tokens、576 工具尝试、50 SSH / 50 GET、
7500 秒预检和 50,700 秒整批壁钟；每任务 10 请求、50,000 Joint Tokens、12 工具、900 秒。
API Key/CA 仍从原安全环境读取，不输出、不生成或更换凭据。

## Local and Remote Environment Work

启动时工作区干净，Run 不存在；既有持久转发控制检查通过，未新建隧道。
双 Worker 的只读 SSH 身份、权重、进程/监听归属与 CA 检查通过；两个认证 GET 均 HTTP 200，
严格 TLS 验证通过，HTTP 客户端和只读 SSH/专属 relay 均释放。
SSH 耗时 50.407157 / 18.073523 秒，GET 0.403166 / 0.390414 秒。
vLLM UNKNOWN 按工程规则接受；`research_dataset_eligible=false` 始终保持。
没有远端服务启停、GPU 修改、Worker Failover 或自动重试。

## Execution Outcome

- Source：**26/48**；模板 13；余下 22 个任务未执行。
- 独立主 CP CONTINUE：**25**；冻结 Verifier 通过 0、失败 25。
- 第 26 任务在 Source 捕获后、CONTINUE 前触发授权 UTC 门禁，y_continue=null。
- CP：**65**，其中主 CP 26、参考 CONTINUE 后缀 CP 39；不是 65 个独立任务。
- 64 个 CP 的原后缀标签为 0，一个为 null；64 个 0 只来自 **25 个独立结果**。
- 22 次 CONTINUE 终止于 final_answer，3 次为正常预算耗尽；Verifier 结果原样保留。
- 原始 0/25 冻结 Verifier 通过率仅为该协议下的观测值，**不作为模型语义能力结论**，原因见下。

| Domain | 计划 | Source attempts | 独立 C | CP |
|---|---:|---:|---:|---:|
| api_workflow | 12 | 0 | 0 | 0 |
| calculation_logic | 12 | 2 | 1 | 3 |
| data_analysis | 12 | 12 | 12 | 28 |
| file_retrieval | 12 | 12 | 12 | 34 |

| FaultType | 计划 | 已尝试任务 | 实际注入事件 |
|---|---:|---:|---:|
| F0_NO_FAULT | 15 | 10 | 0 |
| F1_TIMEOUT | 7 | 4 | 4 |
| F2_API_503 | 7 | 4 | 4 |
| F3_INVALID_ARGUMENT | 7 | 4 | 0 |
| F4_STALE_OBSERVATION | 1 | 0 | 0 |
| F5_REPEATED_ACTION | 8 | 4 | 4 |
| F6_PARTIAL_FAILURE | 3 | 0 | 0 |

F1/F2/F5 各触发 4 次；F3 的四个目标调用未被自然路径选中，不重分配或替换任务。
API 未进入，因此 F4/F6 没有真实覆盖，不能声称完成四领域或 F0–F6 的真实验收。
另有 DataAnalysisError、FileNotFoundError、TaskDefinitionError 等公开自然工具错误，保留原始记录。
CP 步数为 step 1=26、step 2=5、step 3=25、step 4=7、step 5=2，15 个 CP 有公开工具错误。
采样只使用已发生的公开证据，未用 Verifier/隐藏故障挑选状态。

## Stop Condition: Authorization UTC Window

任务 `iexp_logic_two_conversion_reconcile_002` 的错误：
`LiveAdmissionDenied: approval_expired_or_not_yet_valid`。
单调任务壁钟仅 **1.950095870 秒**，不是 900 秒任务时限耗尽；Source 发生一次真实请求，
本地 Probe 完成后在进入 CONTINUE 时被拒绝。没有模型 CONTINUE 请求。

该任务记录：

| 事件 | UTC |
|---|---|
| Provider request started | 2026-12-06T10:15:27.432444+00:00 |
| Provider response received | 2026-12-06T10:15:29.014220+00:00 |
| Capture completed | 2026-12-06T10:15:25.386204+00:00 |

Capture UTC 比刚收到的响应早 3.628016 秒，而 capture 单调耗时为正。
全批另有五条 Provider 记录 UTC 响应结束早于开始、同时单调 latency 为正。
**UTC 回退已直接观测**，与授权绝对时间窗口拒绝一致。
精确签发/检查 UTC 未持久化，无法逐字重放那个边界比较，因此不伪造精确分支或签发时间。
`AuthorizationSession.check` 仍按 issued_at ≤ UTC_now < expires_at 检查；本轮没有绕过或放宽它。

父批失败、Quota stopped 后按冻结入口停止，保留该任务删失，未重试或继续第 27 任务。
CLI 在 Collector 返回部分结果后正常退出 **0**；实验 Gate 以 JSON 的
BLOCKED_OR_PARTIAL 为准，不能把 Shell 0 当作 PASS。

## Additional Finding: Final-answer Type Contract Conflict

离线检查实际安装的 `smolagents.models.get_tool_json_schema`：

| 层次 | final_answer.answer 类型 |
|---|---|
| 公开 FinalAnswerTool.inputs | any |
| SDK 发送的 Function Schema | string |
| 48 个原始任务的 expected.result | native dict / JSON object |
| 22 次实际 final_answer 工具响应 | str（其中可见 JSON 编码文本） |

从原 Agent tool_registry 重建完整 SDK Schema，与 **169/169** 条实际 Wire Audit 的
sdk_tool_schema_hash 一致。不是根据日报摘要猜测；证据来自已保存响应、状态和 Wire Hash。
严格 ExpansionVerifier 的 `result` / `typed_result` 会拒绝字符串与原生对象的不一致。
这至少限制了 22 个终止答案的解释；三项正常预算耗尽单独保留。
不能把这些记录直接描述成 25 次语义求解失败或模型整体 0% 能力。

没有 JSON 解码后改判、重写旧标签、改变 Verifier、工具 Schema、Prompt 或模型参数。
原始 y=0 与原始 SDK 合同都保留；派生质量标记为 **HOLD_OUTPUT_CONTRACT_REVIEW**。
这些记录不合并 Train95、不训练、不作为 Test，不发布新预测或恢复率收益。
原 Fake E2E 验证了链路和失败路径，没有证明一个遵守实际 Wire Schema 的正例可返回原生对象；
后续需要补这个正向验收，不能用已有离线 PASS 掩盖语义合同缺口。

## Checkpoint and Provider Quality

- 65 个本地零发送 Restore Probe、390 项六 Hash 检查通过，工具游标/故障/Runtime 恢复一致。
- 25 次独立 CONTINUE 六 Hash、首次输入、Source/Checkpoint 不变和 ReplayGuard 检查通过。
- 64 个已发生的下一模型输入匹配；删失 CP 没有下一真实请求，保持缺证与 null。
- 每 CP 原 18 特征使用累计 Source+CONTINUE 前缀，先于未来标签冻结；不修改采样规则。
- 169 条真实 Provider Response、169 Parsing Outcome、169 Wire 记录匹配，Usage 完整、HTTP 200、
  served model 均为 Qwen/Qwen3-8B，全部 LiveHTTPTransport，Run 中没有 Mock/Fixture 结果。
- UTC 不能作为唯一因果排序依据；步数、累计模型请求截止、实际输入 Hash 和单调耗时证据保留。
  这不把时钟问题改成新的通过结论。

## Cost and Budget Analysis

| 指标 | 实际观测 |
|---|---:|
| 模型请求 | 169 |
| Prompt Tokens | 397,027 |
| Completion Tokens | 8,033 |
| Joint Tokens | 405,060 |
| 工具尝试 | 144 |
| Session HTTP backend/provider 秒合计 | 300.940164539 |
| Task 单调壁钟秒合计 | 338.898246683 |
| 最长单任务秒 | 28.238159061 |
| SSH / Models GET | 2 / 2 |

Source 使用 26 请求、50,655 Joint Tokens；CONTINUE 使用 143 请求、354,405 Joint Tokens。
Provider Response 的 SDK latency 合计约 316.658513 秒，与 Session backend 计时范围不同，分别保留。
没有把 UTC 首尾差当作完整单调批次壁钟，错误分支没有输出该指标。

前 25 任务结算实际消耗，第 26 个失败任务保留完整最坏预留。
累计账本因此计 178 请求、453,492 Joint Tokens、
155 工具尝试，与实际观测分开；均未超原始上限。
保留的最坏额度不等于实际生成，也不构成继续旧授权的权限。

## Applicability, Rescue/Harm and Next Proposal

原脚本按公开错误/重复/较晚步数，最多每任务一 CP、每模板两 CP，提出 26 个原始候选：
26 CONTINUE、26 REPLAN、8 安全只读 RETRY 选项，共 60 个拟议分支。
另 18 候选没有安全 RETRY 选项；没有为了数量放宽 committed/unknown 写安全门禁。
最后一个 Source-only 删失 CP 没有已观测 CONTINUE 标签，明确保留该区别。

原剩余预算推导的上限为 468 模型请求、2,735,146 Joint Tokens、
588 工具、53756.522662 秒。这是**独立、未批准的后续方案**，
不是对本批预算加额；Source 任务预算及本批硬上限均未修改。

候选及预算状态为 PROPOSED_NOT_APPROVED_NOT_EXECUTABLE_COMPATIBILITY_REVIEW_REQUIRED。
输出合同或时间来源修订后必须重新核验适用性、身份/输入合同与预算，不能直接执行该旧提案。
本轮无 RETRY/REPLAN，Rescue/Harm、效用收益及配对置信区间均为 N/A，不能写成 0 或收益。
26 Source / 13 模板仍是聚类单位，不能把 65 CP 当作独立样本；同任务/模板所有分支同组。

## Resources, Authorization and Preservation

51 个 Source/C 模型客户端、65 个 Probe 客户端均按所有权关闭；26 个任务释放收据均通过。
两个 SSH 预检进程及其专属 relay 回收，两个 GET 连接池关闭。
独立通信修复的持久 Master 是批次外既有资源，未被停掉；本轮没有新建或重启通信资源。

生产 Nonce 从 31 到 60：新父授权、Run、Preflight 三项和 26 个任务授权；旧记录全保留。
父批 failed=true、closed=false 保持原样；25 个任务结算，最后一个失败，禁止隐式 Resume。
旧 001 的 16 文件、旧 B2 的 411+77 文件、原扩充 481 文件及所有冻结依赖 SHA 匹配。
本批 3162 文件、6 份 Manifest、
6312 项成员检查通过；分析不回写原 Run。
没有重复旧 95 特征/语义审计或 96 Restore 审计，没有使用 Validation/Test 标签设计样本。

## Artifacts and Tests

- 原始 Run：`runs/phase2_exploratory_collection/exploratory_expansion48_20261206_002/`。
- 独立审计：`runs/phase2_exploratory_execution_audit/exploratory_expansion48_20261206_002/`。
- 机器结果：`docs/phase2/audits/exploratory_expansion48_20261206_002_results.json`。
- 独立候选提案：`docs/phase2/audits/exploratory_expansion48_20261206_002_intervention_proposal.json`。
- 所有 Raw Provider、轨迹、CP、Feature、SDK 答案和私有数据库均留在忽略的 runs。

唯一真实执行命令：

```bash
.venv/bin/python -u scripts/run_exploratory_trajectory_collection.py \
  --mode live \
  --output runs/phase2_exploratory_collection/exploratory_expansion48_20261206_002 \
  --run-id exploratory_expansion48_20261206_002 \
  --approval-reference USER_CONFIRMED_EXPLORATORY_EXPANSION48_V2_20261206_02 \
  --confirm-live-batch
```

停批后的操作均为本地证据分析，没有追加 SSH、HTTP 或模型请求。
私有 `test_partial_evidence.py` 经网络禁用审计包装器执行，**8 passed / 0 failed / 0 skipped**：
原始与冻结文件、48 状态清单、实际与预留预算、65 Probe、UTC 回退、实际 SDK Schema、
候选未授权及资源/真实传输分别检查。compileall、diff、敏感信息检查见交付收据。
仅文档/结果交付，不修改冻结生产逻辑。
交付检查确认 666 个原跟踪文件中 663 个未变化，只有 README、复现和简历文档为预期修改；
6 个交付文件敏感信息扫描 0 命中，原始 3162 文件在分析后再次逐项匹配。

## Minimal Next-stage Review — Not Executed

1. 时间：审查稳定 UTC 与单调时间的授权时间源，保留原有效期、900 秒预算与 fail-closed，
   增加签发/校验 UTC、单调基准与拒绝子原因审计；不得简单关掉 UTC 检查或延长有效期。
2. 输出：让实际 Wire 的 final-answer 合同支持任务要求的原生 JSON，和公开 any 意图一致。
   保持原 Verifier、任务、领域工具和模型参数；不在 Verifier 前静默解码历史字符串。
3. 离线正例必须遵守实际 SDK Wire Schema，经真实生产序列化入口验证能返回原生对象并通过
   原 Verifier；再覆盖字符串错误、正常预算耗尽、时钟回退/快进、过期、Nonce 和隔离恢复。
4. 这是需要版本化复核的合同/授权兼容修订，不是本轮自动实施许可。
   冻结新实现并确认后才可新实验，旧批次和标签永久保留。

## Status: BLOCKED_OR_PARTIAL

真实多点状态和完整工程证据已采得，但 48 任务没有完成；授权时钟异常停批，
输出合同冲突进一步限制原失败标签解释。无新风险模型训练或恢复率提升结论。

## Git Commit

执行代码为上述 bbf05a7（生产实现与 b431a98 相同）；报告交付 Commit/Push 由最终回复记录。
