# P2-D7 Stage 2 — Public Tool Evidence Provenance Repair

日期：2026-12-07（Asia/Shanghai）。最终阶段状态：**AWAITING_STAGE3_APPROVAL**。

## Objectives / Root Cause

用户审计指出的错误成立：旧生成器在所有 Template 的 tool_shape_evidence 中写入相同
API SELECT 描述，导致 Data/File/Logic 三领域的证据来源错误。原测试只核对存在公开证据，
未核对 Domain、真实函数或返回类型。此前 Stage 2 的证据溯源声明因此不充分。

本次按 24 个 Template 的公开目标分别指定可用工具路径，再从实际实现 AST 提取返回注解、
函数行范围、类名及文件 SHA-256。说明的是公开工具语义和合法可用路径，不是隐藏参考计划。

## Work Completed / Files Changed

- `scripts/build_p2_d7_public_contracts.py`：新增显式 Domain/Template→工具引用。
  Data 使用 read_csv、aggregate_data/records、filter_data/records；File 根据具体公开任务
  使用 list_files、search_files/search_paths、read_file；Logic 使用 calculator、
  unit_converter、validate_result；API 使用 query_inventory、get_order、update_order。
  按实际模板精确区分，例如公开起点的引用链只需 read_file，纯分段运算只引用 calculator。
- `configs/answer_contracts_v1.json`：更正 24 项 public_evidence，增加结构化 tool_sources。
  API 明确区分 update_order 的 idempotent_replay 和最终 get_order 三字段 readback。
- `scripts/audit_p2_d7_answers.py`：增加仅公开溯源刷新模式，重算 inventory 的 48 个合同 Hash，
  重生成 Stage 1 报告；保留旧失败 taxonomy 字节不变，不重新解析历史 Provider/工具轨迹。
- `tests/test_p2_d7_provenance.py`：新增 32 项测试，包含 24 模板逐项源码校验、具体工具组合、
  跨领域拒绝、仅公开投影生成、禁止 Schema 变更、刷新不读取历史结果、Mock 本地代理清理。
- `tests/test_p2_d7_gate.py`：仅调整离线身份 Fixture 的时间，使用其 AuthorizationSession
  的同一逻辑 UTC 构造模拟证据；生产身份验证器和授权时钟不修改。
- `scripts/prepare_p2_d7_stage3.py`：仅允许显式替换未批准提案，并将现有 SSH 预检的本地
  Windows TCP 代理清理边界纳入新 Manifest。Stage 3 请求同步披露，不执行清理。

## Schema / Historical Protection

与整改前私有快照逐项比对：24 份模板答案 Schema、48 个任务绑定、公开 Task Prompt、
实例绑定规则均不变。证据引用不从 expected.result、reference_steps 或隐藏故障补充。
原 48/48 expected 结构一致性检查仅作为此前收据复用，本次刷新路径不访问 expected。
模板证据进入合同 Hash，因此 24 模板/48 实例的合同 Hash 均重新计算；Wire 和 Prompt 内容
未改变，其 Hash 重新渲染确认，而不是假定必须随 metadata 改变。

原任务数据、历史 Run/CP、标签、原 Verifier、故障、预算、三动作 Runner 和生产身份门禁
保持原样。先前提案的 Manifest 和授权申请保留在 Git 历史及本次私有基线快照；
当前提案重生成，不修改已执行实验。

## Commands and Tests

本地 WSL，现有 `.venv`。使用进程审计钩子禁止 Socket/外部实验子进程。
私有审计目录：`runs/phase2_p2_d7_offline/p2_d7_provenance_20261207_001/`。

```bash
.venv/bin/python scripts/build_p2_d7_public_contracts.py --refresh-provenance
.venv/bin/python scripts/audit_p2_d7_answers.py --refresh-public-provenance

OFFLINE_RECEIPT=runs/phase2_p2_d7_offline/p2_d7_provenance_20261207_001/accepted_tests.json \
.venv/bin/python runs/phase2_p2_d7_offline/p2_d7_provenance_20261207_001/offline_tests.py \
  tests/test_p2_d7_contracts.py tests/test_p2_d7_gate.py tests/test_p2_d7_budget.py \
  tests/test_p2_d7_provenance.py tests/test_standing_authorization.py \
  tests/test_continue_output_contract_v2.py -q --tb=short \
  --basetemp=runs/phase2_p2_d7_offline/p2_d7_provenance_20261207_001/pytest_accepted

.venv/bin/python -m compileall -q src scripts tests
git diff --check
```

生成命令同样在离线审计钩子下通过 runpy 调用。冻结代码后用
`prepare_p2_d7_stage3.py --frozen-code-commit <new-code-commit> --replace-proposed-manifest`
生成新的未批准 Manifest，再以该 Manifest SHA 更新授权申请。

## Test Results

最终重新运行 **419 passed / 0 failed / 0 skipped / 0 deselected**：
32 项新增溯源测试、145 项既有 D7 回归、242 项相关授权/Wire 回归。
本次机器收据：`docs/phase2/audits/p2_d7_stage2_acceptance.json`。
初版 536 项是上轮验收记录，不作为本轮运行数量。未重复全仓或历史采集审计。

首次运行：418 passed / 1 failed。失败用例是 early_string，尚未创建模型请求就收到
`server_identity_evidence_stale_or_incomplete`，原始失败记录完整保留在私有 `tests.json`
及 `pytest_acceptance/` 中。Fixture 原先分别采样真实 UTC 与逻辑授权时间；日志未保存
该次模拟证据的 observed_at/expires_at，确切偏移为 UNKNOWN，不能断言发生了多少秒系统跳时。
改为同一逻辑时钟后重新验收；不扩大生产证据有效期、不放宽生产身份检查。

## Stage 3 Boundary / Windows Proxy Disclosure

仍仅申请原主选 `iexp_data_crossledger_balance_001` / worker-0，一次 Source、一个主 CP、
一次独立 CONTINUE。共享 10 请求 / 50,000 Joint Tokens / 12 工具尝试 / 900 秒及分阶段
预留不变；预检最多一次只读 SSH、一次认证 GET，总授权最长 1,050 秒。

现有 StandingPreflight 在 SSH 结束后可能调用本地 Windows PowerShell，清理该次 SSH
创建的 TCP 代理。只接受该次 SSH stderr 的创建收据；仅 PID 与 UTC 启动时间同时匹配
才允许 Stop-Process。PID 复用时不操作，已退出时只记录；收据缺失/异常则 fail-closed。
该清理不接触远程进程、共享 Worker、既有隧道或其他用户进程。
单次本地清理超时 15 秒，计入原预检/整次授权时限，不增加预算。
本轮仅静态审计及 Mock 子进程测试，未调用 PowerShell、SSH 或实际清理进程。

## Remote Environment Work / Resources

真实 SSH、认证 GET、TLS、Qwen、GPU/vLLM 操作与真实模型 CP 实验均为 0。
不执行 Stage 3，不新增真实标签，不修改研究资格；research_dataset_eligible 仍为 false。
GitHub Commit/Push 是用户本轮明确要求的代码交付，单独记录。

## Git / Remaining Work

初始 HEAD：`9298c1f081b95b424f2b9e13fe2746cdfeb99593`，初始工作区干净。
验收后先 Commit 冻结代码，再 Commit 新 Stage 3 提案/授权申请并 Push。
完整新 HEAD、代码冻结 Commit 和新 Manifest SHA 由最终交付记录与授权申请提供。
旧提案 SHA 不适用于本次授权。完成交付后停止，等待新的明确 Stage 3 批准。
