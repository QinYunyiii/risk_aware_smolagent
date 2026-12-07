# P2-D7 SSH Identity Timeout — Storage I/O Diagnosis

日期：2026-12-07（Asia/Shanghai）。**Status: BLOCKED_STORAGE_IO**。
已定位当前可复现的权重扫描瓶颈，底层存储性能尚未恢复；不能宣称 Stage 3 已修复通过。

## Findings

用户要求解决两次 SSH 身份预检超时。本轮先读本地代码及封存日志，再进行 5 次相互独立、
有不同验证目的的只读 SSH 诊断。没有重新运行 Gate、GET、Qwen、Source 或 CP。

1. **传输及 EOF 正常**：7420 字节原 collector 经相同 SSH 路径发送，远端只接收、不执行，
   SHA-256 完全一致，成功读取 EOF、返回 stdout，SSH exit 0。
2. **身份前半段正常**：复用原 collector 的容器/用户/Worker/部署/模型参数检查，在完整权重
   扫描前主动停止，公开归属前置检查通过。每分片只采样 1 MiB，总量 5 MiB。
   此结果不是完整 Worker/权重/TLS attestation。
3. **顺序扫描明显受阻**：原 8 MiB 分块读取与 SHA-256 循环处理 64 MiB 用时
   **43.807893 秒**，进程 CPU 时间 **0.262895 秒**，约 **1.460924 MiB/s**。
   时间主要不是消耗在本次哈希 CPU 计算。原有 120 秒完整身份预检要求扫描
   **16,381,516,776 字节**权重，还需其他身份检查及连接开销。
4. **存储压力可见**：模型目录位于容器 `/` 的 overlay；`/proc/pressure/io` 的
   some avg10/60/300 分别为 34.53/34.81/35.82%，full 为 19.68/19.53/21.55%。
   这些是 I/O 停顿压力指标，不是磁盘利用率、某个具体盘的吞吐或模型独占负载。
   容器根下没有暴露可读的相关 cgroup 限额文件；不能因此断言没有限速。
5. **历史与当前的区别**：相同 collector 曾在约 84.02 秒完成完整检查。旧两次失败没有
   分阶段日志，不能倒推它们一定停在某个具体字节；本次慢扫描为其提供高可信的候选解释。

按样本速率线性估计，全量扫描约 2.97 小时。**这是局部样本外推，不是完整实测，也不是
已批准的新预算**；后续文件缓存、预读、竞争负载和限速都可能改变速度。
因此不把 120 秒改成某个任意更大值，不跳过权重 Hash，不用部分样本替代完整身份。

## Implementation / Local Tests

新增 `scripts/identity_progress_probe.py`，仅离线生成有上限的只读诊断程序：

- 通过 AST 在原 collector 的权重循环中插入非敏感阶段进度，不依赖源代码行号。
- 保留原完整模式的计算结果；诊断模式始终明确 `full_weight_identity_verified=false`，
  不输出可冒充完整身份的 weights 字典。
- 记录阶段、累计字节、monotonic 耗时、CPU 时间，stdout 与进度 stderr 分离。
- CLI 默认仅计划，不创建 SSH/HTTP 客户端；可选输出仅允许全新私有 runs/ 文件。
  CLI 最多 128 MiB / 50 远端秒，无真实执行入口，不自行发送 SSH 或请求模型。
- 原 production collector、Standing/D7 Preflight、Verifier、任务、预算、Manifest 均未修改。
  当前生产依赖仍与原批准的 Manifest 完全匹配；新工具不自动接入原 Gate。

首次行级跟踪探针在原脚本同一行的 for/update 处触发 KeyError，未读取权重。
该失败保留为探针自身错误，未误记服务故障。改用 AST 后先通过本地测试，再执行新的
有字节上限探针。**不能只发布成功探针而隐藏此失败。**

```bash
.venv/bin/python -m pytest -q tests/test_identity_progress.py --tb=short
.venv/bin/python scripts/identity_progress_probe.py
.venv/bin/python -m compileall -q src scripts tests
git diff --check
```

本轮最终 **19 passed, 0 failed, 0 skipped**；先前开发阶段的 13/15 项通过记录不重复计数。
新增小于原读取块的字节上限测试，确保在 I/O 前限制实际读取量，不以读后截断掩盖超量。
首次在私有 runs/ 下执行测试驱动时，输出路径拒绝测试曾为 14 passed / 1 failed：
该测试误将位于 runs/ 的 tmp_path 当作公开目录。修正测试目标为实际 docs/ 路径后重跑通过；
没有放宽程序输出限制。失败与最终收据均保留在私有 offline_acceptance/ 中。
覆盖真实原脚本 AST、同一行/多行循环、Hash 结果不变、部分校验不可当身份、Stream 分离、
资源上限拒绝、CLI 零网络及输出目录保护。不重复历史 419 项测试或轨迹审计。

## Evidence / Resources

私有证据目录：`runs/phase2_p2_d7_ssh_repair/`。

| 诊断 | 唯一验证目的 | 结果 |
|---|---|---|
| ssh_stdin_probe_20261207_001 | 原脚本字节/EOF/输出 | PASS |
| weight_io_probe_20261207_001 | 原身份前半段 + 5 MiB 样本 | PASS |
| sequential_weight_probe_20261207_001 | 初版行级进度探针 | 探针 KeyError，保留 |
| sequential_weight_probe_20261207_002 | AST 进度 + 64 MiB 顺序扫描 | 达到字节上限，未完整核验 |
| storage_metadata_20261207_001 | overlay/容器可见限额/I/O pressure | 只读元数据完成 |

合计 5 次 SSH/远端只读命令，约 69 MiB 权重样本及少量配置/index 读取。
每项本地进程均已回收，专属 Windows 代理释放收据已保存；各独立 Manifest 全部匹配。
没有新隧道、GPU 查询、GPU/vLLM 修改、服务重启、远端文件写入或其他进程管理。
没有全量权重 attestation、Provider Usage、真实 Agent 轨迹、新标签或研究资格提升。

[机器可读诊断](../audits/p2_d7_ssh_identity_io_diagnosis.json)保存实际数量、阶段与 Manifest SHA。
原两次 Gate Run、原标签和报告保持原样。

## Remaining Work / Resolution Boundary

当前瓶颈是共享服务器存储路径上的完整权重扫描；应用层传输与身份前半段检查能够完成。
具体底层设备、竞争任务或 cgroup 限速的原因仍 UNKNOWN，SSH 入口只到容器，未审计宿主机。
应用改代码不能保证消除这些外部 I/O 等待；不能以伪造缓存 Hash、忽略失败或放宽 TLS 推进。

下一步使用[管理员交接说明](../p2_d7_storage_admin_handoff.md)检查并恢复存储性能。
涉及存储限额调整、迁移权重、系统权限或协议预算变更时须单独批准；本轮均未执行。
恢复后先用小规模、有限读取验证吞吐，再在新授权下完整核验模型身份并重新验收 Gate。
保持原任务预算和 research_dataset_eligible=false，不自动发起下一次真实尝试。

## Git

基线：`83fac5a07e0c791f8839ae902cec8cf67643c761`，初始工作区干净。
仅提交独立诊断工具、测试及脱敏结论。原冻结 Manifest SHA 仍为
`2eb161c8f7475aedcceb1409bc1f20a6d55005018bf313e29e17e0090e12a453`。
