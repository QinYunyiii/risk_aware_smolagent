# P2-D9 environment and clock audit

2026-12-08（Asia/Shanghai）；Run `p2_d9_expansion48_20261208_001`，实验BLOCKED。
当前报告仅基于已保存证据，不发任何新增SSH/HTTP/TLS请求。

## Identity and configuration evidence

现有Worker-0，Qwen/Qwen3-8B，容器`36f825bcc5da`/uid0，物理GPU0。
使用原专用SSH身份、严格known_hosts、公钥BatchMode、禁止密码/交互/隐式重连；
只读身份命令ClearAllForwardings=yes，没有创建隧道。模型HTTPS走已有受控本地转发，
CA校验开启。20次认证GET均200、model ID与Worker一致、TLS及客户端关闭均通过。
26次SSH均退出0、回收与本次PID/UTC启动时间匹配的Windows代理释放证据通过。
旧持久隧道只读/proc核验仍存在并属于原进程，不清理其他资源。

实际完整权重扫描4次、65,526,201,528 bytes，21次轻量刷新；另1次软件metadata SSH。
总26SSH/20GET，未超过57/48授权上限。metadata本身读取权重0 bytes。
原部署model/config/tokenizer小文件Hash、进程argv/启动身份及GPU映射均保留原始证据。
未修改服务、GPU、TLS、密钥或模型推理参数；生成206次全部HTTP200、Usage206/206完整。
共享实验室GPU型号以原始可核验GPU身份信息为准，不以空进程表或旧部署说明推断空闲。

## Loaded runtime qualification

只读发现两个vllm dist-info候选，均Version0.34.0；保留metadata文件Hash、mtime/ctime、
服务进程可执行文件/argv、已有maps、驱动字段、模型/tokenizer小文件Hash。
没有在新解释器import vllm冒充服务进程已加载版本；实际Python import path及loaded
vLLM版本仍UNKNOWN，CUDA Runtime完整版本也UNKNOWN（仅保留库映射，驱动不是Runtime）。
因此 `research_dataset_eligible=false`。已有安装包版本不能自动消除这个限制。

## Time-order failure

第21任务：`d9e_data_crossfile_unit_reconcile_005`。
冻结校验位置：`src/risk_agent/collection/separated_identity_evidence.py` 的 `validate_pair`。
要求完整扫描时间≤刷新时间≤本地now；异常为 `separated_observation_time_order_invalid`。

| 事件（UTC） | 已保存值 |
| --- | --- |
| epoch4 完整观察 | 2026-12-08T07:49:52.935252+00:00 |
| 当前刷新观察（远端） | 2026-12-08T07:50:47.901709+00:00 |
| 原始刷新文件本地mtime | 2026-12-08T07:50:45.761201+00:00 |
| 本地最终结果mtime | 2026-12-08T07:50:45.829041+00:00 |

远端refresh比本地证据文件mtime约快2.140508秒；第一项≤第二项成立。
直接确定的是跨主机时间顺序冲突使门禁拒绝。
精确validator now未持久化，文件mtime不是该now的替代品；无法确定偏差来自哪一端、
是否发生NTP/WSL时钟调整，也不能据此认定模型或服务身份实际变化。
不删除此失败、不增加固定容差、不更改系统时间、不放宽600秒新鲜度或3600秒有效期。

## Minimal next proposal, not execution

先离线复现偏差/时钟回拨/跳变，用既有授权UTC-单调时间机制设计有界、可审计的跨机
收发时间与偏移区间绑定；认证截止、证据年龄、身份不变条件继续fail-closed。
同步持久化实际比较双方时间与单调时间锚点，不能只把异常隐藏或sleep后重试。
新设计/代码/Manifest/离线Gate须单独审核后，才能获得一次新的真实续批授权。
原Nonce已失败关闭；续批预算必须与本阶段已花额度合并核算，不能重置630等硬上限，
还需重新核算额外完整扫描/刷新能否容纳于原预检上限。

原Run和D8历史证据未修改；本审计网络请求0，远端新资源使用0。
