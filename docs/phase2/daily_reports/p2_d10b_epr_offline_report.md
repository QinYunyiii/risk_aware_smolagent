# P2-D10-B — EPR Offline Prototype Report

日期：2026-12-09，Asia/Shanghai。

最终状态：**D10B_COMPLETE_OFFLINE_PASS**。

通过范围为受支持公开任务形式的离线候选检查器、反例回归、证据保护及工程交付。
真实 EPR rollout 为 0，EPR Recovery Success Rate 为 null，不存在恢复率提升结论。
vLLM 运行软件版本 UNKNOWN，`research_dataset_eligible=false`。

## Objectives

实现独立 PublicTaskView、Evidence Ledger、Obligation Ledger、Candidate Plan、
Consistency Validator 和 Rolling Updater；验证 D10-A 的真实机制，同时保留未知与合法替代路径。
不修改生产 Runner/Prompt、CONTINUE/RETRY/REPLAN、安全/重放门禁、Verifier 或原预算。

## 基线与证据可用性

- 实际起点 HEAD：`1ed8dd56e0dd61b9e06f08c9fc446293030e1594`，与指定 D10-A 基线一致。
- 起点分支 `exp/p2-d9-expansion-48`，本地与已存 origin 引用相同，工作区干净。
- 安全新建 `exp/p2-d10b-epr-offline`；未 Reset、Rebase 或改写历史。
- 逐一读取指定 D10-A 报告、四份 JSON 与 Schema，并把文件 SHA-256 绑定到本轮五份 JSON。
- 两个私有 Run 存在且可读，原 Manifest 均匹配：2,355 + 3,197 = **5,552** 文件。
- 原 Manifest SHA 分别为 `d1eb378926ed7719afff098fc3f3277d2ddc91ad7de0b13453a98987b3f5bc48`、
  `bef97df904544c6798095e46c343deb9ec30a4cb948db9e3373e4d6f73445633`。
- 起点全部 853 个已跟踪文件另外保存 SHA-256 基线；本轮交付只新增任务文件。

私有审计目录：`runs/phase2_p2_d10b_epr_offline/d10b_offline_20261209_001/`。
保存基线、先冻结的 Fixture Oracle、冻结检查输出、JUnit 收据及最终完整性/敏感扫描记录。
该目录不上传 GitHub，也不是新真实实验 Run 或新授权。

## Local Environment Work

新增独立 `src/risk_agent_epr/`，没有接入生产 Harness。
结构、状态、API 和信任边界见[设计](../p2_d10b_epr_offline_design.md)。
公开解析器支持八种明确句式；所选 16 CP 中 12 CP 可分解，3 个 API CP 和 1 个 Logic CP 为 UNKNOWN。
没有按 Template ID、expected.result、reference_steps、隐藏故障或最终标签补齐未知。

源事件引用关联 D10-A 的 R_ID；原文件/Fragment Hash 先校验，再生成公开投影 Hash。
投影 Hash 与原文件 SHA 是两个层次，不混称为同一个 Hash。
原始请求、Observation 记录/文件正文、最终答案及模型响应只在本地读取，不复制到公开历史摘要。

PublicTaskView、双账本和 Validator 只得到公开投影。
历史容器本身含 posthoc 字段；适配器立即丢弃这些字段，并有标签翻转/他分支污染回归。
具名 Y 和对照关联在检查输出冻结之后由隔离 Evaluation 提取。
由于案例源于既有 D10-A 选择，本分析仍是已接触案例的回归，不能称独立盲测。

## 完成的核心行为

1. 工具成功仅为 TOOL_REPORTED；局部关系、Lock 和全任务完成分别记录。
2. 来源、版本、列、单位、筛选、分组、数量类型、变换和事件顺序可追溯。
3. 引入 selection_completeness，防止把“来源可追溯的任意子集”当成“完整目标集合”。
4. 空账本合法；ERROR_ONLY 可保留为历史但不可作数据证明；4 个 error-only Harm CP 没有伪造锁。
5. 已完成 region 与未完成 threshold 分开；所有已知硬约束需保留或合法重算。
6. A/B、mean/sum、row_count/group_count、units/value、category/identifier 不能互换；数值相同不证明来源。
7. count gate 的阈值和跨文件联合条件必须真实保留，不能仅声明关系名称。
8. 合法过滤顺序、替代工具路径、必要重读和公开有据的重验证允许通过；重复聚合默认警告。
9. 公开版本变化追加 INVALIDATED，矛盾追加 CONFLICTED；旧事件和 revision 不回写。
10. 五类决策均附 Issue/来源/受影响对象；不修复候选、不补发请求、不自动回退或执行。
11. 绑定 CP、公开视图、预算账本和 Source 累计消耗；检查五个预算维度与后续预留。

未知文件版本仍 UNKNOWN。VERIFIED_PRESERVE 仅锁公开快照上的局部关系，不证明当前文件新鲜或工具真值。
候选要求 current-version 却无证明时 NEEDS_REFRESH；旧 UNKNOWN 不会静默升级。

## Fixture Oracle 与结构指标

先固定 27 条结构 Oracle，再执行检查。最终为 ACCEPT 9、REJECT 12、NEEDS_REFRESH 2、
BLOCKED_BUDGET 3、UNKNOWN 1；27/27 与 Oracle 一致。

| 指标 | 本轮结果 | 分母含义 |
|---|---:|---|
| Constraint Coverage | 33/33 | 9 条合法 Fixture 中的已知硬义务 |
| 未完成义务遗漏检出 | 2/2 | 预定义遗漏反例 |
| Provenance 违反检出 | 3/3 | 血缘回退、A/B 混用、数值巧合反例 |
| Semantic Type 违反检出 | 4/4 | 类别/计数、行/组计数、value/units、mean/sum |
| Invalid Candidate Rejection | 12/12 | Oracle 为 REJECT 的合成候选 |
| Valid Alternative Acceptance | 6/6 | 替代路径、顺序、重读、重验证 |
| Evidence Invalidation Correctness | 2/2 | 版本变化及同版本冲突 |
| Unknown Handling Accuracy | 1/1 | 主 Fixture 中未知公开任务 |
| False Positive | 0/9 | 合法合成候选被严格拒绝；弃权另计为 0 |
| False Negative | 0/12 | 非法合成候选被 ACCEPT |

额外单元测试覆盖未知完整性、空集/多来源歧义、版本 UNKNOWN、未来账本、事件重放/倒序、
图依赖、原生工具输出形状、预算各维度、保留错误历史、候选越界和公开输入防泄漏。
上表分母不把这些额外单元测试混入主 Fixture 指标。

平均单次 Validation 约 **0.300 ms**，27 条各测一次，排除账本构建及历史 I/O，不能视作性能保证。
合成账本规范化序列化为 **22,473 bytes**，对应 PublicEvent 输入 **10,915 bytes**，
增量 **11,558 bytes**，比值约 **2.059**；导出含历史版本和引用的摘要为 **44,151 bytes**。
这只是该 Fixture 集合的本地 JSON 存储，不是模型 Prompt Token 成本。

这些结果只证明手工 Fixture 下代码规则符合预定义 Oracle；不是 Agent 成功率，也不是独立总体估计。

## 历史机制回放与冻结对照

重建 **Observed Action Path**，不虚构原始自由文本计划。
所选 16 个不同 CP 共 37 条可观察动作路径；终止时结构检查为 ACCEPT 10、UNKNOWN 15、REJECT 12。
各动作共享同一个原公开 Source Prefix Hash，但后续 Ledger 独立追加。
调用前只用已发生前缀，调用后才新增 Observation；最终关系仅用该分支数据。

| Harm CP | 动作 | 已检出执行关系 |
|---|---|---|
| `cp_6169eb68c31a1acb8591f9db14f959ad59abf0f4` | REPLAN | 后续 read_file 与最终 ticket 选择冲突 |
| `cp_44285d89e7a0bab3f97b0f03bc7d774443c45640` | REPLAN | 原始全集替代 region 子集 |
| `cp_2d49d70cc38d3fa1a93ee82bbc29f0e5024e2ee9` | REPLAN | 类别字段当计数，联合结果冲突 |
| `cp_e706751a7a17eca794df2fa2bdea0c6c8aa170fd` | REPLAN / RETRY | 最终计数/资格冲突；错误 value 度量与非任务终止输出 |
| `cp_6782f06cb0b41619581340aabed19dcb19f45cd1` | REPLAN | 类别/计数与最终公开关系冲突 |
| `cp_3ce98c822857e668aa8d7bfaba953a458b8db9a7` | REPLAN | 仍用 region 子集但遗漏 value 阈值 |
| `cp_649f1684c8c4c935c6efc907912bc8e263fc17ae` | REPLAN / RETRY | 最终计数/资格冲突；错误 value 度量与非任务终止输出 |

9 条 Harm 动作检查均有 REJECT 证据，但只对应 7 CP。
其中若干冲突必须等后续 Observation/最终输出出现才能识别，**不是在 CP 时已经预测出 9/9 Harm，
也不是证实 EPR 能挽救 9/9**。

严格保留原 18 条匹配、10 个不同控制 CP，没有重新选择或替换对照。
按这 18 个匹配行统计动作检查为 ACCEPT 5、UNKNOWN 11、REJECT 2。
REJECT 的两个匹配行复用了同一个 RETRY 成功但来源不完整的控制路径，不是两个独立新案例。
跨域/不支持的公开目标和文件发现完整性均明确弃权，没有降低成功条件制造通过。

另两条特殊负例：

- `cp_2d49d70cc38d3fa1a93ee82bbc29f0e5024e2ee9 / CONTINUE`；
- `cp_6782f06cb0b41619581340aabed19dcb19f45cd1 / RETRY`。

两者在原数值 Verifier 下 Y=1，但未观察到所需 A 来源；检查器拒绝把 B 的巧合数值当来源证明。
原 Y、成本、成功率和原 Verifier 永久不变。
历史中还存在先执行错误调用再恢复成功的路径；拒绝其错误片段不等于最终 Agent 失败。
因此不能用原 Y 直接给所有历史路径分配结构合法性 Oracle，不能把这些匹配计为通用 FPR/FNR。

## Commands and Tests

```bash
.venv/bin/python scripts/build_p2_d10b_schema.py
.venv/bin/python scripts/run_p2_d10b_epr_offline.py --mode build
.venv/bin/python -m pytest -q tests/test_p2_d10b_epr.py tests/test_p2_d10a_harm_audit.py \
  --junitxml=runs/phase2_p2_d10b_epr_offline/d10b_offline_20261209_001/final_pytest.xml
.venv/bin/python scripts/run_p2_d10b_epr_offline.py --mode validate
.venv/bin/python scripts/analyze_p2_d10a_harm.py --mode validate
.venv/bin/python -m compileall -q src scripts tests
git diff --check
```

## Test Results

- 新增测试 **108 passed**；D10-A 相关回归 **29 passed**；合计 **137 passed，0 failed，0 skipped**。
- 最终 pytest 控制台 7.10 s；JUnit 记录 137 tests、0 failures/errors/skipped，约 7.102 s。
- 本轮五份 JSON 通过 Draft 2020-12 Schema 和跨文件一致性；D10-A 四份原 JSON/报告绑定仍通过。
- 使用系统已有 jsonschema 4.10.3，不安装依赖、不改变项目生产环境。
- compileall、diff 检查通过；原 Run 文件 Hash 及全部既有已跟踪文件检查通过。
- 测试拦截网络；离线入口审计钩子在创建 socket/DNS/SSH 子进程前拒绝操作。
- 未重复全仓回归，未重跑 D10-A 分析、95 样本审计、采集或训练。

## Remote Environment Work 与资源使用

实验 SSH、GET、TLS、Qwen、Source、Checkpoint、Restore、CONTINUE、RETRY、REPLAN、GPU、vLLM、训练均为 **0**。
未读取或领取任何新实验授权/Nonce，未占用远端 GPU，未创建或关闭 SSH Tunnel。
已有连接和远端服务未触碰；无需清理任何远端资源。
仅使用本地 Python、CPU、磁盘与测试临时目录；GitHub 分支 Push 为单独的交付网络操作。

## Files Changed / Artifacts Generated

- 新包 `src/risk_agent_epr/`，三个离线/Schema 脚本，一个新增测试模块，一个独立 Schema。
- [设计](../p2_d10b_epr_offline_design.md)。
- `docs/phase2/audits/p2_d10b_evidence_ledger_fixtures.json`。
- `docs/phase2/audits/p2_d10b_obligation_ledger_fixtures.json`。
- `docs/phase2/audits/p2_d10b_candidate_plan_fixtures.json`。
- `docs/phase2/audits/p2_d10b_validator_results.json`。
- `docs/phase2/audits/p2_d10b_epr_metrics.json`。

各 JSON 绑定输入文件、算法/脚本/Schema/测试源码 SHA-256。
历史派生摘要不含原始请求、工具数据、完整文件正文、最终答案、密钥、证书或模型。

## 最终十一问与限制

1. **来源与 scope 可记录吗？** 可以，含依赖、局部完整性、事件顺序及失效；不把它们当全局真值。
2. **未完成约束能保留吗？** 八种受支持公开形式可以；未知 API/Logic 等仍 UNKNOWN，不能承诺自动提取全部任务。
3. **筛选血缘回退能识别吗？** 对明确公开谓词和可追溯输入可以；缺少选择证明的任意子集弃权。
4. **A/B 混用能识别吗？** 可识别显式来源/依赖冲突及完全未观察的必需来源；内容歧义不猜归属。
5. **计数量纲错误能识别吗？** 已覆盖所列语义类型、度量列、输出形状和必要联合条件，未声称任意自然语言推理。
6. **数值巧合会当来源证明吗？** 不会，原两条负例拒绝来源证明，历史 Y 保留。
7. **合法替代路径能通过吗？** 本轮 6/6 人工合法替代 Fixture 通过，路径无须等同 CONTINUE。
8. **空/错误/陈旧证据如何处理？** 不伪造成功、不锁 ERROR_ONLY；公开变化追加失效，无法确认时 UNKNOWN/NEEDS_REFRESH。
9. **是否过度拒绝？** Fixture 为 0/9 严格误拒，但人工覆盖有限；历史有 15/37 UNKNOWN，存在支持范围过窄的现实限制。
10. **距真实集成还缺什么？** Qwen 生成结构化候选、原上下文保留、执行参数和候选一致性、预算真实记账、拒绝/刷新策略、Safety/Replay 接线和新授权。
11. **值得新真实配对实验吗？** 有工程动机，但当前不具备直接启动条件。先审核最小 Harness 接线与同预算协议，再用未见实例单任务验证；没有自动实验授权或收益承诺。

## Git Commit 与停止状态

基线干净；只新增本任务文件，既有生产/历史文件不修改。
本报告与实现一起正常 Commit 到 `exp/p2-d10b-epr-offline` 并 Push；不合并 main，不 force。
报告不能在同一提交中自引用其完整 SHA，最终实际 HEAD、远端匹配和工作区状态见交付回复及私有 delivery_receipt。

最终 `D10B_COMPLETE_OFFLINE_PASS` 仅指上述限定范围的离线工程验收。
完成交付后停止，等待下一阶段审核；不部署 EPR、不启动真实 Pilot、不训练模型。
