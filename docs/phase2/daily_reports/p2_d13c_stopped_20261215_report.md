# P2-D13-C 真实批次中止审计

2026-12-15，上海时间。**BLOCKED**。共登记 20 项。首项在 Source 启动前中止，19 项未启动。没有模型生成、检查点或验证器标签。本批无法估计 EPR 挽救率，也无法验证收益能否稳定复现。

## Objectives

依据[独立预注册](../p2_d13c_pilot.md)复现原 D13-B 未启动的第 5–24 项。核实停止位置、例外处理、预算和证据完整性。保留[原 D13-B 中止记录](p2_d13b_stopped_20261215_report.md)和[D13 的 16 项结果](p2_d13_live_20261214_report.md)，分批报告。

## Local Environment Work

复核终端事件、一次性账本、授权范围、清单、原序号与新运行编号。确认启动保护正常，单调时钟等待 8.03 秒，原始 UTC 年龄 8.06 秒，授权有效期 18000 秒。本批只出现第 1 项启动记录，对应原第 5 项。批次存在中止和关闭记录，无完整实验报告文件，禁止重试。原始目录没有补写。

## Remote Environment Work

执行期间使用 1 条临时转发、2 次身份 SSH、1 次认证 GET、1 条 CPU 计量 SSH。两次身份观测对应同一 worker-0。GET 返回 HTTP 200，TLS 校验成功，客户端已关闭。计量 SSH 通过公钥认证并发送命令，通道标准输出为 0 字节。没有收到 hello，校准和在线计量均为 0，计量身份核验未完成。身份观测无独立服务端签名。未调整 GPU、vLLM、模型或预算。

|预检环节|耗时（秒）|证据|
|---|---:|---|
|首次身份检查|233.64|包括 16,381,550,382 字节的权重只读校验|
|身份刷新|2.04|身份一致|
|GET|2.57|模型生成数为零|
|其余预检时间|150.64|总预检减去以上三项，包含计量等待和本地开销|
|总预检|388.88|任务执行时间为零|

首次身份检查在 D13 的 16 项中位数为 23.35 秒，在 D13-B 四项依次为 195.55、172.96、163.50、252.22 秒。此次耗时约为 D13 中位数的 10 倍。身份检查与计量启动使用不同计时范围，不能据此断言握手超时的根因。150 秒限制适用于计量启动。依赖导入、文件校验和 Tokenizer 加载均发生在首次响应之前，原日志无法分解各环节耗时。

## Work Completed

- 批次、通道与父级收尾记录均保留原发错误 `RemoteMeterFailure / remote_response_timeout`，阶段为 `remote.channel`。次生错误为 `remote.close / D10C4_remote_clean_shutdown_unconfirmed`。未再出现 D13-B 的重复 `phase` 异常。
- 父级成功写入计量释放收据、最终结果、账目、文件清单和收尾异常记录。核对父级清单 35 个条目及下级清单的字节数与 SHA-256。使用相对路径及内容摘要绑定本批 46 个文件。
- 临时转发和本地计量代理均已释放。计量通道未返回正常关闭帧，父级会话标记失败，清理校验未通过。历史 D13-B 的进程核查不能用作本次远端退出证明。
- 模型请求、输入输出 Token、工具、步数、Source、分支和自动重试均为 0。预定的首次读表 503 没有触发。所有比较的配对数和有效对照失败数均为 0，挽救率和成功率差保留 null。没有把基础设施超时计为任务失败，未产生研究数据。

## Files Changed / Artifacts Generated

仅新增本报告及[脱敏中止摘要](../audits/p2_d13c_stopped_20261215_results.json)。摘要 SHA-256 为 `797f3de8237cf248ddfa7fb1f1e956775658685abfd281bcb7d512f12cdf5d83`。原始账本、私有核查脚本及身份材料留在执行机。

## Commands and Tests

```bash
.venv/bin/python -B scripts/run_p2_d13c.py --mode audit
.venv/bin/python -B runs/phase2_p2_d13c_audits/p2_d13c_20261214T165732Z_cb5508c3/verify_stop.py
.venv/bin/python -B scripts/run_p2_d13b.py --mode audit
.venv/bin/python -B scripts/run_p2_d13.py --mode audit
.venv/bin/python -B scripts/run_p2_d12r1.py --mode audit
.venv/bin/python -m compileall -q src scripts tests
git diff --check
git diff --cached --check
```

## Test Results

D13-C 官方审计入口对未完成批次按设计返回 `BLOCKED_OR_IN_PROGRESS` 和退出码 1。结合停止与关闭记录判定为 BLOCKED。独立脚本复核原始证据并复算摘要，两次输出逐字节一致。D13-B、D13、D12-R1 复核与原审计输出一致。[离线 17 套 1306 项](p2_d13c_offline_20261215_report.md)沿用此前冻结的独立收据，本次重新核验收据、JUnit、节点与七个场景，未重新运行 pytest。

## Acceptance Checklist

- [x] 中止证据及原发、次生异常一致，未复用授权、重试或补造标签。
- [x] 原批次审计、计量日志和模型用量核对完成。
- [ ] 未取得本次远端计量程序正常关闭帧。
- [ ] 0/20 项完成，未达到至少 5 个合格检查点要求。复现组和均值专项均无可比观察。

## Known Issues / Remaining Work

连续两个批次在计量握手阶段出现超时。下一步优先分段核查 CPU 计量启动并确认残留进程状态。原授权已消费，未启动任何补充批次。

## Status / Git Commit

真实批次 BLOCKED。执行版本 `103a4e3eee8e36c9732de61743e796fc829a9eb5`，对应公开版本 `7ec80ef3a024c75c2cc69a13224b33e5efd44356`。
