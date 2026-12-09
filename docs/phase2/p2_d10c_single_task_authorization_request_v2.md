# P2-D10-C4 — Single-Task Authorization Request v2

日期：2026-12-09，Asia/Shanghai。

**PROPOSED_NOT_APPROVED_NOT_EXECUTABLE**。尚未获得真实执行授权。
本次 C4 实现任务仅允许离线开发，不能代替以下单任务批准。
旧 Manifest/旧 HEAD/旧授权与 Nonce 均不得复用。

## 1. 审核对象

分支 `exp/p2-d10c-epr-integration`。

- 代码冻结 Commit：`c7a8672aa5e8b3514ede3aed9fc5acd5922ed156`。
- 新 Manifest：[p2_d10c_single_task_manifest_v2.json](audits/p2_d10c_single_task_manifest_v2.json)。
- Manifest **文件字节** SHA-256：`d7ab3bbd9b01cd79d5faf949067e003adbe486dd597a2319fcd9a98c2e9137f0`。
- 最终完整 HEAD：交付回复所列、包含本申请和新版收据的文档提交。
  新批准必须复制该完整 HEAD；执行时与干净工作区的实际 HEAD 相同。
  不在同一 Commit 中伪造自引用 SHA，不将代码 Commit 单独视为最终文档 HEAD。

原 Manifest SHA `220242d0ee52a01133a0e96c70a7b483537a156e56456344ede2f1a3632d5b9d`
只作历史引用，不是本次新文件的 SHA。

| 冻结合同 | SHA-256 |
|---|---|
| TaskSpec | `3f9c7034a1a2b6a569db16a99f79aca6632c62244d0f278a2c9e8cd0e5e877ba` |
| Fixture | `64e3766c0d1d8f30b24d42eca679f74e751af9b1ddffeee1d671df5d85a410ad` |
| Answer Contract | `8919b2c944915ae511cd139f350e64d511abde673c4c928ee2e7560f04cf0743` |
| PublicTaskView | `14bca2510a043e9798e7c01f32a26c118fcd5268872cce6eb1824598da1e9256` |
| 原 EPR Schema 文件 | `6ce41e924f207581248a9f0dd949a5f07012f0830bd5f64547774572164b1618` |
| Candidate 基础 Schema | `53f73b3335f04cfa8e7dcbfd47b5e83f4c12918a386833f489b2b47ce48a8309` |
| 基础 Tool/FinalAnswer Wire Schema | `de1ce8e6d584441c1bc4f7a27e4a32b315ee4feeb5efd0c7498b86b791e68b3f` |
| Source Goal | `90a7332c2b7eac699ae48decf5469fd40abbeaedc0ca3e45be0a52918536966f` |
| Original REPLAN Prompt | `ae0514bb6eb2811e130a74c49d0b5a9ece5fb722551219b54a75bb67398d4b0e` |
| EPR Candidate Prompt | `8b154e52e34ee637ed2e49789e39672ec0363cbbe84357a76f25291271044081` |
| EPR Final Answer Prompt | `3680e86b5b8b9013a1f0b34a998485ac82cbde5456936a338a04c319427a4b34` |
| 原 ExpansionVerifier | `d8dea47734f0fc5bc80ce09154a47da859e3b891969022fe05e35253d2bd3cea` |
| Budget | `8a7ed2186a1a7ea4e5449f718dd0ab4ed80868e391c1195391fc65054ee67d4a` |

Generation Config Hash：`355df2b53c6d53dc947fa5132a01a85dacb09b60d25e2104634b81ff774992bf`。
模型 Qwen/Qwen3-8B，worker-0，seed=20261118，temperature=0，Completion max=1024，thinking=false。
不替换模型、修改参数、扩大工具权限或切换 Worker。

## 2. 一次性真实范围

仅 Task `d10c_data_twostage_threshold_total_001`（Train/Data Analysis，新实例、已见模板）。
公开要求 region north 与 value >= 97200 双条件筛选，输出 totals/counts。
沿用原 TaskSpec/Fixture/Answer Contract/Verifier，不使用隐藏答案或 reference_steps 生成模型输入。

一次 Source，最多一个主 CP，各独立 Restore 一次 CONTINUE、Original REPLAN、EPR。
固定 seed=20261209，执行顺序 C → EPR → RP，三个分支独立 Agent/Client/Session/Runtime/工具/workspace/SQLite。
EPR 只允许一次候选、零纠正、至多一次 Final Answer、最多五次受控只读工具。
拒绝/未知/需刷新/预算不足不会回退到其他动作，不自动再生成计划。

采样规则 `d10c-first-public-unfinished-v1`：第一个已经出现公开 Observation/Error、
仍有已知未完成硬义务、尚未终止、可完整恢复且无基础设施故障的自然边界。
没有合格 CP 就结束，不第二次 Source、不备用任务、不选择未来成功或可 Rescue 的状态。
原只读 F2 注入器在首次 read_csv 配一次 503；若合法替代工具未触发，不追补故障。

未来 CP ID/Hash、六 Hash、Source Prefix、双账本和真实动态 Schema Hash 仍为 null。
预留 slot 名只是命名合同；捕获后才能记录实际证据。
实际动态 Schema 来自本次 Restore 的公开 Context，在候选发送前落盘并与真实 Wire 对比。
禁止用本轮 Fixture 的 Hash 代替真实动态 Hash。

## 3. 硬预算

| 项目 | 父任务上限 |
|---|---:|
| Model Requests | 19 |
| Joint Tokens | 118,432 |
| Tool Attempts | 20 |
| Agent Steps | 26 |
| 完整任务墙钟（含本地编排/恢复/规划/验证/清理） | 900 秒 |

原 v2 快照预算不改。Source+各分支共同外层上限为 9请求/50,000 Joint/8工具/10步/300秒；
Source 子上限为 3请求/27,648 Joint/3工具/3步/90秒。
各分支继承相同 Source 后剩余额度，不转移其他分支未用预算，不为 EPR 规划另加额度。
EPR Candidate/Final 各预留一请求、9,216 Joint Tokens 和一步；执行阶段最多五个工具。
Source 实际成本只算一次，所有阶段分别预留、结算、记录实际成本和未知用量。

该父上界来自 C4 现有路径：s>=1 时请求 s+2×(9−s)+2<=19；
Joint<=2×50,000+2×9,216−SourceTokens<=118,432；
t>=1 时工具 t+2×(8−t)+5<=20；a>=1 时步骤 a+2×(10−a)+7<=26。
不承诺全部分支能完成；预算不足或 Usage 不可证明即按原规则停止/删失，不扩大额度。

## 4. 只读预检与资源影响

最多两次只读 SSH（prepare/refresh）、一次认证 GET `/v1/models`、零生成；仅 worker-0。
不创建新隧道，不重试，不恢复通信环境，不修改远端目录、配置、GPU 或 vLLM。

完整身份准备最多一次，权重最多只读 16,381,550,382 bytes。
预检最多 14,550 秒，分为 prepare 14,400、refresh 120、GET 30；任务另有 900 秒，
总父墙钟最多 15,450 秒，Grant 有效期最多 18,000 秒。额度不是 I/O 性能或完成时间承诺。
源代码与原完整权重 Hash 规则保留，繁忙/过期/不可核验就停止，不重复扫描或扩大授权。

SSH 用原专用密钥、严格 known_hosts、BatchMode、禁止密码回退和历史转发。
TLS 保留 CA/hostname/peer 检查，trust_env=False，零重试。
必须通过 boot/PID/start、monotonic、UTC interval/uncertainty、challenge nonce、
权重、Tokenizer、模型和 Worker 的 `separated_identity_time_evidence_v2` 检查。
原 V1 不升级；未知身份、模型、权重或 TLS 不能以 vLLM UNKNOWN 降级替代。
vLLM 软件版本仍 UNKNOWN 时只允许工程探索，研究资格保持 false。

仅可释放本次 SSH 新建且 PID 与 UTC process-start 都匹配 ownership receipt 的本地 Windows TCP 代理。
无法证明归属就停止并报告；不清理旧隧道、他人进程或远端 Worker。

## 5. 可信确认与正式入口

沿用既有可信本地账户模式，非独立签名。它不抵抗本地账户主动运行恶意 Python/篡改代码或回滚自身存储。
一次 JSON、`approved=true` 或 CLI 的 live 标志都不能发放许可。
可信交互宿主必须先收到用户的新批准消息，核对实际原文与事件引用，
由原用户确认模块生成绑定 Scope 的内存见证，再调用 C4 受控入口。
本申请不要求用户配置新的独立签名密钥，也不假称拥有独立 Operator 证明。

入口：`risk_agent_epr.live.runner.execute_live`。
可信宿主可用 `grant_from_trusted_user_event` 构造完整 Grant 与见证；
该构造步骤本身不领取 Nonce、创建 Session 或发送请求。
`open_live_parent` 在完整 HEAD/Manifest/所有合同/代码 blobs/验收/确认验证后，
才使用原生产 NonceLedger 与 DurableQuota 建立父/子 Session 和唯一 Run。
一次批准消费后不能靠新 nonce、旧 Session、换 output 目录或重新启动进程自动重做。

建议的新引用（尚未批准）：`USER_CONFIRMED_P2_D10C4_SINGLE_TASK_20261209_01`。
用户的新消息应以“批准执行 P2-D10-C4”开头，并明确包含上述新 Manifest SHA、交付回复的完整最终 HEAD 和新引用。
只提供旧的实现任务、旧 SHA 或未绑定的“批准”不构成本次 Gate 授权。

## 6. 输出和停止

拟用唯一 Run：`p2_d10c4_prospective_single_20261209_001`。
私有目录：`runs/phase2_p2_d10c_prospective/p2_d10c4_prospective_single_20261209_001/`，本阶段未创建。

完成后保留所有 Source/分支轨迹、六 Hash、输入/Schema/Prompt/预算 Hash、Provider/Usage、
原 Verifier、配对结果和清理证据。公开数据仅脱敏汇总；不训练、不宣称单任务总体收益。
身份/授权/预算重置/数据完整性/资源释放严重异常立即停批，未知成本不记为 0。
已验证的普通任务失败、EPR 拒绝或弃权独立保留，不事后修复答案或改标签。

真实预检尚未执行，当前服务器状态 UNKNOWN；离线准入 PASS 不代表当前远端已就绪。
完成本申请交付后停止，等待用户单独批准。没有任何自动真实执行权限。
