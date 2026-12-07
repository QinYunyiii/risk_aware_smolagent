# P2-D8 Engineering Readiness Report

日期：2026-12-08（Asia/Shanghai）。开始基线 `dd23f1b0d30ee270582d19413e609db5a607cdb8`，main，工作区干净。`git fetch origin` 成功，当时本地领先 1、远端独有提交 0。

## Objectives

按用户本轮附件的一次性批准，补齐原 12 个新实例的 Source→公开 CP→三动作独立恢复生产接线；关键工程 Gate 通过后直接进行既有 worker-0 的只读预检和一次真实 Pilot。没有授权48扩展、模型训练或远程服务/GPU修改。

## Local Environment Work

新增 `d8_cases/admission/provider/runner/live/results` 六个范围明确的模块、准备与生产 CLI、专项测试。新 API 写操作只落在项目 TaskEnvironment 的独立本地 SQLite Benchmark 数据，模型不能访问真实业务系统。

当前 Codex 环境已有 API Key 和 CA 环境变量（只检查存在性，不输出值）；本地旧转发通过 PID、启动 ticks、命令、监听 inode 所有权检查，未创建隧道、未做 TCP 网络探测。磁盘约929GiB可用。预检将复用严格 TLS/鉴权和原 SSH 身份，不启动或重启服务。

## Work Completed

- 复用12个指定模板纯函数，使用已提案的显式新 n 和新身份；原 TaskSpec/公开合同/原 Verifier 的正反例及 F0–F6 本地故障路径通过。F3 的合法替代参数验证使用新 n，不借用旧 seed%100 解释；不向真实 Provider提供参考路径。
- 最新用户要求固定 worker-0，在新执行 Manifest 明确覆盖旧双 Worker 候选分配；保留旧七份提案与历史数据。
- 新生产批次准入绑定冻结代码、Manifest/实例 Hash、批准来源 Hash 和持久 Nonce，限制12个顺序 Source及冻结动作顺序；不复用旧单 CP 授权。CLI 默认只显示计划，真实执行仍须完整参数及本轮已批准范围。
- Source 只在完整 ActionStep 结束后检查公开错误/重复同Observation/第三次工具尝试，不读取未来Verifier或隐藏Fault来选CP；一个任务最多一个主CP，不补样。
- 通过既有真实三动作引擎做独立 Restore、六 Hash、Memory/Workspace/SQLite/Runtime/Fault/Tool 隔离、ReplayGuard、安全门禁、公开 RETRY、真实 Qwen REPLAN 和原 Verifier。新工厂仅接入严格 typed final_answer及实际原生candidate，原Runner与Verifier文件不改。
- Source和各动作账本独立、Source物理成本一次、每分支继承同一累计 Runtime；父任务/批次持久预留。模型336/Joint1,800,000/工具408硬上限不变，不借其他动作余量扩单分支预算。
- 每个Provider故障保留原响应/异常、删失、未知保守占额并停批，零自动重试；客户端和响应关闭，代理只清理本次PID及启动时间匹配者。
- 保存25字段公开X_t和既有18特征溯源，预算耗尽/NA/Veto/基础设施删失分开；分支成本和Source成本分开；新增描述性配对统计，不训练。
- 同一worker-0分两个预排身份epoch，每个6任务；复用原只读完整Hash＋轻量metadata核验实现，明确新批次allowlist绑定和时效。详细边界见 `docs/phase2/p2_d8_pilot_execution_addendum.md`。

## Remote Environment Work

截至工程冻结，实验 SSH、GET、TLS、Qwen、GPU、vLLM 操作均为0。后续真实预检/执行由独立最终报告记录，不把本报告的Mock结果当真实结果。版本无法证明时仍UNKNOWN，research_dataset_eligible=false。

## Commands and Tests

```bash
.venv/bin/python scripts/prepare_p2_d8_pilot.py
OFFLINE_RECEIPT=runs/phase2_p2_d8_engineering/p2_d8_engineering_20261208_001/test_receipt.json \
  .venv/bin/python runs/phase2_p2_d8_engineering/p2_d8_engineering_20261208_001/offline_tests.py -q \
  tests/test_p2_d8_pilot.py tests/test_p2_d8_design.py \
  tests/test_model_backed_safety.py tests/test_model_backed_branch_isolation.py \
  tests/test_model_backed_budget_classification.py tests/test_p2_d7_contracts.py \
  tests/test_intervention_expansion_verifier.py tests/test_separated_identity.py \
  --basetemp=runs/phase2_p2_d8_engineering/p2_d8_engineering_20261208_001/pytest_accepted
.venv/bin/python -m compileall -q src/risk_agent/collection/d8_*.py \
  scripts/prepare_p2_d8_pilot.py scripts/run_p2_d8_pilot.py tests/test_p2_d8_pilot.py
.venv/bin/python scripts/design_p2_d8.py --check
git diff --check
```

结果：**308 collected / 308 passed / 0 failed / 0 skipped，34.47秒**。含原23项设计检查、新24项D8检查和直接复用模块的相关安全/隔离/Verifier/身份回归，未重复全仓审计。新D8中一个测试经过正式批次/Provider入口执行全部12个Mock Source和三动作检查；oracle仅属于测试终答，未纳入生产模块。

离线audit hook禁止真实socket连接及非白名单子进程，成功实验网络0；记录两项被阻止的环境探测：socket.bind和uname，不是已完成网络请求。早先默认/tmp运行有307通过、1个旧测试因要求Run在仓库runs下失败；随后一次测试目录父级未创建导致setup错误。两项是本地测试组织问题，均修正后以上308全部通过，未修改路径安全门禁或掩盖失败。开发过程中的D8普通接线失败已修正并由最终测试覆盖。

## Acceptance Checklist

机器收据 `docs/phase2/audits/p2_d8_engineering_acceptance.json` 为PASS；Manifest SHA：

`75a735632184bd5caf9c35dacfab9f7b583f957e7a311e58001f3f368dd544d8`

关键Gate：新实例/四域类型合同、原Verifier、Source/三动作Mock生产路径、六Hash/存储隔离、预算继承、父累计预算、Nonce重放、Worker/候选/动作越界、Retry/API写安全、故障停批和资源释放、公开特征截止均通过。738个原有受控文件Hash匹配，无历史Run/标签/Verifier更改。compileall/diff check及设计可重现检查通过。

## Known Issues / Remaining Work

真实vLLM加载版本尚未知；只读软件元数据核验不承诺解决歧义。真实RETRY数量、有效CP和效果均UNKNOWN；不能用Mock预先填真实标签。共享服务器负载和收据新鲜度可能导致删失/部分完成，禁止以延长预算/重试解决。CLI、身份复合证据、弱权限本地批准模式不等于独立外部安全沙箱/签名证明。

本轮用户已批准工程通过后的一次12任务真实Pilot，故无需再申请普通逐任务审批。先冻结并提交这些代码/配置，随后只读预检，前置失败立即保留证据停批。真实数据与统计交付另见最终报告。48扩展与风险训练保持未执行。

## Status: PASS

这里的PASS只指离线工程验收，不预先宣称真实Pilot或研究效用通过。完整执行冻结Commit由实际运行授权记录与Git历史记录，避免在提交内容中自引用自身Hash。
