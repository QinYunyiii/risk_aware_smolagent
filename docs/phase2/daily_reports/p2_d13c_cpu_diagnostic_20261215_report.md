# P2-D13-C 独立 CPU 计量启动诊断

2026-12-15，上海时间。**复现启动超时，D13-C 维持 BLOCKED**。本次诊断在导入 Python 依赖时用尽启动时限。没有进入 Tokenizer 实例加载，没有请求 Qwen，也没有重新执行任务。

## Objectives

在[原批次中止审计](p2_d13c_stopped_20261215_report.md)之外，按单独授权使用一次 SSH。先核查上次会话残留，再对 CPU 计量启动分段计时。不更改实验协议、服务配置或 150 秒启动上限。

## Local Environment Work

只读核对原批次清单、执行版本、停止证据、worker-0 身份摘要和批准的 SSH 配置。为独立诊断生成一次性记录，使用原 CPU 计量代码的启动部分并加入阶段时间戳。把 Transformers 顶层导入与 AutoTokenizer 类导入拆开计时，在加载就绪或失败后直接收尾。没有进入校准、测量或模型调用循环。探针使用独立会话，采样和计时本身会产生开销。

## Remote Environment Work

严格校验主机密钥，公钥认证成功。主机、UID 和启动身份与原批次匹配。当前可见进程范围内，按相同解释器、会话和程序标识核查，原计量会话匹配 0 个进程，不可读候选为 0。该观察只适用于核查时刻，原会话缺失的关闭回执仍然缺失。

独立诊断使用原解释器和本地文件，关闭 CUDA 可见性，强制依赖离线，保留身份、文件版本、摘要和临时目录边界。没有下载、HTTP 调用、模型生成、自动重试、外部进程操作或 GPU、vLLM 配置变更。

## Work Completed

远端同一单调时钟的分段记录如下。起点在远端完成残留进程核查之后，不包含建立 SSH 的时间。CPU 列为诊断子进程的增量。

|阶段|开始时间（秒）|经过时间（秒）|进程 CPU（秒）|
|---|---:|---:|---:|
|子进程开始至身份检查|0.6411|0.1943|0.0005|
|Worker 身份检查|0.8354|2.2548|0.1077|
|包版本检查|3.0902|0.0900|0.0141|
|Tokenizer 文件校验|3.1802|0.4026|0.0483|
|依赖文件校验|3.5828|0.1312|0.0036|
|`import transformers`|3.7140|124.6533|4.0921|
|`from transformers import AutoTokenizer`|128.3673|至少 21.63|超时，未取得结束值|
|`AutoTokenizer.from_pretrained(...)`|未进入|无法测量|无法测量|

最后一次采样在第 150.003 秒，累计 CPU 为 5.19 秒。每约 10 秒读取一次诊断子进程的状态，15 个采样点均为 D。按 Linux 手册 `proc_pid_stat(5)` 的第 3 个字段定义，D 表示不可中断的磁盘睡眠。离散采样不等于连续阻塞时间。当前证据支持优先排查导入依赖时的 I/O 等待，不能定位到具体文件、存储设备或挂载点，也无法证明原实验和本诊断的耗时分布完全相同。

## Files Changed / Artifacts Generated

新增本报告和[脱敏计时与核查摘要](../audits/p2_d13c_cpu_diagnostic_20261215.json)。摘要 SHA-256 为 `f98ddf71b98b271c43c8231be09b658c2e8f31dd8b2eaa257ffcb37d3a23ed82`。原始脚本、输入、通道记录和凭据引用只保存在本机。未修改生产代码或原 D13-C 证据。

## Commands and Tests

```bash
.venv/bin/python -B runs/phase2_p2_d13c_audits/p2_d13c_20261214T165732Z_cb5508c3/process_timing.py check
.venv/bin/python -B runs/phase2_p2_d13c_audits/p2_d13c_20261214T165732Z_cb5508c3/process_timing.py once
.venv/bin/python -B runs/phase2_p2_d13c_audits/p2_d13c_20261214T165732Z_cb5508c3/verify_diagnostic.py
.venv/bin/python -B runs/phase2_p2_d13c_audits/p2_d13c_20261214T165732Z_cb5508c3/verify_stop.py
.venv/bin/python -B scripts/run_p2_d13c.py --mode audit
.venv/bin/python -m compileall -q src scripts tests
git diff --check
git diff --cached --check
```

`once` 仅执行一次，额度已用完。复核只运行离线验证和只读审计命令。

## Test Results / Acceptance Checklist

- [x] 单次 SSH、同主机与启动身份核验，原会话未发现匹配进程。
- [x] 原始记录、分段顺序、计时、进程采样、异常、摘要和回收凭据交叉复核一致。
- [x] 远端返回 `TimeoutError / remote_renderer_deadline`，诊断进程退出码 2。诊断的关闭帧确认子进程已回收、临时目录已移除，次生错误为空，本地代理已退出。关闭帧的 `clean=false` 保留启动失败语义。
- [ ] 未完成 AutoTokenizer 类导入，无法取得实例加载、校准或动态测量耗时。未运行新批次或重新跑 pytest。

## Known Issues / Remaining Work

建议先核查远端 Python 依赖所在文件系统的读取延迟和当时的共享负载。恢复后，先单独验证 CPU 计量能在原时限内完成启动、校准和关闭，再决定是否登记未启动的 19 项。未申请或消费新的实验批次授权。诊断不改变原实验结论，也不提供对照失败样本。

## Status / Git Commit

D13-C 真实实验和本次 CPU 启动均为 BLOCKED。诊断前的公开中止报告版本为 `eda210169c3b5144c0ccf6b5a71b30716fce56d6`。
