# P2-D16 上下文、证据复用与计划结构修复

2026-12-15，上海时间。工程验收覆盖本地工具执行、历史请求重建和 CPU Tokenizer 复测。没有新增真实模型结果。

## Objectives

[D15 实验](p2_d15_live_20261215_report.md)有 19 个合格检查点。7 条计划请求和 7 条最终答案请求在派发前超窗，另 5 条候选计划解析失败。7 条实际执行过的 EPR 计划均重新读取了已有数据。D16 目标是减小两阶段输入、允许从有效依赖处继续、消除步骤字段的结构歧义。保留原窗口和成本上限、采样规则、状态标签及验证器。

## Local Environment Work

- 先按清单和结果摘要只读校验 D15。复算原始上下文、事件、工具参数、证据修订链和计量请求哈希。仅对实际出现过的 19 条计划及 7 条最终答案输入重建请求，不为未到达的步骤推算结果。
- `d16_projection.py` 对重复行建立索引，保留顺序、重复次数、列名、值和来源。操作、证据、输入记录和原始调用保持可回溯。只压缩能唯一匹配到失败调用的错误参数回显，原文、完整引用和校验元数据保存在本地。每次编码后解码并与原公开投影逐值核对。
- 在来源、版本、完整性、父记录、谓词顺序及过滤结果均匹配时，用 `reusable_prefix` 提示可复用的证据链。部分结果、冲突、失效或无法验证的依赖不能作为推荐前缀。仍允许在需要时重新读取，保留原候选验证与工具调度。
- 计划和最终答案共用两个原生工具声明，各自限定可调用的工具。计划步骤按操作声明必需字段并拒绝额外字段。保留预算计数与重复聚合校验。最终答案使用已执行工具的公开观测、原任务和当前义务，省去重复的代理历史和过期计划预算。原始记录不删减。

## Remote Environment Work

worker-0 两次串行 CPU SSH 计量，使用 `AUDIT`，每次限单线程、2 GiB。核验 SSH 参数、当前进程、渲染程序、Tokenizer 文件及实际模板摘要、字符串格式和版本。两个通道均与 D15 历史记录匹配，每次先校准 17 条，包括 C4 原 12 条计数、渲染和 Token ID 摘要，3 条动态探针及 6656 和 6657 两个边界。随后分别计量 19 和 7 条输入。共 60 次 CPU RPC。收据中的 `live_RPC` 是沿用的协议字段，指校准后计量次数。

没有向模型服务发送 HTTP 请求，没有读取权重、调用 Qwen、初始化 CUDA、领取生产授权或重试。两条通道均确认子进程回收、临时目录清理和连接释放。身份来源为 SSH 观测，无独立签名。未来真实批次仍须重新核验当前 Worker。

## Work Completed

### 输入计量

窗口 8192，输出预留 1024，安全余量 512，输入上限仍为 6656。每条请求按实际模板、消息、工具声明顺序和强制工具选择计量。降幅按相同输入集合的总量计算。

|历史输入|条数|原输入 token 范围|新输入 token 范围|原合计|新合计|降幅|最少剩余输入额度|
|---|---:|---:|---:|---:|---:|---:|---:|
|计划|19|5998–7172|3764–4274|123557|76017|38.48%|2382|
|最终答案|7|6900–7859|3949–4373|51490|28402|44.84%|2283|
|全部|26|5998–7859|3764–4373|175047|104419|40.35%|2283|
|其中原超窗|14|6728–7859|3949–4373|100055|57514|42.52%|2283|

26 条输入均缩短，原来被阻断的 14 条全部落入窗口。7 条最终答案沿用 D15 实际工具结果，包含历史计划的重复读取。计数包括当时未派发的输入，不能将降幅解释为实际推理成本下降。

### 证据与候选计划

19 个历史计划中，12 个可从完整读取结果继续，7 个可从首次过滤结果继续。另用脚本模型覆盖 24 个本地任务，强制在对应位置产生模拟故障，12 个复用读取记录，12 个复用读取和过滤记录。逐次比对来源、派发哈希、工具实参和原始结果。共执行 36 次过滤、36 次聚合，未重读文件，24 个模拟答案均通过原始验证器。

原始 5 条畸形候选仍遭拒绝。3 条 `read_csv` 多出 `predicates`，2 条缺少 `operation`。新声明和本地解析验证都拒绝这些输入，没有改写候选或补发请求。24 条合法脚本候选均通过 JSON Schema 与本地检查。

## Files Changed

- `src/risk_agent_epr/integration/` 下的 `d16_projection.py`、`d16_planner.py`、`d16_replay.py` 负责可逆编码、候选结构及历史重建。`branch.py`、`planner.py` 允许调用方显式选择生成器和工具声明。默认分支行为保持不变。
- `src/risk_agent_epr/live/pilot_analysis.py` 固定 D15 历史校验入口，`c6_remote_tests.py` 增加独立的 D16 离线套件。
- `scripts/prepare_p2_d16.py`、`scripts/measure_p2_d16.py`、`tests/test_p2_d16.py` 分别提供冻结与回放、CPU 复测与只读核验、专项验收。
- README、本报告、两份审计摘要和 23 份独立测试收据。原始输入、模型输出、检查点、连接日志和授权材料留在本机。

## Artifacts Generated

- [离线总账和 51 个新增节点](../audits/p2_d16_offline_20261215.json)包含源码摘要、独立 JUnit 摘要、收据哈希、7 个历史场景状态和脚本轨迹摘要。
- [逐条窗口复测](../audits/p2_d16_context_20261215.json)按原批次序号和阶段列出请求哈希、输入计数、余量和通道核算。
- 节点与源码冻结 SHA-256 为 `0fb76788ced8927db71f065373b2eae2f0c6b15abcad836e3cb024f26d8a6f58`。在运行用例前冻结，历史 22 组与 D15 对齐。

## Commands and Tests

以下为本轮命令记录，依赖本机封存材料。测试按总账中的六组并行，每组内依次执行。输出目录仅允许新建。只读核验使用最后一条计量命令，省略 `--measure`。

```bash
.venv/bin/python -B scripts/prepare_p2_d16.py freeze --output runs/phase2_p2_d16_offline/20261215_01/freeze
.venv/bin/python -B scripts/prepare_p2_d16.py test --suite "$suite" --output runs/phase2_p2_d16_offline/20261215_01/"$suite" --freeze runs/phase2_p2_d16_offline/20261215_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d16.py validate --tests runs/phase2_p2_d16_offline/20261215_01 --freeze runs/phase2_p2_d16_offline/20261215_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d16.py replay --tests runs/phase2_p2_d16_offline/20261215_01 --freeze runs/phase2_p2_d16_offline/20261215_01/freeze/freeze.json --output runs/phase2_p2_d16_offline/20261215_01/replay
.venv/bin/python -B scripts/measure_p2_d16.py --tests runs/phase2_p2_d16_offline/20261215_01 --measure
.venv/bin/python -B scripts/measure_p2_d16.py --tests runs/phase2_p2_d16_offline/20261215_01
.venv/bin/python -m compileall -q src scripts tests
git diff --check
```

## Test Results

23 组共 1584 项全部通过，失败、错误、跳过均为 0。分开保存[主套件 481 项](../audits/p2_d16_main_test_receipt.json)、[Provider Audit 16 项](../audits/p2_d16_provider_test_receipt.json)、[D16 专项 51 项](../audits/p2_d16_d16_new_test_receipt.json)及其他各套件收据。未合并 JUnit。7 个历史端到端场景的状态和计数全部匹配。专项覆盖重复行、同值多来源、部分记录、失效、冲突、依赖链、修改引用、错误回显、预算派发前阻断和 CPU 清理复合失败。

对 D15、D14、D13-C-R2、D13-C-R1、D13-C、D13-B、D13、D12-R1 分别运行对应入口的 `--mode audit`，输出与封存结果逐字节一致。历史中止批次仍返回原中止状态。`compileall` 和 `git diff --check` 均通过。

## Acceptance Checklist

- [x] 26 条原请求均有来源与计量绑定，每条缩短且未放宽输入上限。
- [x] 复用提示只取决于公开观察。压缩后可逐值恢复，脚本路径和原验证器通过。
- [x] 拒绝多余字段、缺失操作和被篡改的证据，保留既有预算校验和失败路径。
- [x] D15 仍有 19 个 EPR 空标签、0 个完整三元组。无替换标签或补跑。

## Known Issues

D16 通过 `run_epr(..., planner_factory=D16PlanGenerator)` 显式启用。现有真实入口继续执行原注册版本，未改变生产输入准入。单次历史回放无法覆盖模型未来可能生成的不同计划和工具轨迹。脚本已指定复用，无法据此估计 Qwen 自发复用率、计划合法率或相对 REPLAN 的恢复收益。

## Remaining Work

若后续安排真实验证，需要为新请求格式单独登记并核对提供方准入与计量的一致性。使用独立新实例，分别报告超窗、合法计划、真实证据复用及完整三元组。保留空标签与真实任务失败的区别。

## Status: PASS

仅覆盖 D16 工程修复、离线测试和历史输入计量。尚无 D16 真实推理样本。

## Git Commit

公开基线为 `071da3dbc5a0a43851149745449b925b656cea3b`。本报告及配套工程的公开交付提交可用 `git log -1 --format=%H -- docs/phase2/daily_reports/p2_d16_offline_20261215_report.md` 核对。
