# P2-D9 continuation cross-Run budget report

仅离线计算，目标仍为原剩余28任务。不能把候选28任务写成保证28有效CP。

代码冻结 Commit：`c46cf64e37af5e4eb913fb1614f6bafa3337d217`。
Continuation Manifest SHA-256：`b7d9da5e6842f1e8ab56ef6fd54e8a384aec832578ec11e8190f8b587d34c03f`。
新增时间协议 SHA-256：`338db8e35374e3a5819826868923f28e669ceb325e68865bc3b00a5d0f689e08`。

## Actual, Reserved, Available, New Limit

| Axis | Original total | Actual consumed | Reserved（未使用） | Available after actual | Available unreserved | New Continuation Limit |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Requests | 630 | 206 | 28 | 424 | 396 | 396 |
| Joint Tokens | 1,630,120 | 524,258 | 150,000 | 1,105,862 | 955,862 | 955,862 |
| Tool attempts | 531 | 167 | 34 | 364 | 330 | 330 |
| Agent seconds | 129,600 | 409.501678 | 2,700 | 129,190.498322 | 126,490.498322 | 126,490 |

Actual中Source为32请求/67,642 Tokens/32工具/59.645690秒；
各独立分支合计174请求/456,616 Tokens/135工具/349.855989秒。
父批次未执行Task21的完整组预留继续停放在原失败账本，不释放、不改成消耗，也不私自挪用。
New Limit向下取整，确保Actual+Reserved+New≤Original。Reserved同时作为显式安全余量。
旧cohort实际活动壁钟625.495521秒，新批活动壁钟累计上限258,574秒；
两Run活动壁钟合并不超过259,200，离线开发时段不冒充实验执行时间。
新授权是独立授予，不复活旧已失败会话的期限。

## Complete groups

保持原Source子上限3请求/27,648 Tokens/6工具/3steps/180秒，
Source+每动作总上限10请求/50,000 Tokens/12工具/10steps/900秒。
三个动作继承同一Source后剩余预算，分支增量独计、Source物理成本只记一次。
在不知道RETRY真实适用性前保守预留完整组28请求/150,000 Tokens/34工具/2,700秒。

28组最坏需要784请求/4,200,000 Tokens/952工具/75,600秒，远超剩余执行额度。
按各轴可预留14/6/9/46组，因此**预算最多支持6个最坏完整组**。
这是额度容量，不保证6个Source都能捕获有效CP或通过身份/服务预检。
实际消耗较低时可继续按原序，但每任务先完整预留，不足时停在任务之前。
不能以父批次平均消耗保证全28，不按标签或未来效果挑选便宜任务。

## Preflight is a separate hard blocker

| Axis | Original cap | Already used | Available | Required for remaining28 | Deficit |
| --- | ---: | ---: | ---: | ---: | ---: |
| Read-only SSH | 57 | 26 | 31 | 33 | 2 |
| Authenticated GET | 48 | 20 | 28 | 28 | 0 |
| Full preparations | 8 | 4 | 4 | 5 | 1 |
| Weight read bytes | 131,052,403,056 | 65,526,201,528 | 65,526,201,528 | 81,907,751,910 | 16,381,550,382 |

沿用每epoch最多6任务：ceil(28/6)=5 full preparations，另28 refresh，合计33 SSH。
新时钟字段同一原命令内采集，不额外查询NTP/Chrony或软件metadata；额外探测额度0。
旧V1完整扫描没有V2挑战/Boot/Monotonic，不能自动转用新证明或声称新校验完成。

即使模型任务很便宜，剩余预检额度最多支持**原序前缀24任务**：4扫描+24刷新=28 SSH。
第25个任务需要第五次新完整扫描，超权重/扫描上限；不可用多余3个SSH绕过扫描额度。
未改变epoch大小、合并/删减检查或重置扫描预算。本阶段没有实际扫描权重。

## Decision

完整28任务续批申请BLOCKED，不能靠一句批准规避数字限制。
现有额度内的有界前缀方案需要用户另行明确范围且持续满足动态完整配对预留。
若希望在原预算内覆盖全部28，必须先提出并离线验收不削弱身份保证的预检接线方案，
再审核其原协议差异；本轮没有实施或默认批准这种调整。
当前不得启动任何续批，预算配置为PROPOSED/NOT_EXECUTABLE，原数据和账本不变。
