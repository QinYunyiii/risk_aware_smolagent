# P2-D9.1 clock evidence repair report

2026-12-08，Asia/Shanghai。仅本地离线整改，实验SSH/GET/Qwen/GPU操作均0。
父Run `p2_d9_expansion48_20261208_001` 保持BLOCKED，不追认任何历史结果。

代码冻结 Commit：`c46cf64e37af5e4eb913fb1614f6bafa3337d217`。
Continuation Manifest SHA-256：`b7d9da5e6842f1e8ab56ef6fd54e8a384aec832578ec11e8190f8b587d34c03f`。
新增时间协议 SHA-256：`338db8e35374e3a5819826868923f28e669ceb325e68865bc3b00a5d0f689e08`。

## Actual call chain and clock sources

| 字段/事件 | 实际生成及使用位置 | 时钟域 | 原始持久化 |
| --- | --- | --- | --- |
| full_time | separated_identity_remote.collect_document 完整扫描后 metadata.observed_at | 远端datetime.now(timezone.utc) | epoch/prepare/stdout.raw及packet.document |
| refresh_time | 同一collect_document的refresh分支完成后metadata.observed_at | 远端UTC墙钟 | task/refresh/stdout.raw及packet.document |
| local_now | D9Preflight.__call__/verify（d9_live.py）直接datetime.now；D7 separated_identity_preflight同样直接取值 | 本地UTC墙钟 | 原失败没有持久化该精确now |
| 旧SSH elapsed_seconds | separated_identity.execute_identity_phase 的run.clock()前后差 | 本地monotonic相对耗时 | ssh_audit.json，不是远端事件时间 |
| 远端进度elapsed_seconds | build_remote_program launcher里的time.monotonic差值 | 单条远端命令的相对时钟 | 原stderr.raw；未绑定Boot ID，不能自动成为跨命令时钟证明 |
| 文件mtime | 本地文件系统写入元数据 | 本地FS墙钟相关元数据 | stat；不是远端事件时刻，也不是validator now |

`separated_identity_evidence.validate_pair`直接要求full_time≤refresh_time≤local_now，
之前只有原SSH/身份/权重/文件验证，没有跨机offset/uncertainty证明。
`SeparatedIdentityVerifier`又将远端observed_at生成ServerIdentityEvidence期限，
`live_preflight.verify_server_identity`与本地授权UTC比较；仅修复一个if不够。
原AuthorizationClock已对授权期限使用单调高水位，但D9前置校验直接读取墙钟，
没有共享该绑定，因此授权时钟的保护不能自动修复这一条路径。

ssh_evidence_transport的V1帧有nonce、remote_utc、remote_monotonic_ns和退出收据，
其时钟字段不包含本次身份采样的Boot/worker/挑战合同；不得拿历史TLS帧时间补成新证明。
本轮未修改V1 Frame/Encoder/Decoder、原SSH实现或原身份模块。

## Historical diagnosis boundary

旧Run保存的远端刷新UTC比本地文件mtime约快2.140508秒；只能辅助说明时间顺序冲突。
精确旧validator now仍UNKNOWN。不能证明哪一端快/慢，不能认定漂移、NTP、WSL或vLLM根因。
新合同不会事后为旧Run补Boot ID、Monotonic或offset，也不把BLOCKED改PASS。

## V2 contract and producer integration

新增 `src/risk_agent_d91/time_evidence.py`、`preflight_time.py`，独立于D8/D9冻结依赖闭包。
权威Schema：`schemas/separated_identity_time_evidence_v2.schema.json`，可由schema_document导出。

远端实际可采集字段：新evidence_id/challenge_nonce/binding、内核Boot ID、hostname、
worker PID/启动ticks/原启动时间、UTC及time.monotonic_ns。前后复核Boot和worker未变。
没有额外执行NTP/Chrony查询：sync status、远端自报offset/uncertainty明确UNKNOWN。

本地记录issue/receive的原始UTC、Monotonic、Boot和进程时钟域；独立记录anchored UTC。
anchor是本地UTC的一次表示，再由Monotonic推进，不是外部授时证明。
实际wall clock实现由time.get_clock_info采集；前跳/回拨原值保留，截止时间取单调高水位，
前跳可提前过期，之后回拨不能续期。

新挑战及认证程序证明远端事件发生在本地发送/接收因果窗口内。
对远端事件UTC W、本地anchored窗口[S,R]，明确offset区间[W-R,W-S]；
uncertainty记录整个窗口宽度和中点最大偏差。此offset仅相对此anchored参考，
不声称NTP同步、物理UTC精度或跨请求offset恒定。

同Boot远端Monotonic严格递增、本地请求Monotonic顺序和同anchored参考的映射UTC区间
都必须通过。区间重叠/缺失、不同参考域输出CLOCK_ORDER_UNVERIFIABLE；
Boot/PID/启动身份不匹配立即拒绝。不添加2.14秒容差，不使用mtime。
UNKNOWN NTP本身不伪造同步；只有新挑战与可验证边界齐全才可证明顺序，否则拒绝。

AST只给原实际launcher插入新采样，原collector/扫描策略/超时不变。
新profile、实际program SHA及原始stdout SHA按真实新程序验证，全部原SSH、CA、
文件/权重、ownership和release检查复用。clock-only envelope不是模型准入证据。
Mock链已跑通：新packet→完整结构/身份验证→time proof→原verify_server_identity。
没有为旧packet改profile或伪造新收据。失败nonce也消耗，重新提交拒绝；密封证明可重复验证。

## Freshness and limitations

600秒新鲜度、3600秒寿命、至少3000秒余量不变。
以完整扫描挑战发送的最早时刻保守计算年龄，包括扫描和传输不确定度。
因此慢扫描可能无法证明新鲜度，即使远端完成UTC看起来很新，也拒绝；没有弱化规则。
新本地授时域必须贯穿后续授权期限，不能重启进程后恢复旧session。
当前只提供经过Mock验收的producer/admission部件；未启用真实续批Runner或网络入口。
原D9执行路径仍冻结，新模块不会自动改变旧CLI或复用其Nonce。

## Tests and checks

带socket/外部实验程序阻断的离线测试：245 passed、0 failed、0 skipped，11.35秒。
其中本轮新增36项，另209项为相关身份、传输、导出回归；不是完整仓库重跑。
覆盖远端±3秒、本地前跳/回拨及组合高水位、远端重启、双端Monotonic倒退、
延迟mtime、Nonce错误/重放、worker/PID不匹配、UTC区间重叠、NTP UNKNOWN、
原始SSH/清理失败、新旧schema隔离、真实packet到原身份准入Mock E2E。
Schema字段与真实Mock收据一致；生成远端程序仅编译，采样函数仅对Mock /proc执行。
compileall、diff检查、敏感值扫描通过。
两次初期开发问题已修复：本地误用系统Python缺PIL后改用项目.venv；
新launcher的字符串匹配遇到原builder内嵌模板，改为只修改实际顶层AST，未改旧模块。

## Final Gate

**D9_CLOCK_EVIDENCE_BLOCKED**。
时钟整改离线验收PASS；全28续批因原剩余预检额度不足而BLOCKED。
不能将这份报告作为真实时钟/远端服务验收或执行授权。
相关Hash与历史保护、预算报告、授权申请配套；完成后停止等待审核。
