# P2-D10-C6 Remote R1 终端修复与单任务授权申请

2026-12-13，修复前的交付版本为 `76e14a9fff0d9538fff575499de3be78fc4a6384`。

## Objectives

在本人的 WSL 控制终端显示 R1 的授权范围，避免本地转发缺失时先消费一次性授权。

## Local Environment Work

上一版的就绪检查核验了代码、计量收据、测试、密钥可用性和 CA，漏掉了终端读写和本地监听。用 WSL Python 3.12.3 和实际伪终端复现了 `UnsupportedOperation: File or stream is not seekable`。原代码以缓冲的 `r+` 模式打开字符设备，在显示确认行前失败。

本机只读排查时，WSL 和 Windows 均无 8000、8001 监听。原 SSH 转发记录中的进程及控制套接字均已失效。冻结的 worker-0 地址为 `https://localhost:8000/v1`。没有对该地址发起探测。工作区最初干净，原 R1 输出目录不存在。

## Remote Environment Work

本次修复与验收阶段实验服务器 SSH、HTTP 和生成请求均为零。复核 12 月 12 日唯一一次独立 CPU 验收的原始帧、程序、环境、17 个输入和响应、校准与清理记录。独立收据的源版本为 `5fc7837e8c2f0db2469677a41761532bd4a5b9ac`。计量程序、Spec、校准输入均与该次一致。历史 SSH 观测没有独立签名。未来 Gate 仍须重新核验当前 Worker 和校准新进程。

## Work Completed / Files Changed

- `src/risk_agent_epr/live/c6_host.py` 分开打开控制终端的输入、输出并刷新提示。仅接受完全一致且以换行结束的确认行。
- `src/risk_agent_epr/live/c6_remote_proposal.py` 读取 WSL 的 TCP 监听表，在显示提示、生成授权及开启 Parent 前检查冻结地址对应的回环端口。此检查不能证明远端 Worker 身份或 TLS 可用性。
- `src/risk_agent_epr/live/contracts.py` 绑定独立的新提案和验收文件。旧材料保留供复核。
- `tests/test_p2_d10c6_remote_r1.py` 增加 3 个 Linux 控制终端用例及 5 个监听状态用例。测试短语只传给文本读写函数。测试不创建生产 Witness。

## Artifacts Generated / Commands and Tests

[测试命令、分组 Hash、收据及七个场景](../audits/p2_d10c6_remote_r1_tty_test_results.json) 与 [冻结清单](../audits/p2_d10c6_remote_r1_tty_test_freeze.json) 可逐项复核。各组单独运行并保存 JUnit。私有输出保存在 `runs/phase2_p2_d10c6_remote_r1_offline/tty_20261213_01`。旧 63 项 Remote 测试均保留，新增用例的 node ID 在运行前冻结。

## Test Results

| 套件 | 通过 | 失败 | 错误 | 跳过 |
|---|---:|---:|---:|---:|
| Main | 481 | 0 | 0 | 0 |
| Provider Audit | 16 | 0 | 0 | 0 |
| C5 Regression | 141 | 0 | 0 | 0 |
| C6 | 91 | 0 | 0 | 0 |
| Remote R1 | 71 | 0 | 0 | 0 |

七个场景的原始绑定、状态和关键计数均通过。两份新 JSON 的 Schema、compileall 和 Git 差异检查通过。历史 C4 清单仍为 125 个文件、7 份 Manifest，原标签和 Checkpoint 未改动。既有 anyio 重写警告未导致跳过或失败。

## Acceptance Checklist / Known Issues

[新 Manifest](../audits/p2_d10c6_remote_r1_tty_manifest_v1.json) 和 [新 Acceptance](../audits/p2_d10c6_remote_r1_tty_acceptance_v1.json) 绑定下列提案。

- 源版本 `a0e4e76cc2ba7e982133ba905e2fbc4205e00a98`
- Manifest SHA-256 `a1ec3758cbb4288bce520db2bfe08950d47ea315eaf88af31c665a88bae2fd8e`
- 新 Run ID `p2_d10c6_remote_r1_20261213T094941Z_da1a9074`
- 任务 `d10c_data_twostage_threshold_total_001`，仅 worker-0，Source → CONTINUE → EPR → REPLAN。单任务限 19 次模型请求、118432 Joint Tokens、20 次工具尝试、26 Steps 和 900 秒。
- 正式 Gate 限两次身份 SSH、一次严格 TLS GET、一条持久 CPU SSH。17 次校准、最多 21 次实时计量，不重试或切换 Worker。Gate 内不建转发。

## Remaining Work

恢复通信需要独立授权一次额外的维护 SSH，仅将 WSL 的 127.0.0.1:8000 转发至远端同一回环端口，无额外 GET。核对转发归属并在使用后释放。若批准，维护和 Gate 合计最多新建四条 SSH 连接。

转发可用后，用户在实际 WSL 终端运行下列命令或使用本轮打开的同一入口，在窗口中核对最终 HEAD、新 Manifest Hash 和动态引用后本人输入完整确认行。Parent 初始化消费一次性授权，失败后不能复用。

```bash
cd /home/three/projects/risk-aware-smolagents
source /home/three/.config/risk-aware-smolagents/codex-project-env.sh
.venv/bin/python scripts/run_p2_d10c6_remote_r1.py --mode live
```

本次提案如产生真实输出，关闭通道与客户端后用以下命令审计。

```bash
.venv/bin/python scripts/audit_p2_d10c6_run.py runs/phase2_p2_d10c6_remote_r1/p2_d10c6_remote_r1_20261213T094941Z_da1a9074
```

## Status: BLOCKED

本报告记录修复交付时点。离线测试通过，实际执行仍缺本机转发和本人终端确认。尚未创建生产授权或真实 Run，未对结果或研究有效性作出判断。

## Git Commit

源提交见上。交付提交另行报告，避免清单引用自身。
