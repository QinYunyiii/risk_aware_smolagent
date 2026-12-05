# 下一阶段 Codex Prompt：最小多候选准入接线与身份预检准备

这是 P2-D6 的**待审核下一步指令**；本文件本身不授权真实网络或 B2。
用户明确交办本 Prompt 后，默认只执行下面 A；B/C 仍须分别明确批准。

项目 `/home/three/projects/risk-aware-smolagents`。先读 AGENTS.md、PROJECT_GUIDE.md、README.md，以及：

- `docs/phase2/daily_reports/p2_d6_expanded_pilot_readiness_report.md`
- `docs/phase2/audits/p2_d6_expanded_pilot_readiness_v1.json`
- `configs/p2_d6_b2_execution_plan_v1.yaml`
- `docs/phase2/p2_d6_paired_pilot_protocol_v1.md`
- `docs/phase2/audits/live_experiment_launch/real_pilot_attempt_20261204_002.json`

继承事实：Train95/48模板；18特征/9常量及 v2 无增益已审计，不再重跑。
96 CP 恢复验收、24/48 扩充模板 Fixture、原 Runner/Adapter/InputContract 已验收，不重建。
最近 B1：01 三动作 y=1，11 requests、23225 tokens，1 CP，Rescue/Harm 均 0。
历史旧 NOT_EXECUTED JSON 保持原样；最新真实收据在独立 attempt2 Run。
vllm_version=UNKNOWN、两条 METADATA 匹配；旧 B0/B1 已消费/过期；没有 B2 授权。
不再要求用户建立独立私钥或管理员环境，沿用用户已批准的直接确认方式并披露其信任限制。

## A. 默认只离线：使既有准入能精确承接冻结计划

当前 `run_live_pilot.py` 固定 bindings[0]，validate_b1_caps 固定 01/worker-1/三动作，
LiveGateAuthorization 也仅识别 B0 和单 CP B1。不要用外部循环绕过它们。
仅实现必要的候选/动作/Worker 受限接线和兼容性测试；原 `_run_checkpoint_engine()`、
Restore、Safety、Replay、Verifier、TLS Client、故障类型、Prompt、预算、标签/资格均不变。

要求：

1. 保持旧 B0/B1 和旧收据兼容；扩展入口默认关闭，授权范围只能取固定 Manifest 的 12 个 CP、
   C12/RP12/RT3，RT NA9 不创建真实分支。不能靠 approved=true/CLI 参数绕过聊天授权。
2. 固定原顺序 01→12，每 CP C→RP→RT（适用时），维持源 Worker：
   worker-0=02/03/05/08/10；worker-1=01/04/06/07/09/11/12。
   不能把所有候选搬到 worker-1，不能 Failover。
3. 将固定批次批准、逐 CP 单次 Session、持久 Ledger 防重放、每动作及累计上限绑定最终干净 Commit、
   候选 Manifest、TaskSpec/Verifier/输入合同/生成配置 Hash。不能无限延长旧 3600 秒有效期。
   若需在已批准批次内签发子记录，必须证明每个子范围均被父批准精确覆盖，父/子消耗持久化且不可重做；
   不把自动生成本地记录当成新用户授权。若现机制不能安全表达，报告最小协议缺口并停止。
4. 所有真实分支仍复用 run_live_branch → 原引擎；独立 Restore/六 Hash/输入 Hash/隔离/预算。
   SDK/HTTP 自动重试=0，最多一次控制器 RT，模型自然重复另计。
5. 准备最小只读版本取证计划：现 collector glob 可能跨 python 目录匹配两份 dist-info。
   需要实际 Worker Python 解释器、对应 Python minor/site-packages、实际 vllm 包来源与匹配 METADATA，
   文件时间和 Worker 启动身份的对应证据。只读，不能安装/卸载/删文件/重启/任选版本。
   避免导入触发模型/GPU初始化；若无法证明唯一版本，正式身份仍 BLOCKED。
   不将 UNKNOWN 改为假版本，不把旧权重摘要当当前证明。
6. 若需要对身份采集程序做参数化，只允许准确绑定已存在、可证明归属的 Worker0/1部署收据；
   不搜索/猜测远程路径，不写远程文件，不另造身份框架。先离线审核，B 才能采集。

Fake E2E 必须覆盖两个源 Worker、两动作/三动作候选、9 NA、顺序和 CP/Worker/动作越界拒绝、
旧 nonce 不能重用、过期/额度/清理失败停批、普通任务失败仍配对继续、源数据不变、
Controller RT/模型重复/SDK 重试区分，以及全部累计上限。只能 Fake，不调用真实 Qwen。
运行受影响回归、compileall、diff --check、敏感扫描；不要重复特征/模型比较或 96 CP 全量恢复审计。
交付最小 diff、离线测试、精确预检次数和资源计划、最终 Commit；**A 结束即停**。
按 AGENTS.md 交付 Git，但网络实验次数保持零。

## B. 只有用户另批才允许：一次有界的新鲜服务身份预检

A 通过后先让用户审核：最终 Commit、两个原 Worker 映射、SSH Remote Command 的确切只读范围、
每端点 GET 次数/超时、是否需要触及既有隧道。不能借身份预检获得改 GPU/vLLM 或创建隧道的权限。
原专用密钥、严格 known_hosts、BatchMode、ClearAllForwardings、单次 SSH、零重试；
可在同一获批只读远端命令中核验两台逻辑 Worker，实际次数由用户批准，不自行增发。
GET /v1/models 最多每个必要 Endpoint 一次、30 秒、TLS/hostname 开启、零生成；
前提是用户批准对应请求。API Key 使用既有安全配置，不输出或生成凭据。

核验容器/UID、部署所有权、PID/启动身份、监听归属、7 个冻结权重摘要、Endpoint/CA/peer certificate、
模型/Schema/推理参数及唯一 vLLM 版本。不要执行 GPU 重分配/进程管理。
任何不匹配或失败立即停止、保留原始证据，零重试/Failover。
旧证据即使曾 PASS 也不能替代当前身份。若版本仍 UNKNOWN，正式研究仍不能执行。
B 通过也不自动运行三动作或批次，不重新做已通过的单 CP B1 来“凑前置”。

## C. 只有独立 B2 明确批准且全部准入满足才允许执行

目前只能提交 B2 **候选**，不能宣称“已经可以运行”。实际申请必须列明：

- 工程/探索性历史 Train Pilot 用途，research_dataset_eligible=false；若要正式研究，
  还须严格唯一版本及独立 cohort/资格审核，不能把这 12 个旧 Train CP 改成 Test。
- 最终审核 Commit、候选/计划 Hash、新唯一 Run、新单次授权引用、准确 Worker 和动作顺序。
- 最多 **27 分支、243 模型请求、1,299,770 联合 Tokens、248,832 Completion Tokens、297 工具**。
  Prompt 分量最多 1,299,770，与 Completion 不可相加；分支墙钟上限合计
  **24255.12668404577 秒**，各 CP 更小上限取冻结计划。预检成本另列，不隐含包含在 243 模型请求中。
- 01 是新批准的一次配对重复，旧三动作结果不得复用或覆盖；不能因此把总 CP 数加一。
- 逐 CP 准入有效期/新鲜度及必要刷新次数、何时停下重新授权；不能边跑边延长预算/授权。

执行顺序身份→授权→预算→逐 CP C/RP/RT；每动作独立 Restore，源预算和原输入差异合同保持。
resume(stream=True) 到终止后执行原 Verifier；工具由本地执行，远端仅推理。
普通可信任务失败可继续配对；身份、授权、基础设施、预算审计、安全失效、数据完整性或清理异常立即停批。
不自动重试、不换任务/Worker、不额外 rollout、不启停服务；未完成和 NA/Veto/Censoring 不填 y=0。

数据交付：全部 Provider Response/Usage/Finish Reason/解析与异常链、六 Hash、四类输入 Hash、
TaskSpec/Verifier 绑定、独立路径/inode、逐动作结果/成本/重试来源、原始 Manifest、源不变、Client 关闭。
按同 CP 分别做 RPvsC、RTvsC Rescue/Harm 和成本差；模板聚类，12 CP/8模板，RT仅3 CP/2模板，
不能将 27 分支当独立样本或证明泛化。不自动训练模型、不混入旧 Train/Day9、不启动 48 Source 扩充。

最终分别报告工程 Gate、真实执行状态、研究资格和缺失；完成或异常后停止，等待审核。
