# P2-D14 设计阶段离线核查

2026-12-15，上海时间。**离线可行性检查已完成，批次尚未登记。** 推荐把首次读取超时、503 和无进展平均分给 24 个新实例。两个时间组分别覆盖每种故障、模板和输入长度组合。详见[设计草案](../p2_d14_design_draft.md)与[可复核索引](../audits/p2_d14_feasibility_20261215.json)。

## Objectives

核对既有对照失败样本和双向独立挽救数。检查候选输入是否重复，以及现有适配器能否在首次读取时给出不同的公开反馈并保存故障游标。

## Local Environment Work / Work Completed

在本地 WSL 对六个历史批次调用只读 `review`，再从各自公开报告按序号核算标签，逐批对比清单摘要、已封存行摘要、启动与排除计数。下表仅列完整三元组。三列标签的顺序是 CONTINUE、EPR、REPLAN。各批独立，未作合并推断。

|批次|已启动|未审计排除|合格三元组|CONTINUE 失败|仅 EPR 挽救 010|仅 REPLAN 挽救 001|共同挽救 011|仅 REPLAN 失败 110|全成功 111|
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
|D12-R1|8|0|8|1|0|0|1|0|7|
|D13|16|0|16|3|0|0|3|1|12|
|D13-B 中止|4|1|3|0|0|0|0|0|3|
|D13-C 中止|1|1|0|0|0|0|0|0|0|
|D13-C-R1 中止|1|1|0|0|0|0|0|0|0|
|D13-C-R2|18|0|18|3|0|0|3|2|13|

45 个封存项逐一核对一致，000、100、101 均未出现。三个未审计项没有分支结果。D13-C-R2 的第 10、12、16 项是均值任务，CONTINUE 失败，另外两种方法都成功。第 5、7 项是总额与计数任务，REPLAN 失败，另外两种方法都成功。D13-C-R2 的 3 个有效失败样本中，EPR 独自恢复 0 个，REPLAN 独自恢复 0 个。这一结果不能证明两种方法等效。

## Remote Environment Work

本阶段 SSH、模型服务 GET、Qwen 生成、生产授权消费均为 0。没有改变 GPU、vLLM、Worker、原批次或本机委托。所有新数据均来自本地离线验证。

## Files Changed / Artifacts Generated

只增加设计草案、本报告和离线索引。索引 SHA-256 为 `d9d9b8da5e4a8ac58a11c530d95874c4d08eac7e2bcc86d6f39e299bc7a2b706`，含各批独立报告文件名、摘要、三元结果序号、候选参数和私有核查脚本摘要。原始轨迹、工具执行日志和检查点保留在本机。

## Commands and Tests

在原执行树执行以下离线命令。前四个脚本启用网络阻断。二次回放时把每个脚本的标准输出与首次产生的对应文件逐字节比较。设计核算仅在本地读取文档。

```bash
d=runs/phase2_p2_d14_design/20261215_01
.venv/bin/python -B "$d/historical.py" | cmp - "$d/historical.json"
.venv/bin/python -B "$d/check_inputs.py" | cmp - "$d/inputs.json"
.venv/bin/python -B "$d/probe.py" | cmp - "$d/probe.json"
.venv/bin/python -B "$d/reconcile.py" | cmp - "$d/reconciled.json"
cmp "$d/reconciled.json" docs/phase2/audits/p2_d14_feasibility_20261215.json
.venv/bin/python -B "$d/verify_design.py"
.venv/bin/python -m compileall -q src scripts tests
git diff --check
```

## Test Results / Acceptance Checklist

- 历史回放、候选输入、适配器探测及离线索引均与首次输出逐字节一致。
- 24 个候选参数与 113 个历史参数无重合，任务 ID 和 CSV 摘要也无重合。各输入按 north 和数值阈值重新筛选，保留重复行，并重新计算均值或总额和计数，24 项均与答案合同一致。
- 对每份输入独立探测三类现有适配器。72 次首次调用的公开错误、私有事件、提交状态与响应字段符合预期。各保存工具和故障游标，在三份重置到相同输入的隔离环境中分别恢复，共 216 次第二次读取，均完整返回原始行且未再次注入。这里只覆盖适配器状态，不代表完整 Agent 检查点或真实恢复结果。
- 三类建议方案首次核算通过。两类备选初稿虽全批平衡，但同组内 12 行输入按故障拆分为 4 与 2。保留初稿摘要 `abf417fb290f5510d8412f1d5bfc378c054790722c41281c5cb46431eae5c227`，调整第一组第 10、12 项并对第二组取互补分配。原脚本保持不变，复核两案的分组边际、交叉覆盖和全部八种结果的净胜数分解均通过。修订后草案 SHA-256 为 `cd09254c48c21fab3a3be6701634dd6cdc92843d7c16f2a67cb883431c8a73ad`。
- 编译和差异检查通过。未修改生产代码及测试，未启动新的 pytest 验收、真实 Gate 或自动重试。

## Known Issues / Remaining Work

只有 503 在当前 Source 资格判断和委托控制内。新组合须独立确认、绑定并测试。运行端和审计端均需检测每个序号预期的私有事件和公开工具响应，拒绝错配。正式预注册前仍需完成授权范围、预算、防回滚、模拟分支与汇总的独立验收。输入数增加不保证对照失败数增加。

## Status / Git Commit

设计阶段可行性复核通过。真实批次 BLOCKED，等待确定故障分组与恢复自动交付。原执行树基线 `e962a161b2cb6d13b3adbfb6d571ba45cf3d09f3`，公开基线 `813e64708719aaba8244ea2625b4e88be6cde119`。
