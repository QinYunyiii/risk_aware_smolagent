# Qwen3-8B GPU 0/2 Deployment Report

日期：2026-12-02，Asia/Shanghai。

## Objectives

按用户授权，将原有 Qwen3-8B 分别部署至物理 GPU 0、2，并建立 WSL 客户端通信。
这是部署与非正式连通性验收，不执行 P2-D5 Gate B、干预 Pilot 或正式轨迹采集。

## Local Environment Work

起始 HEAD：`aae84c72efa9574aa9c0a912af12c7037646b1e8`，main，工作区干净。
复核仓库规范、部署实现与 Day 4.1 报告。Day 4.1 的离线验收不等于真实 Gate B 已通过。
现有 `RISK_AGENT_API_KEY`、`RISK_AGENT_CA_BUNDLE` 可用；没有申请、生成或打印密钥。
本地 CA 可解析，SHA-256 与原部署远端 CA 一致：
`97e07749f90c2d418a8dce22148c2e1fc77a14adbf913d6c74665e477c4b5bef`。

## Remote Environment Work

通过既有 `risk-agent-remote`，专用密钥、公钥认证和严格 known_hosts 核验
容器 `36f825bcc5da`、用户 root。元数据 SSH 禁止历史转发。
启动前两次采样中 GPU 0、2 均为 15 MiB、利用率 0%，且无对应 compute app；
不是仅根据容器进程表为空判断空闲。远端 8000、8001 无监听，旧部署 PID 已失效。
其他正在使用的 GPU 未被修改，没有终止他人进程、reset、下载模型或操作 Docker。

使用既有权重目录 `/mnt/risk-aware-smolagents/remote_models/Qwen3-8B`，
已核验 Qwen3 架构及权重文件存在。沿用既有 TLS 证书、私钥和服务 API Key。
现场版本：vLLM 0.34.0、PyTorch 2.14.0+cu132、Transformers 5.22.2。

## Work Completed

唯一部署 ID：`qwen_gpu0_gpu2_20261202_371c187e`。
两个实例于 07:47:08 UTC 启动，约 07:49:57 UTC 完成应用初始化。

| Worker | 物理 GPU | GPU UUID | Remote PID | Local SSH PID | HTTPS API |
| --- | ---: | --- | ---: | ---: | --- |
| worker-0 | 0 | GPU-12e028da-9b7a-d52b-f8b8-44221a0b0160 | 419381 | 5479 | https://localhost:8000/v1 |
| worker-1 | 2 | GPU-5ede2c5b-1030-501c-897a-d387e66b62f3 | 419382 | 5480 | https://localhost:8001/v1 |

两个独立模型实例，非 Tensor Parallel；各约 21,567 MiB 显存。
共用磁盘权重，分别使用 CUDA_VISIBLE_DEVICES=0/2、loopback 8000/8001。
参数沿用既有部署：bfloat16、max-model-len 8192、gpu-memory-utilization 0.90、
max-num-seqs 1、enforce-eager、Hermes tool parser、TLS、访问日志关闭。
API Key 经进程环境读取，不进入命令行。服务未直接暴露公网。
最终以 PID 起始时刻、部署环境标记、CUDA 分配及监听 socket inode/进程 FD 交叉核验归属。

原生 WSL TCP 隧道第一轮未通过：Worker 0 TLS 握手超时，后续 SSH 日志记录
server not responding；Worker 1 的 401/200 查询成功，但生成请求连接中断。
两服务始终存活，没有模型错误或重启证据；没有把这些异常归为证书错误或 Agent 失败。
仅回收本次拥有的原生隧道，再复用仓库已验证的 Windows TCP Proxy 建立两个独立隧道。
该替换只改变 SSH 底层 TCP 路径，不改变模型、工具、TLS 或研究职责边界。
尚不能根据这些观测确定 WSL 原生网络异常的底层原因。

活跃隧道使用 `-F /dev/null -N -T`、专用密钥、BatchMode、IdentitiesOnly、
StrictHostKeyChecking、显式 known_hosts、ExitOnForwardFailure、ControlMaster=no，
各只有一个 `127.0.0.1:800N:127.0.0.1:800N` LocalForward。
未加入会清除显式转发的 ClearAllForwardings。
WSL OpenSSH 负责加密和认证；现有 PowerShell helper 仅进行二进制 TCP 转接。

## Artifacts Generated

原始证据仅保留在本地忽略目录：

`runs/remote_qwen_deployment/qwen_gpu0_gpu2_20261202_371c187e/`

- GPU、SSH、TLS、启动参数和唯一部署所有权收据。
- `owned_launch_receipt.json`、`owned_startup_status_2.json`、`owned_startup_status_3.json`。
- 首轮 `connectivity_summary.json`：保留 BLOCKED，不覆盖为 PASS。
- `native_tunnels_release.json`：只处理本次原生 SSH，端口释放。
- `tunnel_windows_state.json`：活跃隧道身份、参数和 PID 起始时刻。
- `connectivity_windows/connectivity_summary.json`：替换传输后独立验证 PASS。
- `final_remote_ownership_2.json`、`final_local_ownership.json`：最后的进程/监听/TLS 归属。
- `artifact_manifest.json`：冻结证据大小及 SHA-256；活跃 SSH 日志取快照后纳入，
  持续写入的原日志明确排除。35 项大小与 SHA-256 全部匹配；后续状态改变不会重写本次快照。

远端本次专有日志/状态目录：
`/mnt/risk-aware-smolagents/logs/vllm/qwen_gpu0_gpu2_20261202_371c187e/`。
历史 day2 状态文件、Run、Manifest 和全部研究冻结配置未修改。

## Commands and Tests

```bash
# 独立部署探针：每端点无密钥 GET、有密钥 GET、一次简短 Completion
.venv/bin/python runs/remote_qwen_deployment/qwen_gpu0_gpu2_20261202_371c187e/connectivity_windows/verify_connectivity.py

# 相关离线回归
.venv/bin/python -m pytest -q tests/test_agent.py tests/test_connection_lifecycle.py
.venv/bin/python -m compileall -q src scripts tests
git diff --check
```

## Test Results

| 验证 | worker-0 | worker-1 |
| --- | --- | --- |
| TLS CA/hostname | 通过，TLS 1.3 | 通过，TLS 1.3 |
| 无密钥 `/v1/models` | HTTP 401 | HTTP 401 |
| 有密钥 `/v1/models` | HTTP 200，Qwen/Qwen3-8B | HTTP 200，Qwen/Qwen3-8B |
| 简短生成 | HTTP 200，READY. | HTTP 200，READY. |
| Finish reason | stop | stop |
| Prompt/Completion tokens | 17 / 3 | 17 / 3 |
| 生成请求延迟 | 0.412 秒 | 0.374 秒 |
| 进程和监听归属 | 通过 | 通过 |

成功探针使用 seed=20261118、temperature=0、max_tokens=32、enable_thinking=false。
32 仅是部署探针 Token 上限，没有修改正式预算。客户端复用生产 SDK 构造，
TLS CERT_REQUIRED、hostname verification、trust_env=false、SDK max_retries=0。
两个验证轮次分别保留，不声称整个部署期间所有请求一次成功；未启用自动重试或 Worker Failover。
首轮有一次未获得有效响应的生成尝试；替换隧道后每个 Worker 各一次生成成功。

离线专项：**37 passed，0 failed**；compileall 通过；git diff --check 通过。
全仓测试未重复运行：生产源码、测试、冻结配置均未修改，仅更新部署文档。
初始长命令/CLI help 探针超时、错误解释器下查询 vLLM 包元数据的失败均有保留；
后者改为读取 vLLM 环境的包元数据后通过，未据此安装依赖或重启服务。

## Acceptance Checklist

- [x] 已获授权的 GPU 0、2 在启动前核验空闲。
- [x] 使用原模型、原 TLS 和原 API Key，没有泄露凭据。
- [x] 双 Worker、双独立转发、TLS、鉴权、真实简短生成均通过。
- [x] 验证本次进程、GPU 和端口归属；原生失败证据保留。
- [x] 仅当前部署报告、状态文档和 README 纳入 Git；私有原始产物不上传。
- [x] 未执行 Gate B、干预 Pilot、Agent 任务或正式采集。

## Files Changed

- `README.md`
- `docs/remote_deployment.md`
- 本报告。

## Known Issues / Remaining Work

当前成功仅证明部署和有限连通性；没有完成 90 秒 Smoke 或长期稳定性研究。
Windows TCP 转接路径已经过本轮实际验证，但 WSL 原生 TCP 不稳定的底层原因未确定。
未测试 Windows 程序直接调用 API；已验证的是本地 WSL 客户端。
服务和两条成功隧道按“建立通信”的目标保留运行；WSL 关闭会失去本地转发。
没有设置开机自启。后续使用须重验状态，结束使用时仅释放经过身份核验的本次资源。

旧 `manage_remote_vllm.py` 状态仍指向历史 GPU 0/1，不能用于管理这次独立部署。
接下来若需执行真实干预实验，仍需单独审核 Gate B 的实现与执行授权。

## Status: PASS

仅限 Qwen3-8B GPU 0/2 部署及非正式通信验证。

## Git Commit

起始版本如上；本报告随本次脱敏文档提交。最终 Commit SHA 和 Push 结果在交付消息中提供。
原始部署证据不进入 Git。
