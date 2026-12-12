# P2-D10-C6 Remote R1 — 实际终端确认交接

Remote 架构、SSH 预算及实施链路已经获批。五组独立离线验收通过，唯一一次独立 CPU-only SSH 验收通过。本交接不创建生产 Nonce、授权 Witness、Parent 或真实 Run；实际终端确认仍待用户本人完成。

| 审核绑定 | 值 |
|---|---|
| Source freeze | `5fc7837e8c2f0db2469677a41761532bd4a5b9ac` |
| Manifest | `audits/p2_d10c6_remote_r1_manifest_v1.json` |
| Manifest SHA-256 | `5b92cf78a4414301e8bad57ecad7b0506a2b0a527a989c456bc34c1655f49dee` |
| Acceptance | `audits/p2_d10c6_remote_r1_acceptance_v1.json` |
| 状态 | `C6_REMOTE_R1_READY_AWAITING_ACTUAL_TERMINAL_CONFIRMATION` |
| 新 Run ID | `p2_d10c6_remote_r1_20261212T144819Z_dc6b6288` |
| 私有输出 | `runs/phase2_p2_d10c6_remote_r1/p2_d10c6_remote_r1_20261212T144819Z_dc6b6288/` |
| 独立 CPU 收据 Hash | `8bd3c5e7acd166d6d330754d16157257db338e82caa4146c878660a785fe016d` |

最终交付 HEAD 由终端程序读取并显示，用户输入的确认行必须同时绑定该 HEAD、新 Manifest Hash 和本次生成的 Approval Reference。此文档没有预先填写可消费的授权引用或生产 Nonce。

正式 Gate 最多使用身份 SSH 两次、计量 SSH 一次、GET 一次；独立 CPU 验收已单独使用 SSH 一次，不属于未来 Gate 的三次。计量通道持续复用，不重连、不自动重试。Source → CONTINUE → EPR → REPLAN 的任务、故障、标签、Prompt、工具语义和模型预算保持原协议。最多 19 次模型请求、118432 Joint Tokens、20 次工具尝试、26 Steps、900 秒任务墙钟；计量校准 17 次，live 最多 21 次，总计最多 38 次。窗口为 6656 + 1024 + 512 = 8192。

本次 SSH 观察不是独立签名的 Server Attestation。未来 Gate 必须先重新完成当前 Worker 的两次身份 SSH 和一次严格 TLS GET，再启动新的持久 CPU 计量 SSH 并校准/绑定当前身份。旧 Gate、旧授权、旧 Checkpoint 或此次 AUDIT 计量会话不能替代此步骤。

请在自己的 WSL 交互终端执行：

```bash
cd /home/three/projects/risk-aware-smolagents
source /home/three/.config/risk-aware-smolagents/codex-project-env.sh
.venv/bin/python scripts/run_p2_d10c6_remote_r1.py --mode live
```

程序先做本地只读 readiness 检查，然后打印完整范围和唯一确认行。只有用户本人完整输入确认行，才会创建内存 Witness、一次性授权并初始化新 Parent。初始化即消费授权，即使随后预检失败也不能复用。不要将确认行交给 Agent 代输，不要通过管道或复制旧 JSON 绕过实际终端事件。

运行结束后执行只读审计：

```bash
.venv/bin/python scripts/audit_p2_d10c6_run.py <实际-R1-run目录>
```

正式 Gate 当前尚未运行；没有声称配对成功或研究有效。计量通道、客户端及本次拥有的代理必须全部关闭，并通过完整审计后才能判定最终 Gate 状态。禁止自动开启新任务或下一轮 Gate。
