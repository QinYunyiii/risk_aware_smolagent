# P2-D13-C 独立预注册、异常记录修复及离线验收

2026-12-15。[原批次](p2_d13b_stopped_20261215_report.md)维持 BLOCKED。本报告只评价离线验收。[新方案](../p2_d13c_pilot.md)仅使用原第 5–24 项，需新的终端确认。

## Objectives

原计量超时后的嵌套异常记录失败，必须保留首个异常及全部可获得的次生异常。同时为 20 个未启动实例建立独立批次，原序号 1–4 均不再执行。

## Local Environment Work

已用原执行版本的记录器离线复现 `dict() got multiple values for keyword argument 'phase'`。两层捕获同一个超时时保留原异常并继承内部阶段，只记录一次。不同异常保留内外两个阶段，没有内部主异常时仍保存清理错误。模拟计量不返回 hello 并同时注入收据写入错误，后续结果、账目、文件清单和失败记录仍可生成。未修改原批次文件。

## Remote Environment Work

按单独确认执行一次只读 SSH 核查。[核查摘要](../audits/p2_d13b_process_check_20261215.json)显示主机、用户和启动身份一致。同一可见进程空间内，匹配该解释器、原会话和计量程序的进程为 0，不可读候选为 0。本地代理正常退出。未停止任何进程、探测 API、请求模型或更改 GPU、vLLM。该次观测不能证明原会话曾完成正常关闭。离线回归本身禁用真实网络和授权消费。

## Work Completed / Files Changed

- integration/recorder.py 修复嵌套清理错误的记录。tests/test_p2_d13b_repair.py 覆盖同一主因、不同主因、无内部主因、首个失败、父级收尾和历史封存。
- live/pilot_analysis.py 复核 D13-B 的 461 个私有文件摘要、启动序列、三个检查点与清理核查。live/pilot.py 逐项对照原名单，前四项均排除。只更新运行编号和批内序号。分组为 4、8、8。其余任务内容和阈值逐项绑定。
- live/contracts.py、c6_remote_proposal.py、c6_remote_tests.py、c6_audit.py、pilot_host.py 和两个 D13-C 入口支持独立清单、前序证据、预算展示和测试约束。tests/test_p2_d13c.py 覆盖清单、统计、计时边界和 20 项模拟三分支执行。
- tests/test_p2_d10c4_admission.py 仅改变模拟授权相对生成时刻的位置，起止均向前移 6 秒，保持 14402 秒有效期。验证生效前一微秒和到期时仍拒绝。所有生产时间、授权验证、计量超时和单项预算都保持不变。

## Artifacts Generated

[新清单](../audits/p2_d13c_public_registration.json) · [新测试总账与先前失败证据摘要](../audits/p2_d13c_test_results.json)

原修复回归冻结摘要 `0837a7bc252c1b14e13676d515ecf77f6cc2b235dbbd095faf408498f1ab8468`。主套件 480 通过、1 失败，JUnit SHA-256 为 `19d026f726b78171c4a81722c3d8dc161d5709899f171aa47e0ef2ccd8b0da8c`。失败在 `test_counter_scope_and_parent_mutations_stop_batch[parent_counter]` 创建模拟会话期间，授权时间校验返回 `D10C4_grant_expired`，尚未触发计数篡改。此前 WSL 有 UTC 回拨，现有记录不足以还原本次偏移量。该次另 13 套完成，串行依赖的 c5_regression、c10_new 未启动。保留全部原始收据，原结果未并入新验收。

## Commands and Tests

原修复尝试使用 `.venv/bin/python -B scripts/prepare_p2_d13b.py freeze --output runs/phase2_p2_d13b_offline/repair_20261215_01/freeze`，按对应冻结清单用同一入口运行 test。独立核查使用 `.venv/bin/python -B runs/phase2_p2_d13b_audits/p2_d13b_20261214T155945Z_a910f413/process_probe.py once`。新验收冻结摘要为 `515e37d433504ffed31a109e7f7d1da340411d2268bc6a7e45436ae80b26fd15`。各组的实际顺序为 d13c_new，d13b_repair → d13b_new，d13_new → remote_new → provider，main → c5_regression → c10_new，c6_new → c9_new，d11_new → d12r1_new，d11b_new → d12_new，c7_new → c8_new。

```bash
.venv/bin/python -B scripts/prepare_p2_d13c.py freeze --output runs/phase2_p2_d13c_offline/20261215_01/freeze
.venv/bin/python -B scripts/prepare_p2_d13c.py test --suite main --output runs/phase2_p2_d13c_offline/20261215_01/main --freeze runs/phase2_p2_d13c_offline/20261215_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d13c.py test --suite provider --output runs/phase2_p2_d13c_offline/20261215_01/provider --freeze runs/phase2_p2_d13c_offline/20261215_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d13c.py test --suite c5_regression --output runs/phase2_p2_d13c_offline/20261215_01/c5_regression --freeze runs/phase2_p2_d13c_offline/20261215_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d13c.py test --suite c6_new --output runs/phase2_p2_d13c_offline/20261215_01/c6_new --freeze runs/phase2_p2_d13c_offline/20261215_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d13c.py test --suite remote_new --output runs/phase2_p2_d13c_offline/20261215_01/remote_new --freeze runs/phase2_p2_d13c_offline/20261215_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d13c.py test --suite c7_new --output runs/phase2_p2_d13c_offline/20261215_01/c7_new --freeze runs/phase2_p2_d13c_offline/20261215_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d13c.py test --suite c8_new --output runs/phase2_p2_d13c_offline/20261215_01/c8_new --freeze runs/phase2_p2_d13c_offline/20261215_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d13c.py test --suite c9_new --output runs/phase2_p2_d13c_offline/20261215_01/c9_new --freeze runs/phase2_p2_d13c_offline/20261215_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d13c.py test --suite c10_new --output runs/phase2_p2_d13c_offline/20261215_01/c10_new --freeze runs/phase2_p2_d13c_offline/20261215_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d13c.py test --suite d11_new --output runs/phase2_p2_d13c_offline/20261215_01/d11_new --freeze runs/phase2_p2_d13c_offline/20261215_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d13c.py test --suite d11b_new --output runs/phase2_p2_d13c_offline/20261215_01/d11b_new --freeze runs/phase2_p2_d13c_offline/20261215_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d13c.py test --suite d12_new --output runs/phase2_p2_d13c_offline/20261215_01/d12_new --freeze runs/phase2_p2_d13c_offline/20261215_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d13c.py test --suite d12r1_new --output runs/phase2_p2_d13c_offline/20261215_01/d12r1_new --freeze runs/phase2_p2_d13c_offline/20261215_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d13c.py test --suite d13_new --output runs/phase2_p2_d13c_offline/20261215_01/d13_new --freeze runs/phase2_p2_d13c_offline/20261215_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d13c.py test --suite d13b_new --output runs/phase2_p2_d13c_offline/20261215_01/d13b_new --freeze runs/phase2_p2_d13c_offline/20261215_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d13c.py test --suite d13b_repair --output runs/phase2_p2_d13c_offline/20261215_01/d13b_repair --freeze runs/phase2_p2_d13c_offline/20261215_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d13c.py test --suite d13c_new --output runs/phase2_p2_d13c_offline/20261215_01/d13c_new --freeze runs/phase2_p2_d13c_offline/20261215_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d13c.py validate --tests runs/phase2_p2_d13c_offline/20261215_01 --freeze runs/phase2_p2_d13c_offline/20261215_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d13c.py build --tests runs/phase2_p2_d13c_offline/20261215_01 --freeze runs/phase2_p2_d13c_offline/20261215_01/freeze/freeze.json --code-freeze-commit 747775a2736cf4a336ecdf2ed368863b6897ccc6 --cpu-receipt runs/phase2_p2_d10c6_remote_r1_CPU/20261212T144539Z_7abd2234/cpu_audit.json
.venv/bin/python -B scripts/run_p2_d13c.py --mode plan
.venv/bin/python -B scripts/run_p2_d13b.py --mode audit
.venv/bin/python -m compileall -q src scripts tests
git diff --check
git diff --cached --check
```

## Test Results

|独立收据|通过|
|---|---:|
|[main](../audits/p2_d13c_main_test_receipt.json)|481|
|[provider](../audits/p2_d13c_provider_test_receipt.json)|16|
|[c5_regression](../audits/p2_d13c_c5_regression_test_receipt.json)|141|
|[c6_new](../audits/p2_d13c_c6_new_test_receipt.json)|91|
|[remote_new](../audits/p2_d13c_remote_new_test_receipt.json)|71|
|[c7_new](../audits/p2_d13c_c7_new_test_receipt.json)|46|
|[c8_new](../audits/p2_d13c_c8_new_test_receipt.json)|34|
|[c9_new](../audits/p2_d13c_c9_new_test_receipt.json)|40|
|[c10_new](../audits/p2_d13c_c10_new_test_receipt.json)|43|
|[d11_new](../audits/p2_d13c_d11_new_test_receipt.json)|41|
|[d11b_new](../audits/p2_d13c_d11b_new_test_receipt.json)|67|
|[d12_new](../audits/p2_d13c_d12_new_test_receipt.json)|30|
|[d12r1_new](../audits/p2_d13c_d12r1_new_test_receipt.json)|28|
|[d13_new](../audits/p2_d13c_d13_new_test_receipt.json)|55|
|[d13b_new](../audits/p2_d13c_d13b_new_test_receipt.json)|76|
|[d13b_repair](../audits/p2_d13c_d13b_repair_test_receipt.json)|8|
|[d13c_new](../audits/p2_d13c_d13c_new_test_receipt.json)|38|

新 17 套共 1306 项，失败、错误、跳过各 0。前 16 套的 node ID 与修复时冻结清单完全一致。每套独立核验收据、JUnit、节点和源码摘要，未合并 JUnit。7 个 C5 端到端场景、24 个原 D13-B 合成场景和 20 个 D13-C 合成场景均通过。pytest 提示 anyio 已预载的断言重写警告。

## Acceptance Checklist

- [x] 不复用旧授权、运行编号或先前测试收据。D13-B 原始审计输出保持一致。
- [x] 确认原第 5–24 项未启动，预算、超时、样本内容和测试覆盖核对完成。
- [x] 三分支合成烟测、计量超时和组合写入异常路径通过。
- [ ] 新批次真实终端、身份、窗口、模型及回收证据另行验收。

## Known Issues / Remaining Work

共享负载和 CPU 计量握手延迟仍可能造成中止。异常记录修复不保证通道可用。真实批次不会自动重试或调整时限。前两组长度不同，只有两个已见 Train 模板，均值专项具有选择性。禁止训练和泛化推断。

## Status / Git Commit

离线 PASS。原 D13-B 真实批次 BLOCKED。源码冻结 `747775a2736cf4a336ecdf2ed368863b6897ccc6`，脱敏源码 `ee045cef95fc71ec20102d75cccca39e7d66d1a6`。
