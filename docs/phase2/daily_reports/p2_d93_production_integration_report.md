# Continuation28 production integration closure — 2026-12-09

## Approval and current boundary

用户回复“批准”已绑定D9.2交付HEAD
`8153fbe24af2d44630ad041bb1ef4afaf79b47bb`和Manifest SHA
`b15f8c87ecd3283db83ad4cb1a91085c14f46cff463468dcdac3c80959e83bec`。
预算修订及原序剩余28任务范围记为已批准；未将该批准扩大为任何新增生产代码或额外连接权限。
原HEAD实际上只有离线预算/Manifest生成器，没有28任务生产入口，故本轮先补齐必要实现。

原授权申请明确要求“后续审批须绑定届时完整交付HEAD、上述Manifest SHA及本次最小预检增量”。
新增生产代码改变了HEAD，因此还需要绑定这次交付的完整HEAD；不重复申请相同预算。
Manifest、模型和任务预算、旧Run及其Nonce均未修改、未复用。

## Production wiring

新增独立risk_agent_d93包，未改变D8/D9/D9.1/D9.2的冻结依赖闭包。
复用D9真实Runner、Agent FQN、CheckpointManager、Restore、SafetyGuard、ReplayGuard、
Verifier和typed final_answer；仅增加28任务父准入和v2时钟/传输接线。

- Exact范围为原Source21–48、worker-0，Source/每动作预算及随机顺序保持原样。
- 保留父Actual206请求/524,258 Tokens/167工具和旧未用预留；新额度396/955,862/330。
- 每任务先预留完整配对组，结算实际后释放本组余量，既不限制为6任务，也不保证28完成。
- 身份预检为5个epoch、33 SSH、28 GET、5次完整准备；无额外metadata/NTP探测和重试。
- 新Challenge在真实send之前产生；receive采样在communicate返回后、代理清理和文件写入之前。
- 原SSH body保留严格公钥、known_hosts、零重试、超时、所有权及清理审计，使用实际v2程序Hash。
- 身份验证、B0 GET和Source/动作授权使用同一个TimeEvidenceSession及单调高水位。
- 不把远端raw UTC和本地raw UTC直接比较，不添加2.14秒容差，不使用文件mtime。
- live Provider要求实际v2证明和同一授权时钟，不能降级为V1。
- 授权HEAD、工作区、Manifest、代码闭包和离线验收先于生产Nonce/输出创建。

保留冻结v2严格新鲜度/有效期检查；长耗时若无法维持证明则停止，不静默放宽期限。
此阶段只有Mock结果，不是实时服务健康证明，也不改变research_dataset_eligible=false。

## Local connection prerequisite

当前工具进程默认没有继承API Key/CA。检查项目已有600权限环境加载器后，在隔离子进程
安全加载成功：Key可读取、CA可读，SHA为
`97e07749f90c2d418a8dce22148c2e1fc77a14adbf913d6c74665e477c4b5bef`，
TLS证书及主机名验证开启；未输出、复制或生成密钥。
正式执行应使用同一既有加载器启动子进程，无需申请OpenAI云端Key。

原持久隧道记录仍在，但其中master PID在当前/proc不存在。没有发送TCP探测、SSH或GET。
原D7连接记录有冻结Hash，不能通过覆盖旧ready.json将新PID冒充原进程。

已准备仅worker-0的受控新连接策略：复用原专用密钥/known_hosts/路由和严格参数，
仅`127.0.0.1:8000 → 127.0.0.1:8000`，无worker-1、RemoteForward或动态转发，
无远端命令，最多一次连接。使用新的本地记录及日志，不写入原历史目录。
本轮代码只验证显式授权的新记录、PID/start ticks、精确argv及本地监听socket归属，不启动SSH。
如果创建本次连接，外层创建者负责finally清理且只能清理PID/启动身份匹配的本次资源。

这个连接不在原33次身份预检中，需要独立明确授权。预检总上限仍59，
若额外允许一次连接恢复，则本阶段累计SSH含此辅助连接的上界为60，须单列审计。
没有自行增加原预检额度，也没有拿身份核验次数挪作连接恢复。

## Tests

相关回归：**282 passed、0 failed、0 skipped**，77.15秒；其中本轮新增13项。
完整Mock实际通过28 Source、28 CP、84次动作/Restore检查、33 Fake SSH、28 Mock GET。
验证每CP独立Workspace/SQLite、六Hash、首次输入合同、Source预算继承、累计额度，
以及错误Nonce在GET/模型前停批、候选越界、动作/Nonce重放、PID复用、错误argv/UID/
监听归属、未授权新连接拒绝等路径。
所有传输由显式Fake后端提供，测试进程有socket/外部实验程序阻断；没有真实Qwen。
compileall和diff检查通过；未重复整个仓库测试，原冻结生产源未更改。

历史Run2,355个成员逐项验证一致；起始全部已跟踪文件保持字节一致。
生产Run未创建，提案Nonce未消费；所有SQLite/预算写入仅在独立Mock临时目录。

## Status

离线生产接线PASS；真实执行状态
**AWAITING_PRODUCTION_HEAD_AND_AUXILIARY_CONNECTION_APPROVAL**。
所需补充确认仅为本次新代码HEAD及最多一次Worker-0连接恢复，原预算/任务范围已批准。
详细请求见`docs/phase2/p2_d93_production_binding_authorization_request.md`。
本轮实验SSH/HTTP/TLS握手/Qwen/GPU/权重扫描为0，未开始真实续批。

预算批准记录、执行绑定请求和验收机器记录均为新增文件；原提案及历史结果不回写。
最终交付Commit由最终回复提供，推送当前实验分支，不合并main。
