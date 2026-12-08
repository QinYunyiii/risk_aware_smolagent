# Continuation28 budget revision v2 — authorization request

Status: PROPOSED_NOT_APPROVED_NOT_EXECUTABLE。
本文件是一份可单独审批的预算修订和执行范围申请，尚未获得预算或真实实验授权。
准备Gate为D9_CONTINUATION_BUDGET_REVISION_READY_FOR_APPROVAL，不等于模型实验PASS。

Revision code freeze：`c36a604b07c518df362dd2c6c4a38741345b5c26`。
Clock code freeze：`c46cf64e37af5e4eb913fb1614f6bafa3337d217`。
Manifest SHA-256：`b15f8c87ecd3283db83ad4cb1a91085c14f46cff463468dcdac3c80959e83bec`。

## Scope and new authorization

- Parent Run：`p2_d9_expansion48_20261208_001`；原20个任务和全部历史结果保持不变。
- Parent Manifest SHA：`881abd1484277fa6c1c6493afd8f32382ab3130120cd69dfdbca47faf98ebce1`。
- 新Run候选：`p2_d9_continuation28_v2_20261208_001`。
- 新私有输出候选：`runs/phase2_p2_d9_continuation/p2_d9_continuation28_v2_20261208_001/`，未创建。
- 新提案授权引用：`P2_D9_CONTINUATION28_V2_PENDING_USER_APPROVAL`，未领取授权。
- 新提案Nonce：`234926411139b7dcc43a2bab7b344b9ac2903b0319994d6a28413f9a7eac6208`，未领取/消费，不能使用旧Nonce。
- 后续审批须绑定届时完整交付HEAD、上述Manifest SHA及本次最小预检增量。


仅覆盖原48清单第21–48项，共28个未开始Source的任务。Task21以前只有预检，Source为0。
全部TaskSpec/Prompt/Fixture/Fault/Verifier Hash、Template/Domain、worker-0绑定、
模型生成参数、Checkpoint采样和动作顺序保持原样；不重跑完成20任务，不替换/增加任务。

## Proposed minimum increment — not yet approved

| Preflight | Original total | Consumed | Proposed increment | Revised total | Continuation allowance |
| --- | ---: | ---: | ---: | ---: | ---: |
| SSH | 57 | 26 | 2 | 59 | 33 |
| GET | 48 | 20 | 0 | 48 | 28 |
| Full preparations | 8 | 4 | 1 | 9 | 5 |
| Weight bytes | 131,052,403,056 | 65,526,201,528 | 16,381,550,382 | 147,433,953,438 | 81,907,751,910 |

保持原每epoch最多6任务，五epoch分别6/6/6/6/4任务；5次完整身份准备、28次刷新、
28次认证GET，共33 SSH。不额外提供NTP/Chrony、软件metadata或健康探测额度，网络自动重试0。
身份或服务异常时不能借剩余额度自动补试或切换Worker。

## Unchanged execution budget and full pairing

原执行总上限仍630请求/1,630,120 Joint Tokens/531工具/129,600 Agent秒。
已实际消耗206/524,258/167/409.501678；父失败账本仍保留28/150,000/34/2,700未用预留。
二者严格区分，历史预留不释放、不计作实际、不挪入新授权。
拟议Continuation Limit为396请求/955,862 Tokens/330工具/126,490 Agent秒，
活动cohort壁钟258,574秒；旧Actual+旧Reserved+新Limit不超过原执行上限。

每任务开始前完整预留28请求/150,000 Tokens/34工具/2,700秒的配对组上界。
完成后只按本任务实际用量结算，释放本任务未用部分，继续尝试下一原序任务。
初始最坏容量6组不是任务数限制；最多仍可尝试28个Source，但不承诺28任务/CP都完成。
额度无法容纳下一完整组时，在开始该任务之前正常停止，未执行动作Y=null。

Source原子预算3请求/27,648 Tokens/6工具/3steps/180秒；Source+每动作累计上限
10请求/50,000 Tokens/12工具/10steps/900秒。Source成本只记一次，每动作独立账本，
独立Restore并继承相同Source后剩余预算，不重置计数。

## Mandatory admission and stop conditions

必须使用separated_identity_time_evidence_v2，拒绝旧V1自动升级。
Boot ID、worker PID及启动时间/ticks、远端和本地Monotonic、UTC Offset Interval、
Uncertainty、Challenge Nonce、严格TLS/CA/peer和权重Hash均须可验证。
时序不可证明时CLOCK_ORDER_UNVERIFIABLE；保留600秒新鲜度、3600秒寿命、至少3000秒余量。
不得使用固定2.14秒容差、文件mtime代替事件时间或绕过生产准入。

身份/授权/Nonce/预算或Usage完整性/六Hash或隔离/证据写入/资源释放异常立即停止，
原始证据保留，不自动重试。普通可验证任务失败可继续；NA、Safety Veto、基础设施删失分开保留。
RETRY沿用公开适用性、安全、幂等和ReplayGuard，不因样本少而放宽。

若后续明确批准，可在批准范围与硬预算内自动执行全部合法分支，无需逐任务或逐动作审批。
本轮生成器只有离线模式；此Manifest不是grant，不应把旧48任务入口改参数或临时循环绕过准入。
正式执行仍须由生产准入消费新授权，核对审批HEAD/Manifest/Code Hash及真实身份门禁。

禁止增加模型请求/Tokens/工具或任务上限、切换Worker、改服务/模型/GPU、重跑原20任务或训练。
Runtime vLLM仍UNKNOWN，research_dataset_eligible=false；未获得正式研究数据资格。
本轮SSH/GET/Qwen/GPU/权重扫描/Source/Restore/干预均0，未创建新Run或领取Nonce。
完成本申请后停止，等待用户明确批准；当前没有真实续批权限。
