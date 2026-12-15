# P2-D17 真实多任务验证工程报告

2026-12-15，上海时间。仅记录离线接线和工程验收。

## Objectives

在独立批次上验证 [D16 的请求格式](p2_d16_offline_20261215_report.md)。保持 [D15 的首次公开错误采样](../p2_d15_pilot.md)、资格核验、自然执行顺序、正式验证器和成本上限。按 [D17 预注册](../p2_d17_pilot.md)评价。

## Local Environment Work

从已有历史实例中排除重复参数、任务 ID 和文件。生成 24 项固定 Train 实例。资格不使用未来模型响应。恢复、计量、工具执行和分支审计都沿用本地工程入口。核对磁盘、端口可用性、SSH 固定参数、TLS 配置和本机委托。未操作 Docker 或其他仓库。

## Remote Environment Work

本阶段未连接模型服务和 SSH 计量器。端到端验收用模拟传输与本地真实工具，独立验证 Provider、双重计量、工具调用和验证器。历史 SSH 身份观测没有独立签名。真实执行仍需对当前 Worker 逐项预检。

## Work Completed

- 新批次使用 D16 生成器，保留 D15 和更早版本的计划器及历史校验。D17 在恢复时独立建立公开账本和工具声明。最终答案派发前，使用原始计划、实际 Agent 调用及本地工具记录重建消息，检查依赖、标识、参数和结果。只允许两个原生声明，按阶段限定操作。
- 收据核验从源检查点、工具记录、调度事件和滚动证据重建投影，按原顺序对照 Provider 输入、动态声明和提示摘要，逐次核对计量值与返回用量。
- 单独绑定输入清单、D16 验收摘要和两个提示，拒绝重放旧专项或已撤销的本机委托。固定一次 24 项，原控制项中只有计划提示摘要不同，最终答案提示亦独立绑定。仍按原资格区分未命中、拒绝、截断和失败。

## Files Changed

- `src/risk_agent_epr/live/` 下的 `d17.py`、`provider.py`、`c7_audit.py` 负责请求与工具声明核验。`runner.py`、`c6_audit.py`、`d15.py` 复用公开错误采样。
- `contracts.py`、`pilot.py`、`pilot_analysis.py`、`pilot_host.py`、`pilot_delegation.py`、`c6_remote_proposal.py` 和 `c6_remote_tests.py` 注册新协议、批次、测试与审计。
- 新增 `scripts/prepare_p2_d17.py`、`scripts/run_p2_d17.py`、`tests/test_p2_d17.py`、预注册与审计材料。更新[本机委托说明](../p2_pilot_delegation.md)。

## Artifacts Generated

- [输入索引](../audits/p2_d17_inputs_20261215.json)的 SHA-256 为 `ce20cfcea937c9476ad1075e842eb6b96dcca12163f7186c3dfe9d97ecd8ea92`。
- [工程审计](../audits/p2_d17_engineering_review.json)保留用例摘要和模拟轨迹哈希。节点与源码冻结 SHA-256 为 `b24237fe34307994ff34edac00944d88811914e2d1a5550e609d65e3b3bc67fe`。

## Commands and Tests

按冻结清单运行六组并行工作，每组内顺序执行。下列 `suite` 对应每个独立套件。原目录只读，复核时仅运行 validate。

```bash
.venv/bin/python -B scripts/prepare_p2_d17.py freeze --output runs/phase2_p2_d17_offline/20261215_01/freeze
.venv/bin/python -B scripts/prepare_p2_d17.py test --suite "$suite" --output runs/phase2_p2_d17_offline/20261215_01/"$suite" --freeze runs/phase2_p2_d17_offline/20261215_01/freeze/freeze.json
.venv/bin/python -B scripts/prepare_p2_d17.py validate --tests runs/phase2_p2_d17_offline/20261215_01 --freeze runs/phase2_p2_d17_offline/20261215_01/freeze/freeze.json
.venv/bin/python -m compileall -q src scripts tests
git diff --check
```

## Test Results

24 组共 1624 项通过，失败、错误、跳过均为零。主套件 481 项、Provider Audit 16 项独立核算。7 个历史场景状态和关键计数一致。D17 专项 40 项中，24 条完整 SDK 模拟轨迹全部通过原验证器，36 次过滤与 36 次聚合。另两项超窗、两项解析失败和一项截断按预期保留空标签。其余 11 项覆盖输入登记、变更拒绝、旧委托隔离与撤销。D15、D14、D13-C-R2、D13-C-R1、D13-C、D13-B、D13 与 D12-R1 的历史审计输出和原存档一致。

## Acceptance Checklist

- [x] 独立新实例与 D16 验收材料已绑定。
- [x] 24 条模拟轨迹的原始请求、工具实参、投影与标签一致。
- [x] 全量回归、历史审计、编译和差异核查通过。

## Known Issues

模拟候选主动引用已有证据，不能推断真实复用率、合法率或恢复收益。历史 CPU 实测的输入长度也不能替代新请求的实测。

## Remaining Work

单独登记新的清单和验收收据。检查本机委托、代码冻结、执行目录和连接条件。通过后仅启动一次真实批次。

## Status: PASS

工程验收通过。未发出真实请求，未消费生产授权。

## Git Commit

公开基线 `363d0de1d592697e40aab0b1e47482a1d07f81bb`。工程提交可通过 `git log -1 --format=%H -- docs/phase2/daily_reports/p2_d17_engineering_20261215_report.md` 核对。
