# Exploratory expansion48 — live execution report

Date: 2026-12-06 (Asia/Shanghai). **Status: BLOCKED_BEFORE_SOURCE**。

## Objectives

执行已明确批准的 48 原始 Train 任务 / 24 模板 Source→Checkpoint→CONTINUE 批次。
每任务一次 Source、最多四公开 CP、主 CP 一次独立 CONTINUE，晚期 CP 共享参考后缀。
本次执行遵守冻结入口，在首次 GET 连接拒绝后立即停止；不是完成了 48 次任务尝试。

## Authorization and Frozen Inputs

- 授权：`USER_CONFIRMED_EXPLORATORY_EXPANSION48_V2_20261206_01`。
- 实际执行 Commit：`b431a98b2df2224dd6cdba01f8c72f20f5ed96fd`。
- 冻结 Manifest：`76791b6d7467ea5a7a001656dde04ce5ebd8995cac460a6d6f5f18d1012ddc8f`。
- Run：`exploratory_expansion48_20261206_001`，初始不存在，工作区干净，离线收据 PASS。
- API Key/CA 在执行环境中可读取；没有输出、生成或替换密钥。
- 原模型/Prompt/Schema/Verifier/故障/预算均未修改，研究资格始终 false。
- 原预算：480 请求、2,400,000 Joint Tokens、576 工具；50 SSH / 50 GET；
  7500 秒预检、50,700 秒整批壁钟、最坏 800GB 只读权重校验。

## Local Environment Work

冻结代码、所有 Manifest 依赖、48 保存 TaskSpec、原预算与离线收据核验通过。
可用磁盘启动时 997,982,187,520 bytes；未迁移环境或操作 Docker。
新父批次、Run 和 Preflight 授权按生产入口一次性消费。
没有创建逐任务 Session、Source 环境或 `collection/`，没有开始任何任务。

## Remote Environment Work

唯一一次 SSH 为冻结的只读身份/权重检查：Worker-0，容器 `36f825bcc5da`，uid=0，
物理 GPU 0，模型 `Qwen/Qwen3-8B`，Context=8192。
所有权、进程前后存活、目标端口监听归属、原 CA 与 7 个权重/配置文件 Hash 核验通过。
实际读取字节数未保存，不能把计划约 800GB 上限当作本次实际 I/O 消耗。
vLLM UNKNOWN 依既定工程规则接受；不赋予研究数据资格。

SSH 退出 0，耗时 90.068783108 秒。本次没有第二次 SSH、Worker-1 核验、
Tunnel、重启 vLLM、改 GPU、改远端文件或其他远程服务管理。
证书信息通过只读 x509 文件解码获得，该 SSH 脚本没有执行 TLS 握手或 HTTP 请求。

## Stage Timeline and Failure

| 阶段 | 结果 |
|---|---|
| 本地冻结/凭据/磁盘/新 Run 核验 | PASS |
| 父批次、Run、Preflight Nonce 消费 | 各一次 |
| Worker-0 SSH 身份、权重、监听和 CA | PASS |
| Worker-0 认证 GET /v1/models | BLOCKED：TCP connection refused |
| Worker-1 SSH / GET | 未执行 |
| Source / Restore / CONTINUE / Verifier | 未执行 |
| 本次连接资源释放 | PASS |

目标为 `https://localhost:8000/v1/models`，GET 尝试一次，预算 Timeout=30 秒，
实际测得 0.001819206 秒，没有 HTTP 状态码或 HTTP 响应。
完整异常链保存在私有 stderr 和独立脱敏链：

```text
httpcore2.ConnectError: [Errno 111] Connection refused
  at network_backend.connect_tcp
httpx2.ConnectError: [Errno 111] Connection refused
  at ExpansionPreflight._get -> client.get
```

已确认故障层：配置的本地 Endpoint 的 TCP 连接阶段，尚未进入 TLS 握手或证书验证。
不能把 TLS_verified=false 解释成证书错误，也不能把它解释成新的远端 TLS 通过/失败结果。
CA 的本地/远端 Hash 门禁通过，未更换 CA、超时或验证策略。

失败后只读 `/proc/net/tcp` 和 `tcp6`，当前 WSL 网络命名空间均未见 8000/8001 LISTEN。
最可能是现有本地通信入口/转发不可用或没有映射到当前执行环境。
未新增主动探测，不能确定是转发未运行、绑定/命名空间差异还是主动拒绝规则；
远端 Worker-1 状态未知。Worker-0 的只读预检存活证据不能代替本地 HTTPS 可达性。

## 48-task Execution and Quality Statistics

**0/48 Source attempts，0 完成任务，48 NOT_ATTEMPTED_PREFLIGHT_BLOCKED。**
逐项状态见机器可读结果；全部 y_continue=null，没有把未执行任务记为 y=0。

| Domain | 原计划 | Source attempts | Checkpoints |
|---|---:|---:|---:|
| data_analysis | 12 | 0 | 0 |
| file_retrieval | 12 | 0 | 0 |
| calculation_logic | 12 | 0 | 0 |
| api_workflow | 12 | 0 | 0 |

| FaultType | 原计划 | 实际执行/注入 |
|---|---:|---:|
| F0_NO_FAULT | 15 | 0 |
| F1_TIMEOUT | 7 | 0 |
| F2_API_503 | 7 | 0 |
| F3_INVALID_ARGUMENT | 7 | 0 |
| F5_REPEATED_ACTION | 8 | 0 |
| F4_STALE_OBSERVATION | 1 | 0 |
| F6_PARTIAL_FAILURE | 3 | 0 |

执行阶段分布：一项 Worker-0 预检阻塞；任务阶段均未进入。
主 CP、晚期 CP、共享后缀标签、18 特征、Restore Probe、六 Hash 检查及 Verifier 数均为 0。
没有真实轨迹、任务故障案例或可评价的新 Checkpoint 质量；原始预检证据全部保留。
CONTINUE 成功率/失败率分母为 0，均为 N/A。Agent 任务失败 0；这是批次级基础设施阻塞。

## Rescue/Harm and Intervention Candidates

Rescue/Harm 均为 N/A，不能写作 0：本次没有 CONTINUE 结果，也没有 RETRY/REPLAN 配对。
下一轮新候选清单为空，独立干预预算未提出；没有据此选择历史失败补样或扩展任务。
仅保留冻结的后续候选设计，待真正得到新 CP 后按公开信息评估并另行申请干预授权。
没有训练、访问 Test 标签或合并旧 Train95。

## Cost and Budget Audit

| 项目 | 实际 |
|---|---:|
| Qwen / 模型请求 | 0 |
| Prompt / Completion / Joint Tokens | 0 / 0 / 0 |
| 工具尝试 | 0 |
| Source/C Task wall、Provider wall 秒 | 0 / 0 |
| SSH 尝试 | 1 |
| 认证 GET 尝试 / HTTP 响应 | 1 / 0 |
| 已完成 TLS 握手 | 0 |
| SSH 实测秒 | 90.068783108 |
| GET 实测秒 | 0.001819206 |
| 两项预检操作实测秒合计 | 90.070602314 |
| 两项最坏预检时间预留秒 | 150 |

冻结入口的异常分支未记录整批总单调壁钟，不以 UTC 差值冒充该指标。
任务预算完全未预留；Preflight 消费两个有限名额后 stopped=true，原任务 Quota 也 stopped=true。
没有超预算或增加上限。未使用额度不能作为同一已失败授权的继续执行权限。

## Authorization and Resources

生产 Nonce 从 28 增加到 31，仅为本批父授权、Run 和 Preflight 三项；原 28 条全部保留。
没有逐任务 Nonce。父记录 failed=true，原 closed 字段保存为 false，不事后改写为 true；
执行进程已退出 1，无活跃任务，授权不可复用，禁止隐式 Resume。

SSH 已回收，本地该 PID 后验不存在；专属 Windows TCP proxy 状态 OWNED_PROXY_EXITED，
released=true；GET 客户端 is_closed=true。Source 模型客户端创建数 0。
没有触碰其他进程；失败后未再连接服务器验证状态。

## Artifacts and Integrity

- 原始 Run：`runs/phase2_exploratory_collection/exploratory_expansion48_20261206_001/`。
- 独立执行审计：`runs/phase2_exploratory_execution_audit/exploratory_expansion48_20261206_001/`。
- 原始 16 文件保持原样；3 个 Manifest、22 项成员校验通过。
- 原两批真实 Run 411+77 文件全部保留；扩充源 481 文件、48 TaskSpec、原 Verifier/预算 Hash 匹配。
- 未重做旧 95 语义/特征审计或 96 CP Restore 审计。
- 公共逐任务状态：`docs/phase2/audits/exploratory_expansion48_20261206_001_results.json`。
- 原始 stdout/stderr、身份/权重证据、Quota、释放记录、退出链仅留私有 runs，不上传 Git。

## Commands and Tests

唯一真实执行入口：

```bash
.venv/bin/python -u scripts/run_exploratory_trajectory_collection.py \
  --mode live \
  --output runs/phase2_exploratory_collection/exploratory_expansion48_20261206_001 \
  --run-id exploratory_expansion48_20261206_001 \
  --approval-reference USER_CONFIRMED_EXPLORATORY_EXPANSION48_V2_20261206_01 \
  --confirm-live-batch
```

退出码 1；此命令是历史审计记录，不能再运行来复用同一授权。
停批后的检查全部离线，真实网络请求没有增加。只修改报告/README/实验和简历文档，
生产代码及冻结 Manifest 无修改。
停批后专项 Mock Preflight 测试 4 passed、0 failed、0 skipped，audit hook 禁止真实网络；
compileall、git diff --check 和 5 个交付文件的敏感信息扫描通过，0 命中。
原 662 个跟踪文件中 659 个无变化，仅 README、实验复现和简历文档为本轮预期修改；
冻结生产代码/Manifest 均未改动。原始 Run 的 16 文件在分析后再次逐项匹配。
交付收据保存在独立执行审计目录，公共结果也记录交付检查摘要。
既有离线 35+704 测试结果保留，不将它们冒充本次真实采集成功。

## README and Resume Conclusions

README、实验复现说明和两版简历状态已更新。
研究结论继续来自旧 Train95 与已完成的真实 12 CP / 27 分支；本次不增加样本或恢复率证据。
工程能力可写公开触发多点采样、有限批次授权和失败关闭，但真实扩充采集还没有成功。
不能写完成 48 真实轨迹、共享后缀为独立样本，或本次 Rescue/Harm=0。

## Remaining Work and Stop

本次停止在预检故障。后续最小目标是恢复当前执行环境到既有 Worker 的本地通信路径；
不需要据此修改 Qwen、任务协议或重启共享服务。本轮没有自行修复或新建隧道。
任何新真实验证/重新采集需按新范围明确授权；本次父授权和 Run 永久保留失败状态。
不自动进入下一轮干预、B2、训练或另一采集批次。

## Status: BLOCKED

预检未完成，批次未进入 Source。证据与资源交付检查通过不改变这一实验 Gate。

## Git Commit

执行代码为上述冻结 b431a98；报告交付提交与实际 Push 结果由最终回复记录。
