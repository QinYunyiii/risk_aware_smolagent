# P2-D7 Separated Identity Protocol v1

日期：2026-12-07（Asia/Shanghai）。用户已批准离线流程实现。
**真实执行尚未授权：AWAITING_SEPARATED_STAGE3_APPROVAL。**

本版本实现[已确认的拆分提案](p2_d7_separate_identity_preparation_proposal.md)，
不改写历史两次 Stage 3 的失败 Run、原 Manifest 或原始 Verifier。

## Scope and budgets

唯一任务 `iexp_data_crossledger_balance_001`；唯一 Worker `worker-0`；Qwen3-8B。
一次完整准备、一轮在线复核、最多一次 Source、一个主 CP、一次独立 Restore/CONTINUE。
无 RETRY/REPLAN、自动重试、Worker Failover、服务重启或 GPU/模型参数变更。

| 范围 | 上限 |
|---|---:|
| 完整准备总壁钟 | 14,400 秒 |
| 准备 SSH / 只读命令 | 1 / 1 |
| 原 7 个权重/配置文件的内容读取 | 16,381,550,382 bytes，一次顺序扫描 |
| 在线阶段总壁钟 | 1,050 秒 |
| 在线复核 SSH / 只读命令 | 1 / 1，至多 120 秒 |
| 认证 GET | 1，至多 30 秒 |
| Source+CONTINUE 共享任务预算 | 10 请求 / 50,000 Joint Tokens / 12 工具尝试 / 900 秒 |
| 全部两阶段合计 | 15,450 秒 / 2 SSH / 1 GET |

Source 上限继续为 1 请求 / 9,216 Joint Tokens / 2 工具 / 180 秒；CONTINUE 最低预留
9 请求槽 / 40,784 Joint Tokens / 10 工具 / 720 秒。各预算维度独立；不承诺 9 次最大上下文。
准备不创建任务子 Session，在线才创建原 D7 Session，避免长准备消耗或重置任务预算。
累计父配额、准备收据消费 Nonce 和原任务子配额互相独立、不可互换或补充。

实际监督超时给连接、退出和代理清理留余量：准备远端期限 14,340 秒，SSH communicate
14,375 秒；在线复核远端期限 90 秒，SSH communicate 100 秒。阶段总上限仍为
14,400 / 120 秒，不因此增加额度。远端不可中断 I/O 可能推迟自身信号响应；
本地回收不等于已确认远端终止，异常时保留 UNKNOWN 并停批，不追加 SSH 管理远端进程。

## Full preparation

新增远端包装器保留原 `collect_worker1_identity.py` 的容器、用户、Worker 归属、
进程前后身份、GPU 映射、证书元数据和 vLLM UNKNOWN 保守策略，只替换权重循环。
原 collector 文件本身不修改。

扫描前检查七个固定文件及精确大小；保存路径、解析目标、符号链接链、device/inode、
size、mtime_ns、ctime_ns、mode。通过解析目标的只读文件描述符进行单次顺序 Hash，
不重复扫描、不预热；剩余字节限制在读取前执行。
打开后及读完后核对 fstat，每个文件结束后核对路径，全循环结束和 metadata 完成后再核对
全部文件。进程身份检查仍覆盖原 collector 的整个执行。
任何截断、增长、替换、链接改向、集合/大小不符、Hash 不匹配或审计/释放异常均拒绝。

准备元数据的 observed_at 在完整 Hash 和其余检查完成后产生。收据包含真实原 stdout、
SHA-256、SSH 审计、程序 Hash、原 collector Hash、绑定和全量读取计数。
本地继续用原 validate_metadata 与既有可信权重清单核验全部 Hash。

## Online refresh and explicit combined evidence

在线复核使用同一原 collector 的归属/进程/配置/证书检查；权重部分只读取文件元数据。
远端 refresh 文档明确 `full_weight_hashes_computed=false`、`weight_bytes_read=0`，
metadata 中没有 weights/weight_file_times/weight_files_predate_process_start 字段。
不能伪装成旧“本次完整 Hash”收据。

组合验证器独立校验 prepare 和 refresh 的原始 stdout Hash、SSH 状态、释放和程序 Hash。
两份文档必须属于同一 Run/Task/Worker/Commit/准备 ID，文件快照完全相同；
进程 Hash、PID/start ticks、部署、模型、推理配置、CA/Peer、版本等稳定字段一致。
内存使用量和利用率不作为不可变字段，但仍保留实际观测。

组合 proof 的角色固定为
`PRIOR_FULL_HASH_PLUS_CURRENT_METADATA_NOT_A_FRESH_FULL_SCAN`。
证据 observed_at 与 expires_at 基于 **完整扫描完成时间**，不能用 refresh 时间续期。
准备收据在进入在线阶段时通过持久 Nonce 一次性消费；即使后续失败也不能续跑、换目录复用。
完整收据在任务准入时年龄不超过 600 秒，有效期最多 3,600 秒并覆盖原 900 秒任务。
过期即停，不自动补扫。

原 B0 GET 的单请求、严格 TLS、Peer pin、零重试与客户端释放主体继续复用，仅将证据
解码器限定到当前组合 proof；不改旧全局解码器、不伪造旧 SSH audit。
原 D7 Provider Adapter、Runner、CheckpointManager、SafetyGuard、ReplayGuard、Verifier
继续使用。父准入只对持有当前 sealed 两阶段父授权的 Session 接受新 preflight 类型。
普通旧单阶段授权不能升级为长准备。

## Trust limits and eligibility

使用现有 trusted-local-user 模式，不是新的独立 Operator 签名。完整磁盘 Hash 加当前
元数据/进程复核并不证明 GPU 中每个已加载字节；文件元数据检查不能防御可任意篡改系统
元数据的管理员。这里改变的是证据时间组织与绑定，不能声称与每次在线全量扫描完全等价。
研究资格始终 **research_dataset_eligible=false**，即使真实 Gate 将来通过也不提升。

SSH 只用原专用密钥、严格 known_hosts、BatchMode、ClearAllForwardings 和一次连接。
仅允许按本次 SSH stderr 的 PID＋UTC 启动时间双重匹配规则清理本次 Windows TCP 代理。
缺失/错误收据或清理异常 fail-closed；不扫描其他进程，不触碰既有隧道/远端 Worker。

## Entry and authorization

```bash
# 只输出计划；不建授权账本、SSH、HTTP Client 或真实 Run
.venv/bin/python scripts/run_p2_d7_separated.py --mode plan
```

真实模式必须同时提供：新的 `USER_CONFIRMED_P2_D7_SEPARATED_STAGE3_...` 引用、
明确双阶段确认参数、实际交付 HEAD、新提案 Manifest SHA、新私有 Run ID/目录。
入口验证当前离线验收收据和完整依赖，建立 2 SSH / 1 GET / 全部权重字节的持久累计上限，
各实际操作前先保留对应最大额度，再按固定顺序执行。发生异常停止，未知消耗保留最大预留，
不通过重试恢复额度。
旧 Manifest 与旧授权前缀均不能用于本入口。

本日仅离线实现和 Fake/Mock 验收；不存在真实准备收据、在线复核、TLS 或新 CP 证据。
验收后另行冻结代码/Manifest，并统一申请一次两阶段真实授权。
