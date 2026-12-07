# P2-D8 real paired intervention Pilot — final report

日期：2026-12-08（Asia/Shanghai）。**Status: PILOT_COMPLETE_RESEARCH_INELIGIBLE**。

本轮已按用户一次性批次授权完成真实实验和离线分析，未启动48任务Expansion或风险模型训练。vLLM运行版本仍UNKNOWN，`research_dataset_eligible=false`。

## Objectives / authorization

- 授权：`USER_CONFIRMED_P2_D8_PILOT_20261208_01`，原附件SHA `01db8c43ee242df5dd0bb8efc16d86317039f5aadf98a82edd01dd255d260467`。
- 执行代码：`797e62f44fbceb0a89b7509b599b97824a8d220c`。
- 冻结Manifest：`docs/phase2/audits/p2_d8_pilot_manifest.json`，SHA `75a735632184bd5caf9c35dacfab9f7b583f957e7a311e58001f3f368dd544d8`。
- 唯一真实Run：`p2_d8_pilot_20261208_001`；私有目录 `runs/phase2_p2_d8_pilot/p2_d8_pilot_20261208_001/`。
- 现有worker-0、Qwen/Qwen3-8B、严格TLS/鉴权、固定生成参数。旧双Worker提案保留，新执行Manifest按最新指令明确改为全worker-0。
- 父批次、逐任务、各Source/动作均为新持久Nonce；批次结束closed=true、failed=false，不能复用为新实验授权。

## Engineering and local work

离线接线报告见 `p2_d8_engineering_readiness_report.md`。原23设计测试、新24 D8专项及相关安全/隔离/Verifier/身份回归，共**308 passed**；5项导出/证据完整性测试通过；compileall和diff检查通过。没有修改原Verifier、原故障适配器、原三动作Runner、历史Run或历史标签。

新实例复用模板纯函数、显式n、新ID；原模板TaskSpec/Schema/Fault可行性经离线验收。Source和三个动作均走新的正式批次准入、既有严格Provider和真实执行引擎；没有临时循环绕过旧授权入口。API更新只修改隔离本地Benchmark SQLite，没有访问真实业务系统。

## Remote environment work

实际仅使用worker-0。两次完整只读核验均确认同一已拥有进程PID 419381、物理GPU0、模型/权重/监听/CA及证书绑定通过；GPU映射来自本轮核验，不从旧编号推断。未启动或停止服务、未修改GPU、未修改TLS/鉴权、未下载或安装任何模型/包。

一次额外软件元数据SSH约2.86秒、exit0；查到两份发行METADATA均写0.34.0，并保存实际进程可执行路径、启动参数、库映射、模型/Tokenizer小文件Hash、驱动580.178.04。发行版本不能唯一证明进程实际加载的Python代码，故不升级为VERIFIED；CUDA实际运行版本也不凭驱动支持版本猜测。

两个预排身份epoch各覆盖6任务；完整权重扫描分别约137.28秒、148.30秒，每次16,381,550,382 bytes，总32,763,100,764 bytes。每任务另有一次轻量只读刷新和一次认证models GET，全部TLS/证书和模型ID通过。合计**15 SSH、12 GET**（含额外软件元数据SSH）；零自动重试、零Worker切换。轻量刷新没有伪称重新Hash权重。

## Real execution results

**12/12 Source attempts；11有效主CP/11模板；33动作Session和独立恢复检查，其中25真实模型分支、8 RETRY NA。** 任务计划四域各3，CP覆盖Data3/File3/Logic3/API2。不能把25分支作为25个独立任务。

| 动作 | 真实有标签分支 | 成功 | 失败 | NA | 成功率 |
| --- | ---: | ---: | ---: | ---: | ---: |
| CONTINUE | 11 | 6 | 5 | 0 | 54.55% |
| REPLAN | 11 | 6 | 5 | 0 | 54.55% |
| RETRY | 3 | 2 | 1 | 8 | 66.67%（适用条件下） |

RETRY与C：3对、Both Success2、Both Failure1、Rescue0、Harm0。REPLAN与C：11对、Both Success6、Both Failure5、Rescue0、Harm0。Safety Veto0、Infrastructure Censoring0。无标签项不记失败。

| Domain | C成功/有效CP | 主要结果范围 |
| --- | ---: | --- |
| Data Analysis | 3/3 | 包括Timeout恢复；F3分配可能被合法工具路径绕过 |
| File Retrieval | 2/3 | 503/no-progress可恢复；文件交叉核对出现错误空对象 |
| Calculation Logic | 1/3 | 重复非法参数/不支持的Compare表达式导致有限预算失败 |
| API Workflow | 0/2 | 本地业务状态正确，但终答订单选择/对象引用错误 |

已保存Y_continue/Y_retry/Y_replan、公开前缀X_t、逐动作Source剩余预算、六Hash及首次输入合同、原Verifier检查、Provider响应/Usage/Parsing、模型和工具轨迹、资源释放和统一Manifest。Source成本与分支增量分开；所有分支初始预算和状态一致。

### CP采样与未捕获分母

step1=4、step2=2、step3=5；公开工具错误触发6次、固定第三工具尝试5次、no-progress/重复1次（同CP可多触发）。公开规则未读取未来Verifier或隐藏Fault进行选择，未强求12CP。

F4 `d8p_api_cancel_conflict_readback_003` 在3次请求内已经给出终答，但只有两次业务工具尝试、没有公开异常，未达到非终止CP规则，原Source Verifier失败。没有补采或把它赋成C失败。原reason字段因第三请求处的检查顺序记作 `SOURCE_MODEL_REQUEST_LIMIT_NO_CP`；派生账本按终止事件明确标 `SOURCE_TERMINAL_NO_CP`，保留原字段，不篡改原Run。

### 失败分类

25个有标签分支中成功14、失败11。失败为6个终答值/任务验证失败、4个MODEL_REQUEST_LIMIT_EXHAUSTION、1个AGENT_STEP_LIMIT；输出根类型和Schema错误0。请求耗尽案例达到Source+分支共10请求，未耗尽50,000 Joint；RETRY的另一个Logic失败用满Agent steps而只消耗累计9次模型请求，不能错标成Token或请求耗尽。

原Verifier结果中环境/文件/业务状态检查通过，失败主要集中result/typed_result。具体失败机制和术后解释见 `docs/phase2/p2_d8_pilot_analysis.md`；这些未来信息没有加入X_t或Prompt。受控RETRY工具调用成功不等于整体任务恢复成功。

## Budget and cost audit

| 范围 | 模型请求 | Joint Tokens | 工具尝试 | 阶段wall秒 |
| --- | ---: | ---: | ---: | ---: |
| Source | 26 | 57,192 | 25 | 52.663 |
| CONTINUE | 49 | 128,173 | 38 | 90.665 |
| REPLAN | 50 | 135,346 | 39 | 95.180 |
| RETRY/NA检查 | 15 | 41,538 | 16 | 32.625 |
| 实际总计 | **140** | **362,249** | **118** | **271.133** |
| 批次硬上限 | 336 | 1,800,000 | 408 | 32,400 Agent秒 |

实际Prompt356,313、Completion5,936。三轴分别消耗41.67%/20.12%/28.92%硬预算。12个Source子预算均符合3请求/27,648Joint/6工具/180秒；每个Source+对应独立分支都满足原10请求/50,000Joint/12工具/900秒，未通过恢复重置预算。Source只计一次；每分支独立剩余额度，无跨分支借额。整批文件时间跨度估计约592.31秒，标明为文件时间估计，不冒充单调时间收据。

RETRY在3个配对案例平均少3,819.67 Joint Tokens、约2.335秒Recovery Latency；含一个最终任务失败案例。REPLAN在11对平均多652.09 Joint Tokens、约0.410秒。不能宣称已验证普遍成本优势或成功率改善。

## Statistical analysis

名义McNemar精确p和Holm校正p均为1；模板聚类配对Bootstrap10,000次，成功率差退化区间[0,0]只反映观测无discordance，不证明等效或功效足够。REPLAN额外Joint成本的近似簇Bootstrap95%区间约[-735.09,2331.91]；RETRY每域只有一个模板，成本区间不可可靠估计，机器结果为UNKNOWN。Pilot以描述为主，未训练任何预测或策略模型。

## Evidence integrity and resource release

- 原始Run Manifest含**1,230个文件**，逐文件size/SHA-256全部匹配；导出前后再次验证，无原始修改。
- 140条真实Wire、140条Provider响应、140条Parsing记录匹配，HTTP均200，Usage Joint之和与父账本362,249一致。
- 33次恢复的六Hash一致；25个实际模型分支首次输入合同通过；每CP三分支不同Workspace/SQLite inode，初始Hash/预算完全相同。
- 12个Source客户端、33个动作客户端均关闭；响应及预检GET客户端关闭；本次SSH exit0、回收与代理释放确认。
- 使用旧持久转发，本轮新建隧道0；结束时仅做本地/proc所有权复核，旧转发仍有效，没有清理非本次资源。
- 未为结束状态额外SSH/GPU探测；远端身份一致性依据两次完整和12次轻量预检，最后模型响应仍200。未声称做过额外结束后服务器检查。
- 原历史738受控文件保持；本轮README另行更新当前进度，其余历史文件/Run/标签不变。实验原始证据只留本地，不上传。

## Artifacts generated

1. 本最终报告。
2. `docs/phase2/audits/p2_d8_pilot_results.json`。
3. 原冻结 `docs/phase2/audits/p2_d8_pilot_manifest.json`（执行后不重新生成）。
4. `docs/phase2/audits/p2_d8_checkpoint_ledger.json`。
5. `docs/phase2/audits/p2_d8_branch_results.json`。
6. `docs/phase2/audits/p2_d8_budget_ledger.json`。
7. `docs/phase2/p2_d8_pilot_analysis.md`。

可复现导出：

```bash
.venv/bin/python scripts/export_p2_d8_results.py \
  --run-dir runs/phase2_p2_d8_pilot/p2_d8_pilot_20261208_001 --check
```

导出程序先校验原始Manifest、所有执行依赖、新实例/故障Hash、原预算继承及Workspace/SQLite隔离，再输出脱敏派生结果；不启动Agent/Restore/网络。附加5项完整性测试通过，原始数据不变。

## Limitations / remaining work

这是11CP的四域工程Pilot，模板有历史工程暴露、vLLM运行版本UNKNOWN、无独立Test。未观察到Rescue/Harm，不具备成功率提升或最终风险策略结论；RETRY仅3例。F4短任务无CP暴露当前采样覆盖边界，不能事后回填。未来若修改采样或扩大48任务，需新协议/验收/批准；本轮停止，不自动扩展。

## Git commit

执行冻结为 `797e62f44fbceb0a89b7509b599b97824a8d220c`，交付报告另作正常Commit并Push；最终交付HEAD与推送结果由Git历史及最终回复记录，避免自引用。无force/rebase/覆盖历史操作。
