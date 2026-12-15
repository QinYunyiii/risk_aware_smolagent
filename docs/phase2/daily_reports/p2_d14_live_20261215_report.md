# P2-D14 三类首次读取故障的真实恢复实验

2026-12-15，上海时间。**工程验收 PASS。有效 CONTINUE 失败从上一批的 3 项增加到 4 项。两种方法都挽救了这 4 项，未观察到 EPR 独立恢复优势。**

EPR 成功 24/24，CONTINUE 和 REPLAN 各成功 20/24。EPR 相对 REPLAN 的 4 个净胜样本全部来自 CONTINUE 也成功的任务。两个时间组的独自挽救数均为 EPR 0、REPLAN 0，未达到[预注册](../p2_d14_pilot.md)要求的两组均严格领先。

## Objectives

检验两种方法在同一检查点上的独立挽救、共同挽救与反向损伤。固定 24 个全新 Train 实例，分成两个连续的 12 项组。每组覆盖 3 类首次读取故障 × 2 模板 × 2 种行数，每格 1 项。只比较本批配对结果。历史批次单列，不合并推断。

## Local Environment Work

本地 WSL 执行任务、故障注入、工具调用、检查点恢复、验证和审计。每个 Source 只计一次，分支按 CONTINUE → EPR → REPLAN 独立恢复。24 项均在首次 read_csv 触发指定故障，公开响应与私有事件、工具参数、检查点前缀一致。24 个检查点的三个分支均取得二元标签，无删失、替换、重试或缺失配对。

## Remote Environment Work

仅使用自部署 Qwen3-8B worker-0。临时转发 1 条、身份 SSH 48 次、认证 GET 24 次、CPU 计量 SSH 24 条。24 个计量会话共执行 408 次校准和 345 次运行时计量，与模型生成分开记账。逐项核对严格主机密钥、TLS、当前身份、计量、客户端及释放回执。未切换 Worker、重启服务或改动 GPU 分配。身份材料为 SSH 观测，本机委托和服务器身份均无独立签名证明。

## Work Completed

### 成功率与配对分解

|分组|完整检查点|CONTINUE 成功|EPR 成功|REPLAN 成功|共同挽救|仅 EPR 挽救|仅 REPLAN 挽救|仅 REPLAN 失败|
|---|---:|---:|---:|---:|---:|---:|---:|---:|
|全批|24|20|24|20|4|0|0|4|
|第一组|12|10|12|10|2|0|0|2|
|第二组|12|10|12|10|2|0|0|2|
|F1 超时|8|7|8|7|1|0|0|1|
|F2 服务不可用|8|7|8|6|1|0|0|2|
|F5 无进展|8|6|8|7|2|0|0|1|
|均值|12|8|12|11|4|0|0|1|
|总额与计数|12|12|12|9|0|0|0|3|
|12 行输入|12|9|12|10|3|0|0|2|
|16 行输入|12|11|12|10|1|0|0|2|

各分组为同一批的不同切面，不可相加。按 CONTINUE、EPR、REPLAN 排列，三位标签 111 有 16 项，011 有 4 项，110 有 4 项。000、001、010、100、101 均为 0。总额与计数模板没有 CONTINUE 失败，独自挽救率不可估。

- **CONTINUE 失败的 4 项**为第 8、12、18、20 项，EPR 与 REPLAN 均成功。共同挽救率 4/4，EPR 与 REPLAN 独自挽救率各 0/4。第一组和第二组各有 2 个有效失败，独立挽救净差均为 0。
- **CONTINUE 成功的 20 项**中，REPLAN 在第 5、6、13、15 项失败，EPR 在这 4 项均成功。EPR 相对 REPLAN 全样本净胜 4/24，成功率高 16.7 个百分点。REPLAN 成功而 EPR 失败的样本为 0。
- [D13-C-R2](p2_d13cr2_live_20261215_report.md)与本批的有效 CONTINUE 失败比例分别为 3/18 和 4/24，均为 16.7%。样本绝对数增加 1 项，失败比例未升高。两批任务构成不同，不能据此推断增加故障类型的因果效果。

### 失败复算

按原始 CSV 的多重集重算全部 24 份答案。保留重复行，分别检查地区和数值门槛。八个失败标签均来自结果及类型化结果校验失败。原始工具参数的数值复核详见[错误样本](../audits/p2_d14_error_cases_20261215.json)。

|分支|序号|可复查的错误|
|---|---|---|
|CONTINUE|8、12、18、20|均值聚合输入包含全部 north 记录，分别多出 2、2、3、2 条低于门槛的记录。用实际参数重算得到各自错误答案。|
|REPLAN|5、13、15|总额正确，计数字段为空。正确计数分别为 4、4、5。|
|REPLAN|6|均值聚合传入 5 条记录，漏掉 55953，额外重复 56113。均值由 56016.8 变为 56048.8。|

EPR 的 24 份计划均通过实际动态 Schema 和计数检查并进入执行。每项只派发一次最终回答，未发现重复聚合。

### 分支增量成本

|阶段|模型请求|联合 Token|工具尝试|Agent 步数|累计分支耗时（秒）|
|---|---:|---:|---:|---:|---:|
|Source|24|60,567|24|24|59.07|
|CONTINUE|123|474,669|99|123|756.68|
|EPR|48|267,595|108|156|569.84|
|REPLAN|102|352,348|78|102|487.26|
|合计|297|1,155,179|309|405|1,872.84|

输入 1,105,020 个 Token，输出 50,159 个 Token，最大单次输入 6,372 个 Token。模型请求和联合 Token 上限分别为 456 和 2,842,368。累计分支耗时按原始精度求和，不含身份预检等批次开销。

EPR 相比 REPLAN 少 54 次生成、少 84,753 个联合 Token（24.1%），多 30 次工具尝试、多 54 步，累计耗时多 82.58 秒（16.9%）。同一 Worker 上观察到的请求和 Token 节省没有转化为更短的分支耗时。

## Files Changed / Artifacts Generated

- [公开登记](../audits/p2_d14_public_registration.json)、[正式验收绑定](../audits/p2_d14_test_results.json)、[离线报告](p2_d14_offline_20261215_report.md)。
- [完整工程审计](../audits/p2_d14_live_20261215_results.json)、[逐项配对索引](../audits/p2_d14_comparable_slots_20261215.json)、[错误复算](../audits/p2_d14_error_cases_20261215.json)和 README 入口。公开材料仅含汇总、生成数据的必要数值、验证结果及摘要。原始模型消息、授权、身份记录和检查点仅留在本机。

## Commands and Tests

真实入口只执行一次。下列为执行记录，授权已经消费。后续复核使用只读审计入口和原执行树中的私有脚本。

```bash
.venv/bin/python -B scripts/prepare_p2_d14.py build --tests runs/phase2_p2_d14_offline/20261215_02 --freeze runs/phase2_p2_d14_offline/20261215_02/freeze/freeze.json --code-freeze-commit e797b30838beb5399a5e3f207f608fa115a501e2 --cpu-receipt runs/phase2_p2_d13cr1_readiness/20261215_01/20261214T194542Z_6c794723/cpu_audit.json
.venv/bin/python -B scripts/run_p2_d14.py --mode check
.venv/bin/python -B scripts/run_p2_d14.py --mode live
.venv/bin/python -B scripts/run_p2_d14.py --mode audit
d=runs/phase2_p2_d14_audits/p2_d14_20261215T083837Z_c5a7fe4d
.venv/bin/python -B "$d/recheck.py"
.venv/bin/python -B "$d/pairs.py"
.venv/bin/python -B "$d/cases.py"
.venv/bin/python -B "$d/crosscheck.py"
.venv/bin/python -B scripts/prepare_p2_d14.py validate --tests runs/phase2_p2_d14_offline/20261215_02 --freeze runs/phase2_p2_d14_offline/20261215_02/freeze/freeze.json
.venv/bin/python -m compileall -q src scripts tests
git diff --check
```

## Test Results / Acceptance Checklist

- 首轮 C6 接口兼容问题及失败收据已保留。修复后重新冻结，21 组 1,475 项通过，失败、错误、跳过均为 0。主套件 481 项与 Provider 16 项分别保存 JUnit 和收据。七个端到端场景及 24 项模拟 SDK 通过。模拟结果未计入真实实验。
- 真实入口退出码 0，24/24 按序封存，24 个合格检查点，72 个二元标签，648 个布尔检查。复核 168 份清单及 3,288 个封存文件。72 个标签均与原始验证结果一致。授权、预算、计量和释放回执通过核对。
- 正式只读审计输出与独立复算一致。第一版临时复算脚本误用同一变量保存故障顺序与计划事件计数，导致分组数量核对中止。保留初稿，分离变量后用原证据重新核对所有分组与八格频数，未改动运行代码、标签或实验协议，未重跑模型。

## Known Issues / Remaining Work

只有 4 个有效 CONTINUE 失败，且均属于均值模板。两种方法在这 4 项结果相同，不能证明等效。单一 Worker、固定分支顺序、两个已见模板和首次只读失败限制了外推。未覆盖写操作或多级故障链，不生成训练数据。未启动任何后续批次。

## Status / Git Commit

工程 PASS，样本数增加，跨组独立挽救优势未复现。批次 `p2_d14_20261215T083837Z_c5a7fe4d`。本机冻结提交 `e797b30838beb5399a5e3f207f608fa115a501e2`，真实执行提交 `cf5f598e7c8082e6b0d1d98a2f99bde2dee240d7`。对应公开代码和登记提交分别为 `19fe3908e63fb2b2d28c22547cddcd5dd578d7dd` 与 `7e08a9c19226307c19ac29a1af116c168e64b72f`。本报告随最后的审计提交交付。
