# P2-D9 Continuation28 — 真实续批与预算停止报告

日期：2026-12-09（Asia/Shanghai）。

## Status: CONDITIONAL PASS

本次完成 **27/28 Source、27 CP、81次独立Restore/动作检查**，获得60个二元标签。
身份、时间证据、TLS、隔离、产物与清理核验通过；最后一个任务因下一完整配对组预留不足，
在启动前停止，不赋失败标签。不能写成28/28或原48任务全部完成。
原20任务Run保持BLOCKED原样；两Run无重复，累计 **47/48 Source、47 CP、141次动作检查**。
vLLM加载版本仍UNKNOWN，`research_dataset_eligible=false`，未训练风险模型。

## Authorization and execution binding

- 用户先回复“批准”确认D9.2预算，后回复“确认”批准新HEAD及最多一次辅助连接。
- 执行冻结Commit：`6ff21d108905c4b48114b5ad4e2d5831d72fd4f3`。
- Manifest SHA：`b15f8c87ecd3283db83ad4cb1a91085c14f46cff463468dcdac3c80959e83bec`。
- 引用：`USER_CONFIRMED_P2_D9_CONTINUATION28_V2_20261209_01`；持久Nonce已消费，Session已关闭。
- Run：`p2_d9_continuation28_v2_20261208_001`，沿用提案ID，实际执行日期为2026-12-09。
- 私有目录：`runs/phase2_p2_d9_continuation/p2_d9_continuation28_v2_20261208_001/`。
- 仅调用一次冻结生产CLI，无临时任务循环、自动重试、Failover或原20任务重跑。
- 用户会话确认采用本地信任模式，不声称独立签名。

结束后只读核验持久账本：按现有`claim_record`的SHA-256(label)键查询，审批/Nonce/Run三条记录
各恰好一次，digest均匹配本批次。早先以原始标签查询得到0是本地审计查询格式错误，已纠正；未写账本或补造收据。

本轮未修改生产源码、TaskSpec、Prompt、Fixture、Verifier、模型参数、Source预算或历史结果。
交付仅新增脱敏文档、机器审计和README更新。

## Local environment and connection correction

受限环境首次看到历史PID不存在；实际获准执行环境的端口8000由历史受控隧道监听。
第一次外层启动在本地“端口须空闲”检查处停止，SSH/GET/模型请求、生产CLI及Nonce领取均为0。
随后只读核对，历史PID、启动ticks、UID、精确argv及监听FD归属全部匹配。
因此使用冻结入口已有的连接验证路径，**新辅助SSH为0**，旧ready.json和ControlPath不变。
这纠正了上一轮“隧道进程不存在”在实际执行环境下不成立的结论；受限/proc视图不能代表生产环境。
本地检查调整没有重发任何网络请求。

已有安全加载器在子进程提供API Key/CA，未输出密钥、生成新Key或申请OpenAI云端Key。
CA SHA为`97e07749f90c2d418a8dce22148c2e1fc77a14adbf913d6c74665e477c4b5bef`。
证书和hostname验证开启，HTTP客户端不继承环境代理。

## Remote work and time evidence

仅worker-0：32次只读身份SSH、27次认证`GET /v1/models`、5次完整身份准备。
权重逻辑校验读取81,907,751,910 bytes；物理磁盘读取量UNKNOWN，不能与逻辑字节等同。
没有修改/重启vLLM、模型、GPU、远端文件或服务。

32份`separated_identity_time_evidence_v2`全部接受，独立Challenge Nonce32个，拒绝0；
远端Boot ID只有一个，使用一个共享本地时钟域。Boot/PID/Process Start、单调时钟、Nonce、
本地发送/接收、UTC Offset Interval及不确定度沿用冻结校验。
不使用mtime或跨主机raw UTC直接排序，不加固定容差，不将旧V1升级为V2。
NTP/Chrony同步状态及绝对UTC精度仍无法证明，不声称时钟已同步或没有漂移。

## Actual results

| 本次动作 | 检查 | 有二元Y | 成功 | 失败 | NA | Safety Veto |
|---|---:|---:|---:|---:|---:|---:|
| CONTINUE | 27 | 25 | 19 | 6 | 0 | 2 |
| REPLAN | 27 | 26 | 15 | 11 | 0 | 1 |
| RETRY | 27 | 9 | 5 | 4 | 18 | 0 |

63条分支真实调用模型；18条RETRY NA仍独立Restore并检查适用性，不请求模型、不赋Y=0。
3条Safety Veto不赋二元Y；基础设施删失为0。Verifier失败、工具失败、预算失败分别保留。
CONTINUE/REPLAN各1条`MODEL_REQUEST_LIMIT_EXHAUSTION`，RETRY有3条`AGENT_STEP_LIMIT`；
不能把这些分支预算失败误记为Joint Token耗尽或基础设施失败。

本次Data7、File6、API8、Calculation6，共23模板；F0/F1/F2/F3/F4/F5/F6为6/5/5/3/0/5/3。
原20任务已有1例F4。合并后24模板，Data12、Calculation12、API12、File11，覆盖F0–F6。
新27 CP中step1为14、step2为13；合并47 CP中step1为22、step2为25。
公开触发为首次工具错误18、固定第二次业务调用13、可见无进展5；多标签可重叠，不能相加为CP数。
27份X_t与捕获截止点一致，不含未来轨迹、隐藏故障或Verifier结果，未重做Train95审计。

## Paired results and limitations

| 范围/动作（对CONTINUE） | 配对CP | Rescue | Harm | 成功率差 | 平均Joint Tokens差 |
|---|---:|---:|---:|---:|---:|
| 本次REPLAN | 25 | 0 | 4 | -16.00个百分点 | +774.72 |
| 本次RETRY | 8 | 0 | 2 | -25.00个百分点 | -579.75 |
| 两Run合并REPLAN | 44 | 0 | 7 | -15.91个百分点 | +914.77 |
| 两Run合并RETRY | 12 | 0 | 2 | -16.67个百分点 | -1,085.67 |

合并原始成功数为CONTINUE33/44、REPLAN26/45、RETRY7/13；不同有效分母不是共同支持配对。
合并34 RETRY NA、5 Safety Veto、102二元Y；141条动作检查不是141个独立任务样本。
Token节省伴随Harm，不能写成可靠性提升；本次及合并均未观察到Rescue。

合并REPLAN名义McNemar p=.015625、两对比Holm p=.03125；模板聚类Bootstrap描述性95%区间
为[-27.27,-4.55]个百分点。名义McNemar未处理模板内依赖和预算停止，不能写成正式总体显著性结论。
RETRY模板簇不足，冻结分层聚类区间为UNKNOWN，不补造区间。
详见[配对分析](../p2_d93_continuation28_paired_analysis.md)。

## Cost and ledger reconciliation

| 本次阶段 | 请求 | Joint Tokens | 工具尝试 |
|---|---:|---:|---:|
| Source | 40 | 84,092 | 40 |
| CONTINUE | 111 | 288,425 | 84 |
| REPLAN | 115 | 314,139 | 88 |
| RETRY | 43 | 132,921 | 46 |
| 总计 | 309 | 819,577 | 258 |

Provider原始审计309条对账：Prompt803,777、Completion15,800、Joint819,577；
309条均收到响应，finish_reason均为tool_calls。
Provider累计延迟690.277秒、Agent阶段账本709.523秒、整批1210.289秒（约20分10秒），口径不同。

| 维度 | 子批上限 | Actual | 当前有效Reserved | Available | 下一完整组所需 |
|---|---:|---:|---:|---:|---:|
| 请求 | 396 | 309 | 0 | 87 | 28 |
| Joint Tokens | 955,862 | 819,577 | 0 | 136,285 | 150,000 |
| 工具 | 330 | 258 | 0 | 72 | 34 |
| Agent秒 | 126,490 | 709.523 | 0 | 125,780.477 | 2,700 |

27组结算后本组未用预留均释放；raw claims保留原reserved作为审计记录，不能与已结算actual重复相加。
父Run的28请求/150,000 Tokens/34工具/2700秒预留仍保留，未释放或改记实际消耗。
两RunActual为515请求、1,343,835 Joint Tokens、425工具、1119.025 Agent秒。
计入父保留后仍在原模型/工具总额内。预检累计58 SSH、47 GET、9完整准备、147,433,953,438权重bytes。

## Final task and stop

未开始：`d9e_file_version_conflict_evidence_004`，原顺序最后一任务。
原因：`INSUFFICIENT_NEXT_PAIR_RESERVATION:joint_tokens`。其Source、GET、身份刷新均未开始，不赋标签。
原完整组要求150,000 Tokens，可用136,285，最低差额**13,715 Joint Tokens**。
没有按预期低消耗冒险启动部分动作。

该差额只是下一轮修订事实，**不是新授权或可执行入口**。本次授权和Nonce已关闭，不能复用。
后续还需独立新Run/准入/Nonce及匹配新绑定的完整身份准备和在线复核；完整准备及权重额度已用尽。
不能挪用未使用的辅助连接许可，不能复用旧身份收据绕过门禁。本轮不创建下一Run或额外请求。

## Integrity, isolation and resource release

- 原Run Manifest SHA保持`d1eb378926ed7719afff098fc3f3277d2ddc91ad7de0b13453a98987b3f5bc48`，2,355成员全匹配。
- 本Run Manifest SHA为`bef97df904544c6798095e46c343deb9ec30a4cb948db9e3373e4d6f73445633`，3,197成员全匹配。
- 原20 Source、60检查、42二元标签、16 NA、2 Veto及旧授权均未改写。
- 81次独立Restore六Hash匹配、81个独立workspace/SQLite状态、81次源状态不变核验。
- 63条实际请求分支首次输入合同通过；18 NA没有首次模型输入，为NOT_REQUESTED，不冒充验证通过。
- 27 Source和81分支客户端scope关闭；32个身份SSH进程回收，其Windows代理按PID/UTC启动时间匹配清理。
- 历史隧道仍有效并保留；它不是本次创建的资源，不停止或修改。远端Worker未被修改。

## Commands and tests

真实冻结入口（凭据仅由安全子进程环境加载）：

```bash
.venv/bin/python scripts/run_p2_d9_continuation_v2.py --mode live \
  --approved-execution-commit 6ff21d108905c4b48114b5ad4e2d5831d72fd4f3 \
  --confirm-new-code-binding-and-one-live-continuation
```

本轮离线检查：

```bash
.venv/bin/python -m pytest -q tests/test_p2_d93_production.py tests/test_p2_d93_connection.py
.venv/bin/python -m compileall -q src scripts tests
git diff --check
```

专项13 passed、0 failed、0 skipped，63.71秒；Fake/Mock测试外部请求为0。
原冻结代码282项验收保留，不重复计为本轮282项，未重复全仓测试。
原始/新Run Manifest、Usage、Restore/输入、预算及特征溯源离线核验通过。
compileall、diff检查和6个交付文件的敏感扫描均通过；无凭据匹配。
冻结生产依赖闭包Hash不变；有意修改的既有跟踪文件只有README，其余为5个新增脱敏文档。

## Artifacts, Git and remaining work

- [机器结果](../audits/p2_d93_continuation28_results.json)
- [质量审计](../audits/p2_d93_continuation28_quality_audit.json)
- [审批执行记录](../audits/p2_d93_confirmed_execution_record.json)
- 私有原始轨迹、Checkpoint、Provider证据及执行审计保留于runs，不上传Git。
- 执行期间工作区干净、HEAD固定6ff21d1；之后只交付本任务脱敏文档及README。
- 交付Commit及Push由最终回复给出，推送`exp/p2-d9-expansion-48`，不改历史，不推main。

准确简历表述：实现真实Qwen Agent同状态三动作配对及跨主机时钟证据准入，累计保存47个真实CP、
141次隔离Restore/动作检查及完整成本/安全审计；观察到Harm但未观察到Rescue，不宣称恢复率提升，披露研究资格限制。

本轮结束后停止，等待审核；不执行最后一任务、模型训练或其他样本扩充。
