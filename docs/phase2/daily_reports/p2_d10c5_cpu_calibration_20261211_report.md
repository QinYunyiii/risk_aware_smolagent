# P2-D10-C5 Final Offline Repair and CPU Calibration Report

日期为 2026-12-11，Asia/Shanghai。代码基线为 `57dbb7924035003111d918daa13f422c1cf27310`。

最终机器状态为 **C5_OFFLINE_REPAIR_PASS_AWAITING_NEW_LIVE_AUTHORIZATION**，reasons 为空。C5 离线阻塞解除，没有申请或启动新的真实 Gate。

## Objectives

完成已审核的 C5 离线修复、完整测试总账、异常收尾保护、Evidence 无损引用、Step Accounting，以及真实 Tokenizer 身份绑定和历史窗口计量。用户随后单独同意复用服务器现有环境，以 CPU 完成历史校准，避免本地下载或转存渲染依赖。

## Local Environment Work

保留全部已授权的 C5 未提交修改和历史报告。复用 ContextMeter、CandidateAuditFailure、ResultRecorder、BranchBudget 和 outcomes；新增代码负责必要的独立身份/计量证据校验，没有新建另一套预算或执行器。

原主套件 481 个 node ID、独立 Provider Audit 16 个 node ID 保持一致。新增组最终为 141 项，执行前统一冻结，包含前轮 111 项、两个 Transformers 返回类型兼容用例及 28 个 CPU 证据验证用例。每组独立运行、独立 JUnit、独立收据和 Hash，没有合并两次执行结果。

## Remote Environment Work

本轮经用户批准执行服务器 CPU 校准。共 6 次独立 SSH 操作：3 份初始化受保护程序中止的记录、2 份只读诊断、1 份最终成功校准。每次连接只尝试一次，无连接或模型自动重试。原始程序、异常、输入、stdout/stderr、客户端日志和收据全部保留。

初始化诊断确认 Transformers 5.22.2 的 Tokenizer 导入需要 PyTorch 基础模块、`/dev/null` 和 `ldconfig -p` 只读库缓存查询。最终程序允许这些必要操作，将运行时临时位置限定在进程独享目录，完成后清理。没有修改服务、模型或部署配置。CUDA 隐藏，计数前后均未初始化 CUDA；未导入 vLLM、TensorFlow 或 JAX，未加载模型权重。

最终成功计量约 15.7 秒，单线程。HTTP 请求、模型生成、真实 Agent Run、生产 Nonce、GPU 命令和依赖下载均为零。临时目录删除检查通过，持久服务器文件写入为零。未将 Qwen 权重或 Transformers 依赖复制到本地。

## Work Completed

### 异常、证据与步骤

上一轮已实现的组合故障保护继续通过验收，包括 budget/lease 收据、前后 Checkpoint 清单、result.json、stream.close、步骤终结、Memory 和状态快照。保持 Primary Exception，并收集可获得的 Secondary Exceptions。

复杂 Evidence 测试覆盖重复载荷、多个来源相同数据、重复 records 参数、部分结果、冲突、失效、多级依赖和复杂引用。引用展开后与原公开证据 canonical 值一致，损坏引用拒绝。

Final Answer 成功派发对应同编号且唯一的 ActionStep；截断和发送前阻断分别保持正确计数。七个 E2E 场景从实际测试产物重新核对状态、请求、工具、步骤、预算与资源释放。

### Tokenizer 身份和库兼容

固定身份补充材料绑定已归档的 C4 worker-0 prepare/refresh、同一进程身份 Hash、原始 SSH 观测、实际 Tokenizer 文件和模板。CLI 自填 profile SHA 仍无法建立信任。

渲染环境为 vLLM 0.34.0、Transformers 5.22.2、Tokenizers 0.23.3、Jinja2 3.1.6；实际模板来自 tokenizer_config.json，content_format=string。文件 Hash、包元数据和 Worker 身份在最终计量前后相同。

修复本地计量器对 Transformers 5 返回类型的兼容问题。实际服务会显式使用 `return_dict=False`；本地计量器同步显式请求 Token ID 列表，并拒绝字典或非整数 Token ID，避免把 BatchEncoding 字段数误计为 Token 数。

本材料属于经审计 SSH 观测和历史进程连续性支持，不是独立签名 Server Attestation。未来真实 Gate 必须重新预检当前 Worker 身份。

### 十二条真实历史请求校准

37 个 CPU 渲染条目的输入及标识在执行前冻结，其中包括全部 12 条 C4 历史请求，以及原输入、A/B 方案和组件边界。每条记录绑定完整 wire Hash、渲染文本 Hash、Token ID Hash 和计数。

| 历史请求 | Provider 原始输入 Tokens | 本轮 CPU Tokens | 结果 |
|---|---:|---:|---|
| 01 | 2581 | 2581 | MATCH |
| 02 | 7232 | 7232 | MATCH |
| 03 | 2738 | 2738 | MATCH |
| 04 | 2960 | 2960 | MATCH |
| 05 | 3316 | 3316 | MATCH |
| 06 | 3553 | 3553 | MATCH |
| 07 | 3715 | 3715 | MATCH |
| 08 | 2822 | 2822 | MATCH |
| 09 | 3044 | 3044 | MATCH |
| 10 | 3402 | 3402 | MATCH |
| 11 | 3638 | 3638 | MATCH |
| 12 | 3800 | 3800 | MATCH |

离线验收器读取代码固定 Hash 的 CPU 观测材料，验证原始输入、程序、SSH 收据、Worker/资产身份、全部条目及其计数，不执行新的网络请求。历史计量表仅接受封存的完整 wire Hash，未知或变更后的输入拒绝，不将历史表外推为新请求的计量器。

### 实际窗口与组件计量

服务窗口为 8192，输出预留为 1024，安全余量为 512，输入上限为 6656。

| 方案 | 输入 Tokens | 加输出及余量 | 距窗口上限余量 | 结果 |
|---|---:|---:|---:|---|
| 原输入 | 7232 | 8768 | -576 | 超限 |
| A | 5935 | 7471 | 721 | 窗口通过 |
| B，独立规划输入 | 4199 | 5735 | 2457 | 窗口通过 |

保留已审核的 B 方案。B 的顺序差分组件计数为模板和空用户 12、规划系统提示 297、任务 48、公开上下文 1827、原六个工具 953、候选工具 1062，总计 4199。每个边界重新渲染计数，没有将独立字符串的 Token 数相加估计整体。

## Files Changed

前轮变更及用途见保留的 [C5 修订设计](../p2_d10c5_followup_design.md)和旧报告。本轮补充以下实现。

- `identity_observation.py`：代码固定的历史 SSH 连续性证据链。
- `cpu_calibration.py`：完整校验固定 CPU 原始计量材料，只支持封存历史输入。
- `context_budget.py`：Transformers 返回类型兼容、逐条校准收据和计量来源。
- `c4_replay.py`：显式接入身份补充材料。
- `audit_p2_d10c5_offline.py`：独立 CPU 后端、逐项校准绑定和真实 SSH/HTTP 操作统计。
- `test_p2_d10c5_identity_observation.py`、`test_p2_d10c5_cpu_calibration.py`：真实离线证据和篡改拒绝测试。
- 新增最终冻结、三组收据、机器结果、CPU 观测、Manifest、本报告；README 更新到本轮实际状态。

C4 原始报告、Checkpoint、Manifest、Hash 及 y=null 未改动。原 Validator、Updater、Safety、Replay、ExpansionVerifier、Checkpoint 和 CONTINUE/REPLAN 动作含义保持不变。

## Artifacts Generated

- [最终机器验收](../audits/p2_d10c5_final_20261211_results.json)
- [CPU 原始观测及证据清单](../audits/p2_d10c5_cpu_measurement_20261211.json)
- [执行前冻结清单](../audits/p2_d10c5_final_20261211_test_freeze.json)
- [主套件收据](../audits/p2_d10c5_final_20261211_main_receipt.json)
- [Provider Audit 收据](../audits/p2_d10c5_final_20261211_provider_receipt.json)
- [新增回归收据](../audits/p2_d10c5_final_20261211_new_receipt.json)
- [最终交付 Manifest](../audits/p2_d10c5_final_20261211_manifest.json)

CPU 私有目录为 `runs/phase2_p2_d10c5_offline/cpu_calibration_20261211_2845b98e/`。CPU 观测清单绑定最初的 44 个文件；verification 另存最终测试与验收输出。初始化失败及诊断材料均保留。旧 followup、calibration 准备阶段的报告、JUnit、收据和 Manifest 继续保存。

## Commands and Tests

```bash
.venv/bin/python scripts/run_p2_d10c5_offline_tests.py freeze \
  --output runs/phase2_p2_d10c5_offline/cpu_calibration_20261211_2845b98e/verification/freeze_01 \
  --baseline-collection docs/phase2/audits/p2_d10c5_followup_baseline_tests.json
.venv/bin/python scripts/run_p2_d10c5_offline_tests.py run \
  --freeze runs/phase2_p2_d10c5_offline/cpu_calibration_20261211_2845b98e/verification/freeze_01/freeze.json \
  --suite main --output runs/phase2_p2_d10c5_offline/cpu_calibration_20261211_2845b98e/verification/final/main
.venv/bin/python scripts/run_p2_d10c5_offline_tests.py run \
  --freeze runs/phase2_p2_d10c5_offline/cpu_calibration_20261211_2845b98e/verification/freeze_01/freeze.json \
  --suite provider --output runs/phase2_p2_d10c5_offline/cpu_calibration_20261211_2845b98e/verification/final/provider
.venv/bin/python scripts/run_p2_d10c5_offline_tests.py run \
  --freeze runs/phase2_p2_d10c5_offline/cpu_calibration_20261211_2845b98e/verification/freeze_01/freeze.json \
  --suite new --output runs/phase2_p2_d10c5_offline/cpu_calibration_20261211_2845b98e/verification/final/new
.venv/bin/python scripts/audit_p2_d10c5_offline.py \
  --tests runs/phase2_p2_d10c5_offline/cpu_calibration_20261211_2845b98e/verification/final \
  --freeze docs/phase2/audits/p2_d10c5_final_20261211_test_freeze.json \
  --cpu-measurement docs/phase2/audits/p2_d10c5_cpu_measurement_20261211.json
.venv/bin/python -m compileall -q src scripts tests
git diff --check
```

实际 SSH 使用既有别名 risk-agent-remote 和审阅参数，保持严格主机密钥校验、仅公钥认证、ClearAllForwardings=yes、ConnectionAttempts=1。最终命令为既有解释器的 `python -B -u -`，设置 CUDA 隐藏、线程数 1 和离线标志，从 stdin 接收有 Hash 的程序。完整收据留在私有目录，不公开凭据。

## Test Results

最终冻结 SHA 为 `af76a9d94ad30b1e9ecb26b1d47edb1ea8ccaf1bde1ec04756fea891d973522a`。

| 测试组 | Tests | Failures | Errors | Skipped | JUnit 秒 |
|---|---:|---:|---:|---:|---:|
| main | 481 | 0 | 0 | 0 | 123.739 |
| provider | 16 | 0 | 0 | 0 | 0.195 |
| new | 141 | 0 | 0 | 0 | 4.892 |

| 测试组 | JUnit SHA-256 |
|---|---|
| main | `0b894f1c9cc4792597c02ae121b8c8ce17d04e92198c50d2069f8b028169bee7` |
| provider | `07a5acd436f0fef0f6df2bfce3f3cde84c40ffd133c0acaaa1adb7b7f4a0a523` |
| new | `43bba7798ad9628488787a720be0f199fc394f48e8d4ee4138bcb527b67271e1` |

三组分别保存 JUnit，没有合并运行。测试仅使用离线数据或进程内 fixture；真实 CPU 校准另有完整原始证据，不冒充模型实验。各组原有 anyio PytestAssertRewriteWarning 不计作 failures/errors/skipped。

新增测试验证固定材料不可被 CLI 自填 Hash 替换；校准计数、wire 顺序、文件、模板、版本、Worker、SSH 收据、CUDA 状态、清理结果、覆盖范围及连接计数被篡改时拒绝；工程检查失败不能被真实校准通过覆盖。七场景均由审计器重新核验。最终 reasons=[]。

## Acceptance Checklist

- [x] 主套件 481 与 Provider Audit 16 独立运行和收据。
- [x] 新增 141 个 node ID 在执行前冻结，旧 node ID 保留。
- [x] 所有最终 JUnit failures/errors/skipped 均为零，Hash 和计数一致。
- [x] 七个 E2E 场景状态与关键计数验证通过。
- [x] 组合故障保存 Primary 和可获得的 Secondary Exceptions。
- [x] Evidence 引用恢复与复杂依赖测试通过。
- [x] Final Answer 同编号、唯一 ActionStep 和阻断/截断计数通过。
- [x] Tokenizer 身份绑定经审计历史 SSH 与独立补充观测。
- [x] 实际模板、content_format 和三项渲染库版本校验。
- [x] C4 全部十二条输入计数精确复现。
- [x] 方案 B 为 4199 Tokens，满足 6656 输入上限。
- [x] C4 全部 125 个文件、7 个 Manifest 和 16 个受保护基线文件保持一致。
- [x] 无 HTTP/模型请求、真实 Agent Run、生产 Nonce、GPU 操作或依赖下载。
- [x] 无新真实 Gate 申请或启动。

## Known Issues

没有未完成的 C5 离线验收项。历史计量表只支持已封存的输入，不能代替未来新输入的真实计量。该限制通过代码拒绝未测 wire Hash，并有回归测试。

独立签名 Server Attestation 仍不存在，research_dataset_eligible=false。C4 原始 EPR 仍为 REJECT、y=null；本轮历史校准通过不改变这些原始结论。

## Remaining Work

后续真实实验需要独立审核、重新核验当前 Worker 身份及服务配置，并对实际新请求执行完整窗口计量。本轮不申请或启动该 Gate。

## Status: PASS

C5 离线修复、身份绑定、十二请求校准和窗口验收均通过。机器状态为 C5_OFFLINE_REPAIR_PASS_AWAITING_NEW_LIVE_AUTHORIZATION。

## Git Commit

本报告随本轮 C5 代码及脱敏审计材料交付。最终 Commit SHA 与 Push 结果由会话交付消息记录，避免在提交内容中嵌入其自身 Hash。原始请求、Checkpoint 和 SSH 日志保留在忽略的私有 runs 目录。
