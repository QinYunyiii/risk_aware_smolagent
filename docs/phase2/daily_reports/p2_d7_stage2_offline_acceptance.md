# P2-D7 Stage 2 — Typed Final Answer Contract Offline Acceptance

Date: 2026-12-07, Asia/Shanghai. Status: **PASS (offline only)**.
Next state: **AWAITING_STAGE3_APPROVAL**.

本报告下方保留初版验收记录。本次证据溯源整改及重新运行结果见新增的
[整改报告](p2_d7_stage2_provenance_repair.md)；机器可读验收收据已更新为本次结果，
不得将初版 536 项称为本次重新运行数量。

## Objectives

落实用户批准的五项修订：按公开任务推导根类型；区分请求数与 Token 耗尽；
动态映射使用有类型的 additionalProperties；Source/CONTINUE 共享预算并保留最低余量；
vLLM UNKNOWN 时即使将来真实正例通过也保持 research_dataset_eligible=false。
本日只验收 Stage 1/2 和准备 Stage 3，不宣告 P2-D7 总体验收通过。

## Local Environment Work / Work Completed

1. 新增独立版本 `answer_contracts_v1`，覆盖 24 个 Template / 48 个原任务。
   先从公开目标、工具语义和公开字段标签推导，再将原 expected 用于离线一致性检查。
   本目录 48/48 的公开要求均为 object，因此当前 Wire 均为 object；解析器同时支持
   显式声明的 array、string、number、integer、boolean、null 和类型联合。
   不把这一目录结论推广为所有任务的默认根类型。
2. 动态分组键使用 number 值约束，record→path 使用 string 值约束；嵌套结构同样有类型。
   不从隐藏答案枚举动态键。API statuses 的固定键只从原 Prompt 中显式 order ID 提取。
   公共工具描述、SDK 渲染、实际 Mock Wire 和恢复探针使用同一合同及 Hash。
3. 最小范围调整实例级 FinalAnswerTool、SDK 序列化和 System Prompt 最终答案示例。
   原 Task Prompt、其他业务工具 Schema、温度、Seed、1024 Completion Tokens 和模型配置保留。
   不修改 SDK 全局函数，不把 any/string 当作结构化答案的退路。
4. 首个 final_answer 的根类型、字段、动态值类型或调用封装不合法即结束；不发送修正请求。
   不对 answer 字符串再次 json.loads，不剥 Markdown，不更改字段，不宽松转换类型。
   原 Provider 原生候选直接交给原 ExpansionVerifier；类型合法但值错误仍由原 Verifier 判失败。
   正确 inner answer 搭配非法 outer 参数，即使 Verifier 单独通过，整体 Gate 仍不能通过。
5. 新增 D7 单任务父准入，复用原单 CP AuthorizationSession、持久 Nonce、Source/capture、
   CheckpointManager、Restore、Replay/Safety 和原 CONTINUE Runner。
   原 48 任务入口和历史三动作 Runner 均未修改。
   Code/Task/Fault/Worker/合同/CP 绑定、独立一次会话、预留和结算均在生产入口检查。
6. Source、恢复零发送探针、CONTINUE 的工具与 Prompt 合同一致；Mock E2E 验证六 Hash、
   首次输入合同、源 CP 不变和资源释放。Source 直接答完但未捕获 CP，不计 Restore 正例。
   Provider 503 无重试并作基础设施删失；安全否决、输出类型/结构/值错误分开记录。

## Shared Budget and Reserve

| 维度 | Source 上限 | CONTINUE 交接最低预留 | 原任务共享上限 |
|---|---:|---:|---:|
| 模型请求 | 1 | 9 | 10 |
| Joint Tokens | 9,216 | 40,784 | 50,000 |
| 工具尝试 | 2 | 10 | 12 |
| 顺序壁钟秒 | 180 | 720 | 900 |

9,216 是 8,192 Prompt + 1,024 Completion 的保守单请求预留。
各维度独立约束；剩余 9 次请求槽位不保证可发送 9 次最大上下文请求。
真实费用由 Provider Usage 结算，未结算请求或工具批次不能交接。
Source 工具批次在执行前整体预留，三次调用批次直接拒绝；恢复后不重置请求、Token、
工具计数、起点或授权时钟，账本影子计数检测篡改和回退。
交接时任何最低预留不足即停机；不得挪用预检预算增加 Agent 预算。

将来 Stage 3 至多 1 次只读 SSH（120 秒）+ 1 次认证 GET（30 秒），预检 150 秒；
整次授权最长 1,050 秒。只复用已存在、可证明归属的连接；无连接则 BLOCKED，不能自行建隧道。

## Files Changed / Artifacts Generated

- `configs/answer_contracts_v1.json`：权威公开答案合同和 Task→Template 绑定。
- `answer_contracts.py` / `final_answer_contract.py`：严格非转换校验、实例级 Prompt/工具/Wire 合同。
- `d7_admission.py` / `d7_budget.py`：单任务准入、原始共享预算、分阶段预留和账本保护。
- `d7_adapter.py` / `d7_runner.py`：复用原传输和执行主体的 D7 接线。
- `d7_connection.py` / `d7_preflight.py`：未来单任务授权后的既有连接及身份门禁；本轮未调用真实预检。
- `build_p2_d7_public_contracts.py` / `audit_p2_d7_answers.py`：公开合同生成和独立派生取证。
- `run_p2_d7_single_positive.py`：默认仅离线计划，真实模式必须新的显式 Stage 3 授权。
- `prepare_p2_d7_stage3.py`：冻结代码后生成非授权 Manifest，不初始化生产账本或模型客户端。
- 三个 `test_p2_d7_*.py`：新增专项、预算和 Mock E2E。
- Stage 1 报告、inventory、failure taxonomy；本报告和机器可读验收收据。

## Commands and Tests

均在本地 WSL 的现有 `.venv` 内执行。私有审计目录：
`runs/phase2_p2_d7_offline/p2_d7_20261207_001/`。
离线驱动安装进程级 Socket/子进程审计钩子，并对允许的本地子进程注入同类限制。
Socket bind 和 uname 探测被拦截；没有因此开放网络。

```bash
OFFLINE_RECEIPT=runs/phase2_p2_d7_offline/p2_d7_20261207_001/accepted_d7_tests.json \
.venv/bin/python runs/phase2_p2_d7_offline/p2_d7_20261207_001/offline_tests.py \
  tests/test_p2_d7_contracts.py tests/test_p2_d7_gate.py tests/test_p2_d7_budget.py \
  -q --tb=short \
  --basetemp=runs/phase2_p2_d7_offline/p2_d7_20261207_001/pytest_d7_accepted

OFFLINE_RECEIPT=runs/phase2_p2_d7_offline/p2_d7_20261207_001/related_regression.json \
.venv/bin/python runs/phase2_p2_d7_offline/p2_d7_20261207_001/offline_tests.py \
  tests/test_exploratory_trajectory.py tests/test_exploratory_admission.py \
  tests/test_exploratory_preflight.py tests/test_exploratory_compatibility.py \
  tests/test_live_gate_authorization.py tests/test_live_production_adapter.py \
  tests/test_continue_output_contract_v2.py tests/test_intervention_expansion_verifier.py \
  -k 'not test_all48_wire_conforming_oracle_covers_four_domains_and_seven_faults' \
  -q --tb=short \
  --basetemp=runs/phase2_p2_d7_offline/p2_d7_20261207_001/pytest_regression

.venv/bin/python -m compileall -q src scripts tests
git diff --check
```

## Test Results / Acceptance Checklist

- 新增专项 **145 passed, 0 failed, 0 skipped**。
- 相关旧回归 **391 passed, 0 failed, 0 skipped, 1 deselected**。
  排除的是重复全 48 typed-answer oracle 审计，保留原公共 Fixture 回归。
- 合计 **536 项不同测试通过**；不宣称运行全仓测试。
- 覆盖四领域完整 Mock Source→CP→Restore→CONTINUE；动态 Schema、SDK/Wire、错误类型、
  第一次非法答案、合法结构错误值、无 CP、授权越界、Nonce 重放、共享预算、工具批次、
  预算回退、Provider 异常及资源释放失败。
- Fixture 的 expected 只供测试 Provider/断言使用，不进入模型 Prompt，也不是新增真实轨迹。
- compileall、diff whitespace 和发布前敏感信息扫描通过；只提交代码、公共 Schema、脱敏派生报告。

## Historical Protection

生成验收收据时，对比本轮初始基线，**680 个原跟踪文件均未变化**，原 v3 Manifest 的
**38 个依赖全部匹配**；历史真实 Run 根 Manifest SHA-256 保持
`a45e3963bd482beecd514c42a86ee75aaff3e54235f82f447d8ade87e2e70dc0`。
复用此前历史产物完整性收据，没有重跑 95 样本特征审计、96 CP 恢复审计或历史 Run。
本次仅分析必要的已存 Provider/工具记录，不修改原始数据、expected、Verifier 或标签。
后续 README 的本日状态说明是有意文档更新，不属于原始实验产物。

## Remote Environment Work / Resources

真实 SSH、HTTP/认证 GET、TLS 握手、Qwen 请求、GPU/vLLM 操作、真实模型 CP 实验均为 **0**。
没有新建、关闭或修改既有共享连接与远程服务；测试仅创建隔离临时资源和 MockTransport。
GitHub 交付按仓库既有授权单独进行，不作为实验请求。

## Known Issues / Remaining Work

离线 PASS 只证明合同与工程链路，不证明 Qwen 会按新合同答对。
历史 0/45、3 Safety Veto 和原始失败标签全部保留，不能离线改判成成功。
Stage 1 进一步区分为 36 OUTPUT_TYPE_ERROR、1 OUTPUT_SCHEMA_ERROR、
8 MODEL_REQUEST_LIMIT_EXHAUSTION；后者均未达到 50,000 Joint Tokens。

下一步只有独立 Stage 3 单任务授权：主选公开 F0 数据任务，首次合格 CP 后停止 Source，
独立恢复一次 CONTINUE，再运行原 Verifier。备选任务不得自动替换。
实际 CP 六 Hash、运行时 TLS 证据及 Nonce 尚未产生，计划中明确标记 PENDING。
vLLM 版本仍 UNKNOWN，未来即使 VALID_REAL_POSITIVE 也必须保持研究资格 false。
本轮不执行 Stage 3，不生成真实正例结果，不开展 RETRY/REPLAN 或批量重采。

## Git Commit

初始 HEAD：`bb19415854bfd39ba120caf2d0b391e4b3035436`。
代码验收后单独 Commit 冻结，再生成引用该 Commit 的 Stage 3 计划，文档另行 Commit；
实际 SHA 由 Git 历史及 Stage 3 Manifest/授权申请记录。用户授权执行时还须绑定交付后的实际 HEAD。
