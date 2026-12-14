# P2-D13-B 真实批次中止报告

2026-12-15。**BLOCKED**。24 项中启动了 4 项，3 项通过完整审计，第 4 项在首个模型请求前中止，20 项未启动。原批次已关闭，授权不可复用。第 4 项没有任务标签。

## Objectives

按[预注册方案](../p2_d13b_pilot.md)进行平衡复现和均值专项。原 [D13](p2_d13_live_20261214_report.md) 的三个失败只用来确定新批次设计。两批分开统计。

## Local Environment Work

[离线验收](p2_d13b_offline_20261214_report.md)完成后，用独立终端取得用户确认。复核清单、时钟、每项启动顺序、各层预算和审计记录。前三项从各自的同一检查点执行三分支，分别核验初始状态、隔离、Source 不变、工具步骤和验证器结果。使用 461 个本地文件的相对路径和内容摘要绑定本批证据，未对原始记录补写或修改。

## Remote Environment Work

用户确认后只建立一次临时转发。共使用 8 次身份 SSH、4 次认证 GET 和 4 条 CPU 计量 SSH。未更改 GPU、模型服务或部署。前三项校准 51 次，在线计量 46 次，40 个模型请求的输入计量与服务返回用量一致，最大输入为 6,249 Token。SSH 身份观测无独立服务端签名。

第 4 项身份和 GET 预检完成。计量通道未返回 hello，原始标准输出为零字节，未校准、未计量、无任务预算申请。通道记录为 `remote_response_timeout`，随后出现 `remote_clean_shutdown_unconfirmed`。启动等待上限 150 秒。记录无法确定远端为何没有响应。该项本地代理与批次转发均已释放，未收到远端正常关闭帧。无自动重连或重试。

## Work Completed / Files Changed / Artifacts Generated

[脱敏中止审计](../audits/p2_d13b_stopped_20261215_results.json)保留官方状态、已审计的三项、异常链、清理范围和私有证据摘要。官方入口会对尚未完成或已中止的批次返回 `BLOCKED_OR_IN_PROGRESS`。本次同时存在中止和关闭记录，最终状态为 BLOCKED。

|序号|模板|行数|CONTINUE|EPR|REPLAN|
|---:|---|---:|---:|---:|---:|
|1|总额与计数|12|1|1|1|
|2|均值|16|1|1|1|
|3|总额与计数|16|1|1|1|
|4|均值|12|未启动|未启动|未启动|

三个已审计 Source 均触发一次公开可见的 503，9 个二元标签和 81 个检查项全部通过。每对的有效对照失败数均为 0，挽救率均为 null。三个配对的成功率差均为 0。未完成第一组，无法判定恢复收益是否稳定复现。

|阶段|模型请求|联合 Token|工具尝试|步数|
|---|---:|---:|---:|---:|
|Source|3|7650|3|3|
|CONTINUE|15|58229|12|15|
|EPR|6|33779|14|20|
|REPLAN|16|63171|13|16|
|合计|40|162829|42|54|

## Commands and Tests

```bash
runs/phase2_p2_d13b_offline/terminal_20261214_01/start.sh check
runs/phase2_p2_d13b_offline/terminal_20261214_01/start.sh terminal
.venv/bin/python -B scripts/run_p2_d13b.py --mode audit
.venv/bin/python -B runs/phase2_p2_d13b_audits/p2_d13b_20261214T155945Z_a910f413/verify_stop.py
.venv/bin/python -B scripts/run_p2_d13.py --mode audit
.venv/bin/python -B scripts/run_p2_d12r1.py --mode audit
.venv/bin/python -m compileall -q src scripts tests
git diff --check
```

## Test Results / Acceptance Checklist

- [x] 15 套 1,260 个离线测试已通过。独立中止审计复算一致，两次官方审计均按设计返回未完成状态及退出码 1。旧批次结果逐字节一致。
- [x] 完整核对前三项原始模型用量、预算、验证器、检查点及关闭凭据。第 4 项无 Source 或分支，未把基础设施异常记为失败样本。
- [ ] 第 4 项远端正常关闭证明及父级收尾文件缺失。
- [ ] 未满足 24 项完成要求及至少 5 个合格检查点的要求。

## Known Issues / Remaining Work

远程计量异常触发收尾时，外层操作及内层异常同时提供 `phase`。合并异常字典抛出 TypeError，遮蔽原发异常并中断后续父级记录写入。上述诊断来自原始通道日志和中止异常链。应离线修复记录路径，保留原始异常及所有可获得的清理异常。未获独立确认前不启动其他批次。本次只用于工程审计，不进入研究数据集。

## Status / Git Commit

真实批次 BLOCKED。执行版本 `7d269ef3bb059e99280a0382060a022e1b00f232`，对应脱敏发布版本 `0b74a56dfbb3e1fb9eec0ccd866e3a2082364b76`。
