# P2-D8 Preflight Audit — Offline Design

2026-12-08，Asia/Shanghai。实际开始 HEAD：`02a811a718a2de77a37f93c785ab543f25319cf3`，分支 main，开始时 `git status --short` 为空。已阅读 AGENTS.md、PROJECT_GUIDE.md、README.md、最近 legacy 日报 day_14 及当前 Phase2 相关报告。当前阶段为 D7 正例之后的 D8 设计；前置真实证据只证明单任务 CONTINUE，不能自动当作新四域三动作准入。

**设计状态：CONDITIONAL PASS；真实执行状态：BLOCKED_FOR_LIVE_EXECUTION。** 七份交付物均为提案；机器配置 `PROPOSED_NOT_APPROVED_NOT_EXECUTABLE`，无 run_id、无执行入口，研究资格 false。没有启动 12 CP Pilot。

## 实际检查范围和证据定位

本轮只读取本地仓库、已保存报告及少量原始身份元数据；不重新执行历史恢复/特征/失败审计。使用既有机器结果，不修改任何历史 Run 或标签。

| 证据 | 本地文件 | 当前结论 |
| --- | --- | --- |
| D7 完整报告 | `docs/phase2/daily_reports/p2_d7_separated_single_positive_20261207_001_report.md` | 单一 F0 data 真实正例 |
| D7 机器结果 | `docs/phase2/audits/p2_d7_separated_single_positive_20261207_001_results.json` | 5 请求、13,680 Joint、4 工具、原 Verifier 9/9，研究资格 false |
| B2 报告/机器结果 | `docs/phase2/daily_reports/p2_d6_b2_retry_20261205_01_report.md` 和 `docs/phase2/audits/p2_d6_b2_retry_20261205_01_results.json` | 12 CP、8 模板簇、27 分支；C/RP 各 11/12、R 3/3，Rescue/Harm 各 0；98 请求、242,303 Joint、74 工具 |
| 新 48 采集结果 | `docs/phase2/audits/exploratory_expansion48_20261207_001_results.json` | 48 attempts、48 主 CP、65 共享后缀；45 失败、3 Veto；300 请求、663,906 Joint |
| 既有质量归因 | `docs/phase2/audits/p2_d7_failure_taxonomy.json` | 36 类型合同、1 Schema、8 请求次数耗尽、3 Veto；未重新解释成推理失败 |
| 24 模板公开合同 | `configs/answer_contracts_v1.json`、`docs/phase2/audits/p2_d7_answer_contract_inventory.json` | 四域各 6；该目录审计证明全部 object 根类型；动态键类型约束继续保留 |
| 旧候选故障协议 | `configs/formal_intervention_expansion_v1.yaml`、`docs/phase2/formal_intervention_expansion_manifest_v1.json` | 旧 48 分配/预算和审批边界未改；新 D8 另建版本 |

B2 的三个 RETRY 案例只有两个模板簇、都是安全 API；平均少 1,847.67 Tokens 是工程观测，不是恢复率提升。零 discordance 没有功效保证。旧 48 的主 CP 全在 step 1，不能从 65 共享后缀伪造独立对照；旧 8 个满 10 请求但未满 50,000 Tokens 的失败独立保留 MODEL_REQUEST_LIMIT_EXHAUSTION。

Day1 Validation 汇总误读披露保留，不能声称从未访问过 Validation。本轮没有打开 Validation/Test 标签来选任务、特征、阈值或超参数。

## 从当前实现核实的复用边界

| 实现 | 核实内容 | D8 尚缺 |
| --- | --- | --- |
| `benchmark/intervention_expansion_generator.py` / saved-case loader | 原 24 模板和旧 48 离线保存链路存在；生成器固定旧 Manifest、seed%100 | 新 003/004/005 实例显式 n 绑定、真实数据查重、合法性与 Hash 验收，不能直接重跑旧生成入口 |
| `collection/formal_faults.py` / `faults/schema.py` / `faults/operations.py` | 四域 F1/F2/F3、只读 F5 第一调用；F4/F6 的受限 API 计划 | 新实例 F3 合法修正和 F4 初始陈旧行的 Fake E2E，assigned 不等于 realized |
| `intervention/model_backed_actions.py:public_retry_target` | 最近单一真实失败调用，仅公开 Timeout/503，原参数和唯一调用身份 | 真实新 CP 的数量 UNKNOWN；不把 F6 not_committed 算作公开适用 |
| `model_backed_safety.py` / `faults/safety.py` | 独立内部安全门禁，幂等写和 committed/unknown 的保守保护 | 新 D8 Session 不能绕过既有 SafetyGuard/ReplayGuard |
| `intervention/model_backed_runner.py` | 独立恢复、六 Hash、输入差异合同、Qwen resume 到终止、原 Verifier | 当前生产候选准入仍绑定旧批次，不接收 D8 新 ID；不得临时循环绕过 |
| `intervention/runner.py` / `scenarios.py` | legacy 参考计划路径会使用 reference_steps | 明确排除该路径，不能拿它代替真实 Qwen REPLAN |
| D7 typed answer 和 separated identity | 动态 JSON 类型合同离线存在，单域 CONTINUE 真实通过；完整 Hash+即时 metadata 刷新存在 | 四域三动作 typed Schema、D8 新主 CP、子账本、批次授权及身份 epoch 复用尚未接线验收 |

六 Hash 沿用现有 `agent_state_hash`、`environment_state_hash`、`runtime_state_hash`、`identity_config_hash`、`next_model_input_hash`、`combined_state_hash`；本轮没有生成新 CP 或更改这些定义。当前代码保留，未增加新 Runner、网络客户端或连接框架。

## vLLM UNKNOWN 的本地证据和最小核验提案

读取 D7 原始私有 `runs/phase2_p2_d7_separated_live/p2_d7_separated_single_positive_20261207_001/full_preparation_receipt.json` 的 **document.metadata.vllm_version_audit**，只提取无密钥的软件审计字段：

```json
{"status":"UNKNOWN","version":"UNKNOWN","reason":"METADATA_MATCH_COUNT_NOT_ONE","match_count":2}
```

该历史记录猜测的环境为 `/root/miniconda3/envs/risk-agent-vllm`。`scripts/collect_worker1_identity.py:inspect_vllm_metadata` 从 executable 的父目录猜测环境，遍历 `lib/python*/site-packages/vllm-*.dist-info/METADATA`，只有恰好一个候选、Version 非空、mtime/ctime 早于进程启动才输出版本。因此这里的直接原因是**两个候选导致歧义**，不是已确认包损坏、模型错误或服务不可用。

两份文件的具体路径、各自版本、实际被运行进程加载的代码版本没有保存，均为 UNKNOWN。worker-0 该历史进程启动时间为 `2026-12-02T07:47:08+00:00`；不把过去身份当当前身份。worker-1 当前具体歧义原因 UNKNOWN；不从 worker-0 外推。仅运行一个新 Python 导入 vllm 所显示的版本，也不能证明已有 Worker 启动时加载的版本。

后续最小方案（**另需授权，本轮不执行**）：一次只读 SSH Remote Command、20 秒、无 GET/TLS/权重/GPU 操作，按原所有权身份核对两个 Worker 的 PID、UTC 启动时间/start ticks、exe 和脱敏启动来源；列出这两个环境中实际 METADATA 候选的 Name/Version、文件 Hash、mtime/ctime 与发行 RECORD/安装来源，结合既有启动记录或不可变代码清单进行唯一绑定。禁止输出带 api-key 的原始命令行、进程环境或凭据。若实际路径/加载关系仍不能唯一证明，继续 UNKNOWN，不任选“最新版本”，不删除文件、不重启、不下载、不重新扫描权重。

该额外软件元数据探针不包含在 Pilot/扩展请求授权中。执行它的代码和证据仍需离线验收。即使唯一核实版本，也须另行审核实例/协议/授权和研究资格；不能因此追认旧数据。当前所有新计划仍 `research_dataset_eligible=false`。

## 候选任务、顺序和预算审查结果

12 个推荐具体任务见 [protocol](p2_d8_experiment_protocol_v1.md#推荐-pilot-的-12-个具体实例)，机器 ID/参数/顺序/Worker 见 [Manifest](audits/p2_d8_task_cohort_manifest_v1.json)。两个 Cohort 新 ID 共 60 个、种子/n 不重复，与旧 001/002 身份不交叉；这是设计身份去重，不是已经生成数据的内容去重。

Pilot 每域 3、两 Worker 各 6，12 个不同模板；扩展每域 12、两 Worker 各 24，24 个模板各两实例。每个扩展模板的两实例在同一 CV fold、分配不同 Worker；每折留出每域一个完整模板。六种动作顺序 Pilot 各两次，扩展每领域各两次。NA/Veto 跳过后可能不再平衡，必须报告实际顺序。

| 范围 | Source | 最多分支槽 | 模型请求硬上限 | Joint Tokens | 工具尝试 | Agent 合计秒 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Pilot | 12 | 36 | 336 | 1,800,000 | 408 | 32,400 |
| 扩展（另批） | 48 | 144 | 1,344 | 7,200,000 | 1,632 | 129,600 |

每 CP Source 至少 1 请求和 1 工具后才捕获；每动作继承相同 B−s，物理 Source 仅一次，因此三动作合计最多 28 请求、150,000 Joint、34 工具。Source 未产生 CP 时最多消耗 Source 子上限，仍在最坏父上限内。Joint 无可证明的正下界，未从历史平均消耗虚减授权。Prompt 上限等于 Joint 上限、Completion 上限请求数×1024，都是各自边际上界，不能相加为新 Joint 预算。

只有计划 Timeout/503 候选适用、其余确实 NA 的条件情景：Pilot 27 分支、255 请求/1,350,000 Joint/309 工具；扩展 113 分支、1,065 请求/5,650,000 Joint/1,291 工具。实际 RETRY **UNKNOWN**（候选 3/17），这些不是经验“预计消耗”。硬预算保留所有 CP 三分支可能性，不按隐藏分配限制公开适用。

新身份 epoch 和 CP 控制提案见 [预算](../../configs/p2_d8_budget_plan_v1.yaml)：Pilot SSH14/GET12、完整只读校验约32.76GB、整批18小时；扩展 SSH56/GET48、约131.05GB、整批72小时，十进制 GB。每 epoch 6 CP，收据过期立即停，不自动额外扫描/重连。D7 单次完整校验实测约231秒不能保证共享服务器未来耗时；这些是硬上限，不是要求占满或完成保证。没有启动任何远程进程。

## 离线验证与证据保护

只新增设计生成脚本、设计静态测试和七份提案；生产 `src/`、原工具、Verifier、历史 Run、预算配置均不变。无需重复全仓真实 Runner/历史恢复测试。

实际命令：

```bash
.venv/bin/python scripts/design_p2_d8.py
.venv/bin/python runs/phase2_p2_d8_design/p2_d8_design_20261208_001/offline_tests.py -q tests/test_p2_d8_design.py
.venv/bin/python -m compileall -q scripts/design_p2_d8.py tests/test_p2_d8_design.py
.venv/bin/python scripts/design_p2_d8.py --check
git diff --check
```

结果：**23 collected、23 passed、0 failed、0 skipped**，compileall 和 diff check 通过。测试由本地私有 audit hook 禁止 socket 网络事件和子进程；阻止尝试列表为空，成功外部操作 0。测试还自行禁止 socket connect/getaddrinfo 和 Popen。未安装依赖、未请求网络。Schema 的静态条件/来源检查通过；本环境没有 jsonschema 包，未声称完成独立 Draft2020-12 引擎或生产导出接线验证，后续接线验收须覆盖。

检查覆盖：60 新身份互斥、四域/F0–F6 分配、目标工具实际域/源文件 Hash、F6 三模式、RETRY 不扩大、独立模板折、随机动作排列、预排 Worker epoch、独立预算推导与可行路径上界、Source 最低预留、NA/Veto/censor/null 和 budget 子类、公开特征禁用字段、所有输出不可执行，以及原 D7 冻结依赖未漂移。没有使用新真实结果作测试期望。

本轮私有设计证据目录：`runs/phase2_p2_d8_design/p2_d8_design_20261208_001/`，仅 baseline、离线测试收据和文件保护检查，不是实验 Run。开始记录 729 个原有受版本控制文件的 SHA-256；完成时全部匹配。读取历史机器结果和 Manifest 自身 Hash，不重新扫描所有历史 CP/原始产物，不宣称重做其历史完整性审计。生成文件间 Hash 由 `--check` 验证；最终 Git 提交绑定报告，避免循环 Hash。

## 风险、未解决项和启动决定

1. 新 TaskSpec 尚未生成：实例可解性、F3 替代合法参数、F4 陈旧行、实际触发率、typed Wire Schema 仍未验收。现有已验收的是旧 48，不可移花接木。
2. D8 新采样/公平子账本/批次授权/6CP 身份收据复用尚未生产集成；当前单 CP/旧 B2 入口不能直接启动。
3. 晚一点的 CP 可保留更少预算，Source 3 请求预留与合法多工具批次边界必须共同测试；预算耗尽是可预期结果，不通过加预算隐藏。
4. RETRY 预计候选少且可能被多调用 batch、安全或替代工具路径减少；F6 可能被保守安全门禁拒绝，不能为了配对整齐放行。
5. 四域和故障是设计分层而非部署基率；模板曾用于工程调试。24 簇/最多48CP、可能零 discordance，模型和显著性均可能不可估计。
6. 共享服务器负载/I/O、身份新鲜度、成本未知导致删失或停批；不重启服务、不借新 epoch 自动重试。
7. vLLM 当前 UNKNOWN、所有 research_dataset_eligible=false。未证明的当前服务器/GPU/软件身份统一 UNKNOWN。

**启动决定：目前不具备启动 Pilot 的完整条件。** 下一步应先审核本提案，再单独完成新实例和生产准入的离线验收，生成具体代码/数据/Manifest Hash 的 Pilot 一次性授权申请。不得把本次设计验收当真实实验批准。12 CP 通过后，48 扩展仍需独立批准。

## Git 与本轮资源统计

开始工作区干净；交付只含本任务新文件，无用户旧修改。原有729文件、历史标签、Verifier、Checkpoint v2、原故障适配器和冻结预算保持原样。敏感信息检查和最终交付 Hash 记录在私有 `delivery_checks.json`；不上传私有证据目录、原始轨迹、凭据、证书或模型。报告中的最终交付 Commit 以 Git 历史为准，避免自引用 Commit Hash。

本轮实验 SSH/认证 GET/TLS/Qwen/Source/Restore/干预/GPU/vLLM 操作全部 **0**，训练 **0**，Docker 操作 **0**。无隧道、无远程/共享服务创建或清理。没有实际 Pilot 数据或新恢复率结论。

按仓库交付规范在检查通过后仅做本地 Commit；**本轮不 Push**，因为本轮明确限定离线且禁止真实 SSH，现有 GitHub 交付使用 SSH，故本次不使用它。停止等待用户审核，不自动进入真实 Pilot、48扩展或前瞻策略实验。
