# P2-D9.1 historical artifact protection

父Run `p2_d9_expansion48_20261208_001`，原始结果BLOCKED永久保留。
本报告不重算/替换历史Verifier结果，所有校验只读取原始文件。

- 原始Artifact Manifest SHA：`d1eb378926ed7719afff098fc3f3277d2ddc91ad7de0b13453a98987b3f5bc48`。
- 原始2,355成员的完整集合、大小和SHA逐项一致，Manifest本身未修改。
- 20个Source/20CP及所有源目录成员Hash不变；Source记录摘要：`a2f8ff99df462b577d4de7126be24da34be802ba3c3c75defa512007a914dcde`。
- 60条动作检查不变；摘要：`3c5f3a8856d1d5da9089cab3e4aa70522d7b7b0d97e19c9ea7e1ee5b31d33a3f`。
- 42个二元Y、16 RETRY NA、2 Safety Veto不变；标签/状态摘要：`a44d013f4a54a53f7cb50e6552a42e749d195e563e073816d7801e80984a7985`。
- 所有48个保存TaskSpec/Fault Fixture都与父Manifest原Hash一致，不是只按任务名判断。
- 父D9依赖闭包、原Schema/Verifier/Task Catalog/Prompt和协议Hash不变。
- 本轮起始790个已跟踪文件字节一致；新增独立D9.1命名空间没有改旧模块。
- 不打开或复用历史operator Nonce库；新Nonce仅为提案字段，未领取或消费授权。
- proposed Run路径未创建；没有Source、Checkpoint、Restore或干预真实执行。
- 生成历史保护JSON与本报告属于新派生产物，不写回旧Run。

保护基线保存在私有 `runs/phase2_p2_d91_engineering/d91_offline_20261208_001/`。
测试前后原Run内容及mtime一致（mtime仅用于检查文件未被写入，不用于判断远端事件时间）。
机器报告：`docs/phase2/audits/p2_d91_history_protection.json`。

状态：PASS（数据保护）；不覆盖父实验BLOCKED，也不构成续批授权。
