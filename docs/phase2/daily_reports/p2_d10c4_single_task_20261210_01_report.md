# P2-D10-C4 — Authorized Single-Task Real Gate

日期：2026-12-10，Asia/Shanghai。

## Status: BLOCKED

本次一次性真实执行已经结束。Source 捕获一个 Checkpoint，CONTINUE 与 Original REPLAN 均通过原 Verifier 的 9/9 检查。
EPR 的唯一候选响应被截断，原生 Tool Call 缺失，随后候选错误日志序列化又发生异常；没有执行受控工具或最终答案，没有二元标签。
EPR 完整链路尚未验收通过。原 Runner 返回 `PAIRED_SINGLE_TASK_COMPLETE`，该原始状态保留；本报告的 Gate 判定为 BLOCKED。

没有重试、修改冻结代码、替换任务或扩大到第二次真实实验。研究数据资格继续为 false。

## Objectives / 授权与冻结基线

- 新批准引用：`USER_CONFIRMED_P2_D10C4_SINGLE_TASK_20261210_01`。
- 执行 HEAD：`377f0096c420ef5b4eb62c39bf19a89461ae090d`。
- 代码冻结 Commit：`c7a8672aa5e8b3514ede3aed9fc5acd5922ed156`。
- Manifest v2 文件 SHA-256：`d7ab3bbd9b01cd79d5faf949067e003adbe486dd597a2319fcd9a98c2e9137f0`。
- 分支：`exp/p2-d10c-epr-integration`。
- 唯一 Task：`d10c_data_twostage_threshold_total_001`，worker-0，Qwen/Qwen3-8B。
- 唯一 Run：`p2_d10c4_prospective_single_20261209_001`。名称中的日期来自冻结 Manifest；实际执行日为 2026-12-10。
- 私有原始目录：`runs/phase2_p2_d10c_prospective/p2_d10c4_prospective_single_20261209_001/`。

使用原可信本地账户确认模式，实际新批准消息生成内存见证，再调用
`grant_from_trusted_user_event` → `execute_live`。该模式不是独立 Operator 签名。
reference、nonce 和 run 三项持久 Claim 已只读核验，不能重新使用本次批准。
Manifest 的提案状态保持原样；真实授权记录位于本次 Run 的 `parent_receipt.json`，没有事后改写提案。

## Local Environment Work

启动前工作区干净，完整 HEAD、Manifest、冻结依赖和原离线验收收据一致。
复用已有安全环境加载器，仅在子进程内读取原有凭据；没有输出或复制密钥明文到产物。
凭据文件为当前用户所有、权限 0600；CA 可读、可加载、处于有效期，SHA 与冻结值一致。
本地约有 926 GiB 可用空间；目标 Run 此前不存在。

没有安装依赖、修改模型参数、创建 Tunnel、调用其他任务、运行风险模型训练或进入批量实验。

## Remote Environment Work / Preflight

| 检查 | 真实结果 |
|---|---|
| 完整只读身份准备 | 一次 SSH，退出码 0，81.770 秒 |
| Worker-0 身份刷新 | 一次 SSH，退出码 0，1.751 秒 |
| 认证 GET `/v1/models` | 一次，HTTP 200，0.543 秒 |
| Model ID | Qwen/Qwen3-8B |
| SSH | 原专用公钥、BatchMode、严格 known_hosts、禁止密码回退、清除转发 |
| TLS | CA、hostname、peer 验证通过；未关闭验证 |
| 时间证据 | `separated_identity_time_evidence_v2` 验证通过 |
| 身份 | Container、Worker、PID/start、boot/monotonic/challenge、权重和 Tokenizer 门禁通过 |
| 完整权重读取 | 16,381,550,382 bytes，一次 |
| vLLM 软件包版本 | UNKNOWN |
| 服务上下文窗口 | 8,192 Tokens，来自本次只读元数据 |

没有增加预检请求。软件包版本仍为 UNKNOWN；响应中的版本样式 fingerprint 不替代软件环境身份核验。
`research_dataset_eligible=false`，没有将本次结果合入旧 Train 或其他研究数据。

## Work Completed / Source 与配对分支

Source 一次请求后，自然出现预注册的只读 `read_csv` F2 503。
该错误属于本地任务故障注入；真实 Provider 请求正常返回。
依照 `d10c-first-public-unfinished-v1` 在 step 1 捕获主 Checkpoint：
`cp_601a63b7087b06c8acf7f13e35dacfac2c52d50e`。

按冻结顺序 CONTINUE → EPR → Original REPLAN，各独立 Restore 一次。
三分支六 Hash 一致，首次输入合同通过，继承相同 Source 请求/Token/工具预算；
workspace 和 SQLite inode 互不共享，源 Checkpoint 在分支结束后保持不变。
CONTINUE 首次输入精确匹配基线；两种规划动作各自的输入增量单独绑定。

| 阶段 | 原始状态 | y | 原 Verifier | 请求 | Joint Tokens | 工具尝试 | 阶段墙钟秒 |
|---|---|---:|---|---:|---:|---:|---:|
| Source | CHECKPOINT_CAPTURED | — | 尚未完成任务 | 1 | 2,603 | 1 | 4.366 |
| CONTINUE | VERIFIED | 1 | 9/9 | 5 | 16,774 | 4 | 16.238 |
| EPR | REJECT | null | 未执行 | 1 | 8,192 | 0 | 31.174 |
| Original REPLAN | VERIFIED | 1 | 9/9 | 5 | 17,198 | 4 | 20.483 |
| **合计，Source 只计一次** | | | | **12** | **44,767** | **9** | **72.261** |

阶段墙钟包含各自的本地处理和清理；表中合计是阶段记录之和。
本地 V2 首末单调时钟记录跨度为 156.876 秒，含预检，不作为精确的任务总墙钟。
完整任务 900 秒门禁由冻结父 Runner 检查；精确的独立总墙钟没有单独持久化，机器报告保留 null。

## EPR 真实响应与异常链

直接证据来自保存的 `provider_response_audit.jsonl`、`parsing_outcome_audit.jsonl` 和 EPR 结果：

1. 唯一候选请求正常收到 SDK 可见响应；Usage 完整，Prompt 7,232、Completion 960、Total 8,192。
2. `finish_reason=length`；原生 `message.tool_calls=null`，content 包含未完成的候选工具封装文本。
3. 本次元数据记录服务上下文窗口为 8,192。输入与输出已填满窗口，证据强烈支持候选被上下文上限截断；
   不能仅凭这些证据断言所有 Tool Call 格式问题都由同一个原因造成。
4. `planner.py:83` 因没有唯一原生候选调用而抛出 `ValueError: one_candidate_call_required`。
5. `planner.py:146` 试图对 `response.dict()` 计算 JSON Hash；该对象包含 SDK `ChatCompletion`，
   再抛出 `TypeError: Object of type ChatCompletion is not JSON serializable`，掩盖原始解析异常。
6. 通用异常分支保存原始状态 REJECT、y=null；EPR 专用审计缺少本应记录的 `candidate_parse_failed` 事件。
   独立 Provider Audit 已保存原始 SDK 可见响应及解析失败，相关文件 Hash 完整。

没有从自由文本重建 Tool Call、修补候选、重新生成计划、执行 fallback、追加 Final Answer 或补充预算。
EPR 一次 Candidate、零 Correction、零工具、零 Final Answer；原始状态和缺失标签保留。
这次 REJECT 同时包含响应截断和错误记录缺陷，不能解释为经过 EPR Validator 的有效拒绝，不能编码为任务 y=0。

实际动态 Schema 在候选发送前由本次 Restore 上下文注册。
Candidate Schema Hash：`228c3c494f86dd72e34876074a0263147dc81fba0fda05f34e6c707017b49e2b`；
Wire Schema Hash：`c3e59749c059e893d41808b767cdbd88bf49efaf8a24340e3da5e89ff6c0201d`。
与本次请求记录的 CandidateTool 权威封装一致；没有复用 Mock Schema Hash。

## Budget / 成本审计

父硬上限保持 19 请求、118,432 Joint Tokens、20 工具、26 步、900 秒任务墙钟。
实际 Prompt 42,801、Completion 1,966，Joint 44,767；12 条 Provider 响应 Usage 完整且与 Session 账本一致。
Source 成本只结算一次，预留没有当作实际消耗，分支未复用其他分支的余额，没有重置原快照预算。

另发现一个必须披露的步骤账本差异：
EPR 原生预算账本正确记录一次 planning step，但父阶段收据从 Agent ActionStep memory 推导，记录为 0。
父阶段收据合计 11 步；计入已观测的 EPR planning step 后为 12 步，仍低于 26。
原始两个账本均保留，没有事后改数；该计数接线需要后续离线修复和专项回归。
这次请求、Token、工具消耗不存在相同差异。

## Paired Analysis

- Original REPLAN / CONTINUE：一个有效二元配对，两者均成功；Rescue=0，Harm=0。
- REPLAN 比 CONTINUE 多 424 Joint Tokens；分支记录墙钟多 4.245 秒，请求数和工具尝试相同。
- EPR / CONTINUE：零个有效二元配对，Rescue/Harm 为 null，不补成 0，不宣称成本优势。

一个已见模板的新实例不能支持总体恢复率或泛化收益结论。
本次没有统计显著性检验、风险训练或策略优越性主张。

## Resource Release / 历史保护

两个 SSH Client 均退出并回收；本次 Windows TCP 代理的释放收据包含 PID 和 UTC process-start，
记录 `OWNED_PROXY_EXITED`、released=true、other_processes_touched=false。
Source、三分支和 GET 的客户端均关闭；四个子 Session 正常关闭，无 cleanup_errors。
没有清理旧 Tunnel、其他本地进程或远端 Worker。
远端没有写入、服务管理或 GPU 修改；执行后没有增加远端存活探测请求。

原始 Run 保持 125 个文件，根 Manifest 覆盖 124 个成员；七份 Manifest 全部 SHA-256/size 匹配。
根 Manifest 文件 SHA-256：`ffd81a394ba2622d5cc49765434b3857144909aff964121a152e65fe7e01c51b`。
离线审计前后原始目录每个文件 Hash 一致，历史 Run 和标签没有修改。
本报告和机器结果写入独立的跟踪文档，没有向原始 Run 添加文件或重写 Manifest。

## Commands and Tests / Test Results

启动前复核：

```bash
.venv/bin/python scripts/prepare_p2_d10c4_admission.py --mode validate \
  --code-freeze-commit c7a8672aa5e8b3514ede3aed9fc5acd5922ed156
```

真实执行使用 `/tmp/p2_d10c4_authorized_launch_20261210_01.py` 作为可信交互宿主，
仅调用冻结授权/执行函数；该宿主不修改生产代码，不暴露任务、Worker 或预算覆盖接口。

执行后离线检查使用 `/tmp/p2_d10c4_audit_completed_20261210_01.py`：
**44 项证据断言通过，0 失败**。覆盖授权绑定/持久 Claim、依赖 Hash、Source 与三次 Restore、
输入/Schema、Usage、硬预算、资源释放、七份 Manifest、原始 Run 不变及敏感信息检查。
这是产物审计数量，不是新增模型实验或新增 44 个 pytest 用例。
首次核验脚本对 CandidateTool description 和 NonceLedger 的 Hash 存储格式作了错误假设，
按未改动的权威实现纠正核验脚本后得到上述结果；没有修改生产协议或原始记录。

原离线验收收据为 453 passed，本次仅验证其绑定，没有重跑或将其报成今日新增测试。
Python compileall、git diff --check 与最终文档敏感扫描结果见机器结果及交付回复。

## Known Issues / Remaining Work

1. EPR 候选输入与 Schema 合计较长，在当前 8,192 上下文窗口下未产生完整候选。
   后续只先离线检查上下文/输出预留及可行的压缩方案；不得擅自修改服务或扩大预算。
2. 修复错误路径的 SDK 对象序列化，保留原始 parsing exception，并为真实截断响应增加离线回归。
3. 修复父步骤结算对 EPR planning step 的计数；原 Native 账本、当前 Run 不回写。
4. 原 Verifier lineage 的 `source_task_run_id` 仍是复用引擎的历史字串 `offline_source`。
   新父授权、真实 Source/Provider 轨迹、六 Hash 和本次 Run 提供真实溯源；不将该旧字段解读为 Mock，也不改写它。
5. vLLM 版本继续 UNKNOWN，研究资格 false；没有独立前瞻性研究收益证明。

本次批准已经消费。下一次真实尝试需要先完成离线修复、重新冻结与用户授权；本轮到此停止。

## Files Changed / Git Commit

仅新增本日报和
`docs/phase2/audits/p2_d10c4_single_task_20261210_01_results.json`。
生产代码、配置、原 Verifier、冻结 Manifest 和历史数据不变。

执行 HEAD 保持 `377f0096c420ef5b4eb62c39bf19a89461ae090d`。
真实实验及初次离线审计结束时未创建 Commit 或 Push。
随后用户明确要求推送 GitHub；本次发布仅提交本日报和脱敏机器结果，保留 BLOCKED 状态。
发布前 14 项文档/产物一致性核验通过，compileall、差异空白检查和敏感扫描通过；未重跑真实实验或无关 pytest。
文档发布 Commit 与 Push 结果以 Git 历史和交付回复为准；不将发布 Commit 作为实验执行 HEAD。
