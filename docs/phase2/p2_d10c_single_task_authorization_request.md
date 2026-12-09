# P2-D10-C — Prospective Single-Task Authorization Request

日期：2026-12-09，Asia/Shanghai。

**PROPOSED_NOT_APPROVED_NOT_EXECUTABLE**。本申请未获批准，未创建真实 Run，未领取 Nonce。
离线状态为 `D10C_OFFLINE_INTEGRATION_PASS_AWAITING_SINGLE_TASK_APPROVAL`。
vLLM UNKNOWN，`research_dataset_eligible=false`。

## 1. 需要单独批准的范围

仅一个全新 Train/Data 实例 `d10c_data_twostage_threshold_total_001`：

- worker-0，Qwen/Qwen3-8B，固定原模型版本/生成参数，不切换 Worker。
- 一次 Source attempt，最多一个主 Checkpoint。
- 同 CP 的 CONTINUE、Original REPLAN、EPR，各独立 Restore 一次。
- seed=20261209，固定顺序 CONTINUE → EPR → REPLAN。
- EPR 一次候选，最多五次受控只读工具和一次原 final_answer；没有纠正请求或 fallback。
- 最多两次只读 SSH（一次完整身份准备如确有必要、一次轻量挑战刷新）、一次认证 GET /v1/models。
- 不创建新隧道；既有通信路径不可用即停止，不在本授权下修建通信环境。
- 单独完整审计，保留原始产物、异常链、预算与本次资源清理证据。

不包含备用实例、第二 Source、重试、其他 Worker、RETRY、批量实验、训练或服务/GPU 操作。

## 2. 冻结绑定

分支：`exp/p2-d10c-epr-integration`。
代码冻结 Commit：`0a40a146d6c27499e1739f38721a0325d1231c54`。

Manifest：[p2_d10c_single_task_manifest.json](audits/p2_d10c_single_task_manifest.json)。
其**文件字节** SHA-256：

`220242d0ee52a01133a0e96c70a7b483537a156e56456344ede2f1a3632d5b9d`

最终交付 HEAD 是包含本申请及上述 Manifest 的最终文档提交，其完整 SHA 在交付回复给出。
用户新批准记录必须明确填写该完整 HEAD；执行时必须与 `git rev-parse HEAD` 相同，工作区干净。
不得仅批准代码 Commit、分支名或短 SHA；也不得在同一 Commit 文件中编造自引用的最终 SHA。
机器静态校验 `validate_approval_bindings` 同时核对最终 HEAD、代码 Commit、Manifest 文件 SHA、
Task/Run/Worker/Actions/TaskSpec/预算；静态匹配不构成生产许可、不领取 Nonce。

| 合同 | SHA-256 |
|---|---|
| TaskSpec | `3f9c7034a1a2b6a569db16a99f79aca6632c62244d0f278a2c9e8cd0e5e877ba` |
| Fixture | `64e3766c0d1d8f30b24d42eca679f74e751af9b1ddffeee1d671df5d85a410ad` |
| Answer Contract | `8919b2c944915ae511cd139f350e64d511abde673c4c928ee2e7560f04cf0743` |
| PublicTaskView | `14bca2510a043e9798e7c01f32a26c118fcd5268872cce6eb1824598da1e9256` |
| 原 EPR Schema 文件 | `6ce41e924f207581248a9f0dd949a5f07012f0830bd5f64547774572164b1618` |
| 候选基础 Schema canonical hash | `53f73b3335f04cfa8e7dcbfd47b5e83f4c12918a386833f489b2b47ce48a8309` |
| 基础工具/原 final_answer Wire Schema | `de1ce8e6d584441c1bc4f7a27e4a32b315ee4feeb5efd0c7498b86b791e68b3f` |
| Source 公开目标文本 | `90a7332c2b7eac699ae48decf5469fd40abbeaedc0ca3e45be0a52918536966f` |
| Original REPLAN Prompt | `ae0514bb6eb2811e130a74c49d0b5a9ece5fb722551219b54a75bb67398d4b0e` |
| EPR Candidate Prompt | `8b154e52e34ee637ed2e49789e39672ec0363cbbe84357a76f25291271044081` |
| EPR Final Answer 指令 | `3680e86b5b8b9013a1f0b34a998485ac82cbde5456936a338a04c319427a4b34` |
| 原 ExpansionVerifier 文件 | `d8dea47734f0fc5bc80ce09154a47da859e3b891969022fe05e35253d2bd3cea` |

未来真实 CP ID、CP Hash、Source Prefix、六 Hash、双账本 Hash 和上下文绑定后的候选
Wire Schema Hash 保持 null。只能从获批的一次 Source 和其公开 Context 生成并落盘后继续。
不把 Fake CP 或旧 Run 的 Hash 伪装成未来证据。

## 3. 任务、故障和采样

模板 `iexp_data_twostage_threshold_total`，确定性新参数 n=48600。
公开要求同时保留 region north 与 value >= 97200，返回 totals/counts 两个按 region 索引的对象。
选择标准是受支持且可执行 Data 形式中较多的公开硬义务（四项），不是挑最容易成功的任务。
实例与旧 D9 48 实例、D10-B 已分析实例均不相同；模板已见，不能作为独立未知模板评估。

使用原只读故障注入器：首次 read_csv 的一次 503。故障配置为 evaluator-only，
模型只读实际公开错误；若合法替代路径未触发故障，不追补、不改任务、不重新执行。

采样版本 `d10c-first-public-unfinished-v1`：第一自然决策边界，已有至少一次公开
Observation/Error、仍有已知未完成硬义务、尚未终止、状态可恢复、无基础设施故障。
不为了获得异常或成功恢复而推迟采样；公开异常与部分证据只作当时状态记录。
没有合格 CP 则 NO_ELIGIBLE_CHECKPOINT，结束本次候选，不生成任务失败标签。

## 4. 共同预算和父上限

所有分支采用原配置 `remote_model_continue_v2_2.yaml`：seed=20261118、temperature=0、
max_tokens=1024、enable_thinking=false；不修改旧配置。
模型/Schema/任务权限一致，额外 Candidate Tool 仅是 EPR 动作的声明，不能执行业务操作。

| 维度 | 原 v2 Checkpoint 上限（不改） | Source 子上限 | Source + 每分支共同外层上限 |
|---|---:|---:|---:|
| Model Requests | 10 | 3 | 9 |
| Joint Tokens | 50,000 | 27,648 | 50,000 |
| Tool Attempts | 12 | 3 | 8 |
| Agent Steps | 10 | 3 | 10 |
| Wall Seconds | 900 | 90 | 300 |

EPR 候选和最终答案各预留 1 请求、9,216 Joint Tokens、1 步、30 秒；执行最多五次工具。
预留是共享额度内的预留，不能当作已经消耗，也不能在 Restore 后补给。
无法同时容纳规划、受控执行和最终答案的计划为 BLOCKED_BUDGET，不提高限额。

父批次最大预算：**19 模型请求、118,432 Joint Tokens、20 工具、26 步、900 秒任务墙钟**。
Source 计一次，各分支独立继承 Source 后累计预算。

- Source 请求 s>=1：s + 2×(9−s) + 2 <= 19。
- Joint <= 2×50,000 + 2×9,216 − SourceTokens <= 118,432。
- Source 工具 t>=1：t + 2×(8−t) + 5 <= 20。
- Source 步数 a>=1：a + 2×(10−a) + 7 <= 26。
- 三分支共享同等 Source 后剩余墙钟，合计不超过 3×300=900 秒。

这些是硬上界，非预计实际成本或完成保证。Fake Provider 的虚拟 Usage 不用于预测真实消耗。
每次请求保守预留 9,216；原 Harness 的 context/Token 检查继续保留。
规划、解析、账本、验证、执行和清理的时间必须在父墙钟中检查；不得只累计 Provider Latency。
Usage 缺失记 null、保留未知用量预留并停止，而不是按 0 继续。

## 5. 真实准入和预检要求

本轮未连接远端，实际环境为 UNKNOWN。本申请不宣称只需改一个 live 标志即可执行。
现有离线 CLI 不接受 live；Context/Planner/Executor 的低层通用接口不授予授权。
未来执行必须在既有受信任入口中登记新单任务、EPR 动作和动态 Schema，取得独立父 Session、
新持久 Nonce、有限授权和受控模型客户端，并保留全部原有身份/预算/Wire/Restore 检查。
禁止把旧 D8/D9 Session、CONTINUE 许可或一个自填审批 JSON 当作 EPR 许可。
若该绑定不能在冻结代码和既有接口上完成，必须在连接前 BLOCKED；
有必要新增生产准入代码时，先离线验收、重新冻结并更新申请，不能用本授权执行不同代码。

拟申请身份预检：最多 2 SSH、1 GET、0 Completion；独立预检上限 **14,550 秒**。
仅 worker-0，严格 SSH 主机/专用密钥和 TLS CA/hostname，禁止密码回退与自动重试。
使用 `separated_identity_time_evidence_v2` 验证 boot/PID/start/monotonic/UTC interval/Nonce；
V1 不自动升级。模型 ID、权重、Tokenizer、进程启动参数等必须匹配可信基线。
实际 Python/vLLM/CUDA/驱动版本无法证明时 UNKNOWN，不能从本轮离线配置假定当前服务身份。

最多一次必要的完整身份准备（14,400 秒）加轻量刷新（120 秒）和 GET（30 秒）；
若需要更新权重证明，最多只读 **16,381,550,382 bytes**，不下载、不修改模型。
可信新鲜证明可按原门禁复用，不能为了省预检跳过缺失身份。
该读取可能受共享磁盘负载影响，预算不是完成时长承诺；失败立即停止，不再扫描第二次。
预检与任务总硬墙钟最多 15,450 秒，拟申请授权有效期 18,000 秒，过期不续用。

vLLM 版本 UNKNOWN 仅可按既定 Engineering 降级；身份、权重或 TLS 本身不可验证仍拒绝。
研究资格保持 false；不重启/安装/升级服务，不抢占 GPU，不创建远端文件或目录。

如既有只读 SSH 连接组件本次新建了本地 Windows TCP 代理，仅在**PID 与 UTC 启动时间
同时匹配本次 ownership receipt** 时允许释放。所有权无法证明时停止并报告，不按端口或名称杀进程。
不清理旧隧道、用户进程、其他批次资源或远端 Worker。

## 6. 输出、停止和结果边界

拟用唯一 Run：`p2_d10c_prospective_single_20261209_001`。
私有目录：`runs/phase2_p2_d10c_prospective/p2_d10c_prospective_single_20261209_001/`，目前不存在。
新授权引用须以 `USER_CONFIRMED_P2_D10C_SINGLE_TASK` 开始；新 Nonce 只在批准后由持久准入领取。

身份、TLS、授权、状态 Hash、预算重置、审计完整性或资源释放异常立即停止并保存证据。
EPR 非 ACCEPT 记录其原决定，不执行受控工具、不第二次规划、不改成 CONTINUE。
普通最终 Verifier 失败保留原 y，不解码改判，不覆盖旧 Run 或复用旧授权。

结束后逐分支比较原 Verifier、公开违反（可判定时）、请求/Joint/工具/步骤/恢复延迟；
EPR 另报生成、五类决定、弃权、滚动执行及全部规划/验证开销。
不可把三分支算三个独立任务，不把一个任务当总体提升证据，不训练风险模型。
报告、原始 Manifest、全过程 Hash/Provider Audit 和本次资源释放收据均保留。

本申请等待用户单独明确批准；当前没有任何真实执行权限。
