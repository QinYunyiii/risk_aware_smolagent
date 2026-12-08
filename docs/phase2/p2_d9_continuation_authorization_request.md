# P2-D9 continuation authorization request — BLOCKED, not executable

2026-12-08，Asia/Shanghai。此为一次独立续批的审核材料，**尚不具备全部28任务可执行条件**。
本文件不授予授权，不创建Run、不领取Nonce、不调用任何远端服务。

代码冻结 Commit：`c46cf64e37af5e4eb913fb1614f6bafa3337d217`。
Continuation Manifest SHA-256：`b7d9da5e6842f1e8ab56ef6fd54e8a384aec832578ec11e8190f8b587d34c03f`。
新增时间协议 SHA-256：`338db8e35374e3a5819826868923f28e669ceb325e68865bc3b00a5d0f689e08`。

## Frozen scope

- Parent Run：`p2_d9_expansion48_20261208_001`；原交付Commit `9fe9e8618b194cb70a7b8d4e770691165ff67167`。
- Parent Manifest SHA：`881abd1484277fa6c1c6493afd8f32382ab3130120cd69dfdbca47faf98ebce1`。
- 新Run候选ID：`p2_d9_continuation28_20261208_001`。
- 新私有输出候选：`runs/phase2_p2_d9_continuation/p2_d9_continuation28_20261208_001/`（不存在/未创建）。
- 提案授权引用：`P2_D9_CONTINUATION28_V1_PENDING_USER_APPROVAL`，不是USER_CONFIRMED记录。
- 新提案Nonce：`dd6c642d9243697a524c37567490725edb132d489c869c086950f2409c1b071d`，未领取；不得换成父Run任何Nonce。
- 未来授权还必须绑定届时完整HEAD、上述Manifest SHA与代码冻结依赖Hash。


剩余任务严格为原48清单第21–48项：Data7、File7、Logic6、API8；
Task21以前只有预检、没有Source，属于未开始Source；原20个已完成任务全部排除。
每行Task/Template/Domain/Fault、TaskSpec/Prompt/Fixture/Fault Hash、worker-0、
Source序号、随机动作顺序与原Manifest逐字相等。20∪28=48，无重复/遗漏。
不生成替代题，不按成功/失败挑选，不重新执行已完成20任务。

## Requested bounds and blocker

拟议新增上限396请求、955,862 Joint Tokens、330工具尝试、126,490 Agent秒；
活动cohort壁钟258,574秒；原未用预留继续单列停放，跨Run总额不增加。
全组28/150,000/34/2,700预留后才开始Source；预算维度只支持6个最坏完整组，
后续只能按实际结算后的余量继续，不保证28CP或28完整组。

预检剩31SSH/28GET/4次完整扫描，但28任务按原epoch规则需33SSH/5扫描。
因此本申请**不可被当作完成全部28任务的可执行授权**。
现有预算预检最多容纳原序前缀24任务，且模型配对预算仍可能更早停止。

## Conditions for a future executable authorization

先明确解决范围/预检额度可行性，审核后再生成可执行授权记录和独立持久父批次。
不能给续批再发原630请求/1,630,120 Tokens的完整新额度；不得释放或复用旧失败授权。
当前时钟部件只有Mock验收，不存在可绕过生产准入的真实执行入口。

在一个未来明确批准的可执行范围内，允许自动完成各任务的独立CONTINUE、REPLAN、
公开适用且经原SafetyGuard/幂等/ReplayGuard通过的RETRY，无需逐任务/动作审批。
必须共享同一Source后剩余预算、原Verifier/模型/Prompt/工具合同/采样不变，
维持严格SSH/known_hosts/BatchMode、TLS/CA、Worker和权重/进程身份要求。
适用性NA、安全Veto和基础设施删失不赋0；身份/预算/授权/隔离/释放异常立即停批。

禁止Worker切换、增加任务/预算、重跑完成20任务、复用旧Nonce、服务/GPU变更、
改模型配置、放宽RETRY安全门禁或训练风险模型。Runtime UNKNOWN，研究资格false。
本次无真实SSH、认证GET、Qwen、GPU操作、权重扫描或Source/Restore/干预。

当前审核结论：**D9_CLOCK_EVIDENCE_BLOCKED**。完整28任务的预算可行性尚未成立；
待用户审核材料后另行决定可行范围，不自动执行任何真实续批。
