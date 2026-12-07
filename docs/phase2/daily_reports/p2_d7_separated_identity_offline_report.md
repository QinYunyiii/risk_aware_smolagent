# P2-D7 — Separated Identity Preparation Offline Acceptance

日期：2026-12-07（Asia/Shanghai）。**Offline Status: PASS**。
真实执行状态：**AWAITING_SEPARATED_STAGE3_APPROVAL**。

## Objectives

用户已明确确认“独立完整身份准备＋短时在线复核”的离线实施。
本日完成最小生产准入接线和离线验收，没有执行 4 小时长扫描或任何真实模型实验。
原身份门禁、两次失败记录不被事后改判。

## Work Completed / Files Changed

- `separated_identity_remote.py`：内存中包装原 collector，完整准备执行精确一次七文件
  Hash；在线复核只做文件元数据/链接身份检查，明确不输出重算权重的声明。
  对每个打开文件核验 fstat，并在扫描前、文件读后、全量读后、metadata 完成后核对路径。
  保留原容器/Worker/进程/证书/GPU 映射验证，原 collector 源文件未修改。
- `separated_identity_evidence.py`：直接用原 validate_metadata 核验准备 Hash，再绑定
  当前 refresh 快照与稳定身份字段，生成独立组合 proof。observed_at 和有效期以准备结束
  为准；原证据验证器不被修改，不把旧时间续期，也不伪造旧格式来接受 metadata-only。
- `separated_identity.py`：两阶段父准入、持久 Nonce 和 DurableQuota，准备单次、
  收据一次性消费、逐阶段 SSH 和单 GET 配额、失败停批。完整 SSH/stdout/stderr/释放收据
  与 Manifest 复用现有机制。审计写入失败也先执行本次代理清理；不触碰其他进程。
- `separated_identity_preflight.py`：新组合证据的 sealed 在线门禁，复用原单 GET 的
  TLS/Peer/零重试/客户端释放主体和原 D7 Adapter，不改全局 decoder。
- `d7_admission.py`：原 D7Session 增加明确绑定的两阶段父引用；只有当前新父授权允许
  使用新 preflight 类型。原来源预算、Nonce、Restore、Runner、Safety/Replay/Verifier
  保持不变。普通单阶段授权不能因该改动扩成 4 小时准备。
- `run_p2_d7_separated.py`：默认计划零网络；真实入口必须新的双阶段明确授权与新 Run。
- `prepare_p2_d7_separated.py`：验收后生成独立未批准提案，旧 Manifest 不覆盖。
- [协议 v1](../p2_d7_separated_identity_protocol_v1.md)、机器验收、授权申请和测试。

## Bounds / Evidence Meaning

完整准备最多 14,400 秒、1 SSH、原七文件 16,381,550,382 bytes；
在线阶段最多 1,050 秒、1 SSH/120 秒、1 GET/30 秒；合计最多 15,450 秒、2 SSH、1 GET。
该额外资源范围尚未授权真实执行，也不能保证在当前 I/O 竞争下四小时足够。

原任务共享预算仍为 **10 请求 / 50,000 Joint Tokens / 12 工具 / 900 秒**。
准备阶段不创建 Source 子 Session，在线阶段再创建；Restore 后没有任何预算重置。
Source 上限 1 请求/9,216 Tokens/2 工具/180 秒及 CONTINUE 最低预留保持原样。

新的身份角色明确为“先前完整 Hash＋当前元数据/进程复核”，与当次在线完整扫描有区别。
收据必须在完整准备结束后 600 秒内准入，最大寿命 3,600 秒，覆盖原 900 秒任务。
任何文件集合/大小、Hash、device/inode、路径/链接、mtime/ctime、Worker 或参数变化均拒绝。
不抵抗可篡改系统元数据的管理员，不直接证明 GPU 加载字节；继续披露 vLLM UNKNOWN，
research_dataset_eligible 始终 false。

## Commands and Tests

本地现有 `.venv`，使用审计驱动禁止 Socket 连接及未批准子进程；Fake SSH 和 MockTransport
均为隔离 Fixture。原 expected 仅供测试 Provider/断言，不进入模型 Prompt。

```bash
OFFLINE_RECEIPT=runs/phase2_p2_d7_separated_offline/p2_d7_separated_20261207_001/accepted_tests.json \
.venv/bin/python runs/phase2_p2_d7_separated_offline/p2_d7_separated_20261207_001/offline_tests.py \
  tests/test_separated_identity.py tests/test_p2_d7_contracts.py tests/test_p2_d7_gate.py \
  tests/test_p2_d7_budget.py tests/test_p2_d7_provenance.py tests/test_standing_authorization.py \
  tests/test_continue_output_contract_v2.py tests/test_identity_progress.py \
  -q --tb=short \
  --basetemp=runs/phase2_p2_d7_separated_offline/p2_d7_separated_20261207_001/pytest_accepted

.venv/bin/python -m compileall -q src scripts tests
git diff --check
.venv/bin/python scripts/run_p2_d7_separated.py --mode plan
```

## Test Results / Acceptance

**519 passed / 0 failed / 0 skipped / 0 deselected**，实测约 66.35 秒。
其中 81 项新两阶段测试，419 项原 D7/授权/Wire 回归，19 项诊断工具回归。
不声称本轮全仓测试，也不重复历史 95 样本或 96 CP 审计。

- 完整 Hash、精确读取量、零读取 metadata refresh、原结果返回语义通过。
- 文件读前/读中/读后替换、截断、增长、链接改向、错误大小/缺失、部分校验均拒绝。
- 陈旧/未来/过期证据、参数/CA/进程改变、伪造完整声明、错误源码/程序/原始 stdout Hash
  拒绝；旧授权不能扩权，候选、Worker、预算、生成配置变化拒绝。
- 持久 Nonce/收据重放、分阶段上限、总时限和在线起点篡改拒绝。
- Fake SSH 真实生产函数路径验证：退出 255、超时、Popen 失败、释放失败、审计磁盘失败
  均停批；每次只一个进程，资源清理仍执行，Manifest 匹配。
- Mock GET 验证严格 CA/hostname/Peer、模型身份、单次请求、零重试与客户端释放。
- 新组合证据驱动原 Mock Source→CP→独立 Restore→CONTINUE：一 CP、原 Verifier 通过，
  六 Hash/首次输入一致、同一账本/预留不变、资源释放；明确 OFFLINE_FIXTURE_POSITIVE。

首次专项运行 49 passed/1 failed，为测试错误禁止内嵌原 collector shebang 中的 python3
字样；修正无意义断言后保留失败记录，再完成最终验收，没有放宽身份/安全条件。

## Historical Protection / Resources

本轮初始 HEAD `39274a61edcf7f32364053c534f2aa1373fddb79`，工作区干净。
基线 715 个原跟踪文件中，最初代码验收时只修改 `d7_admission.py`，其余为新增文件；
随后 README 仅追加本轮状态。原 v3 Manifest 的 38 个依赖全部匹配，原 collector、
工具、答案 Schema、原 Verifier、任务预算均未修改。
旧 Stage 3 Manifest SHA 仍为
`2eb161c8f7475aedcceb1409bc1f20a6d55005018bf313e29e17e0090e12a453`，旧两次真实 Run
根 Manifest 不变。本版本使用全新提案，不把旧离线收据冒充新依赖验收。

真实 SSH、认证 GET、TLS、Qwen、全量权重扫描、真实 CP、GPU/vLLM 操作均为 **0**。
私有离线审计根：`runs/phase2_p2_d7_separated_offline/p2_d7_separated_20261207_001/`。
代码提交后，仅运行离线提案生成器，再提交新 Manifest/授权申请；GitHub 交付单独记录。

## Remaining Work / Git

离线工程链路通过不代表磁盘性能恢复、不保证真实 Gate 能成功。后续只有收到新的完整双阶段
授权后，才允许执行约 16.38 GB 读取和原单任务；授权应绑定最终 HEAD、新 Manifest SHA、
资源预算和代理清理范围。没有新增真实标签，不重试原 Run，不扩大到其他任务。
本日完成后停止，等待审核；新代码冻结 Commit 和提案 SHA 记录在独立授权申请中。
