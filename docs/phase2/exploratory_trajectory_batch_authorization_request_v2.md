# 48-task exploratory trajectory collection — batch authorization request

**REQUEST_ONLY_NOT_APPROVED**。本文件、离线 PASS 和 Git 推送均不代表用户已授权真实采集。

批准时引用最终交付回复的 Git Commit；生产入口要求该 Commit 工作区干净。
冻结 Manifest：`docs/phase2/audits/exploratory_trajectory_manifest_v2.json`。
SHA-256：`76791b6d7467ea5a7a001656dde04ce5ebd8995cac460a6d6f5f18d1012ddc8f`。
离线验收：`docs/phase2/audits/exploratory_trajectory_offline_acceptance_v2.json`。

## 范围

- Cohort：`exploratory_expansion48_v2`，复用 Manifest 中原 48 TaskSpec、24 模板，仅 Train。
- 建议新 Run：`exploratory_expansion48_20261206_001`；建议私有目录：
  `runs/phase2_exploratory_collection/exploratory_expansion48_20261206_001/`。
  目录当前未创建；若执行时已存在则停止，不覆盖。
- 批次授权引用建议：`USER_CONFIRMED_EXPLORATORY_EXPANSION48_V2_20261206_01`；当前未消费。
- 原 slot 顺序串行，Worker0/1 原绑定各 24 任务，每任务一次 Source attempt；不替换任务。
- 每任务主 CP 独立 Restore 一次 CONTINUE；沿同一参考后缀最多四个公开触发 CP，最多 192。
  晚期 CP 的标签明确为共享已观测后缀，不执行独立 rollout。
- 不执行 RETRY/REPLAN/B2，不训练模型，不并入旧 Train95，不作为 Test。

## 硬预算

| 上限 | 每任务 Source + CONTINUE 合计 | 全批 |
|---|---:|---:|
| 模型请求 | 10 | 480 |
| Prompt Tokens | 50,000 | 2,400,000 |
| Completion Tokens | 10,240 | 491,520 |
| Joint Tokens | 50,000 | 2,400,000 |
| 工具尝试 | 12 | 576 |
| Task wall / Provider wall 秒 | 900 / 900 | 43,200 / 43,200 |

Joint 为联合上限，不能把 Prompt 和 Completion 相加扩额。
Qwen/Qwen3-8B，原模型版本、Seed、Temperature、Prompt、工具 Schema、Verifier 不变。
每请求 Completion ≤1024、Context=8192、Timeout ≤120 秒。

只读预检最多 **50 SSH + 50 认证 GET /v1/models**，覆盖初始双 Worker 与每任务边界的
必要新鲜度刷新；缓存新鲜时不请求。单次 SSH ≤120 秒，GET ≤30 秒，预检合计 ≤7500 秒。
全批壁钟 ≤50,700 秒（14 小时 5 分），到期只允许资源释放和证据保存。
最坏权重完整性检查约 800GB 逻辑只读磁盘读取；不申请新 GPU、不修改资源分配。

## 安全与停止

身份、权重和严格 TLS 必须通过。沿用 vLLM UNKNOWN 的 Engineering/Exploratory 降级规则，
研究数据资格保持 false。使用既有 Worker 和通信路径，不创建隧道、不启动/重启 vLLM，
不修改共享 GPU、远端文件或服务，不自动重试或 Worker Failover。

父批次和逐任务 Session 使用持久 Nonce；不复用历史授权、Run 或结果。
普通可验证任务失败继续；身份、安全执行、授权、预算超限、完整性或释放严重异常立即停止，
保留原始证据与未结算的最坏预留，不自动恢复。

## 执行后

生成完整 Source/C 轨迹、CP 六 Hash/精确输入、Provider/Wire Audit、质量报告、实际覆盖与
公开状态挑选的下一轮干预候选及预算。48 尝试不保证 48 个有效任务/CP；共享后缀不当作独立样本。
保留模板/任务聚类与独立评估边界，不虚构恢复率提升。

需要用户明确批准本范围、上述硬预算和只读预检资源影响后，才能运行真实入口。
