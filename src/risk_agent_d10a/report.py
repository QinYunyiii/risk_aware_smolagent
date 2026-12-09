"""Render the specific D10-A report from the checked machine evidence."""
from .evidence import digest


DETAILS={
 'POST_TOOL_EVIDENCE_CONFLICT_AT_FINAL_OUTPUT': '两分支经历相同的目录误用错误，并用相同路径、参数和返回值完成后续文件读取。CONTINUE只输出满足身份条件的引用，REPLAN额外纳入与目标文件ticket不一致的引用。后者读文件的事实行仍以JSON转义文本进入最后请求；差异在最终选择，不是路径或证据传输丢失。不能由此证明内部注意力忽略。',
 'FILTERED_TO_RAW_RECORDS_REGRESSION': 'Checkpoint已经完成region筛选。CONTINUE在该子集上继续应用数值阈值；REPLAN却把原始未筛选记录作为第二次筛选入参，重新引入被排除的region。两条工具名称序列相同，但参数和数据血缘不同。已完成筛选的有效性被执行路径覆盖，记忆中的原结果没有删除。',
 'PENDING_THRESHOLD_FILTER_OMITTED': 'REPLAN实际复用了Checkpoint的region筛选结果，却直接求均值，省略了尚未完成的数值阈值筛选。CONTINUE完成该步骤后再聚合。这是保留已得证据仍然失败的反例：需要保留未完成约束，不能只锁定历史结果。',
 'CATEGORY_LABEL_COMPARED_AS_ROW_COUNT': '实际调用把类别group字段与数字行数门槛比较，触发工具错误，后续选择或最终输出仍违反B文件的分组计数资格。公开任务要求A的均值、B的计数，两个来源和两种量不能互换。不是由于已经完成的分组计算被丢弃：捕获点尚没有这样的分组结果。',
 'GROUP_COUNTS_OR_ELIGIBILITY_CONTRADICT_ROWS': '已有两文件记录和units聚合可供对照，但最终资格或计数字段与这些记录矛盾。CONTINUE显式获取两文件计数和units和；REPLAN改变了后续路径。没有调用count工具本身不能证明模型没有心算计数，已证明的是最终计数/资格关系错误。',
 'WRONG_MEASURE_THEN_STEP_EXHAUSTION': 'Source的read_csv出现公开503，控制器以相同参数和独立身份只读重试成功。随后Qwen对value而不是目标units求和，并逐组重复计算，最终步数耗尽且没有原生任务答案。工具重试成功不等于恢复成功；步骤和工具预算被消耗，但请求/Token/工具总上限并未全部用尽。',
}


def render(documents: dict) -> str:
    m,s,p,c=(documents[k] for k in ('matrix','summary','preservation','controls'))
    out=[f'''# P2-D10-A — Harm Mechanism Analysis

日期：2026-12-09（Asia/Shanghai）。最终状态：**{s['status']}**。

<!-- D10A_CASE_MATRIX_SHA256:{digest(m)} -->

## 执行摘要与研究边界

复核动作级 Harm **{m['case_count']}**、不同 Checkpoint **{m['unique_checkpoint_count']}**：REPLAN7、RETRY2，后者与前者共享两个CP。
9条不是9个独立任务，7个CP来自4个Template。所有所需原始Harm轨迹可访问，没有通过摘要猜测缺失行为。
状态PARTIAL_EVIDENCE表示执行层错误可以定位，但内部注意力、隐含计划重置和EPR的反事实效果不能从现有单次轨迹证明。

主要结论：没有发现Source消息被恢复/传输删除；REPLAN包含最终答案冲突、筛选血缘回退、计数语义混淆和未完成条件遗漏。
两个RETRY工具重试均成功，随后出现错误度量列及重复工作并耗尽Agent步数，不能靠放宽安全门禁解决。
“普通REPLAN会清空历史”与“Evidence Lock必然改善”均没有被本次证据证明。

## 实验基线与完整性

基线Commit为`{m['base_commit']}`，分支`exp/p2-d9-expansion-48`；开始时工作区干净，已Fetch并核对远端相同HEAD。
两个Run合计47 Source/CP、141次独立Restore/动作检查、102二元Y、24模板、四领域；515请求、1,343,835 Joint Tokens、425工具。
原计划最后1任务尚未执行，不加入本次对照或失败分母。原Run仍BLOCKED，续批仍CONDITIONAL PASS，没有修改其状态。
vLLM实际运行版本仍UNKNOWN，`research_dataset_eligible=false`；没有训练、调阈值或将样本当独立Test。

REPLAN共同支持44 CP（双成功26、双失败11、Rescue0、Harm7）；RETRY共同支持12 CP（7、3、0、2）。
REPLAN名义McNemar p=.015625、Holm p=.03125、描述性模板聚类区间[-27.27,-4.55]个百分点，不能因此宣称总体有害。
47 CP不是47模板；同模板相关性、历史接触、预算停止和软件资格限制仍然存在。

两份历史Manifest共5,552文件在分析前后SHA-256全部匹配（原Run2,355、续批3,197）。
原Source、Checkpoint、141条动作、102个Y、NA/Veto、Prompt、预算、Verifier和Nonce都未修改。
本轮只解析JSON/JSONL和保存状态，不调用CheckpointManager、Agent恢复、工具或模型。
实验SSH/GET/Qwen/Source/Checkpoint/Restore/干预/训练均为0；GitHub Fetch/Push单列为版本交付操作。

人工计划中RETRY第一个CP ID误拼，实际是`{m['manual_id_correction']['corrected']}`。
Template原生名称带`iexp_`前缀；Run和动作以所属Run Manifest及原生分支收据确定。
部分历史日志存在`offline_source`/`model_backed_smoke`等沿用字段；没有据此把真实Provider轨迹误判为Mock，也没有改写这些旧字段。

## 对照选择规则（先固定后读取机制轨迹）

匹配规则先写入本地独立审计目录并冻结，再查看私有轨迹行为。每个Harm动作分别从同批次Both Success和Both Failure选一例：
先同Template、同Domain、同Fault Type、同CP Step、同公开错误，再按公开进度差和Task/CP字典序破同分。
Fault仅用于事后匹配，不进入X_t或EPR输入。严格采用第一名，无手工替换，无对照则UNKNOWN。
共18条匹配、10个不同对照CP；去重后连同Harm共16 CP。允许对照复用，但不增加独立样本量。
Data三个Harm模板各已观察的两个实例都是REPLAN Harm，没有同模板非Harm对照；Data没有REPLAN Both Failure，部分失败对照跨域，匹配较弱。
同一CP可对REPLAN为Harm而对RETRY为Both Success，必须按动作分层，不能称其独立阴性样本。

## Checkpoint Evidence Inventory与四阶段区分

每个公开任务约束、成功返回和错误记录均分配`<CP>:E###`，关联原文件、JSON Pointer、唯一分析Event ID、原Step和SHA-256。
原tools日志的step_id会重复，不能把它当全局唯一事件；分析用调用序号并与保存的Action Step对齐。

- Available：历史Restore六Hash及Snapshot证明状态保留；没有重新Restore来“验证”。
- Visible：实际model_requests与Checkpoint消息逐条对照，9条Harm完整保留原始消息内容和顺序。
- Used：只有结果结构确实进入后续工具参数或可追溯派生链时记为可观测使用；否则UNKNOWN，不从“存在”推断“使用”。
- Consistent：只做已保存Observation与输出之间的公开关系核验；不读取expected.result/reference_steps构造输入，也不回写原Y。

7个Harm CP中4个尚无成功业务返回，不能把它们解释为丢失已验证中间计算。
3个有成功返回的CP也不能把“工具成功”当成真值证书；等值筛选只作公开局部关系自检，不证明全局真值或新鲜度。
数据血缘回退发生1例；另1例虽然使用了已筛选记录，却遗漏未完成阈值。File冲突出现在后续读文件之后，需要滚动一致性，Checkpoint-only Ledger覆盖不到。
7个Harm CP的全部发模型分支（含CONTINUE及适用RETRY）共92份SDK可见响应，均无非空content或reasoning_content；没有可引用的显式自然语言计划。
因此Plan Diff记录实际工具路径/公开约束差异，原始隐含计划与“计划重置”均UNKNOWN。

## 逐案例与事件路径
''']
    for index,row in enumerate(m['cases'],1):
        cp=row['checkpoint_id'];action=row['action'];ledger=next(x for x in p['checkpoints'] if x['checkpoint_id']==cp)
        prefix=[x['tool_summary']['tool_name'] for x in ledger['public_evidence'][1:]]
        diff=row['plan_diff']
        baseline=' → '.join(diff['continue_observed_path']) or '无业务工具'
        alternative=' → '.join(diff['intervention_observed_path']) or '无业务工具'
        toolrefs=[r for r in row['source_event_refs'] if ':TOOL:' in (r['event_id'] or '')]
        relevant=[r for r in toolrefs if f':{action}:TOOL:' in (r['event_id'] or '')]
        witness_index=(row['diagnostic']['wrong_measure_tool_indices'] or row['diagnostic']['invalid_count_predicate_indices'] or [0])[0]
        witnesses=([relevant[witness_index]] if len(relevant)>witness_index else [])+relevant[-1:]+[
            r for r in row['source_event_refs'] if ':TERMINAL' in (r['event_id'] or '')][-1:]
        out.append(f'''\n### H{index:02} — {action}: {row['task_id']}

- CP：`{cp}`；Template：`{row['template_id']}`；Domain：`{row['domain']}`。
- Run：`{row['run_id']}`；捕获Step {ledger['checkpoint_step']}；Source路径：{' → '.join(prefix)}。
- CONTINUE：`{baseline}`；干预：`{alternative}`。前者Y=1，后者Y=0，原记录状态`{row['recorded_intervention_status']}`。
- 主要执行机制：`{row['root_cause']}`，置信度`{row['root_cause_confidence']}`；范围仅为可观测执行错误。
- Token差：{row['token_delta']:+,}；恢复延迟差：{row['latency_delta']:+.4f}秒；来源/首次输入合同均保留。

{DETAILS.get(row['harm_type'],row['root_cause_description'])}
''')
        if row['baseline_semantic_shortcut_caveat']:
            out.append('\n**CONTINUE解释限制：** 它在已保存执行中仅计算B的均值，没有读取/聚合A，但该组B均值恰与A目标均值相同，最终数值因此通过原Verifier。不能把这当作正确来源推理的证据，也不把原Y改成失败。EPR需同时防止锁住错误来源的“已验证”数值。\n')
        if action=='RETRY':
            r=row['retry_specific']
            out.append(f'''\n重试收据：源调用与Checkpoint匹配=`{r['source_call_matches_checkpoint']}`，参数相同=`{r['same_original_arguments']}`，独立新身份=`{r['distinct_attempt_identity']}`，只重试{r['controller_attempts']}次。
工具成功=`{r['retry_tool_success']}`，Agent恢复/最终任务成功均False。
控制器重试把可用步骤{r['remaining_steps_before']}减到{r['remaining_steps_after']}；最终cursor {r['final_step']}，实际最后模型Action在Step10。
总模型调用{r['final_model_calls']}/10、Tokens {r['final_tokens']:,}/50,000、工具{r['final_tool_calls']}/12，不能把停止归因于Token/请求上限。
重试本身没有额外模型请求；后续分支较CONTINUE多1次模型请求、3次工具尝试，且历史更长。
初始状态/SQLite隔离一致，均为只读操作，没有支持幂等写故障或跨分支状态串扰的证据。上下文顺序改变是否诱发选错度量列仍是待验证解释。
''')
        out.append('\n最小事件索引（完整表与来源见JSON；路径仅供本地审阅）：\n\n| Event ID | Step | 本地文件与Selector | 文件 SHA-256 | 引用 |\n|---|---:|---|---|---|\n')
        for ref in witnesses:
            out.append(f"| `{ref['event_id']}` | {ref['step'] if ref['step'] is not None else 'N/A'} | `{ref['path']}` `{ref['selector']}` | `{ref['sha256']}` | `{ref['ref_id']}` |\n")
        out.append('\n每个引用在Evidence JSON的reference_catalog中提供本地相对路径和精确Selector；没有上传原始Observation/响应或完整答案。\n')
    out.append('''
## 机制汇总、负例和未知

| 主要机制（动作级） | 数量 |
|---|---:|
''')
    out += [f'| {key} | {value} |\n' for key,value in s['primary_counts'].items()]
    out.append('''
REPLAN7例为3个最终输出冲突、1个筛选入参血缘回退、2个类别/计数语义错误、1个剩余阈值遗漏。
RETRY2例的近端失败是错误度量/重复工作后的步数耗尽。标签可有次因，次因计数不能再当独立任务数。
EVIDENCE_DROPPED为0；内部EVIDENCE_IGNORED、PLAN_RESET、RETRY_INTERPRETATION_ERROR均不能由记录证明。
“没有看到count工具”不等于模型没有尝试心算，真正的直接证据是输出计数与已读行记录矛盾。

对照反证：

1. 同模板File `_005`的两分支也有相同目录误用错误和相同后续工具路径，但均成功；错误/路径重复本身不是Harm充分条件。
2. Data crossledger成功对照中，REPLAN额外进行了与已有聚合一致的records聚合，仍成功；额外调用主要增加成本，并不必然导致失败。
3. 两个跨文件RETRY Harm对应的成功对照为groupmean count gate `_005`：重试同样成功，且恢复成功，但其RETRY也存在B均值恰好满足A均值的来源捷径。
4. Both Failure对照中可出现两分支相同查询路径且都失败；记忆/路径保留也不是成功充分条件。跨域失败对照不能解释Data模板的精确机制。

## 干预前信号：三种目标分开

特征只读取Checkpoint公开任务、Source工具/错误Observation、已消费预算和保存的X_t。
诊断中使用干预后数据核验输出的部分明确为POSTHOC，不进入X_t。内部Injected异常类也不作公开错误特征，只按模型已见错误文本归一化。

| 目标 | 阳性/对照 | 说明 |
|---|---:|---|
| CONTINUE Risk | 11失败 / 33成功 | 排除Safety Veto；不是REPLAN Harm标签 |
| REPLAN Harm（限C成功） | 7 Harm / 26双成功 | 不把11双失败误作Harm阴性来训练 |
| RETRY Harm（限C成功） | 2 Harm / 7双成功 | 两个阳性只有一个Template |

公开候选包括多文件sum/count并存的目标、剩余步骤/请求预算、成功返回数、错误类别、重复率及Observation长度。
两个RETRY Harm均为两文件units与计数复合目标、公开503、Step1、尚无成功数据；然而成功对照中也有503，且复合目标完全与一个Template重合。
结构性信号在同模板File成功/Harm中重叠，不能声称已有可预测能力。Data领域CONTINUE全部12例成功却出现6个REPLAN Harm，直接说明Continue风险不能替代干预Harm风险。
显式计划变更数、已完成/未解决子目标比例和真值已验证证据数缺少独立公开判定器，保持null/UNKNOWN，不补0或使用Verifier结果制造特征。
没有训练、阈值调优、统计筛选后验证或独立前瞻性结论。

## EPR设计结论与下一步

详见`p2_d10a_evidence_preserving_replanning_design.md`：建议约束/数据来源感知的证据账本、保留未完成义务、局部重规划和滚动一致性检查。
机制依据是实际筛选血缘、计数量纲/来源和最终证据冲突；不是“历史被删除”的假定。Checkpoint-only Evidence Lock无法覆盖4个error-only CP，也无法单独防止后续File最终冲突。
先做离线原型/反例与数值来源捷径诊断；通过后才能另行预注册单任务工程Gate及未见实例的前瞻性比较，不优先扩大真实采集。
历史已知Harm可用于工程回归，不能成为EPR正式效果验证集；任何未来Prompt/动作/预算/数据版本变更都须单独审核。

## 最终十问

1. **主要是证据丢失吗？** 不是可支持的解释。9条Harm完整保留Source消息，4/7 CP没有成功业务数据可丢。
2. **更接近哪些机制？** 执行层有参数/血缘回退、未完成条件遗漏、类别计数混淆、最终答案冲突和预算退化；内部因果不统一。
3. **集中在少数模板吗？** 是，REPLAN6/7来自三个Data模板的各两个实例，另1来自File模板；仅4个Template。
4. **两个RETRY的机制？** 正确只读重试之后选错度量列、重复工作，最后步数用尽；工具成功与任务成功必须区分。
5. **过度重规划吗？** 部分有冗余聚合，但有的少做步骤、有的路径完全相同；无法统一称为完整计划重置。
6. **证据被重新解释/忽略吗？** 有可观测的筛选血缘替换和最终证据冲突；内部注意力“忽略”UNKNOWN。
7. **动作前负效用信号？** 有公开复合目标和预算/进度候选，但模板混杂、小样本且无独立验证，不能声称预测已有效。
8. **EPR有依据吗？** 约束、来源和滚动一致性部分有动机；单纯保留历史的充分性与EPR净收益未证实。
9. **哪些是直接证据？** 原始消息、工具参数/结果、计数关系、步数和最终答案可直接对照；内部计划、注意力、诱因和反事实效果未知。
10. **下一步？** 先离线原型和Fixture来源区分能力检查；不直接追加数据或启动真实Gate。

## 验证、Git和交付

4份JSON以`schemas/p2_d10a_deliverables_v1.schema.json`验证，报告通过矩阵Hash绑定并作一致性检查。
本地使用既有系统jsonschema（项目venv无此包），不安装依赖、不修改生产环境；验证器也禁止网络访问。
离线脚本默认validate，build只解析历史文件。本轮专项29 passed、0 failed、0 skipped；4份JSON Schema和报告/引用一致性检查通过。
使用系统jsonschema 4.10.3；原始5,552个文件前后Hash核验通过，compileall、diff及交付敏感扫描通过。
未重复全仓测试，未将历史测试数量加总为本轮。实际命令/结果保存于本地独立审计目录，Commit/Push在最终回复给出。
原始Run、完整请求/Observation/答案不上传，只交付摘要、形状、关系判断、计数和文件/事件Hash引用。

```bash
.venv/bin/python scripts/analyze_p2_d10a_harm.py --mode build
.venv/bin/python scripts/analyze_p2_d10a_harm.py --mode validate
.venv/bin/python -m pytest -q tests/test_p2_d10a_harm_audit.py
.venv/bin/python -m compileall -q src scripts tests
git diff --check
```

本轮新增独立离线分析包、脚本、Schema、测试及六份指定交付物，生产Runner/Prompt/Verifier均不变。
Commit/Push到`exp/p2-d9-expansion-48`，不force、不改历史；最终完整HEAD见交付回复。
完成后停止，不启动新Source、Restore、干预或风险训练。
''')
    return ''.join(out)
