# P2-D7 — Two-Phase Real Execution Authorization Request

日期：2026-12-07（Asia/Shanghai）。**AWAITING_SEPARATED_STAGE3_APPROVAL**。
本文件是待批准提案，不授权真实准备或实验；用户此前的“确认”仅批准离线实施。

## Ready for review

- [离线验收报告](daily_reports/p2_d7_separated_identity_offline_report.md)：519 passed，
  0 failed/skipped/deselected；[协议](p2_d7_separated_identity_protocol_v1.md)。
- 代码冻结 Commit：`a0a39f3333240350aec2c3332427dbd92527f81d`。
- [新 Manifest](audits/p2_d7_separated_identity_manifest.json) SHA-256：
  **`df92c5f26acafdd90bdc91c6a29342f6f820b4014ce9f437c755ca1bf64c4996`**。
- 实际执行还须绑定**本次文档交付后的完整 HEAD**；代码依赖须与上述冻结版本一致。
- 旧 `2eb161...` Manifest、旧单阶段授权和旧失败 Run 不能授权该新入口。

主选仍为 `iexp_data_crossledger_balance_001` / worker-0，原 Qwen3-8B、Seed 20261118、
Temperature 0、Completion 1024、上下文 8192、enable_thinking=false。
原 Task Prompt、答案合同、基础工具 Schema、故障与 Verifier 不变。
没有备选任务、Worker 切换、RETRY/REPLAN、批量采集或训练。

## Single combined scope requested

新授权引用必须为 `USER_CONFIRMED_P2_D7_SEPARATED_STAGE3_...`。
建议新 Run ID `p2_d7_separated_single_positive_20261207_001`，当前不存在真实 Run。
私有输出建议位于 `runs/phase2_p2_d7_separated_live/<new-run-id>/`。
一次明确授权覆盖两个阶段，无须准备成功后再逐动作审批；任一异常停止，不自动重试。

1. **准备阶段**：最多一次严格只读 SSH/一个命令，顺序完整扫描原七文件，
   总内容读取上限 **16,381,550,382 bytes**；壁钟上限 **14,400 秒**。
   无并发扫描、缓存预热、模型请求或服务操作。
   该读取会给已拥塞的共享存储增加约 16.38 GB 顺序 I/O；4 小时不是完成保证。
2. **在线阶段**：准备成功且收据仍新鲜时，另一次严格只读 SSH（至多 120 秒）
   复核文件/链接、进程、参数、CA/证书状态，不重复全量读取权重。
   随后最多一次严格认证 GET（30 秒），再执行一次 Source、最多一个主 CP、
   一次独立 Restore/CONTINUE 和原 Verifier。
3. 在线阶段最多 **1,050 秒**；两阶段合计最多 **15,450 秒 / 2 SSH / 1 GET**。
   准备耗时不能增加模型请求、Token、工具尝试或任务期限。

| 原任务预算 | Source 上限 | CONTINUE 最低预留 | 共享总上限 |
|---|---:|---:|---:|
| 模型请求 | 1 | 9 | 10 |
| Joint Tokens | 9,216 | 40,784 | 50,000 |
| 工具尝试 | 2 | 10 | 12 |
| 壁钟秒 | 180 | 720 | 900 |

完整准备收据只可消费一次，准入时距完整校验结束不超过 600 秒；有效期最多 3,600 秒并
覆盖原任务。元数据复核不能刷新完整 Hash 的观测时间或有效期。
文件、进程、路径/链接变化，证据不完整、过期、预算、身份、授权、安全、审计完整性或
资源释放异常均停止。不替换样本，不自动补扫或续跑失败授权。

## Trust and resource boundaries

新的证据明确是**先前完整 Hash＋当前元数据/进程复核**，不宣称在线又做了一次全量 Hash。
它可检测常规文件变化，不能防御有权限伪造文件元数据的管理员，也不直接核验 GPU 显存字节。
vLLM 版本仍 UNKNOWN，**research_dataset_eligible=false** 始终保持，即使真实正例成功。

只复用已存在且归属可证明的转发，不新建/重连隧道。SSH 使用原专用密钥、严格
known_hosts、BatchMode、ClearAllForwardings、禁止密码回退和零连接重试。
允许按本次 SSH stderr 创建收据清理该次新建的 Windows TCP 代理：只有 PID 与 UTC
启动时间均匹配才允许 Stop-Process；PID 复用时不操作，缺失/异常收据 fail-closed。
清理计入各阶段时限，不接触其他进程、既有隧道、远程 Worker 或 GPU。
远端只读程序有独立期限；若超时后无法证明远端已经退出，保留 UNKNOWN，不额外 SSH 清理。

禁止：远端写文件、模型下载/迁移、vLLM 重启、GPU 修改、抢占其他任务、放宽 TLS、
跳过完整 Hash、复制历史 Hash 冒充当前校验或将部分样本当作身份通过。

## Deliverables after a future approved execution

保留完整准备/复核原始输出、进度、Hash、SSH/代理生命周期、持久配额、组合 proof、
Provider Response/Usage/finish reason/latency、Source/CP/Restore/CONTINUE 证据、
六 Hash/首次输入、原 Verifier 结果及最终 Manifest。原始证据私有留存，报告脱敏提交。
不存在的实际准备、TLS、CP、Nonce 字段仍为 null，不预填模拟成功。

默认命令仍是零网络计划：

```bash
.venv/bin/python scripts/run_p2_d7_separated.py --mode plan
```

## Explicit approval wording

审核后可以批准：

> 授权执行 P2-D7 两阶段单任务真实 Gate，绑定交付完整 HEAD 与新 Manifest SHA。
> 批准一次完整身份准备，最多 14,400 秒、16,381,550,382 bytes；
> 批准随后原主选 worker-0 单任务在线复核与 Source→Checkpoint→Restore→CONTINUE。
> 两阶段总上限 15,450 秒、2 SSH、1 GET；原任务共享预算及阶段预留不变。
> 允许按 PID＋UTC 启动时间匹配清理本次 Windows TCP 代理。
> 零自动重试、零任务/Worker 替换、不修改共享服务，研究资格保持 false。

在收到这项新的明确真实授权之前，不执行长扫描、SSH、GET 或 Qwen。
