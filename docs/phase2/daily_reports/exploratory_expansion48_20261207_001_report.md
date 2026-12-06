# Exploratory expansion48 v3 — full real collection report

日期：2026-12-07（Asia/Shanghai）。Run：`exploratory_expansion48_20261207_001`。
**生产 Runner Gate: PASS；研究数据发布：HOLD，research_dataset_eligible=false。**

## 执行摘要

48/48 次真实 Source 已执行，24 个模板、四领域各 12、两 Worker 各 24。
保存 113 个真实 CP：48 个主 CP、65 个共享自然后缀 CP。
48 次独立主 CP CONTINUE 已启动；45 次完成 Verifier，成功 **0**、失败 **45**，
另 **3 次 Safety Veto** 不赋 y，不计为普通失败。未执行 RETRY/REPLAN。

300 次真实模型请求、663,906 Joint Tokens、252 次工具尝试，全批 629.218 秒。
工程链路运行结束，不再停在连接或授权时间问题；这些结果不能写成任务成功或恢复率提升。

## 授权与冻结基线

用户在交付 v3 修复、说明需新批次授权后，指令为：**“继续之前未完成的任务”**。
本轮将该指令记录为相同 48 任务范围的新版整批执行指令，引用
`USER_DIRECTED_EXPLORATORY_EXPANSION48_V3_20261207_01`。
该引用由执行方定位本次用户指令，不声称用户另行提供了签名授权或完整新表单。
原始指令、范围推导和硬预算在新的私有审计目录执行前保存。

执行 Commit：`53b078e8a5150c34014707cc9000f3a8d71eea2a`，开始时 main 工作区干净。
Manifest：`53a16666fce7d19b5e34d0a185972061d6a1be36d7f12c6d2073e683bb75b12f`。
匹配的 v3 离线收据为 PASS（392 项既有验收）；本轮未重复这 392 项。

新 Cohort `exploratory_expansion48_v3` 使用原保存 TaskSpec、Train Split、Prompt、
Fault Fixture、Verifier、Worker 绑定和原预算。没有修改生产代码或冻结文件。
旧 v2 两批 Run、旧授权、旧标签全部保留，不续接旧 Session，不复用旧结果。
本轮有新的 Run、父批次授权及持久 Nonce，不是自动网络重试。

## 本地和远端工作

本地核对凭据环境变量存在、CA 可读，未输出或生成 Key；磁盘可用约 929 GiB。
原有 127.0.0.1:8000/8001 监听进程的 PID、start ticks、socket inode 与所有权匹配。
未新建隧道，既有持久通信 Master 在批次结束后仍按相同身份保留。

使用正式冻结 CLI 单次启动，内部复用持久准入、Source/C Runner、Checkpoint v2、
Restore、SafetyGuard、ReplayGuard、原 ExpansionVerifier；没有外部循环绕过准入。

两次只读 SSH 身份/权重检查均成功，随后两个认证 GET 均 HTTP 200、TLS 验证通过。
Worker 0 / 1 分别核实在物理 GPU 0 / 2；这是已有项目 Worker，本轮没有部署或占卡。
容器身份和模型 Qwen/Qwen3-8B 均通过。vLLM runtime 仍 UNKNOWN，沿用已批准的
Engineering/Exploratory 降级规则，未提升研究资格。

未启动、停止或重启服务，未修改 GPU、模型配置、远端文件或任务计划。

## 采集与质量

| 指标 | 实际 |
|---|---:|
| Source attempts / 预注册范围 | 48 / 48 |
| 任务簇 / 模板簇 | 48 / 24 |
| 主 CP / 共享后缀 CP | 48 / 65 |
| 独立 CONTINUE 启动 | 48 |
| 完成 Verifier / 成功 / 失败 | 45 / 0 / 45 |
| 无标签 Safety Veto | 3 |
| 公开错误 CP | 38 |
| Restore 本地探针 / 六 Hash 检查 | 113 / 678 |
| 探针实际模型发送 | 0 |
| Provider / Parsing / Wire 记录 | 300 / 300 / 300 |
| 实际 SDK Wire Schema Hash 匹配 | 300 / 300 |

45 条完成 Verifier 的链路具备六 Hash、精确首次输入、ReplayGuard、Source 状态不变与
Checkpoint 不变的完整终止证据。3 条 Safety Veto 没有完整 Verifier/Source 末态比对收据，
不能把它们计作 3 条完成验证的失败标签；所有 113 CP 的本地 Restore 探针均通过。
原始缺失或 null 记录不补造成通过。

CP 位于 Agent step 1/2/3/4/5 的数量分别为 **48/11/44/8/2**。
四种触发标签计数为 first_eligible 48、fixed_tool_batch 44、first_public_tool_error 30、
first_repeat_or_no_progress 31；同一 CP 可以有多个触发标签，不能把标签数当 CP 数。
113 个状态不等于 113 个独立样本；同 Task/Template 和共享后缀保持分组。
旧 v2 的 26 次 Source 与本轮任务存在重复，不能相加成 74 个独立任务。

## 领域、故障与执行阶段

| Domain | Source | CP | 有效 C 标签 | C 成功 | Safety Veto |
|---|---:|---:|---:|---:|---:|
| data_analysis | 12 | 28 | 12 | 0 | 0 |
| file_retrieval | 12 | 34 | 12 | 0 | 0 |
| calculation_logic | 12 | 24 | 12 | 0 | 0 |
| api_workflow | 12 | 27 | 9 | 0 | 3 |

| 故障分配 | 计划/执行 Source | 实际触发事件 |
|---|---:|---:|
| F0 | 15 | 0（对照） |
| F1 Timeout | 7 | 7 |
| F2 HTTP 503 | 7 | 7 |
| F3 Invalid Argument | 7 | 3 |
| F4 Stale Observation | 1 | 0 |
| F5 可见 No-progress | 8 | 8 |
| F6 Partial Failure | 3 | 3 |

F6 实际触发中 committed、not_committed、unknown 各 1；内部状态仅用于审计/安全，
未进入模型 Prompt 或公开采样特征。
F3 未在全部计划任务触发，F4 没有触发，不能声称全部 F0–F6 均获得实际故障覆盖。
本轮没有补跑、换任务或重标故障来凑数。

观察到 NoProgressFailure、InjectedTimeoutError、ServiceUnavailable、InvalidArgument、
PartialFailure、UnsafeExpression 等公开工具错误。原事件计数保留在机器可读报告；
注入事件、工具错误日志和独立任务是不同计数单位。

## CONTINUE 失败与最终答案合同

严格原 Verifier 的描述性结果为 **0/45**，不把 3 个 Veto 纳入分母。
终止构成为 37 次 final_answer、8 次 budget_exhaustion、3 次 Safety Veto。

37 次最终工具答案：**36 次 str，1 次 dict**。
唯一原生对象案例 `iexp_api_order_dependency_readback_001` 也未通过原结果比较。
8 次预算耗尽均用满原 10 次模型请求，Joint Tokens 仍低于每任务 50,000；
正常保留为任务失败，不增加请求额度；Veto 保持 null。

与旧 v2 不同，本轮 300 条实际 Wire Tools Hash 均匹配新 JSON-any profile；
并已真实收到一个原生对象，说明 SDK 的 string 强制限制已解除。
因此不能再把全部失败归为旧 SDK 类型转换，也不能声称该修复保证真实模型正确求解。
36 个字符串直接违反这些任务的原生 JSON 输出约定，不做 json.loads 后改判。

实际保存的 Agent 系统 Prompt 含 `{"answer": "insert your final answer here"}` 字符串示例；
目标 Prompt 要求 native JSON，而当前 public any / wire 无类型约束也允许字符串。
示例可能影响输出，这是待验证解释，不是已证实因果。
仅凭客户端 Provider 响应不能进一步区分模型生成习惯与服务端工具解析的影响。

本批没有成功类，失败又被格式问题主导，**不适合直接训练具有区分度的风险模型**。
不把 0/45 外推为 Qwen 推理能力、不作正式 Test、不混入旧 Train95。

## 授权时钟真实证据

48 个新任务均完成，未触发旧授权 UTC-window 异常。
2064 条时钟检查记录中，有 2 组相邻 raw UTC 倒序，但 effective UTC 全程不下降。
1612 条 raw UTC 低于单调投影，最小差约 -0.842159 秒；这些是采样条数，
不是 1612 次独立时钟回退事件。issued_at、expires_at 与桥接时间逐任务保留。
原 900 秒任务和 50,700 秒整批期限未放宽，没有宣称系统 UTC 同步已修好。

## 请求、Token、工具和延迟

| 资源 | 实际 | 原上限 |
|---|---:|---:|
| 模型请求 | 300 | 480 |
| Prompt Tokens | 651,485 | 2,400,000（受 Joint cap 约束） |
| Completion Tokens | 12,421 | 491,520（受 Joint cap 约束） |
| Joint Tokens | 663,906 | 2,400,000 |
| 工具尝试 | 252 | 576 |
| SSH / GET | 2 / 2 | 50 / 50 |
| 整批壁钟 | 629.218 秒 | 50,700 秒 |

Source：48 请求、85,394 Joint Tokens；C：252 请求、578,512 Joint Tokens。
Wire Provider wall 451.487 秒，SDK latency 累计 481.383 秒，任务单调壁钟合计 518.937 秒；
不同计时边界不混用，也不使用 UTC 时间差替代耗时。
单任务最大为 10 请求、31,076 Joint Tokens、9 工具尝试、28.803 秒，均在原上限内。
Quota 按实际完整结算；父 Session 完成 48、closed=true、failed=false。

生产 Nonce Ledger 60→111，新增 51（父/Run/预检 3、任务 48），历史 60 条全部保留。
旧授权没有复用，批次关闭后不可再续接。

## 资源释放与完整性

96 个 Source/C 模型池、113 个探针池已关闭；2 次 SSH 已回收，所属 Windows 代理释放，
2 个 GET 客户端关闭。零自动重试、零 Worker Failover、零远端服务修改。
既有跨批次通信隧道保留，未误杀外部进程。

5317 个原始文件，6 个 Manifest、10,526 次成员 SHA-256/size 检查全部通过。
旧两份扩充 Run 的 3178 个文件、历史 B2 的 488 个文件、原任务目录的 481 个文件
核对不变。历史原始标签、Checkpoint、训练 release 未修改。

## 下一轮干预候选与独立预算

冻结质量报告按公开错误→重复→较晚 step 选取，每任务至多一个 CP、每模板至多两个，
不读取 C 标签/Verifier Outcome 选样。原计划生成 **48 候选、24 模板**：
C 48、REPLAN 48、满足公开适用性与当前安全门禁的 RETRY 12，共 108 个拟议分支。
全体 CP 的 Retry 公共适用/安全条数各为 14，不等于 14 个独立候选。

根据每 CP 原剩余预算逐动作累加，上界为 853 请求、4,977,354 Joint Tokens、
1069 工具、96,809.757 秒分支顺序壁钟。该数值是独立未来方案，**不在本批授权内**，
不含尚未设计的预检和整批调度开销，不能冒充可执行全批预算。

机器可读候选明确 `PROPOSED_NOT_APPROVED_NOT_EXECUTABLE_PROFILE_REVIEW_REQUIRED`。
三动作 Adapter 尚未接入同一新版 native JSON profile；不能直接启动或用 Python 计划替代模型。
当前 48 候选是工程候选，尚未证明能修复哪些失败，也不称为已验证的高效用样本。

下一步建议先离线冻结一个最小输出合同修订（例如明确最终答案工具的对象要求，并同步
公共/Wire Schema），再做一个单独授权的真实正例 Gate；不建议立刻再跑整批或 108 分支。
该建议会涉及工具输入合同，需用户审核，本轮未实施、未改变 Prompt 或 Schema。

Rescue/Harm 均 **不适用（null）**：本轮没有干预配对，不报告为 0。

## Commands and Tests

真实 CLI 只启动一次；日志、PID/进程组、起止时间及退出码保存在独立审计目录。

```bash
.venv/bin/python scripts/run_exploratory_trajectory_collection.py --mode live \
  --output runs/phase2_exploratory_collection/exploratory_expansion48_20261207_001 \
  --run-id exploratory_expansion48_20261207_001 \
  --approval-reference USER_DIRECTED_EXPLORATORY_EXPANSION48_V3_20261207_01 \
  --confirm-live-batch
```

CLI exit=0；Gate 以实际 results.json / Session 为准，不能仅凭 Shell 状态。
本轮没有修改生产代码，新增 8 项只读证据验收：**8 passed，0 failed，0 skipped**。
测试网络审计开启，无额外实验请求；仅被阻止的库初始化探测，不是真实连接。

```bash
.venv/bin/python runs/phase2_exploratory_execution_audit/exploratory_expansion48_20261207_001/audit_results.py
.venv/bin/python runs/phase2_exploratory_execution_audit/exploratory_expansion48_20261207_001/finalize_audit.py
OFFLINE_RECEIPT=runs/phase2_exploratory_execution_audit/exploratory_expansion48_20261207_001/evidence_tests.json \
.venv/bin/python runs/phase2_exploratory_execution_audit/exploratory_expansion48_20261207_001/offline_tests.py \
  runs/phase2_exploratory_execution_audit/exploratory_expansion48_20261207_001/test_live_batch_evidence.py \
  -q --tb=short --basetemp=runs/phase2_exploratory_execution_audit/exploratory_expansion48_20261207_001/pytest_evidence
.venv/bin/python -m compileall -q src scripts tests
git diff --check
```

## 文件、研究边界与 Git

原始证据留在忽略的 `runs/phase2_exploratory_collection/exploratory_expansion48_20261207_001/`。
独立审计脚本、最终汇总、测试收据留在 `runs/phase2_exploratory_execution_audit/` 同名目录。
Git 仅交付本日报、脱敏 results/proposal、README、复现指南和简历事实更新。
当前 Batch 用 frozen commit 53b078e 执行；本次文档提交 SHA 与 Push 由最终消息提供。

本轮未使用 Validation/Test 标签；历史 Day1 意外读取 Validation 汇总的披露继续保留，
不声称 Validation 从未访问。没有重跑 Train95 OOF、特征审计、96 CP 审计或模型训练。
新增 Cohort 独立保存，后续所有 CP 和动作都须按 Task/Template 分组，不越过独立评估边界。
完成后停止，等待下一阶段审核。
