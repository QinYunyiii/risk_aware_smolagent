# P2-D9 checkpoint sampling and feature provenance audit

Run `p2_d9_expansion48_20261208_001`；整体BLOCKED，已完成数据审计PASS。

## Frozen rule and achieved coverage

每任务一次Source、一个主CP；完整工具ActionStep结算后、终答前、下一模型请求前，
依次考虑首次公开错误、重复公开参数、重复同工具/参数/结果、公开no-progress、
至少第二次完整业务工具尝试；多触发原因同时记录，最终答案事件优先终止。
没有按Verifier标签、hidden fault、未来可救性或完成率补采。

计划48 Source/24模板/四域各12，实际20 Source/20模板/20CP。
Domain Data5、File5、Logic6、API4；step1=8、step2=12。
CP优先原因以各capture.json为准；公开错误标记11、no-progress3、固定两业务工具12可重叠。
没有重复参数/Observation触发被观察到，不能把所有CP称为错误状态。
无Source提前终止/缺CP；第21任务预检阻塞，不存在其Source/CP，余27任务未开始。

## Features and input boundary

20个CP均核验25个结构化公开特征、提取UTC时间、代码Commit/文件SHA、
截断Agent step/工具历史长度和Source Prefix Hash。Prefix Hash与捕获agent_state_hash一致；
截止工具长度与capture文件相等；Runtime与Agent原始状态可追溯。
原18特征与新增公共语义特征文件分别保留，不调用训练器。

X_t不含Task/Template ID、expected、reference_steps、Verifier结果、隐藏Fault或未来Y。
Domain及last_tool是允许的公开字段；样本血缘ID、assigned Fault和事后标签在审计层单列。
本地精确tokenizer统计不可得时baseline_input_tokens=null，明确缺失原因，不伪造数值。
44条模型分支首次输入合同通过，CONTINUE与原next input一致，REPLAN/RETRY允许的差异
单独记录；未把内部Safety/Fault状态注入Qwen指令。
此审查覆盖结构化X_t与冻结公开输入生产边界，不宣称已证明信息论意义上的无泄漏。

## Restore, isolation and budgets

60次独立Restore（包括NA适用性检查）六Hash均通过；同CP初始状态及Source后剩余预算一致，
Workspace/SQLite互不共享，原Source Hash未变。44条发模型的分支中2条Veto无Y。
NA不生成；未执行的28任务/动作全部null，详见p2_d9_execution_audit.json完整48任务账。

## Assigned versus actual Source fault

| Fault | 已执行Source分配 | Source实际触发 |
| --- | ---: | ---: |
| F0 | 5 | 不适用 |
| F1 | 5 | 3 |
| F2 | 2 | 1 |
| F3 | 4 | 3 |
| F4 | 1 | 1 |
| F5 | 3 | 3 |
| F6 | 0 | 0 |

分支阶段的实际事件另存逐phase fault trace，不能把Source未触发等同全任务无故障。
Fault标签仅用于事后覆盖审计；当前真实数据不具备F6覆盖，Mock48才验证F0–F6。
捕获点提前后可能在计划故障工具前捕获；合法替代路径可能绕过故障，不回写标签。

## Independence, limitations and qualification

两个实例使用不同显式n输入；Logic环境原本为空，输入Fixture Hash包含公开数值目标，
同时保留独立environment_fixture_hash，未靠添加无用文件制造差异。
实际前20来自不同模板；计划后半伙伴实例尚未采集，不把48计划当已实现48独立样本。
模板历史暴露和Validation汇总误读披露保留；不混入Train95/D8，不声明独立Test。
`research_dataset_eligible=false`，loaded vLLM UNKNOWN，批次因时间身份门禁不完整。
本审计仅离线读取，新增网络/Restore/模型请求均0，原Run/标签/Verifier未修改。
