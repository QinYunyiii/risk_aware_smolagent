# Continuation28 — production HEAD and one connection recovery binding

Status: AWAITING_PRODUCTION_HEAD_AND_AUXILIARY_CONNECTION_APPROVAL。
预算及原序28任务范围已由2026-12-09“批准”确认，**无需再次审批同一预算**。

原批准绑定8153fbe24af2d44630ad041bb1ef4afaf79b47bb及Manifest
`b15f8c87ecd3283db83ad4cb1a91085c14f46cff463468dcdac3c80959e83bec`。
新增真实入口不在该旧HEAD中；原申请要求“后续审批须绑定届时完整交付HEAD”。
本请求只补充绑定包含本轮生产代码、验收和请求的完整交付HEAD（最终回复给出）。
源码闭包Hash载于`docs/phase2/audits/p2_d93_production_acceptance.json`。

## Additional connection scope awaiting approval

旧隧道进程已不存在，不能覆盖历史记录伪装恢复。
申请最多一次额外SSH连接，复用原专用密钥/严格known_hosts/BatchMode及原路由：

- 仅worker-0，LocalForward为`127.0.0.1:8000:127.0.0.1:8000`。
- `-F /dev/null`、`-N`，严格主机校验、IdentitiesOnly、禁密码、转发失败立即退出。
- 无worker-1、RemoteForward、动态转发、远端命令、GET或模型生成；零自动重试。
- 新连接证据位于`runs/connection_repairs/d93_worker0_20261209_001/`，尚未创建。
- 精确argv的私有引用及摘要见执行绑定JSON；新日志不写回旧Run。
- 原33 SSH身份预检不变；辅助连接单列1次，累计SSH上界为59+1=60。
- 仅创建者在finally按PID/启动身份确认并清理本次SSH/Windows代理；不影响其他进程。

这是新增网络动作，尚未获得授权，代码不会自动创建连接或使用未明确授权的新记录。
凭据已能从既有安全加载器获取，不需要用户提供密钥明文或生成新Key。

## Scope after both bindings are explicitly confirmed

使用本次完整交付HEAD，原Manifest不变，创建原提案唯一新Run及单次生产授权。
最多28 Source、每任务最多一个主CP及独立CONTINUE/REPLAN/适用安全RETRY。
396请求、955,862 Joint Tokens、330工具、126,490 Agent秒；原历史预留保留。
33身份SSH、28 GET、5完整准备、81,907,751,910权重bytes，另最多1次已明确批准的辅助连接。
逐任务完整配对预留、实际结算和预算前置停止；不把6组初始容量当任务上限。
v2时间证据、严格TLS/CA/权重/Worker/Boot/PID身份、六Hash和原安全/Verifier均保持。
关键异常立即停；不自动重试、Failover、增加任务/模型预算或改服务/GPU/模型。
Runtime UNKNOWN、研究资格false，不训练，不重跑原20、不覆盖历史数据。

确认可表述为：

> 授权使用本轮最终交付HEAD，允许额外一次SSH恢复仅Worker-0的受控隧道，
> 并按原Manifest及已批准的预算执行一次Continuation28；保持全部停止条件。

在明确确认之前，不启动连接、领取生产Nonce或执行真实实验。
