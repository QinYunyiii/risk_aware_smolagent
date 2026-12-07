# P2-D7 Stage 3 — Single-Task Real Gate Attempt

日期：2026-12-07（Asia/Shanghai）。**Status: STAGE3_FAILED**。
失败层：**SSH 身份预检 / INFRASTRUCTURE_CENSORING**。
没有进入 Source，不赋 y_continue=0，不判模型或 Agent 任务失败。

## Authorization / Local Environment Work

用户明确批准本次唯一任务，新增授权记录：
`USER_CONFIRMED_P2_D7_STAGE3_20261207_01`。

- 执行 HEAD：`47dca25f989170b92c66c3b5d5ba7ea91624cf46`。
- 冻结代码：`02b94ebc5f7c4b932463237f310520292cbc4fb8`。
- 批准的提案 Manifest SHA-256：
  `2eb161c8f7475aedcceb1409bc1f20a6d55005018bf313e29e17e0090e12a453`。
- Task：`iexp_data_crossledger_balance_001`；worker-0；没有替换或 Failover。
- 新 Run：`p2_d7_single_positive_20261207_001`。
- 私有 Run：`runs/phase2_p2_d7_single_positive/p2_d7_single_positive_20261207_001/`。
- 独立授权及本地核验：
  `runs/phase2_p2_d7_stage3_authorizations/USER_CONFIRMED_P2_D7_STAGE3_20261207_01/`。

执行前 HEAD、干净工作区、Manifest SHA、全部冻结依赖、Stage 2 PASS 收据均匹配。
已有 API Key 可读，只记录存在性；本地 CA 可读并建立严格证书与 hostname 校验 Context。
现有转发的 UID、PID/启动 ticks、完整 argv 和 worker-0 监听 socket 归属验证通过。
这些本地检查没有 HTTP/TLS/SSH 请求，不等同于本次远端模型身份或服务可用性验证。

原生产入口仅调用一次，没有修改冻结代码或绕过父 Session：

```bash
.venv/bin/python scripts/run_p2_d7_single_positive.py --mode live \
  --approval-reference USER_CONFIRMED_P2_D7_STAGE3_20261207_01 \
  --approved-repository-commit 47dca25f989170b92c66c3b5d5ba7ea91624cf46 \
  --approved-manifest-sha256 2eb161c8f7475aedcceb1409bc1f20a6d55005018bf313e29e17e0090e12a453 \
  --confirm-live-single-task \
  --output runs/phase2_p2_d7_single_positive/p2_d7_single_positive_20261207_001 \
  --run-id p2_d7_single_positive_20261207_001
```

完整 stdout/stderr 留在独立私有授权目录，不上传凭据和原始 SSH 配置。

## Remote Environment Work / Direct Evidence

唯一 SSH 使用既有专用身份、严格 known_hosts、BatchMode、ClearAllForwardings，
没有建立任何新转发。SSH Client Log 直接记录公钥认证成功，并发送：
`python3 - --worker-id worker-0 --engineering-pilot`。

冻结的 120 秒期限内未收到完整元数据，supervisor 触发 TimeoutExpired，
按原逻辑向本次 SSH 进程组发送 SIGTERM 并回收。SSH Log 结束为 `Killed by signal 15`，
SSH 进程返回 255；没有远端 `Exit status`，不得把 255 当成远端 collector 的退出码。
monotonic 实际耗时 **120.122548929 秒**；Raw UTC 仅作为原始时间证据保留，不用于重算预算。
`server_metadata.stdout` 为 **0 bytes**。

异常链：

1. SSH supervisor：120 秒 TimeoutExpired。
2. OpenSSH Client：signal 15 / return code 255。
3. StandingPreflight：LiveAdmissionDenied，`SSH_FAILED_STOP_NO_RETRY:255`。
4. D7 Collector：PREFLIGHT_CENSORING，source_attempted=false。
5. Gate：STAGE3_FAILED / INFRASTRUCTURE_CENSORING。

TimeoutExpired 在冻结代码中被捕获，原始审计保存 local_timeout=true；上述链条由该标志、
原代码路径和实际 SSH 日志对应，未伪造不存在的 Python traceback。
入口正常产出停批结果后返回进程码 0，runner.stderr 为空；这不代表 Gate 成功。

仅能确认认证通过、命令已发送、完整身份检查未完成。不能确认远端容器、模型权重、Worker
身份或 collector 停在哪一步；不能推断是权重读取慢、GPU 负载、网络、TLS 或模型故障。
远端命令最终终止状态为 UNKNOWN；本轮没有第二次 SSH 核实或管理远端进程。
认证 GET 未执行，因此没有 HTTP 状态码、Model ID 或新 TLS Peer 成功/失败结论。

## Actual Execution / Cost / Verifier

| 项目 | 实际结果 |
|---|---|
| SSH / 只读命令 | 1 / 1，未完整返回 |
| 认证 GET / Qwen 请求 | 0 / 0 |
| Source / CP / Restore / CONTINUE | 0 / 0 / 0 / 0 |
| Prompt / Completion / Joint Tokens | 0 / 0 / 0 |
| 工具尝试 / Provider Wall Time | 0 / 0 秒 |
| Final Answer 原始类型 / Schema | 未产生 / 未执行 |
| 原 Verifier / 逐项检查 | 未执行 / 无结果 |
| 六 Hash / 首次模型输入 / 实际 Wire Hash | 未产生，不能填模拟值 |
| y_continue / Rescue / Harm | null / 不适用 / 不适用 |

原共享 10 请求、50,000 Joint Tokens、12 工具尝试、900 秒和 Source/CONTINUE 分阶段预留
均未变更。预检失败发生在 Source 配额分配前，任务累计账本 claims 为空并已停止。
没有重置预算、补发 Source、重复执行、替换任务或切换 Worker。

## Resources / Integrity

SSH 进程已回收，本地对应 PID 已不存在。本次 SSH stderr 留有 Windows TCP 代理的
PID 与 UTC 启动时间收据；现有本地清理函数检查后返回 **OWNED_PROXY_EXITED**。
因此没有执行 Stop-Process，没有通过历史 PID 或名称终止其他进程。
本次没有新建隧道；事后仅用本地 /proc 再次确认原 worker-0 转发仍归属同一现有进程。
没有模型客户端需要关闭，没有远端服务重启、GPU/vLLM 配置修改或远端进程管理。
不能把这些本地资源证据表述为远端 Worker 健康检查通过。

根 Artifact Manifest 的 **15 个成员**和 SSH 子 Manifest 的 **5 个成员**全部 SHA-256/
长度匹配（子成员与根成员有重叠，不称作 20 个独立文件）。根 Manifest SHA-256：
`f66b990c5a7ab6e75113b33384becbab1e05889796c1bff87dda17a69cfc39ae`。
后处理写在独立授权审计目录；没有修改封存 Run、批准的提案 Manifest 或历史 Run。

父收据真实记录 closed=false、failed=true、durable quota stopped=true。
本报告不将 closed 改成 true；失败标志、停止配额及已占用的父授权/Run Nonce 阻止复用。
没有创建 Source/CONTINUE 子 Session；后续尝试必须另行明确授权，不能续跑本次 Run。

## Commands and Tests / Artifacts

运行后的本地只读核验：Manifest SHA/长度、失败状态、未发模型请求、未赋任务标签、
SSH PID 已回收、代理退出、既有监听归属、冻结代码与提案不变，全部通过。
执行 compileall 和 git diff --check。生产代码未变，本轮不重复上轮 419 项离线测试，
也不把上轮数量当作本次真实验收结果。

新增[机器可读结果](../audits/p2_d7_single_positive_results.json)及本报告，README 更新本次状态。
原始 SSH stderr、SSH Client Log、超时/释放/配额收据、异常链、授权记录全部私有保留。

## Remaining Work / Final Status

**STAGE3_FAILED**：本次未取得真实正例，不能声明 P2_D7_PASS。
研究资格继续为 **research_dataset_eligible=false**；没有新增训练样本、模型训练或恢复率结论。
根因尚未确定。本轮不延长超时、不修改身份 collector、不追加诊断连接、不重试 Stage 3。
完成证据交付后停止，等待审核。

## Git Commit

实验执行基线为上述批准的 `47dca25...`。报告及 README 的随后文档提交单独记录，
不改变本次执行 Commit、原始证据或用户批准的 Manifest SHA。
