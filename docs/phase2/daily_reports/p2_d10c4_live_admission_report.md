# P2-D10-C4 — Trusted Production Admission Report

日期：2026-12-09，Asia/Shanghai。

最终状态：**D10C4_OFFLINE_ADMISSION_PASS_AWAITING_USER_APPROVAL**。

单任务可信生产入口、父/子授权、持久 Nonce、同预算执行和动态 Schema 绑定已完成离线验收。
**没有真实 SSH、GET、Qwen、Source、Checkpoint、Restore 或动作执行；没有生产 Nonce/父 Session/Run。**
Mock 成功不是实际 Qwen Gate 成功。vLLM 版本仍 UNKNOWN，研究资格 false。

## Objectives

沿用 D10-C 已完成的 EPR 算法模块，补齐正式生产准入，生成新的独立单任务申请并停止。
不重建 Evidence/Obligation/Validator/ControlledExecutor，不改变研究定义、任务、故障或 Verifier。

## 基线与前置 Gate

- 实际起点 HEAD：`967cf161610ec33211e4369c73d9f4c6a2129771`，分支 `exp/p2-d10c-epr-integration`，工作区干净。
- 起点代码冻结 `0a40a146d6c27499e1739f38721a0325d1231c54`，旧 Manifest SHA `220242d0ee52a01133a0e96c70a7b483537a156e56456344ede2f1a3632d5b9d`。
- 完整阅读 C4 指令、仓库规范/指南/README、D10-C 报告、原生产授权/Session/Nonce/Quota/身份/SDK/Source/Restore 实现。
- 开始时保存 905 个跟踪文件 SHA 和原历史 Manifest；沿用已通过 D10-C 离线 Gate，未重复 D10-A/Train95/96 CP 审计。
- 旧 D8/D9 Grant 固定各自的任务，旧 Native Scope 不允许 EPR，无法作为本次生产许可；原 offline-only 检查必须保留。

## Local Environment Work / Work Completed

具体接口、信任模型和调用顺序见[设计](../p2_d10c_live_admission_design.md)。

1. 在原 Native Session 注册两个精确 C4 Scope，EPR 不进入旧 B1/B2；子 Session 要求确切父 Verifier。
2. 使用原 NonceLedger 与可信本地账户持久库，三类 reference/nonce/run 永久 Claim；不创建平行生产 Ledger。
3. 使用原 DurableQuota 和 AuthorizationSession，父/子请求双重预留和结算，Source 计一次；未知用量留最坏预留并停批。
4. 用户确认沿用既定本地账户信任模式，新增实际用户事件的内存见证；自填审批 JSON、CLI flag 和伪造对象不能发放执行权。
5. 新单任务合同绑定全部 HEAD/Manifest/Task/Fixture/Answer/PublicView/Schema/Prompt/Verifier/模型/生成/采样/预算/身份/有效期/Nonce Scope。
6. 原 D93 V2 身份/严格 SSH/GET body 通过新的 C4 父入口接线，2 SSH/1 GET/1 完整准备/权重读取上限均固定。
7. 复用原生产 SDK/HTTP/RecordingModel/Safety/Replay/Monitor/ResourceLease；客户端和真实 Wire 必须属于当前父/子 Session。
8. 原 Planner 仅提取纯 `bound_schema` 方法供两端共用；上下文绑定后、候选发送前保存实际动态 Schema Hash，防止假 Hash 或实际 Wire 不一致。
9. 原 Source body 注入首合格公开边界；原 C/RP engine 和原 EPR branch 均保留，真实入口不能扩大任务/Worker/动作/预算/模型/Run。
10. 三分支核对六 Hash、输入与 Source 预算，独立 Agent/Model/Client/Session/Runtime/预算/workspace/SQLite。
11. 验证完整性、身份、计数回退或清理失败时停止。原 Final Answer Contract 和 ExpansionVerifier 没有改动。

### 确认与身份的实际信任含义

本次不是独立 Operator 签名，也不声称能抵抗本地账户主动执行恶意 Python、改写代码或回滚自身状态。
这是用户之前明确选择的 `USER_CONFIRMED_LOCAL_NOT_INDEPENDENTLY_SIGNED`。
可信交互宿主必须提供本次实际批准消息，包含新最终 HEAD、Manifest SHA 和新引用；不允许从文件自行宣称已批准。
本阶段没有发放真实用户见证。当前服务器身份/服务/软件版本均未重验，保持 UNKNOWN。
V2 证明基于严格 SSH 与 challenge/clock，日志明确标记 local-account V2，不能写成独立签名。

## 新版单任务材料

- [Manifest v2](../audits/p2_d10c_single_task_manifest_v2.json)。
- [离线验收收据](../audits/p2_d10c_live_admission_acceptance.json)。
- [授权申请 v2](../p2_d10c_single_task_authorization_request_v2.md)。
- [预检计划](../../../configs/p2_d10c_production_preflight_plan.yaml)。

唯一任务仍为 `d10c_data_twostage_threshold_total_001`，worker-0 / Qwen3-8B；任务与预算没有扩张。
拟用新 Run `p2_d10c4_prospective_single_20261209_001`，其真实目录尚未创建。
Manifest 状态为 `PROPOSED_NOT_APPROVED_NOT_EXECUTABLE`，approval/reference/nonce 均未激活。
未来 CP/六 Hash/Source Prefix/双账本/实际动态 Schema Hash 保持 null，没有复制 Fixture Hash。

父任务硬限维持 **19 请求、118,432 Joint Tokens、20 工具、26 步、900 秒**。
Source+各分支共同外层 9/50,000/8/10/300，Source 子上限 3/27,648/3/3/90；原 v2 快照预算不改。
EPR 一候选、零纠正、一最终答案、最多五工具，规划仍在相同剩余预算内。
预检另有 2 SSH/1 GET/最多一次完整准备/16,381,550,382 bytes/14,550 秒；不创建 Tunnel 或修改服务/GPU。

## Commands and Tests

```bash
.venv/bin/python -m pytest -q \
  tests/test_p2_d10c4_admission.py tests/test_p2_d10b_epr.py \
  tests/test_p2_d10c_epr_integration.py tests/test_model_backed_intervention.py \
  tests/test_model_backed_branch_isolation.py tests/test_model_backed_safety.py \
  tests/test_live_gate_authorization.py tests/test_user_confirmed_admission.py \
  tests/test_separated_identity.py tests/test_checkpoint_v2_isolation.py \
  --basetemp=runs/phase2_p2_d10c4_offline/pytest_final_20261209_c4c \
  --junitxml=runs/phase2_p2_d10c4_offline/d10c4_offline_20261209_001/acceptance_pytest.xml
.venv/bin/python -m compileall -q src scripts tests
.venv/bin/python scripts/prepare_p2_d10c4_admission.py --mode build \
  --code-freeze-commit c7a8672aa5e8b3514ede3aed9fc5acd5922ed156
.venv/bin/python scripts/prepare_p2_d10c4_admission.py --mode validate \
  --code-freeze-commit c7a8672aa5e8b3514ede3aed9fc5acd5922ed156
git diff --check
git diff --cached --check
```

旧 separated-identity 的一个正向测试把生产输出放在默认 `/tmp` 时，被未改动的私有 `runs/` 路径门禁拒绝。
因此最终使用全新、单独的仓库 `runs/.../pytest_*` 作为 basetemp；原门禁和旧测试均未修改。
早期临时 Fixture 目录保留，没有清除或覆盖历史 Run；这不构成真实采集。

## Test Results

| 范围 | Passed |
|---|---:|
| 新增 C4 授权/准入/身份/动态 Schema/预算/清理 | 66 |
| D10-B EPR | 108 |
| D10-C Fake E2E/合同/执行 | 70 |
| 原模型干预 | 25 |
| 分支隔离 | 3 |
| Safety/Replay | 17 |
| 原授权 Session | 39 |
| 原用户确认模式 | 37 |
| 原 separated identity | 81 |
| Checkpoint v2 隔离 | 7 |
| **合计** | **453** |

最终 **453 passed，0 failed，0 errors，0 skipped**；控制台 75.17 秒，JUnit 75.156 秒。
没有重复无关全仓测试。

拒绝覆盖：错误/过期/扩大 Grant、所有合同 Hash、Task/Worker/Generation/采样、旧 reference/nonce/run、
缺用户确认、自填 JSON、任意 Verifier、Fixture 提升为 live、未恢复 CP、旧 Session/预算计数回退、
Fake/Arbitrary/未绑定 Client、裸 HTTP、未验证 TLS/Identity/V2 nonce、实际动态 Schema 与 Hash 变化。
预算覆盖 Source 只计一次、相同 Source floors、候选/最终答案真实走 SDK Recorder、未知 Usage 预留、超限和清理失败停批。

独立验收生产者随后以 exact MockTransport/FakeSSH 运行当前冻结代码：
2 次 FakeSSH、1 次 Mock GET、Source+三动作，共 **15 次 Mock 模型发送、540 合成 Joint Tokens、16 次工具**。
六 Hash/Source 预算、三分支隔离、清理和动态 Schema 预先注册均通过。
这些 Usage 和路径由手工脚本决定，只用于工程预算测试，不能作为 EPR Token 节省或恢复收益。

新 Manifest 与验收 JSON 通过 Draft 2020-12 Schema 及跨文件/代码/预算 Hash 校验；
253 个 Git 中的依赖由冻结 Commit 的实际 blobs 核对，另有 1 个私有只读 SSH argv 证据单独校验。
compileall、diff 检查和敏感扫描通过。没有下载或安装依赖。

## 历史数据与资源保护

起点 905 个跟踪文件中，仅 3 个必要代码文件改变；其余 902 个均匹配起点 SHA。
旧 D10-B/C 收据、报告、Schema/标签与原 Verifier 不改写，历史代码版本仍可追溯。
两个 D9 Run 原 Manifest 和 **5,552** 个成员全部匹配；没有重跑历史统计或选择样本。

实验 SSH、真实 GET/TLS/Qwen、GPU/vLLM/Docker 操作、真实 Source/CP/Restore/动作、训练均为 **0**。
生产 Nonce、真实父 Session、真实 Run、实际用户确认见证均为 **0**。
只创建明确隔离的 Fixture 文件/SQLite/Session/模型池；只清理本次测试资源。
既有 Tunnel、用户其他进程和远端 Worker 未触碰。
GitHub Push 仅为本次授权的代码交付网络操作，单独记录，不混称全部网络为 0。

私有基线、JUnit、Hash/敏感扫描和交付收据位于
`runs/phase2_p2_d10c4_offline/d10c4_offline_20261209_001/`；
额外 Mock Suite 为唯一 `receipt_fixture_*` 目录，不是未来真实 Run，也不上传 GitHub。

## Files Changed / Git Commit

- 原 Native 授权文件：两个新精确 Scope 与父 Verifier 接入。
- 原用户确认文件：可信本地账户事件见证；旧 B0/B1 路径保留。
- 原 Planner：提取权威动态 Schema 绑定方法，算法行为不变。
- 新 `src/risk_agent_epr/live/`，两个入口/验收脚本、一个 Schema、一个测试模块。
- 本轮设计、Manifest v2、验收、预检计划、新申请和本报告。

代码冻结 Commit：`c7a8672aa5e8b3514ede3aed9fc5acd5922ed156`。
Manifest v2 文件 SHA-256：`d7ab3bbd9b01cd79d5faf949067e003adbe486dd597a2319fcd9a98c2e9137f0`。
最终文档交付 HEAD 见 Git 和交付回复，新授权必须明确绑定它；不在同一文件提交中伪造自引用 SHA。
正常 Commit/Push 至当前实验分支，不改写历史、不自动合并 main。

## Known Issues / Remaining Work / Status

软件离线准入条件满足；当前服务器、身份新鲜度与通信现状未核验，真实候选生成能力未实测。
实际用户批准、持久生产 Session 和本次只读预检仍是运行门禁，不能用 Mock 成功替代。
收到新 HEAD/新 Manifest 的一次明确用户批准后，才可由可信宿主调用已实现入口。
本阶段不自动运行真实 Gate，不复用旧批准，也不训练或宣称算法收益。

**D10C4_OFFLINE_ADMISSION_PASS_AWAITING_USER_APPROVAL**。
