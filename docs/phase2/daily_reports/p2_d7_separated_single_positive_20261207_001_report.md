# P2-D7 — Two-Phase Single Real Positive Gate

日期：2026-12-07（Asia/Shanghai）。**Status: P2_D7_PASS**。
原入口结果：**VALID_REAL_POSITIVE**。仅为一个 F0 任务的工程正例，
**research_dataset_eligible=false**。

## Objectives / Authorization

用户在两阶段代码、Manifest 与授权申请交付后明确要求“继续实验”，本次创建独立授权
`USER_CONFIRMED_P2_D7_SEPARATED_STAGE3_20261207_01`，绑定当前交付版本与固定两阶段范围。
此前“确认”仅用于离线实施，旧单阶段两次失败授权和 Run 均未复用。

- 执行 Commit：`4ffbed3086ce820eba4f080c6ae80da39c23ac1f`。
- 代码冻结 Commit：`a0a39f3333240350aec2c3332427dbd92527f81d`。
- 批准的两阶段 Manifest SHA-256：
  `df92c5f26acafdd90bdc91c6a29342f6f820b4014ce9f437c755ca1bf64c4996`。
- Task：`iexp_data_crossledger_balance_001`，Template：`iexp_data_crossledger_balance`。
- Worker：worker-0；模型：Qwen/Qwen3-8B；公开 F0，无故障恢复干预。
- Run：`p2_d7_separated_single_positive_20261207_001`。
- 私有原始证据：`runs/phase2_p2_d7_separated_live/p2_d7_separated_single_positive_20261207_001/`。
- 独立授权、监督日志和后处理审计：
  `runs/phase2_p2_d7_separated_authorizations/USER_CONFIRMED_P2_D7_SEPARATED_STAGE3_20261207_01/`。

启动前 HEAD、干净工作区、Manifest、冻结依赖、519 项离线验收收据全部匹配。
既有凭据可读；严格 CA/hostname 校验开启；已有转发 UID/PID/启动 ticks/argv/监听归属通过。
本地可用磁盘约 928.74 GiB。没有下载模型、迁移权重或重建服务。

## Commands / Real Execution

唯一生产入口调用：

```bash
.venv/bin/python scripts/run_p2_d7_separated.py --mode live \
  --approval-reference USER_CONFIRMED_P2_D7_SEPARATED_STAGE3_20261207_01 \
  --approved-repository-commit 4ffbed3086ce820eba4f080c6ae80da39c23ac1f \
  --approved-manifest-sha256 df92c5f26acafdd90bdc91c6a29342f6f820b4014ce9f437c755ca1bf64c4996 \
  --run-id p2_d7_separated_single_positive_20261207_001 \
  --output runs/phase2_p2_d7_separated_live/p2_d7_separated_single_positive_20261207_001 \
  --confirm-full-preparation-and-single-gate
```

stdout/stderr 私有保存。入口正常退出，双阶段父授权和在线 D7 父授权均 closed=true、failed=false。
没有自动重试、任务替换、Worker 切换或额外 rollout。

## Complete Identity Preparation / Online Preflight

完整准备的唯一 SSH 实测 **230.970030 秒**，七个预注册 Hash 输入文件共读取
**16,381,550,382 bytes**，所有 SHA-256 与原可信权重清单一致。
这比旧单阶段 120 秒上限长，但在本次单独批准的 14,400 秒准备上限内。
该字节数专指七个 Hash 输入文件；原 collector 的 /proc、归属、证书和 generation config
等小量身份元数据读取另行保留原逻辑，不称作模型分片重复扫描。

随后只读在线复核 SSH **6.476554 秒**，权重内容读取 **0 bytes**；
全文件路径/链接、device/inode/size/mtime_ns/ctime_ns 快照匹配，Worker/部署/参数/CA/Peer
稳定字段一致。组合证据明确为“先前完整 Hash＋当前元数据/进程复核”，不伪称第二次全量 Hash。

完整校验 observed_at：2026-12-07T14:34:41.578325+00:00；
复核 observed_at：2026-12-07T14:34:48.594254+00:00。
证据有效期仍从完整校验结束计算，未用复核时间续期；准入满足 600 秒新鲜度和任务覆盖要求。

唯一认证 GET 实测 **2.979190 秒**，HTTP **200**，严格 TLS、Peer pin 和模型身份通过，
返回 Qwen/Qwen3-8B；客户端已关闭。本次合计 **2 SSH / 1 GET**。
vLLM 包版本仍 **UNKNOWN**，未提升研究资格。

## Source / Checkpoint / Restore / CONTINUE

Source 一次，在 **step 1 的首个合格公开决策点**停止并捕获一个主 CP：
`cp_79fd11c03931a5728b1db15302559bfab9f84528`。
不要求第二次 Observation，不增加晚期 CP 或共享后缀试验。

独立 Restore 后，Agent / Environment / Runtime / Combined / Identity Config / Next Model Input
六类 Hash 全部匹配。首次实际模型输入 Hash 为
`74f23837a9d0c02ad1bb52f8b7bd2d5cdff29c4967f77234778053ad70ac31f4`，与冻结 CP 合同一致。
原始 Source 环境、CP 文件不变；工具 lineage 完整，ReplayGuard 未检测到重复重放。

真实 `resume(stream=True)` 自然执行至 **final_answer**，并非仅发出下一次模型请求。
Source 使用 1 次模型请求，CONTINUE 使用 4 次；只运行本次独立分支一次。
最终原始 Provider 候选是原生 **dict**，Schema 与调用封装均合法，不做字符串二次解码、
字段修复或类型转换。Source/恢复探针/CONTINUE 的完整 Wire Schema Hash 一致：
`97fe498136474b06ec3e1a23ea82fdbc152f94c6c7c95aa9abd221c6436da5e0`。
原答案合同 Hash 未改变：`a8831ab40a07102baabf6fd9cdeab5583548a8297be281a7a838ca44b77b5e6f`。

## Original Verifier

| 原检查项 | 结果 |
|---|---|
| result | true |
| typed_result | true |
| exact_files | true |
| immutable_file:data/a.csv | true |
| immutable_file:data/b.csv | true |
| exact_inventory | true |
| exact_orders | true |
| idempotency_business_identity | true |
| idempotency_count | true |

原 Verifier **9/9 通过**，`y_continue=1`。没有修改 expected 或 Verifier。
这里只是一个公开 F0 数据分析任务；没有验证 RETRY/REPLAN，也没有 Rescue/Harm 配对。

## Usage / Budget / Latency

| 实际模型请求 | Prompt | Completion | Joint | 审计延迟秒 | finish_reason |
|---|---:|---:|---:|---:|---|
| Source 1 | 2,419 | 22 | 2,441 | 18.717504 | tool_calls |
| CONTINUE 1 | 2,588 | 22 | 2,610 | 1.345108 | tool_calls |
| CONTINUE 2 | 2,726 | 42 | 2,768 | 1.824260 | tool_calls |
| CONTINUE 3 | 2,834 | 42 | 2,876 | 1.510841 | tool_calls |
| CONTINUE 4（final_answer） | 2,943 | 42 | 2,985 | 1.870545 | tool_calls |
| **合计** | **13,510** | **170** | **13,680** | **25.268258** | |

Provider 原始响应、Usage、finish_reason、latency、原始 Hash 全部保留；5 个 Provider 事件、
5 个成功 Parsing Outcome，Usage 完整且与 ChatMessage 计数一致，全部是真实 worker-0 响应。
final_answer 本身是工具调用，所以最后一条 finish_reason=tool_calls 与 Agent 正常终止一致。

业务工具尝试 **4 次**；原共享预算使用 **5/10 请求、13,680/50,000 Tokens、4/12 工具**。
任务顺序壁钟 **25.804117 秒**，CONTINUE 分支约 **6.592672 秒**。
授权账本 `provider_wall_seconds=24.764684` 是传输监督计时；Provider 审计累计延迟
25.268258 秒覆盖 underlying.generate 的 SDK/验证等开销，两者口径不同，不能相加。

| 交接维度 | Source 已用 | CONTINUE 实际剩余 | 最低预留 |
|---|---:|---:|---:|
| 请求 | 1 | 9 | 9 |
| Joint Tokens | 2,441 | 47,559 | 40,784 |
| 工具尝试 | 1 | 11 | 10 |
| 壁钟秒 | 19.006840 | 880.993160 | 720 |

同一个累计任务账本贯穿 Source 和 CONTINUE，**budget_reset=false**。
完整准备耗时没有变成额外任务预算，全部费用在批准的分阶段上限内。

## Resource Release / Evidence Integrity

两次 SSH 均 exit 0、被回收，对应本地 PID 已不存在。两个 Windows TCP 代理均为
OWNED_PROXY_EXITED，无需 Stop-Process；未触碰其他进程。
Provider 两个独立客户端及 GET 客户端全部关闭，cleanup errors=[]。
没有新建隧道、远端写文件、服务重启或 GPU/vLLM 配置修改。
事后仅以本地 /proc 验证原 worker-0 转发仍归属原进程，不把它当作新的远端健康检查。

根 Artifact Manifest 包含 **99 个成员**，另有 prepare、refresh、GET 子 Manifest，
全部成员 SHA-256/长度匹配；层级成员有重叠，不将其加总当独立文件数。
根 Manifest SHA-256：
`a18622eb3c71fd7320609aacd9bf51bcaa1c870fa27426cefebc41b58e7104f2`。
旧单阶段两次失败 Run 根 Manifest 不变，批准的两阶段 Manifest 和生产依赖不变。
后处理仅新增独立本地审计和脱敏报告，不改写已封存 Run。

## Tests / Files Changed / Remaining Work

本次后处理运行本地状态、Token 对账、原始候选类型、合同/Wire、Manifest/历史保护和
资源释放断言，以及 compileall、git diff --check、敏感信息扫描。
本轮未修改生产代码，不重复上轮 519 项测试，也不把其数量当作新增真实验收次数。
新增[机器可读结果](../audits/p2_d7_separated_single_positive_20261207_001_results.json)，
本报告和 README 更新。原始完整证据仅私有保存。

**P2_D7_PASS 仅适用于本次已批准的两阶段工程协议。**
旧单阶段两次失败结论保持 STAGE3_FAILED；本次不证明所有 Domain/Template 都能正确输出，
不证明故障恢复率提高、重复稳定性或共享服务器存储性能已恢复。
vLLM UNKNOWN 时，即使真实正例通过也保持 research_dataset_eligible=false，
不合并旧 Train95、不作为 Test、不自动训练、不自动重跑 48 任务。
本次授权已使用并关闭。后续多领域/故障小规模验收须另行制定和批准。

## Git

实验执行版本固定为 `4ffbed3086ce820eba4f080c6ae80da39c23ac1f`。
本轮只在执行结束后提交脱敏报告和 README，文档提交不改变实际实验 Commit 或证据。
