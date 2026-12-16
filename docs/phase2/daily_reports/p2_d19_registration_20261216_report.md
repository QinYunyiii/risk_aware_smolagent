# P2-D19-B0 运行前登记报告

2026-12-16，上海时间。按[预注册](../p2_d19_pilot.md)执行。

## Objectives

绑定独立的 24 项工程批次与一次性 D19 专项，隔离 16 项 A/C/B 与 8 项 C/D/E 的授权、计量和回放。保持 D18 及更早的标签、报告、冻结值与停批状态。

## Local Environment Work

执行树使用 D19-A 私有版本 `187cd76` 作为前置，独立公开树对应 `84496aa`。本机原始 JUnit、清单、验收和权限材料保留在私有目录。只公开必要摘要，运行前的全部文件逐字节核对。D19-A 汇总所用的专用数组入口继续由原冻结版本保护。

## Remote Environment Work

B0 未向实验服务器发起 SSH、HTTP、计量或生成请求。复核先前已获批准的 CPU 计量身份收据，不把它当成本次的实时身份。B1 只使用已有服务，每项按顺序核验两个身份包、一次严格 TLS GET 和独立计量通道。计量包括 17 次校准，系统项和机制项分别再限 21 和 15 次。首次连接或任何核验失败都停止，不重连。

## Work Completed

- 分支身份绑定原生 EPR 动作，各自独立的阶段名、授权摘要、动态声明与执行目录。恢复后重新计算可用输入、义务信用、预算与最终消息，独立回放生产者身份。
- 通过真实入口的离线传输替身验证 24 次 Source 和 72 个分支。其中系统 48 个、机制 24 个。另有提前聚合、不合格 CP、候选截断和非法复用的负例。
- 经 5 个独立合成场景验证[分析命令](../audits/p2_d19_analyze.py)。4 个有合格 CP，8 个本地确定性分支零生成。模拟场景不进入真实分母。
- 真实专项记录与此前委托分开，禁止自动创建、续期和复用。登记摘要完整性由本机承诺和版本绑定，不声称第三方签名。

## Files Changed

修改 live 下的 contracts、admission、preflight、provider、runner、pilot、pilot_host、pilot_analysis、pilot_delegation、c6_remote_proposal、c6_remote_tests、c6_audit、c6_remote_audit、c7_audit。新增 d19_roster、d19_wire、d19_reporting、独立 CLI、43 个节点、预注册及公开审计脚本。保持 integration/branch.py、原实验协议、历史结果与服务不变。

## Artifacts Generated

[32 套测试与独立收据摘要](../audits/p2_d19_b0_test_results.json)和[一次性登记摘要](../audits/p2_d19_public_registration.json)。本机最终目录为 runs/phase2_p2_d19_offline/b0_final_01，登记清单和验收分别保存在 registration 下。最终冻结 `5dd0d949d7e78601ae95c4fb2357ac594333afa94bfab75d285832540c927c5c`。

## Commands and Tests

- `.venv/bin/python -B scripts/prepare_p2_d19_live.py freeze --output "$base/freeze"`
- 每套使用 `test --freeze "$base/freeze/freeze.json" --output "$base/$name" --suite "$name"`，依赖 main 的回归在 main 生成收据后单独运行。
- `validate --freeze "$base/freeze/freeze.json" --tests "$base"`。
- 同一命令的 build 模式绑定执行提交、测试、冻结和已核验的 CPU 计量收据。
- compileall 与 git diff --check。最终交付后由 `.venv/bin/python -B scripts/run_p2_d19.py --mode check` 核对准入，结果另记入批次执行报告。

## Test Results

独立核对 32 个套件、2,074 个唯一节点和 673 个依赖。1,707 项历史测试、324 项 D19-A 和 43 项 B0 专项全部通过，零失败、零异常、零跳过。main 481 与 provider 16 独立验收，7 个旧场景完整。无生产 nonce 消费。

## Acceptance Checklist

- [x] 检查所有历史节点和独立测试收据。
- [x] 新模板、合同、预算和时限冻结。
- [x] 专项、输入、预注册、执行代码与公开摘要绑定。
- [ ] 最终交付 HEAD 上的本机 check 及 B1 实时资源核验。

## Known Issues

初期联调 b0_smoke_01 中，D/E 的阶段名未映射到原生 EPR 动作，原生授权拒绝。b0_smoke_02 的请求列表读取发生类型错误。两者均限离线传输替身，保留原失败证据。纠正接线后，b0_smoke_03 六项针对性检查通过。阶段结果不并入最终验收。

## Remaining Work

完成本机准入后才消费专项。B1 负责真实结果、异常和清理验收，按合格 CP 条件报告，禁止补抽。

## Status: CONDITIONAL PASS

本报告只记录预注册交付，实际准入结论见批次执行报告。

## Git Commit

执行与公开代码提交记录在独立公开登记摘要中。最终执行 HEAD 由批次作用域绑定。
