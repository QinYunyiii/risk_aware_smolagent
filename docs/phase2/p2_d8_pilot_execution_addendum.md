# P2-D8 Pilot execution addendum — 2026-12-08

本文件落实用户附件 `01db8c43ee242df5dd0bb8efc16d86317039f5aadf98a82edd01dd255d260467` 的一次性批次授权，引用 `USER_CONFIRMED_P2_D8_PILOT_20261208_01`。本次授权为本地用户明确批准，不冒充独立签名的 Operator attestation。

旧七份 D8 提案保持原样。新执行冻结为 `audits/p2_d8_pilot_manifest.json`，实际执行代码由运行时完整 Git HEAD 和 Manifest SHA 绑定。只使用提案 pilot12 的原 12 个新实例，不运行 extension48。最新指令明确固定 worker-0，故本执行 Manifest 覆盖旧提案的双 Worker 计划；种子、实例 n、故障分配、采样和动作排列保持不变。历史 Worker 分配与结果不回写。

## 接线和冻结

`d8_cases.py` 调用现有模板纯函数并显式传递 n，不用 seed%100；保存全新 TaskSpec/Fault 私有文件并绑定其 Hash。原答案注册表不修改，仅建立实例本地公开 ID→原模板合同映射。无 expected/reference/fault 输入进入 Provider；控制器调用真实 Qwen，参考步骤只在离线可解性测试中执行。

`d8_admission.py` 为父批次、逐任务和逐 Source/动作生成持久一次性 Nonce，复用既有 AuthorizationSession 和 DurableQuota。父批次只允许冻结顺序的 12 个实例，各一次 Source；每个 CP 按冻结排列独立开启三个动作 Session（公开 NA/Veto 的检查也消耗对应动作身份，不可再尝试）。不允许换任务/Worker/动作越界，不提供恢复耗尽授权的入口。

`d8_provider.py` 使用原 LiveProductionAdapter 的审计、TLS 证书绑定、严格目标验证、零 SDK/Agent Retry 和真实资源所有权。D8 只新增该批次的入口和 Source 前缀许可；不能使用该许可绕过恢复后的精确输入合同。每个分支创建独立客户端，结束即关闭。

`d8_runner.py` 的 Source 使用既有 Agent、真实本地工具、SafetyGuard、公开采样器和 CheckpointManager。只在完整 ActionStep 结束后判断首次公开错误/相同操作与 Observation 重复/第三次工具尝试。流式中间 ToolOutput 不能清空边界历史，也不能因请求次数到达上限就从未结算批次中断。

分支复用原 `_run_checkpoint_engine`：原 Restore、六 Hash、Fault/Tool State、ReplayGuard、独立 Workspace/SQLite、公开 RETRY 谓词、SafetyGuard、Qwen REPLAN、resume 到终止及原 Verifier。局部工厂注入 typed final_answer 与原生 candidate 采集，不改变原模块全局函数、原 Verifier 或成功标准。新增明确 D8 生产准入，不通过临时循环调用旧单 CP 授权入口。

## 公平预算及停批

单任务 Source+任一独立分支仍为原始 10 请求、50,000 Joint Tokens、12 工具、10 Agent steps、900 秒。Source 子上限 3/27,648/6/3/180，不能侵占最低预留。每个动作 Runtime 保留同一 Source 的累计消耗，独立子账本记录该动作增量；Source 物理成本只记一次。工具整批先检查，不执行半批再发现预算超限。

父批次不超过 336 请求、1,800,000 Joint、408 工具、32,400 Agent 秒。逐任务预留最坏 28/150,000/34/2,700；未完成/未知成本保留预留，不释放为新尝试。合法 NA/Veto/普通失败不补样。预算、身份、安全绕过、状态污染、泄漏或资源释放严重异常立即停批，原始证据保留。

身份为同 worker-0 的两个预定 epoch，每个绑定 6 个顺序任务 allowlist；每 epoch 一次完整只读权重校验，每任务一次轻量只读身份复核和一次认证 models GET。沿用原完整 Hash+当前 metadata 的明确证据角色，不宣称每次轻量核验都重算权重。准备收据最长 3,600 秒；准入年龄≤600秒，并且剩余有效期≥3,000秒，过期停批，不自动扫描/重连。整批总 wall≤64,800秒。

预检预算：完整准备 2 SSH +轻量刷新 12 SSH +额外软件元数据 1 SSH，合计最多15；认证 GET 最多12；完整权重读取最多32,763,100,764 bytes。额外软件元数据为用户本轮授权的只读版本核验，20秒、零权重读取、零GET，不增加任何 Agent/模型预算，总时间仍在整批墙钟内。

软件核验只读检查当前已拥有的进程、启动/可执行文件、发行元数据候选、已加载共享库路径、模型/Tokenizer小文件Hash和驱动；不导入新 vLLM 来冒充运行进程身份，不重启、不安装、不下载。无法证明实际加载的软件版本时仍为 UNKNOWN，研究资格始终 false。

使用现有经本地 PID/start-ticks/命令/监听 inode 验证的转发，不创建新隧道。只读 SSH 禁用所有转发，BatchMode/严格 known_hosts/原专用密钥/禁止密码回退/ConnectionAttempts=1。SSH 结束若创建 Windows TCP 代理，仅复用原 PID+UTC 启动时间双重匹配清理；旧持久隧道不属于本次新建资源，不清理。

## 标签和交付

Y=1 为原 Verifier 全通过；合法已观察的模型/工具/答案合同/任务/预算失败为0；NA/Veto/基础设施/完整性/未执行为null。请求次数耗尽和 Joint Token 耗尽区分。Source 在 CP 处停下时不运行未来 Verifier来选择样本；若 Source 自行终止，无 CP 的 Source Verifier 只作 Source 结果，不伪造 CONTINUE 标签。

X_t 仅在 CP 截止计算，记录工具/模型前缀、公开错误、重复 Observation、可见无进展、消耗和剩余预算等25字段；baseline_input_tokens 没有固定 tokenizer 的本地计数时明确null。另保留既有18特征及Hash作溯源，不训练。Task/Template ID只用于分组和血缘；内部故障与提交模式只作隔离审计，不进入 X 或 Prompt。

配对表以 CP 为单位，模板为簇；Rescue/Harm 仅在有共同标签的可用对上计算，Source和分支成本分列。报告名义 McNemar 精确p和Holm、模板聚类Bootstrap描述区间，小样本/零discordance不能证明普遍收益。Bootstrap 和模型输入均不读取未来样本来选择当次动作。不训练风险模型，不执行48扩展。
