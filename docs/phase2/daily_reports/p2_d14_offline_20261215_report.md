# P2-D14 三类故障恢复实验离线验收

2026-12-15，上海时间。**离线工程验收 PASS。此报告不包含真实模型结果。** 用户已批准[三类均衡方案](../p2_d14_pilot.md)。全部 24 个输入通过模拟 SDK 端到端检查。是否获得更多有效对照失败、EPR 能否独立挽救仍需真实批次验证。

## Objectives

固定每组 12 个新实例，两组分别覆盖首次读取超时、503、无进展与两种模板、两种行数的全部组合。用三分支二元标签区别独自挽救、共同挽救和 CONTINUE 成功时的分支损伤，保留反向证据。有效 CONTINUE 失败数与 D13-C-R2 的 3 项单独对照。分组与判定规则详见预注册方案。

## Local Environment Work / Work Completed

- 按[可行性核查](p2_d14_design_20261215_report.md)保留 24 项输入。D14 单独绑定固定顺序、任务、文件、合同和故障摘要。禁止替换、改序和变更预算。历史六批次只读复核的输出与原件逐字节一致。
- 在本机委托之外绑定 D14 专项，记录控制项和原策略摘要，覆盖 1 批 24 项。运行前和分支授权分别复核，项目路径与授权材料仅保存在本机。模拟验证父策略变动、专项篡改、权限变化和撤销。
- 运行与审计按 D14 策略识别公开工具响应、私有故障、参数和检查点前缀。测试拒绝伪造回复、错误序号、事件重复、私有状态错配和前缀变更。旧批次保持三参数调用接口。
- 八种完整结果分别统计，另报非二元、无检查点和两两可用配对。任何一组无有效 CONTINUE 失败时，跨组复现结论为不可估。1,475 是分组测试数之和，未合并为一个 JUnit。

## Remote Environment Work

真实 SSH、认证 GET、推理请求和生产授权消费均为 0。未改动 GPU、vLLM 和服务器。历史 CPU 计量收据摘要为 `973b6fc926c068fcb491089deece8fe88a66535630f5c4a21e8cd0087edb9ea5`，仅用于离线核对。真实调用仍需逐项校准和当前身份验证。

## Files Changed / Artifacts Generated

新增 [D14 协议和统计](../../../src/risk_agent_epr/live/d14.py)、[专项测试](../../../tests/test_p2_d14.py)、[准备入口](../../../scripts/prepare_p2_d14.py)和[执行入口](../../../scripts/run_p2_d14.py)。更新批次生成、历史证据绑定、独立测试总账、授权检查、运行与审计。保留[首轮失败记录](../audits/p2_d14_initial_offline_20261215.json)与[第二轮验收索引](../audits/p2_d14_offline_20261215.json)。原始日志、JUnit 和脚本执行目录留在本机。

## Commands and Tests

私有目录 `runs/phase2_p2_d14_offline/20261215_01` 和 `20261215_02` 分别保存两轮独立冻结与运行证据。每轮按冻结清单分别执行下表各套件，主套件先于 C5 回归。下列以第二轮和其中的 D14 专项展示实际命令。既有输出目录不接受重复写入。

```bash
.venv/bin/python -B scripts/prepare_p2_d14.py freeze --output runs/phase2_p2_d14_offline/20261215_02/freeze
.venv/bin/python -B scripts/prepare_p2_d14.py test --suite d14_new --output runs/phase2_p2_d14_offline/20261215_02/d14_new --freeze runs/phase2_p2_d14_offline/20261215_02/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d14.py validate --tests runs/phase2_p2_d14_offline/20261215_02 --freeze runs/phase2_p2_d14_offline/20261215_02/freeze/freeze.json
.venv/bin/python -m compileall -q src scripts tests
git diff --check
```

## Test Results

首轮冻结摘要 `b114d9eca1cd0c874cab04141e8cf8b9229685508a19b031c637ff2735d69626`，1,474 项通过、1 项失败。C6 用例 `test_C6_untriggered_source_never_starts_branches` 的模拟函数只接收三个参数。初版将 D14 的专用参数传给旧函数，触发 TypeError。已保留失败 JUnit 摘要 `6b5f85f3dc5b2d0ad5171478a1d573733ee20c08ee291e6f2c6ccd1081019e65`。修复把新逻辑限制在 D14，完整恢复旧接口，未改动测试。首轮未用于登记。

第二轮冻结摘要 `19b37b5734310a6375e346ceb7de03877c56b2b856504c0dc81d7c33cf5b68cc`。21 组测试的节点 ID 与首轮逐项相同。相对上一阶段的 20 组 1,405 个节点，仅新增 70 个 D14 用例。两轮冻结之间的代码差异仅涉及 `runner.py`、`c6_audit.py`、`c6_results.py`，其中最后一个文件已还原至基线。第二轮每一组的 failures、errors、skipped 均为 0，测试数、节点、独立收据及 JUnit 摘要一致。

|套件及收据|通过数|JUnit SHA-256|
|---|---:|---|
|[main](../audits/p2_d14_main_test_receipt.json)|481|`7109fa767530091c4fbf334666b15cf02545773d9c1aa015fb139dfd8f3415b7`|
|[provider](../audits/p2_d14_provider_test_receipt.json)|16|`31871de17108d82fc4db311ef54a14fca83ba4c25063f0ea2bd33fe4dd0e67de`|
|[c5_regression](../audits/p2_d14_c5_regression_test_receipt.json)|141|`c6e689bd5edaddca6b7320fd3286315df58c658317bf26dba263999bcb75fe10`|
|[c6_new](../audits/p2_d14_c6_new_test_receipt.json)|91|`8891267cdcb83d31d499bf792c33eb915c4550d71fecd24130cce7cb9f446faa`|
|[remote_new](../audits/p2_d14_remote_new_test_receipt.json)|71|`5a43741fd593e2870b2b647791d8ba015dd1dab1a5c6fce923e519c2f28f5835`|
|[c7_new](../audits/p2_d14_c7_new_test_receipt.json)|46|`df9c3ddcf1aceae02b561d8e4b26d515f30ebc8af51b343769da297a59511464`|
|[c8_new](../audits/p2_d14_c8_new_test_receipt.json)|34|`dde418c3cbc594d96941c3bb0ded3370140121b0d8f3cd6a8004eaaeda89cd49`|
|[c9_new](../audits/p2_d14_c9_new_test_receipt.json)|40|`5b3056b99a94095a1ca5a16710d3c485a470f63a696ee999338f87e786a945f0`|
|[c10_new](../audits/p2_d14_c10_new_test_receipt.json)|43|`88033c1d29628f1ae18418ccfdd32548b97933d387d9c36930ac26cb94ee3d07`|
|[d11_new](../audits/p2_d14_d11_new_test_receipt.json)|41|`db09a7bc6273ba8a3d2284d3069e1c7f75d1239131f96a62bf2c1d17c3e1dd85`|
|[d11b_new](../audits/p2_d14_d11b_new_test_receipt.json)|67|`53ab790debe2c24f16c6644faf80e9f322cf057378ea2868de14f68011e6fabe`|
|[d12_new](../audits/p2_d14_d12_new_test_receipt.json)|30|`d136d0bc49866795e51aeff118329c2daf2c2c71802ece5ee64f4de1291640cf`|
|[d12r1_new](../audits/p2_d14_d12r1_new_test_receipt.json)|28|`20655e3b505511802470bf86ed587583cb2aaef5559f8838dad2233bf5844ebf`|
|[d13_new](../audits/p2_d14_d13_new_test_receipt.json)|55|`8f47ebc317edb83bc0bf15146e6285d9041cd5d7bd1eb682f1d16028b5eceb5f`|
|[d13b_new](../audits/p2_d14_d13b_new_test_receipt.json)|76|`086466976446a70dcf13474828c0a76f12612c31412d0fadcd337010e68ef65d`|
|[d13b_repair](../audits/p2_d14_d13b_repair_test_receipt.json)|8|`3373f2cbeed28dc5590eac165ad84b288f30e7525233545f9f2d0f5454ae158e`|
|[d13c_new](../audits/p2_d14_d13c_new_test_receipt.json)|38|`ca7308466ba787235c9aec96403bae6bdbc9760e6377a23d4cedeadc01fbd2d5`|
|[pilot_delegation](../audits/p2_d14_pilot_delegation_test_receipt.json)|28|`fc26d241097184434cc51189c8ab1d1a7afd23235c7b7083371575c775245e6c`|
|[d13cr1_new](../audits/p2_d14_d13cr1_new_test_receipt.json)|34|`b31a8d7b334ec17a11fe3eb62936560e844b990c47a9ceafcf42a5420ce0fb7f`|
|[d13cr2_new](../audits/p2_d14_d13cr2_new_test_receipt.json)|37|`a4b5af8f95c9f4fd0f88eb33044369e56067e4ffadb41f9f59363d0ff2efc26f`|
|[d14_new](../audits/p2_d14_d14_new_test_receipt.json)|70|`676a3a74b61b0b35432171b35b913c4c3dc831ac99134e2deb6914ea1865aba3`|

七个端到端场景均核对场景证据、状态和关键计数。下表的阻断、拒绝或删失为相应故障测试的预期结果。

|场景|实测状态|
|---|---|
|valid|VERIFIED|
|reject|REJECT|
|truncated|TRUNCATED_OUTPUT|
|over_budget|BLOCKED_CONTEXT_BUDGET|
|audit_failure|INFRASTRUCTURE_CENSORING|
|cleanup_failure|INFRASTRUCTURE_CENSORING|
|count_failure|INFRASTRUCTURE_CENSORING|

## Acceptance Checklist

- 24 项模拟 SDK 独立重审通过，每类故障 8 项。逐项核对一次触发、公开反馈、故障摘要、分支标签、EPR 步数和单次最终回答。模拟样例预设三分支均成功，不用于研究统计。
- 第二轮验收索引 SHA-256 为 `9bc9bf07174f8d4e4ec60298f89b8aa7a8dd6667dc4ab06ca1c30b2b70becabb`。主套件 481 项与 Provider 16 项分别核对。
- 清单预览、前置历史摘要和 CPU 收据通过离线检查。现有预览不签发正式清单或授权。

## Known Issues / Remaining Work

真实批次需要独立登记和只读预检。工程验收要求 24 项封存且至少 5 个合格检查点，全部账本和清理核对通过。两个时间组共享 Worker、动作顺序和模板，三种故障都在首次读取发生。不得由此推断写操作恢复效果或跨模型泛化能力。

## Status / Git Commit

离线 PASS，真实实验待执行。执行树基线 `e962a161b2cb6d13b3adbfb6d571ba45cf3d09f3`。正式清单须绑定包含本次实现的冻结提交，后续执行记录和审计报告另行保存。
