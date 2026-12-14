# P2-D12 首次批次准入中止记录

2026-12-14。**真实批次 BLOCKED**。8 个预注册实例中仅第 1 个写入启动标记，尚未创建任务 Parent。没有 Source、故障注入、恢复分支或模型结果。不能把 8 个任务记为失败，也没有可估计的成功率或挽救率。

## Objectives / Local Environment Work

按[预注册方案](../p2_d12_pilot.md)执行[离线验收](p2_d12_offline_20261214_report.md)通过的批次。用户在本机终端确认，批次与确认已一次性登记。批次 ID 为 `p2_d12_20261214T111427Z_440b8bef`。

## Remote Environment Work

只建立 1 条临时转发，转发及代理已确认释放。身份与计量 SSH 各 0，GET 0，Qwen 请求 0。没有操作 GPU、vLLM 或 Docker。无自动重试。

## Work Completed / Files Changed / Artifacts Generated

原始目录仅有 8 个文件，包含终端范围、临时转发资料、启动标记、空的首项日志、清理和中止记录。没有 tasks 目录、成员审计或完成报告。控制器保留唯一主异常 `LiveAdmissionDenied: trusted_user_confirmation_witness_missing_or_changed`，无次级异常。新增本记录和[脱敏中止摘要](../audits/p2_d12_stopped_20261214_results.json)。原始材料与私有复核程序仅留执行机。

## Commands and Tests / Test Results

```bash
.venv/bin/python -B scripts/run_p2_d12.py --mode check
.venv/bin/python -B scripts/run_p2_d12.py --mode live
.venv/bin/python -B scripts/run_p2_d12.py --mode audit
.venv/bin/python -B runs/phase2_p2_d12_audits/p2_d12_20261214T111427Z_440b8bef/verify_stop.py
```

check 通过，live 在首项进入预检前拒绝。只读 audit 按预期退出 1，返回 BLOCKED_OR_IN_PROGRESS。结合 stopped.json 与 closed.json 可确认已经中止。独立复核校验了原清单摘要、登记绑定、8 个文件的清单、时间关系、原错误和释放状态。

## Acceptance Checklist / Known Issues

- [x] 12 组 1,101 项离线验收通过，保留首轮 C7 异常证据。
- [x] 1 项启动标记、7 项未开始、0 项审计，0 个有效标签。原授权不可复用。
- [ ] 未达到至少五个合格检查点或八项审计完成条件。

终端确认范围的写盘时间比签发时间晚 0.008266 秒，随后首个启动标记却比签发时间早 0.504696 秒，清理记录早 0.302898 秒。原检查要求当前 UTC 不早于签发时间。这个时间顺序与本机时钟回拨一致，离线时也观察到过相似现象。异常同时涵盖见证对象、内容、范围和时间，未记录拒绝瞬间的 UTC，不能单凭通用异常唯一确定原因。

### 本机时钟复核

中止后只读采样本机 `time.monotonic_ns()` 与 `time.time_ns()`，每次间隔约 50 毫秒。1,765 对采样的首尾单调时间差为 91.966 秒，系统时间只前进 85.540 秒。相邻样本出现三次实际回拨，分别为 2.105、2.149 和 2.018 秒。逐个检查有足够后续观测的起点，满 8 秒单调时间的首个样本相对起点最少前进 5.802 秒。此值仅描述本次观测，无法保证未来回拨幅度。没有修改系统时钟。

本机 `local_clock_diagnostic.json` 的 SHA-256 为 `5f3bc55368c64730dd565960e211c5ac3ff6d6ee3c549fb4e75af17dd7954aca`。这组采样在中止后独立采集，不属于原始八个批次文件。

## Remaining Work / Status

当前批次封存，**BLOCKED**。禁止自动重跑、复用授权、补填标签或回填完成报告。计时保护须保留原有效期、独立的授权事件和原准入校验。

## Git Commit

执行提交 `8f19f0ff0b1d21f820fc0fdb6e3e1d0be161f3ee`。对应公开预注册提交 `701c1e0072b47ec380d50dc1e9da8a1cb7ba5821`。
