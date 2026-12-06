# Exploratory expansion48 — compatibility v3 repair

日期：2026-12-06（Asia/Shanghai）。**Status: PASS（离线兼容修复）**。
真实 v3 采集尚未执行，未获得新版真实批次授权。

## Objectives

用户指令“帮我解决”，处理 Run `exploratory_expansion48_20261206_002` 披露的
授权时间与 final-answer 实际 Wire Schema 两项问题。开始时 main 工作区干净，
HEAD `06f998c60cdcb3182500ebebf6061e9cd392927b`。
本轮仅本地修复与离线验收，不再次采集，不改历史标签或 Verifier。

## 根因与修复

### 1. 授权时间

历史直接证据为 Provider 响应 UTC 与 Capture UTC 的倒序，且单调耗时为正。
历史精确 issued_at/check UTC 未保存，因此该次失败边界不能逐字重放；本轮不补造它。
原任务使用系统 UTC 签发和检查授权，UTC 回退可能使 now 早于 issued_at。

新增 `AuthorizationClock`，仅用于新版扩充任务 Session：

- 新任务签发时以 timezone-aware UTC / monotonic 建立进程内锚点。
- 以后按单调耗时推进，并接纳更晚的原始 UTC；回退不回拨有效授权时间。
- 向前校时可能提前触发到期，不能延长原授权有效期。
- 原 `issued_at <= effective_now < expires_at` 判断及任务 / 批次单调期限均保留。
- 每次调用 fsync 保存 raw/projected/effective UTC、monotonic、校时差与序号；
  签发另存精确 issued_at、expires_at、grant digest、wall cap。
- 时钟无效、monotonic 回退、日志丢失/截断/写入失败均停止父批次。
- 不调整系统时间，不添加过期容差，不恢复旧 Session，不重置 Nonce。

这解决的是应用授权时间连续性，**不是修好或证明 WSL 系统 UTC 同步正常**。
已有预检身份新鲜度、证书有效期仍独立严格检查；若这些检查失败，应继续停批。
不存在通过该修复绕过未来、过期身份或证书的许可。

### 2. final_answer 类型合同

已安装 SDK 的 `get_tool_json_schema` 会把 FinalAnswerTool 的 any 改为 string。
48 个保存 TaskSpec 的 expected.result 均为原生对象。
历史 Wire Hash 169/169 与该旧 SDK Schema 一致；历史 22 个 final_answer 均为字符串。

新增 **实例级** `final-answer-native-json-v1`：在 SDK 原始序列化结果中，仅移除
final_answer.answer 被错误添加的 string 限制。无 type 的 JSON Schema 值接受任意原生
JSON，符合原公开 any 意图。保留 required answer、描述和其他工具 Schema。

Source、独立 Restore CONTINUE、零发送 Restore 探针都使用相同实例级序列化。
生产 Adapter 在发送前核对实例方法和完整 Wire Tools；旧公共 SDK 和三动作 Runner 不变。
Provider identity 保存 profile，现有 Wire Audit 继续保存实际完整 schema hash。
不对模型输出做 json.loads 补救，不修改严格类型比较，不放宽原 Verifier。

原生对象可被原 Verifier 判成功；编码 JSON 的字符串仍判失败。

## 版本与原合同保护

新增 Cohort `exploratory_expansion48_v3`、config、Manifest、验收收据和 v3 CP ID 命名。
活动生产入口切换到 v3；旧 v2 config、Manifest、收据、Run 和报告均保持原样。
v2 的 32 个冻结依赖可由原始 `b431a98` Git 对象逐一验证；当前源码是 v3，
**不能宣称当前工作树仍满足旧 v2 Manifest**。

新 Manifest SHA-256：
`53a16666fce7d19b5e34d0a185972061d6a1be36d7f12c6d2073e683bb75b12f`。

48 TaskSpec、24 模板、Train Split、公开 Prompt、故障、Verifier、Worker 分配不变。
采样仍是 v2 四类公开触发规则，最多四 CP；只在主 CP 独立 CONTINUE，晚期共享后缀。

每任务仍为 10 请求 / 50,000 Joint Tokens / 12 工具尝试 / 900 秒；
全批仍为 480 请求 / 2,400,000 Joint Tokens / 576 工具、50 SSH / 50 GET、
7500 秒预检、50,700 秒整批上限。模型、温度、Seed、1024 completion、TLS、零重试不变。
新 Manifest 的 cases 和 budget 与 v2 完全相同。

旧授权已消费并停批，不能授权新冻结代码或用新 Run 名自动重试。
旧 CP ID 不能进入新准入分支；新的 Manifest/experiment/CP 命名隔离版本。
原 26/48 Source、65 CP、25 个原始失败标签及 BLOCKED_OR_PARTIAL 不变。

## 本地验收

新增 19 项兼容专项，相关既有回归 373 项，**392 个不同测试通过，0 失败、0 跳过**。
起初测试辅助 run_id 含大写，被既有合法 ID 检查正确拒绝；改为小写后专项全部通过。
该问题仅在新增测试辅助代码，未放松标识符规则。

覆盖：UTC 回退、前跳、900 秒到期、独立 wall cap、monotonic 回退/非有限值、
naive UTC、审计文件删除/截断/不可写、不得重建旧时钟证据、Nonce 重放、批次预算、
Source→Restore→CONTINUE 的六秒 UTC 回退、旧 CP 越界、Wire 方法篡改零发送、
原生 JSON 与字符串的严格正负例、其他工具 Schema 不变、未知 SDK 合同 fail-closed。

完整 48 任务 TypedAnswerOracle E2E：

| 项目 | 离线实际值 |
|---|---:|
| Source / 独立 CONTINUE | 48 / 48 |
| 模板 / Domain / FaultType | 24 / 4 / 7 |
| CP（含共享后缀） | 139 |
| 原生对象 final_answer | 48 |
| 原 Verifier 通过 / 失败 | 45 / 3 |
| 资源释放 | 全部通过 |
| 真实 Qwen 请求 | 0 |

正例 Oracle 是测试代码，终止答案显式来自已保存 expected，用于验证原 Verifier 正例路径；
工具序列复用原公开工程 Fixture。不把 expected、reference_steps 或隐藏故障写进生产 Prompt。
不能把 45/48 写成真实模型成功率。三个 API 故障场景的失败保留，不修改门禁来凑全部通过。
原 PublicTrajectoryFixture 的 48 任务回归也通过，失败答案仍作为正常工程结果保留。
六 Hash、精确首次输入、ReplayGuard、原状态不变与资源释放均随 E2E 验证。

测试通过的生产代码未再修改；最终冻结额外绑定了四份专项测试源码，并重新检查
Manifest、生产 plan 和历史完整性。机器可读验收记录见
`docs/phase2/audits/exploratory_trajectory_offline_acceptance_v3.json`。

### 实际命令

所有 pytest 通过私有 `offline_tests.py` 运行，审计钩子拒绝 socket connect/getaddrinfo/
bind/sendto 与未许可子进程，只允许本地只读 Git 等明确白名单操作。
私有目录：`runs/phase2_exploratory_compatibility/offline_repair_20261206_001/`。

```bash
# 下列 OFFLINE_RECEIPT 均指定私有目录中的独立 JSON；不复用 pytest basetemp。
.venv/bin/python runs/phase2_exploratory_compatibility/offline_repair_20261206_001/offline_tests.py tests/test_exploratory_compatibility.py -q --tb=short
# 15 项；此时后四项尚未加入。随后独立执行新增四项，各 2 passed：
.venv/bin/python runs/phase2_exploratory_compatibility/offline_repair_20261206_001/offline_tests.py tests/test_exploratory_compatibility.py::test_source_to_continue_survives_observed_wall_clock_rollback tests/test_exploratory_compatibility.py::test_v2_checkpoint_cannot_enter_new_v3_branch -q --tb=short
.venv/bin/python runs/phase2_exploratory_compatibility/offline_repair_20261206_001/offline_tests.py tests/test_exploratory_compatibility.py::test_other_tool_schemas_unchanged_and_unknown_final_contract_rejected tests/test_exploratory_compatibility.py::test_wire_profile_tampering_is_censored_before_mock_send -q --tb=short
.venv/bin/python runs/phase2_exploratory_compatibility/offline_repair_20261206_001/offline_tests.py tests/test_exploratory_trajectory.py tests/test_exploratory_admission.py tests/test_exploratory_preflight.py tests/test_live_gate_authorization.py tests/test_live_production_adapter.py tests/test_continue_output_contract_v2.py tests/test_intervention_expansion_verifier.py -q --tb=short
.venv/bin/python scripts/freeze_exploratory_trajectory.py
.venv/bin/python -m compileall -q src scripts tests
git diff --check
.venv/bin/python scripts/run_exploratory_trajectory_collection.py --mode plan
.venv/bin/python runs/phase2_exploratory_compatibility/offline_repair_20261206_001/verify_preservation.py
```

测试退出码、审计阻止事件与结果保存在对应私有收据；完整调用参数保存于私有 commands.json。
以上命令为便于阅读省略唯一 basetemp，控制台输出见本轮工具执行记录。
每个测试进程曾阻止库初始化的 socket.bind 和 uname 探测，未产生实际连接。
未重复整个仓库测试或旧 95 特征 / 96 Restore 审计。

## 历史证据完整性

| 对象 | 验证文件数 |
|---|---:|
| 真实 partial Run 002 | 3162 |
| 真实 blocked Run 001 | 16 |
| 两份历史 B2 Run | 488 |
| 原保存任务 Artifact Manifest | 481 |
| v2 冻结 Git 对象依赖 | 32 |

SHA-256 和 size 全部匹配，历史 Run 结果未变。生产 Nonce Ledger 仍为 60 条，
本轮只用独立 Fixture Ledger。旧 Train95、历史 release、标签和 CP 均无写入。

## 修改范围与 Git

生产改动限于扩充任务授权的时钟注入、扩充 Adapter 实例级 Wire profile、
零发送模型使用同一 profile、版本化合同与冻结/执行入口。
新增两个小模块、一份测试文件，以及新版 config、Manifest、收据、协议和本报告。
未修改原 Verifier、故障适配器、Checkpoint v2、三动作 Runner、TLS 或 GPU/服务配置。
README 同步当前修复状态；不更新任何真实成绩或简历成功率。

按 AGENTS.md 第 15 节对本任务文件做敏感信息扫描、检查、Commit 并推送 main。
提交 SHA 与实际 Push 结果由最终交付消息提供；不把基线 SHA 冒充修复 Commit。

## 远程资源与后续边界

实验 SSH / Tunnel / HTTP / TLS / Qwen / GPU / vLLM 操作全部为 0。
既有持久通信隧道保持原样；未连接、修改或重启远端。
GitHub Push 仅为仓库交付，不计为实验服务访问。

真实 Qwen 是否接受新版 JSON-any Schema 尚未在本轮验证；离线 PASS 不能替代它。
后续 RETRY/REPLAN 的三动作 Adapter 尚需独立版本兼容审核，不由本修复自动放行。

下一步为用户审核本次新 Commit 与 Manifest 后，批准新的明确有限真实批次。
新批次必须使用新的 Run、父授权和 Nonce，从冻结 Task 顺序执行，不续接历史停批。
本轮到此停止，不执行任何新的 Source、CONTINUE 或干预。
