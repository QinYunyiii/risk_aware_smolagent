# P2-D10-C5 规划输入与失败处理

## 输入与预算

C4 的候选请求包含五条 Source Prefix 消息、一个附加 TaskStep 和七项工具声明。SDK 清洗后有四条 wire 消息。Provider 记录了 7,232 个输入 Tokens，委托上限为 1,024，产生了 960 个输出 Tokens，结束原因是 length。服务窗口为 8,192。目标 Prompt 上限为 6,656，保留 512 的安全余量。历史 Prompt 距此上限为 576 Tokens。

C5 保留六项原工具和完整的动态 CandidateTool。候选仍须通过唯一原生调用提交。运行时从通过六 Hash 校验的 Restore 状态，使用同一份预算 frame 构造以下消息。

| 消息 | 内容与来源 |
|---|---|
| System | 规划指令、只读工具限制、输出约束、规划与执行边界 |
| User | PublicAnswerTask 完整目标、Checkpoint 和 Source Prefix 绑定、允许操作、当前证据与义务、已观察操作和失败、部分结果、带来源的模型历史备注、五维预算 |
| Wire 工具声明 | 原注册工具及带实例约束的候选 Schema，沿用 typed final_answer 和原顺序 |

完整公开账本继续保存于私有 EPR 审计。规划投影只保留一份目标、带状态的义务定义和当前证据摘要。每一项操作携带原始公开结果、调用 ID 和来源。后续操作若使用完全相同的 records 参数，可以引用之前公开结果的事件 ID。失效、冲突、未知、错误和锁定资格由原账本决定。相同值的引用只表示值相同，证据的依赖关系仍取自 transformation_lineage。既有结论的局部支持范围仍可见。超长证据完整保留，预算门可以拒绝整个请求。

| 方案 | 首次输入合同 | 用途 |
|---|---|---|
| A，保留原 Memory | 原 Source Prefix 加公开投影 | 同一 C4 frame 的离线对照 |
| B，独立规划消息 | 新消息绑定原 Checkpoint、Source Prefix、公开视图、账本、投影和动态 Schema | C5 采用。Provider 从持有的 Restore 状态重建投影，在 SDK 传输前比对完整渲染字段的摘要 |

B 的消息顺序和显著性已经改变。不能将 C5 与 C4 的候选质量差异直接归因于某项 Token 节省。原 CONTINUE、REPLAN、ControlledExecutor 的安全判断、原 Verifier 与 Checkpoint 协议继续作为基线。执行后的 Final Answer 读取原任务和实际动作观察，另做整请求预算检查。

## 精确计数的可复核条件

离线审计重建 C4 的 Source、唯一 EPR 和十条原分支请求，核验可用的 wire 摘要及动态 Schema。真实校准需要与 worker-0 服务对应的 Tokenizer 资产、实际生效的 Jinja 模板、内容格式和渲染环境。受信 profile 记录 bundle 内每个文件的 SHA-256、transformers / tokenizers / jinja2 版本，以及 content_format 取值 string 或 openai。profile 自身须有独立核验的 SHA-256。加载器使用 local_files_only，关闭远程代码。校准必须复现全部 12 条历史输入的 Provider 计数，其中 Source 为 2,581，EPR 为 7,232。

核验后，按模板与空用户消息、System、任务、历史、规划指令、公开上下文、原工具、CandidateTool 的顺序重新渲染，记录各阶段边际值。B 使用其实际存在的消息阶段。完整请求的单次渲染总数决定准入。旧 9,216 的累计请求预留继续用于配额与未知 usage 保护。候选与 Final Answer 的窗口不足时，发送前产生 BLOCKED_CONTEXT_BUDGET、实测值和具体原因。缺少可信身份时计数为 null。合成测试的 lexical tokenizer 具有独立身份，不能签发 Qwen 窗口验收。

只读命令为 `.venv/bin/python scripts/audit_p2_d10c5_offline.py`。已有经过核验的离线资产时，可在对应本地环境中添加 `--bundle DIR --profile FILE --profile-sha256 DIGEST`。命令只向标准输出返回审计结果。当前 C4 Manifest 缺少 C5 的 tokenizer 身份绑定，且旧授权已经消费。

## 失败、结算与配对

| 条件 | EPR 状态及收据 | 继续条件 |
|---|---|---|
| 请求超过窗口或不能可靠计数 | BLOCKED_CONTEXT_BUDGET，记录角色和预算。被阻断的调用消耗零请求、零步 | 分支已可靠结算后独立运行 REPLAN |
| 候选 finish_reason 为 length | TRUNCATED_OUTPUT，先于任何解码检查。Provider 与 candidate_parse_failed 通过请求 ID、快照 Hash 关联 | 同上 |
| 原生调用或外层 envelope 无效 | INVALID_CANDIDATE_RESPONSE，保留首因 | 同上 |
| 外层 JSON 无法解析或候选接口不合法 | CANDIDATE_PARSE_FAILURE，保留类型和原因 | 同上 |
| 必需的审计出口失败 | INFRASTRUCTURE_CENSORING，详细类别 AUDIT_PERSISTENCE_FAILURE。保留主异常及可获得的次级异常 | 关闭资源，Parent 停止 |
| 清理或步骤核对失败 | 基础设施中止，保存可获得的局部收据 | Parent 停止 |

Provider Audit 独占脱敏的 SDK 快照。EPR 只复制可序列化摘要、usage、finish_reason 与原生调用状态。双出口均无法持久化时，程序通过异常向上交付诊断。磁盘完全不可写时，无法承诺产生成功的磁盘收据。

每一个实际委托的规划请求、实际开始的受控派发和实际委托的最终请求各占一步。父收据核对 Source floor、连续绝对步号、角色、会话请求和工具支出。TaskStep 不消耗步骤，最终请求的同编号 ActionStep 只计一次。普通分支沿用编号 ActionStep。失败前已发生的工作仍计费。

Runner 分别报告 execution_completed、all_branches_verified、all_labels_binary、all_verifier_checks_passed、pairing_valid。原验证器已裁决的二元失败可以进入 Rescue/Harm。缺标签的比较返回零对、Rescue/Harm 均为 null。REPLAN 拥有独立 Restore 和 Session。工程结果的 research_dataset_eligible 为 false。

## 回放数据

`tests/fixtures/p2_d10c5/truncated_response.json` 保存 C4 SDK 快照的脱敏、白名单投影。模型 ID、截断正文、角色、finish_reason、缺失原生调用的 null 和三项 usage 源自原记录。响应 ID 改为 fixture ID，created 和 object 为 SDK 包装字段。原快照与派生响应使用独立 Hash。真实回放使用 MockTransport，不能用其历史 usage 估算紧凑请求的输入长度。C4 的历史 y=null 与已发布报告保持原样。
