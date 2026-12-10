# P2-D10-C5 Report

## Objectives

修复 EPR 规划输入、单请求窗口准入、截断失败审计、步骤结算和配对状态。基线为分支 exp/p2-d10c-epr-integration 的 `4c482d28ffdf087c4eb83e57855393083208ed6d`。C4 Gate 的历史状态为 BLOCKED。

## Local Environment Work

在 WSL 和已有 .venv 中实施。重建了 C4 的 12 个请求用于本地校准。历史输入为 EPR 7,232 Tokens、Source 2,581 Tokens，来源为保存的 Provider usage。检查到旧资料中的 tokenizer_config.json Hash，但没有能与该 worker 服务身份核对的完整本地 Tokenizer、有效 Chat Template 和渲染环境。用户未提供额外资产路径。真实 Prompt 分项、方案 A/B 的 Token 数及 B 的实际剩余窗口均保留 null。

## Remote Environment Work

实际 SSH、远程 GET/POST、Qwen 调用、生产 Nonce、生产 Parent 和真实 Run 的次数均为零。没有操作 GPU、Docker 或 vLLM。

## Work Completed

- 候选生成改用独立的 system/user 规划消息。完整公开目标、操作结果、可见错误、未完成及已支持的义务、证据状态、来源与依赖进入投影。完整原账本留在分支审计。
- 对完整消息和七个 wire 工具做模板预算门，候选及 Final Answer 都受约束。发送前拒绝时记录零委托，Source 的累计支出照常保留。Provider 验证投影、动态 Schema 和实际 SDK 请求体。
- 从 C4 私有 SDK 快照重现原始异常链，派生固定脱敏响应，经真实 SDK 类型与 MockTransport 测试。length 在候选解码前终止。Provider 和 EPR 审计可关联，持久化故障保留首因。
- Native 与 Parent 以实际步骤角色和绝对步号核对，已委托的规划请求消耗一步。Runner 分别给出流程结束、原验证器裁决、二元配对与数据资格。
- C4 原报告、机器审计、冻结 Manifest、Checkpoint、Nonce 记录和历史 y=null 均未回写。

## Files Changed

具体路径、角色和 SHA-256 见 [C5 文件 Manifest](../audits/p2_d10c5_offline_manifest.json)。主要变更集中在 EPR integration、live admission/provider/runner 以及 Provider 审计。D10-C 报告 Schema 增加可选的投影摘要和步骤收据字段，旧报告仍可读取。原 Candidate Schema、Validator、Updater、Safety、Replay、ExpansionVerifier 及 CONTINUE/REPLAN 动作实现保持原版本。

## Artifacts Generated

- [设计与 Token 计量协议](../p2_d10c5_epr_context_budget_design.md)
- [脱敏真实响应 fixture](../../../tests/fixtures/p2_d10c5/truncated_response.json)
- [机器审计和七场景结果](../audits/p2_d10c5_offline_results.json)
- [代码、测试、证据与历史 Hash Manifest](../audits/p2_d10c5_offline_manifest.json)

本地独立测试目录为 `runs/phase2_p2_d10c5_offline/c5_acceptance_g9fc8jrd/`，含 console.txt、junit.xml、各场景分支记录和阶段收据。SDK fixture 发送是进程内 MockTransport 交互。回放响应记录的 8,192 Joint Tokens 始终标为 C4 历史 usage。

## Commands and Tests

最终验收由本地 `.venv/bin/python` 调用 `pytest.main`，使用新的仓库内 basetemp，以及拒绝 socket.connect、socket.getaddrinfo 和 socket.sendto 的 Python audit hook。有效 pytest 参数如下。

```bash
.venv/bin/python -m pytest -q \
  --basetemp=runs/phase2_p2_d10c5_offline/c5_acceptance_g9fc8jrd/pytest \
  --junitxml=runs/phase2_p2_d10c5_offline/c5_acceptance_g9fc8jrd/junit.xml \
  tests/test_p2_d10c4_admission.py tests/test_p2_d10b_epr.py \
  tests/test_p2_d10c_epr_integration.py tests/test_model_backed_intervention.py \
  tests/test_model_backed_branch_isolation.py tests/test_model_backed_safety.py \
  tests/test_live_gate_authorization.py tests/test_user_confirmed_admission.py \
  tests/test_separated_identity.py tests/test_checkpoint_v2_isolation.py \
  tests/test_p2_d10c5_context_budget.py tests/test_p2_d10c5_response_replay.py \
  tests/test_p2_d10c5_runner.py
.venv/bin/python -m pytest -q tests/agent/test_provider_response_audit.py
.venv/bin/python scripts/audit_p2_d10c5_offline.py \
  --tests runs/phase2_p2_d10c5_offline/c5_acceptance_g9fc8jrd
.venv/bin/python -m compileall -q src scripts tests
git diff --check
```

上列目录用于定位本次证据。复跑需为 pytest 新建唯一的 basetemp，以保留已有记录。迭代中修复过 Fake Final Answer 对旧规划提示的依赖、合成 Model 的角色转换默认值，以及新步骤字段与历史报告 Schema 的兼容。一次中间运行检测到执行期间代码依赖发生变化并正确中止。在最终套件运行期间保持代码固定。

## Test Results

原范围 **453 passed**，C5 新增 **28 passed**，合计 **481 passed，0 failed，0 skipped**，耗时 117.04 秒。独立 Provider Response Audit 回归 **16 passed**。compileall 与 git diff --check 通过。旧断言有两处有意调整：候选 envelope/内部解析按新原因分别断言，以及无授权访问前后核对已存在的历史目录清单。原安全与验证 oracle 继续生效。

| 离线场景 | EPR 结果 | Native / Parent 步数 | EPR 工具数 | 独立 REPLAN | 整组结果 |
|---|---|---|---:|---|---|
| 合法候选 | VERIFIED，y=1 | 7 / 7 | 5 | 完成 | 有效配对 |
| 原 Validator 拒绝 | REJECT，y=null | 1 / 1 | 0 | 完成 | BLOCKED |
| C4 截断响应回放 | TRUNCATED_OUTPUT，y=null | 1 / 1 | 0 | 完成 | BLOCKED |
| 候选发送前超限 | BLOCKED_CONTEXT_BUDGET，y=null | 0 / 0 | 0 | 完成 | BLOCKED |
| EPR 失败事件写入异常 | AUDIT_PERSISTENCE_FAILURE | 1 / 中止结算 | 0 | 停止 | BLOCKED |
| EPR 所有者释放异常 | INFRASTRUCTURE_CENSORING | 1 / 中止结算 | 0 | 停止 | BLOCKED |
| 故意漏记已发送的规划步 | 步骤完整性失败 | 损坏账本 0 / 中止结算 | 0 | 停止 | BLOCKED |

截断场景下 EPR/CONTINUE 为零对，Rescue/Harm 为 null；REPLAN/CONTINUE 为一对，Rescue/Harm 均为 0。执行后 Final Answer 超限的附加用例保留 1 次规划和 5 次受控工具成本，最终请求数为零。

## Acceptance Checklist

- [x] 六 Hash、原 Source Prefix 和继承预算绑定通过回归。
- [x] C4 原始目录 125 个文件、七份 Manifest 在核验前后保持一致。
- [x] 公开义务、证据、依赖、错误、部分结果与原合法工具在独立投影中可追溯。
- [x] 截断可识别，零重试、零纠正、零工具、零最终请求，y=null。
- [x] 首因、异常链、Provider usage、原快照及派生 fixture 摘要可复核。
- [x] 可结算分支的步骤三方一致，故意不一致时阻断 Parent。
- [x] 未裁决的 EPR 不进入有效配对，独立 REPLAN 按完整性状态继续或停止。
- [ ] 使用与 C4 worker-0 身份一致的真实 Tokenizer 和生效模板复算历史 Token，并证明紧凑请求在 6,656 上限内。

## Known Issues

真实 Tokenizer 和模板身份缺失，生产配置缺少可用的 C5 计量绑定。当前预算门会在发送前停止。工程上已能检测截断和正确结算，但一次历史响应与合成成功样例均不能证明 Qwen 会在 1,024 输出 Tokens 内生成合法候选。vLLM 版本仍为 UNKNOWN。

## Remaining Work

使用获准的本地 Tokenizer bundle、模板、可信来源摘要和相应本地渲染环境完成 12 条历史输入校准，并复测 A/B 和真实窗口适配。若 B 超限，保留阻断。完整离线验收通过后才准备重新冻结代码、新 Manifest、新 Run ID 和新的单次用户授权。

## Status: BLOCKED

缺少真实模型窗口验收的必要资产。未签发 C5_OFFLINE_REPAIR_PASS_AWAITING_NEW_LIVE_AUTHORIZATION。研究数据资格为 false。

## Git Commit

实现基线为 4c482d28ffdf087c4eb83e57855393083208ed6d。2026-12-10 用户明确要求推送后，交付目标为当前实验分支 origin/exp/p2-d10c-epr-integration。
发布前复核了 481 项 JUnit 凭据、16 项 Provider 审计回归记录、代码与 Fixture Hash、13 个受保护基线文件，并通过 compileall、git diff --check 和敏感内容扫描。
本次仅更新发布说明及其 Manifest 摘要，沿用上述已通过的测试结果。具体发布 Commit 与推送结果见 Git 历史和交付回复。C5 验收状态继续为 BLOCKED，真实 Tokenizer 和模板窗口计量待完成。
