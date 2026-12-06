# Local communication repair report

Date: 2026-12-06. **Status: COMMUNICATION_REPAIR_PASS**。

## Objectives

按用户“帮我解决”的新指令修复当前 WSL 到两个既有 Qwen Worker 的本地通信入口。
本次仅为连接维护，不复用已失败的 48 任务授权，不进行 Source、Completion 或干预实验。

## Root Cause and Local Findings

冻结模型客户端的地址为 `https://localhost:8000/v1` 和 `https://localhost:8001/v1`。
修复前，WSL `/proc/net/tcp`、`tcp6` 的两个端口均无 LISTEN。
之前已证实远端 Worker-0 在容器回环端口正常监听；本地没有把这两个入口转到远端。
一次显式转发建立后，同样 CA、Key、URL 和客户端 TLS 策略即能获得两端 HTTP 200，
证据支持本地转发缺失为此次通信阻塞原因。

SSH Alias 的 ClearAllForwardings=yes 适合只读元数据会话，不会自动建立本地转发。
本次没有修改全局 SSH 配置，而是在独立连接中使用 `-F /dev/null` 隔离配置，
明确建立两项 LocalForward，避免 ClearAllForwardings 清除它们或加载历史 RemoteForward。

## Actions and Isolation

1. 复用原专用密钥和严格 known_hosts，执行一次只读 `hostname; id -u`：
   容器 36f825bcc5da、uid 0，退出 0；该临时 SSH/Windows TCP relay 已释放。
2. 使用原 Windows TCP relay helper 建立一个本次拥有的 OpenSSH Master，
   `-f -N -T -M` 与独立控制 Socket；只转发：
   - WSL 127.0.0.1:8000 → 远端 127.0.0.1:8000；
   - WSL 127.0.0.1:8001 → 远端 127.0.0.1:8001。
3. 采用 BatchMode、IdentitiesOnly、公钥限定、禁用密码/交互回退、StrictHostKeyChecking、
   ExitOnForwardFailure、ConnectionAttempts=1；保留 ServerAliveInterval=15、CountMax=3。
   没有自动重连。SSH 控制 Socket 位于本次新建的用户私有 0700 目录。
4. 通过控制 Socket、进程 UID/启动 ticks、监听 inode 与进程 FD 核对两个端口的真实归属。
5. 两端各一次认证 GET `/v1/models`：原 CA、严格证书/hostname 校验、trust_env=false、
   零重试、禁重定向、30 秒上限。模型均为 Qwen/Qwen3-8B，HTTP 客户端均已关闭。

本次新远端 SSH 连接 2 个（一次身份命令、一个双转发 Master）；认证 GET 2 次；
Qwen 生成、工具 Agent、GPU 修改、vLLM 启停、远端文件修改均为 0。
没有修改 CA、密钥、模型、冻结模型端口配置或生产 Runner。

## HTTPS Verification

| Worker | HTTP | Model ID | 严格 TLS | 秒 |
|---|---:|---|---|---:|
| worker-0 | 200 | Qwen/Qwen3-8B | PASS | 0.724502 |
| worker-1 | 200 | Qwen/Qwen3-8B | PASS | 0.473107 |

证书/hostname 验证保持开启，认证使用原环境凭据，没有生成或输出 Key。
Peer certificate SHA 与 CA SHA 保存在审计记录中，证书内容不上传。
这是记录时刻的通信验证，不代替下一批次所需的新鲜权重、进程和完整生产准入检查。

## Persistent Connection and Ownership

持久 Master 与两个 LocalForward **有意保持运行**，用于后续已授权操作的通信。
OpenSSH 自带后台模式使它不依赖本次命令窗口继续存活；不新增守护框架或远端服务。
断网、主动关闭或 WSL 结束时连接可能终止；不设置自动重启。

控制路径、PID、启动 ticks、所有权、启动 argv 和端口 inode 只保存在私有：
`runs/connection_repairs/communication_repair_20261206_001/tunnel_ready.json`。
控制命令只操作该独立 Socket，不使用 killall，也不影响其他 SSH 会话。

本地查看状态（不发起新的远端 SSH 连接）：

```python
import json, subprocess
from pathlib import Path
p = Path('runs/connection_repairs/communication_repair_20261206_001/tunnel_ready.json')
owned = json.loads(p.read_text())
subprocess.run(['ssh', '-F', '/dev/null', '-S', owned['control_socket'],
                '-O', 'check', owned['target']], check=True)
```

今后需要关闭时，在核对 Socket UID、记录 PID 和启动 ticks 后，把上述控制操作 `check`
改为 `exit`；它会关闭本次 Master 的两个转发。若 Windows relay 未随连接退出，
仅按该连接 stderr 中的 PID+启动时间，复用已有 owned-proxy release helper 清理本次 relay。
本轮保留正在提供通信的 Master/relay，不把有意保留的连接误记为已关闭。

## Evidence, Checks and Historical Protection

- 私有证据：`runs/connection_repairs/communication_repair_20261206_001/`。
- 公共汇总：`docs/phase2/audits/communication_repair_20261206_001.json`。
- 原 48 任务失败 Run 的 16 文件再次逐项核对，无变化。
- 生产 Nonce 保持 31 条，没有新建采集授权，原 Run 仍 BLOCKED_BEFORE_SOURCE。
- 冻结 Manifest 及其全部生产依赖 Hash 匹配，无代码变更。
- 实际双端 HTTPS 验证和本地监听/所有权检查通过；没有进行多余生成测试。
- 本轮只涉及运行维护及文档，未重复 48-task Fake E2E 或旧 95 样本/96 Restore 审计。
- 文档 diff、JSON、敏感信息和链接检查见私有交付收据。

## Remaining Work

本地通信修复完成。下一轮 48 任务采集仍需新的明确批次授权和新 Run，
并按冻结入口重新执行必要的身份/TLS 预检；本次没有自动开始采集。
原来的执行授权、Run 和失败证据不可覆盖或复用。

## Status: PASS

仅通信维护 PASS，不改变历史实验 Gate，不生成任何新研究标签。

## Git Commit

报告交付 Commit 和 Push 结果在最终回复中记录；原始连接证据与控制 Socket 不入 Git。
