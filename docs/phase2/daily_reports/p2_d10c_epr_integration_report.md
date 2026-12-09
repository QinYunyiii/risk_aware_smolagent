# P2-D10-C — EPR Harness Integration Report

日期：2026-12-09，Asia/Shanghai。

状态：**D10C_OFFLINE_INTEGRATION_PASS_AWAITING_SINGLE_TASK_APPROVAL**。

本轮完成独立 Adapter、合成端到端接线和前瞻性单任务申请。
**真实 Qwen 请求、真实 Source/Checkpoint/Restore/干预均为 0**。
离线通过不代表恢复率提升，不代表真实生产准入或远端可用性已经验证。
vLLM 版本 UNKNOWN，`research_dataset_eligible=false`。

## Objectives

接通 Checkpoint → Public Context → 一次模型候选 → 冻结 Validator → 受控工具执行 →
滚动双账本 → 原 Final Answer/Verifier。建立同 CP 的 CONTINUE / Original REPLAN / EPR
公平分支，并为一个新实例准备独立授权；本轮不执行该授权范围内的网络或实验。

## 基线和历史保护

- 起点 HEAD：`9a88bfe731ea02f90d332698ecac0276eaf230d8`，起点工作区干净。
- 从 D10-B 分支新建 `exp/p2-d10c-epr-integration`；无 Reset、Rebase 或历史改写。
- 逐一读取任务指定 D10-B 设计、报告、五份 JSON、原 Schema 和相关 Harness 实现。
- D10-B 的 27/27 Fixture、9 条 Harm/7 个 CP、18 个对照匹配/10 个控制 CP 属于历史结果，
  本轮未重跑 D10-A，也未将这些案例作为新的独立实验。
- 保存本轮起点全部 **877** 个已跟踪文件 SHA；截至交付均未改变，只新增 D10-C 文件。
- 两个原 D9 Run 的 **5,552** 个成员 Hash 全部匹配；原 Manifest 未变：
  - 2,355 文件：`d1eb378926ed7719afff098fc3f3277d2ddc91ad7de0b13453a98987b3f5bc48`。
  - 3,197 文件：`bef97df904544c6798095e46c343deb9ec30a4cb948db9e3373e4d6f73445633`。
- 不修改原 Run、标签、预算、任务数据、生产 Runner、REPLAN Prompt、D10-B 核心或 Verifier。

私有基线/JUnit/扫描收据：`runs/phase2_p2_d10c_epr_integration/d10c_offline_20261209_001/`。
Fake Suite 使用另一个唯一 `fixture_e2e_*` 本地目录，五份脱敏收据绑定该目录及源码 SHA。
这些是合成工程审计目录，不是新真实实验 Run；未来真实 Run 尚未创建。

## Local Environment Work / Work Completed

实现、信任边界和限制详见[设计](../p2_d10c_epr_integration_design.md)。

1. PublicAnswerTask 和实际工具 Schema 构建白名单 Context，保留原 Source 前缀。
   公共事件必须对应 CP 中真实 ActionStep/ToolCall；禁止未来或其他分支数据。
2. 新增一次结构化候选接口，复用原 RecordingModel、输入合同和 Provider Audit。
   实际 SDK Mock 验证动态 Candidate Schema 及原 final_answer Schema 均保持一致。
3. 原 D10-B Validator 五种决定保留；非法工具/参数还受收紧的执行准入检查。
   原 Validator 对部分结构可返回 ACCEPT，独立编译器仍会拒绝不具真实绑定的计划；
   不混称这些 Adapter 拒绝为原 Validator 的 REJECT。
4. 受控执行通过原工具注册表、Agent 分发、SafetyGuard、ReplayGuard、Monitor；
   实际参数封印，与候选不符即停止。没有任意代码、Shell、HTTP 或生产写操作。
5. 每个新 Observation 追加 Evidence，更新 Obligation 并重验剩余计划。
   路径式过滤可追加公开关系证明；旧 TOOL_REPORTED 事件保留，不伪造文件 freshness。
6. Final Answer 使用原生值、原 Answer Guard 和 ExpansionVerifier；不修复类型，不重写答案。
7. Source 消耗完整继承，五维累计高水位防止 Restore 后退款；规划、解析、验证和执行均计时。
   未知 Usage 为 null 加保守预留；输入合同/未知 Usage 拒绝不能误标预算耗尽。
8. 同一 CP 三个独立 Agent/Client/Model/Runtime/预算/workspace/SQLite，核对六 Hash、
   首次输入、Generation、公开视图和配对预算。seed=20261209，顺序 C → EPR → RP。
9. 生命周期失败、恢复前身份拒绝或清理失败保留证据并停止后续配对；仅关闭本次拥有客户端。

### Fake E2E

预先写定 **22** 条合成 Oracle，22/22 匹配；不修改历史 Fixture 的预期结果。

| 最终状态 | 场景数 |
|---|---:|
| VERIFIED（合成答案通过原 Verifier） | 4 |
| REJECT | 11 |
| BLOCKED_BUDGET | 2 |
| UNKNOWN | 1 |
| NEEDS_REFRESH | 2 |
| FINAL_ANSWER_CONTRACT_FAILURE | 1 |
| INFRASTRUCTURE_CENSORING | 1 |

覆盖合法计划、缺证据、遗漏义务、A/B 混用、mean/sum/count、value/units、分组错误、未来引用、
陈旧证据、预算低估、未知工具、非法参数、未知语义、执行中冲突/遗漏/耗尽、原生答案错误、
正常答案、Provider 异常，以及全部场景资源清理和失败停止。

初始原 Validator 统计：ACCEPT 9、REJECT 9、BLOCKED_BUDGET 1、UNKNOWN 1、
NEEDS_REFRESH 1、无 Verdict 1。与最终执行状态的分母和含义不同：执行准入、
滚动检查或 Final Answer 仍可停止一个初始 ACCEPT 的候选。
不能据此计算真实模型 ACCEPT Rate 或真实恢复成功率。

四种合法 Fake 路径（records 过滤、path 过滤、过滤顺序交换、必要重读）全部执行通过。
另有单元测试允许有公开理由的重验证、拒绝无理由重复聚合，避免只接受原路径。
反例测试也覆盖 nested JSON string、多个候选、代码操作、额外字段、计数回退、
无合格 CP、身份/清理失败、隐藏 evaluator sentinel 和伪造验收收据。
新增六项执行边界回归覆盖未知/非法 Usage、预算拒绝、审计失败和最终状态写入失败；
确保原异常链不被快照序列化错误替代，证据不完整时删失并停止配对。
另两项回归限制 EPR 最多五个受控工具，拒绝低估实际步骤的计划；
即使模型忽略 Wire Schema 的 maxItems，也不能突破申请中的 EPR 子上限。

同 CP 三分支分别在普通合成 CP 和新候选的 F2 error-only CP 上完成隔离配对测试。
后者 Fake Source 消耗一次请求后，C/RP 各模拟六请求、EPR 模拟两请求，三者各五次工具；
这些请求由人为 Fake 脚本决定，**不能解释为 Token 节省或算法优势**。
Machine Receipt 中合成 Usage 单独标明，真实 EPR 成功率为 null。

## 前瞻性单任务方案

新任务：`d10c_data_twostage_threshold_total_001`，Train / Data Analysis，
来自既有 `iexp_data_twostage_threshold_total` 的全新确定性参数实例（n=48600）。
公开目标为 region north 与 value >= 97200 双条件筛选，输出 totals/counts 两个按 region 索引的对象。
共有四个公开硬义务；按可执行 Data 形式中义务最多原则选择，没有按结果挑简单实例。
Task ID/TaskSpec Hash 不等于旧 D9 48 实例或 D10-B 已分析实例。
模板已见，不能称未见模板测试或独立研究样本。

使用原只读 F2 注入器在首次 read_csv 上配置一次 503，不把配置传给模型。
若模型走其他合法工具路径，故障可能不触发；不追补故障、不重复 Source。
采样第一自然非终止边界：已有公开 Observation/Error、存在未完成硬义务、可完整恢复，
无基础设施异常。没有合格 CP 就结束，没有备用任务或第二次 Source。

只申请一个 Source、一个 CP 和 C/RP/EPR 各一次独立 Restore。
Source + 每分支共同外层上限为 9 请求/50,000 Joint/8 工具/10 步/300 秒；
Source 子上限 3 请求/27,648 Joint/3 工具/3 步/90 秒。
由实际请求路径推导的父硬预算为 **19 请求、118,432 Joint Tokens、20 工具、26 步、900 秒**。
尚未获批；不保证所有分支都能在上限内完成，不能为 EPR 额外增加总预算。

未来 CP ID、Prefix/六 Hash/双账本 Hash、上下文绑定后的 Wire Schema Hash 全为 null。
新候选的 TaskSpec、Answer、PublicTaskView Hash 已与对应 Fake Restore 实际构建值核对一致；
这不把合成 CP Hash 填进未来真实 Manifest。

## Commands and Tests

```bash
.venv/bin/python scripts/build_p2_d10c_schema.py
.venv/bin/python -m pytest -q \
  tests/test_p2_d10c_epr_integration.py tests/test_p2_d10b_epr.py \
  tests/test_model_backed_intervention.py tests/test_model_backed_branch_isolation.py \
  tests/test_model_backed_budget_classification.py tests/test_model_backed_safety.py \
  --junitxml=runs/phase2_p2_d10c_epr_integration/d10c_offline_20261209_001/final_pytest.xml
.venv/bin/python -m compileall -q src scripts tests
.venv/bin/python scripts/run_p2_d10c_epr_offline.py --mode build \
  --code-freeze-commit 0a40a146d6c27499e1739f38721a0325d1231c54
.venv/bin/python scripts/run_p2_d10c_epr_offline.py --mode validate \
  --code-freeze-commit 0a40a146d6c27499e1739f38721a0325d1231c54
git diff --check
git diff --cached --check
```

## Test Results / Acceptance Checklist

- 新增 D10-C **70 passed**，D10-B **108 passed**；原模型干预 25、隔离 3、预算分类 9、安全 17。
- 合计 **232 passed，0 failed，0 skipped**；最终控制台 18.74 s，JUnit 耗时见本地 XML。
- 22/22 Fake Oracle；两个三分支 Fake 配对；一个 actual-SDK/MockTransport 序列化检查。
- 最终六份 JSON 通过 Draft 2020-12 Schema 和跨文件一致性，源码与 31 个冻结依赖绑定。
- 冻结 Commit 的实际 Git blobs 与当前 19 个实现/脚本/Schema/测试文件 SHA 全部匹配。
- compileall、diff 检查通过；敏感扫描未发现密钥、Token、私钥、凭据 URL 或远端身份明文。
- 877 个原跟踪文件、5,552 个历史成员及原 Manifest 均未变。
- 测试阻断 socket/DNS；离线 CLI 还在审计钩子中拒绝 SSH/任意子进程，只允许本地 JSON Schema 校验。
- 没有安装依赖；复用系统已有 jsonschema，本项目生产环境未改变。
- 未重复全仓回归或历史 D10-A 审计；测试范围覆盖本次 Adapter 和所复用的关键对照/安全路径。

## Remote Environment Work / 资源使用

实验 SSH、认证 GET、TLS 握手、Qwen、GPU、vLLM 操作、真实 Source/Checkpoint/Restore/动作、训练均为 **0**。
未读取真实凭据、未领取生产 Nonce、未创建真实 Run、未修改或关闭既有隧道。
仅有本地 CPU/磁盘、Fake 临时 workspace/SQLite 和 MockTransport；资源释放仅限本次 Fake 客户端。
GitHub 正常分支 Push 是单独获准的交付网络操作，不混称全部网络操作为 0。
远端进程/Python/vLLM/权重/Tokenizer/CUDA/驱动/启动配置现状均为 UNKNOWN，未用历史成功替代新核验。

## Files Changed / Artifacts Generated

- [设计](../p2_d10c_epr_integration_design.md)和本报告。
- 独立 `src/risk_agent_epr/integration/`、两个离线脚本、一个 Schema 和一个测试模块。
- 五份 `docs/phase2/audits/p2_d10c_*_results.json` 分别保存候选、验证、执行、隔离和预算结果。
- [单任务 Manifest](../audits/p2_d10c_single_task_manifest.json)。
- [独立授权申请](../p2_d10c_single_task_authorization_request.md)。
- 私有完整 Candidate/工具 Observation/Provider Audit/Fake Agent 状态/JUnit 不上传 GitHub。

## 最终十二问 / Known Issues

1. **真正接入 Harness？** 是，Fake E2E 运行原生 Agent/Checkpoint/工具/Verifier，不只是调用 Validator。
2. **Qwen 候选接口具备真实调用条件？** RecordingModel/SDK 结构化接口及 Wire 已在 MockTransport 验证；
   当前 live 准入尚未建立，也没有实测 Qwen 候选生成。低层接口不授予网络权限。
3. **能映射现有工具？** 七种明确只读绑定可用；无映射的抽象操作拒绝，不能宣称覆盖全部八种公开任务形式。
4. **非法计划会被阻止？** 是，原 Validator 加严格参数/绑定/Safety/Replay 门禁；没有通过冻结校验不能执行。
5. **合法替代可通过？** 四条 Fake 合法路径通过，另测公开有据重验；样本不足以给出总体误拒率。
6. **滚动更新？** 是，实际 Observation 追加双账本，每一步重新校验，冲突/遗漏停止。
7. **额外成本全计入？** 是，模型、工具、步数和累计墙钟包含规划/解析/验证；细分计时可能嵌套，不重复求和。
8. **纠错或 fallback？** 没有；一次候选、至多一次最终答案，非 ACCEPT 不隐式换动作。
9. **公平对照？** 两组 Fake 配对通过相同初始 Hash/预算/Generation 和对象隔离；真实公平性仍待新 Gate。
10. **选了新任务？** 是，新实例非旧 Harm/对照任务，模板已见；预注册首合格边界，不以未来标签选择 CP。
11. **真实实验还缺什么？** 新用户授权绑定最终 HEAD/Manifest；持久新 Nonce/父 Session；
    在既有受信任入口登记本次 EPR 动作和动态 Schema、提供受控客户端/恢复状态；
    新鲜 worker-0 身份/权重/时间 v2/TLS 和一次 GET。离线 CLI 不能直接执行真实阶段。
    任何不能在冻结接口上完成的生产接线必须在连接前 BLOCKED，重新离线冻结并更新申请，不能临时绕过。
12. **研究资格仍 false？** 是。vLLM UNKNOWN；即使未来单任务通过，也只是工程 Gate，不能声称总体收益。

## Git Commit / Remaining Work

代码冻结 Commit：`0a40a146d6c27499e1739f38721a0325d1231c54`。
单任务 Manifest 文件 SHA-256：`220242d0ee52a01133a0e96c70a7b483537a156e56456344ede2f1a3632d5b9d`。
收据/申请为后续文档提交；最终完整交付 HEAD 见 Git 及交付回复，不伪造同一 Commit 的自引用 SHA。
新授权必须明确绑定该最终 HEAD，而不仅引用本报告中的代码冻结 Commit。

正常 Commit/Push 至 `exp/p2-d10c-epr-integration`，不合并 main、不 force、不上传原始轨迹。
完成交付后停止，等待单任务审核；不得自动执行真实 Gate、批量实验或训练。
