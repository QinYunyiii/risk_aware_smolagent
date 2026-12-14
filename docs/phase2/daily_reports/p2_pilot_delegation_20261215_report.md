# P2 多任务工程批次的本机委托验收

2026-12-15，上海时间。本次验收只覆盖本机委托和既有离线回归。D13-C 仍为 **BLOCKED**。

## Objectives

用户安排相同范围的后续实验后，由 Codex 执行已经验收的新批次。保留现有的身份、任务顺序、计时、预算、故障停机和防重放检查，避免重复要求用户输入批准语句。

## Local Environment Work

核对现有批准流程、一次性账本、成员准入和历史审计。本机私有目录和文件的权限分别为 0700 和 0600，已验证 Git 忽略规则。委托记录只保留在本机，按用户、项目和固定实验控制项生效。详情见[委托使用与撤销](../p2_pilot_delegation.md)。

## Remote Environment Work

本次没有访问模型服务器，没有 SSH、模型 API 请求、GPU 或 vLLM 操作，没有建立新实验或消费生产授权。Git 发布单独处理。

## Work Completed

预注册时把委托摘要写入新清单。执行入口先验证离线证据和本机委托，再绑定当前提交、清单、固定顺序、每项授权和原 18000 秒窗口。授权来源与终端事件分别记录。计时等待后、逐项派发和父进程准入时复核委托。保留原有的控制台确认入口供未委托的批次使用。

## Files Changed

- `AGENTS.md`、批次委托说明及 `scripts/prepare_p2_d10c6_remote_r1.py`、`scripts/run_p2_d11.py` 记录适用范围和入口行为。
- `pilot_delegation.py`、`pilot_host.py`、`c6_remote_proposal.py`、`contracts.py`、`user_confirmed_admission.py`、`admission.py` 绑定来源和授权。
- `pilot_analysis.py` 按清单区分来源。D13-C 的归档回放固定清单和封存目录摘要。
- `c6_remote_tests.py` 与 `tests/test_p2_pilot_delegation.py` 增加独立测试组。

## Artifacts Generated

[验收汇总及 28 个新增测试节点](../audits/p2_pilot_delegation_20261215.json)包含 18 份独立收据、JUnit 和节点清单的 SHA-256。原始 JUnit、冻结清单及控制台日志留在本机。以下三份收据分别对应[主套件](../audits/p2_pilot_delegation_main_test_receipt.json)、[Provider Audit](../audits/p2_pilot_delegation_provider_test_receipt.json) 和[委托专项](../audits/p2_pilot_delegation_test_receipt.json)。

## Commands and Tests

沿用当前阶段的离线入口。先冻结，再执行 18 组独立命令，最后校验收据。下列循环按组列出等价命令，实际执行中互相独立的组并行运行，C5 回归等主套件完成后启动。独占输出目录不允许覆盖。

```bash
umask 077
d=runs/phase2_p2_d13c_offline/delegation_20261215_01
entry=scripts/prepare_p2_d13c.py
.venv/bin/python -B "$entry" freeze --output "$d/freeze"
for suite in pilot_delegation main provider c5_regression c6_new remote_new c7_new c8_new c9_new c10_new d11_new d11b_new d12_new d12r1_new d13_new d13b_new d13b_repair d13c_new
do
  .venv/bin/python -B "$entry" test --suite "$suite" --output "$d/$suite" --freeze "$d/freeze/freeze.json"
done
.venv/bin/python -B "$entry" validate --tests "$d" --freeze "$d/freeze/freeze.json"
.venv/bin/python -B scripts/run_p2_d13c.py --mode plan
for stage in d12r1 d13 d13b d13c
do
  .venv/bin/python -B "scripts/run_p2_$stage.py" --mode audit
done
.venv/bin/python -m compileall -q src scripts tests
git diff --check
```

## Test Results

冻结文件 SHA-256 为 `996cd24b689233e0823f829c5eb9302bf21496a0a57957aaff5fceed956f832a`。原有 17 组 1306 个节点与前次冻结一致。主套件 481 项、独立 Provider Audit 16 项、新增委托 28 项均计入 1334 项总数。18 组分别校验通过，失败、错误和跳过均为 0，七个 C5 端到端场景状态和计数全部匹配。没有合并 JUnit。每组有一条 pytest 警告，提示 anyio 已加载，无法重写其断言。

模拟 20 个槽位完整串行派发，终端输入和网络均被替换。连接前撤销时未打开转发，第一项结束后撤销时未发出第二项。另验证跨项目和文件权限不匹配、历史任务、超出范围、角色混用、过期、篡改和重放均被拒绝。SDK 测试保持模拟身份。

## Acceptance Checklist

- 本机委托有效，委托文件、实际运行日志及个人路径未纳入交付清单。
- 四个批次的审计输出与历史文件逐字节一致。D12-R1 与 D13 返回 0，D13-B 与 D13-C 仍按封存状态返回 1。
- 委托撤销不改变历史事实。旧清单没有被改写，未重启、补跑或自动续期。

## Known Issues

没有对新委托执行真实远程试跑。委托由本机用户和文件权限保障，没有独立签名。平台的安全审批仍然有效。[D13-C 的 CPU 计量启动超时](p2_d13c_cpu_diagnostic_20261215_report.md)仍未解决，19 项未启动。

## Remaining Work

后续新阶段仍需按原流程注册独立清单并验收。解决计量启动问题前，不能将本次离线通过解释为模型服务就绪。

## Status

**PASS** 仅适用于本机委托离线验收。D13-C **BLOCKED**。

## Git Commit

本报告和验收收据随同一提交交付。可用 `git log -1 --format=%H -- docs/phase2/daily_reports/p2_pilot_delegation_20261215_report.md` 查看本分支的交付提交。
