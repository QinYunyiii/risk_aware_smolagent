# P2-D10-C5 离线补修设计

本轮基线为 `57dbb7924035003111d918daa13f422c1cf27310`。C4 真实数据与已发布 C5 审计作为历史证据保存。本设计对应 2026-12-11 获准的离线补修。

## 测试总账

测试分为三个独立执行单元，各自保存完整 node ID 清单、JUnit 和运行收据。

| 单元 | 范围 | 数量约束 |
|---|---|---|
| main | 上轮主套件，包含原 C4 范围及已发布的 C5 回归 | 481 |
| provider | Provider Response Audit 独立回归 | 16 |
| new | 补修新增的组合故障、复杂 Evidence 和验收器测试 | 按运行前冻结的清单精确核对 |

`run_p2_d10c5_offline_tests.py freeze` 仅收集测试。它核对 main/provider 与初始基线 node ID 完全相等，并冻结代码、测试、配置、Schema、fixture 和新增 node ID 的 Hash。`run` 每次只执行一个单元，并检查运行前后代码快照一致。每次尝试使用新目录，旧失败记录继续保留。

new 单元读取 main 已生成的七场景收据，进行实际材料校验和隔离副本篡改测试。new 收据额外绑定 main 收据 Hash。三个单元具有独立 JUnit，汇总报告逐份引用。验收器检查 testcase 集合、suite 统计、总数、failures/errors/skipped、JUnit Hash 和冻结代码绑定。缺材料或任意不一致使整体 BLOCKED。

七场景摘要关联实际请求记录、Provider/Parsing Audit、阶段收据、步骤和最终 Memory、资源释放、Checkpoint 绑定、配额及进程内 MockTransport 记录。验收器重算关键计数与配对。预期失败场景的运行 Gate 为 BLOCKED，其对应 pytest 用例应成功通过。

## 异常与收尾

沿用 `CandidateAuditFailure` 保存首因、异常链、带阶段的次级异常及操作结果。原 `primary` 和 `audit_errors` 字段继续可用。收尾通过该载体的逐项 attempt 执行。

`run_epr` 保护客户端关闭、释放收据、预算收据、可观察成本、Checkpoint 清单和最终产物写入。初始清单获取失败也进入正常资源释放路径。`result.json` 无法写入时，异常载体继续向父级传递已有诊断。

`executor.dispatch` 和 `final_answer` 共享动作收尾函数，分别尝试 stream 关闭、步骤终结、Memory 追加、Agent capture 和 runtime Memory 更新。步骤终结或追加失败时，依赖该步骤的快照标为不可用。独立资源释放继续执行。

每个组合保留执行首因。成功执行后的首个收尾故障成为首因。关键收尾失败统一导致基础设施删失、y=null，并停止父级后续派发。可用的未知预算保留保护性预留，收据不可用具有显式标志。真实的最终工具输出可以保存在私有状态中，完整性失败时研究标签仍为 null。

## Evidence 投影

规划输入使用 `epr-planning-v3`。每个公开操作保留调用身份、来源、source Hash、步号、顺序、工具、错误标志和文件版本。首份结果完整保留，重复结果通过 result_ref 复用。重复 records 参数可通过 records_ref 复用前序结果，附带原参数 Hash。

Evidence current 保持原摘要，另有 evidence_payload_refs 映射到实际公开结果。相同数据来自多个文件时，可复用其值表示，data_owner、source_event_ref、revision、status、依赖、作用域和锁定资格仍分别保存。记录内部同名的业务字段按原值保留。

`expand_projection` 只解析协议规定的引用位置，拒绝悬空、自引用、错误 Hash、重复事件和不明确结果。构造投影时即做完整往返核对，恢复的参数、结果和每项 Evidence 载荷必须与原账本 canonical 表示一致。数组顺序、重复值、字符串、布尔值、空值和数值类型均受检查。当前证据状态和义务快照仍由原账本产生。

## 步骤与最终回答

一次实际委托的规划请求计一步，每个实际开始的受控动作计一步，最终请求计一步。最终工具成功派发后，Final Answer ActionStep 必须与最终请求事件同编号、唯一、标记为最终回答，且记录实际 final_answer 调用。Native 和 Parent 都核对这一关系。截断计已委托的一步，发送前阻断计零新增请求步。计量损坏保存原值和独立观测后中止结算。

## Tokenizer 身份与窗口

C4 的来源是经审计的历史 SSH 身份观测，`independent_server_attestation=false`。它没有独立 Server Attestation 签名。历史身份可用于对应环境的离线校准，未来真实 Gate 需要重新进行当时 Worker 的身份预检。

Tokenizer profile 必须与锚定 C4 原始 Manifest 的 worker-0 历史身份字段一致。CLI 可提供 bundle/profile 路径和可选的传输 Hash，匹配自填 Hash 无法建立身份。加载器核对 tokenizer.json、tokenizer_config.json、生效模板来源及模板 Hash、content_format，以及 Transformers、Tokenizers 和 Jinja2 版本。

模板可来自配置中的已核验字段，也可来自已核验的独立文件。校准覆盖 Source、EPR 和两条普通分支的全部 12 个请求，逐条精确匹配 Provider Prompt usage。请求完整渲染包括全部工具及 Candidate Schema、角色转换、生成前缀和 enable_thinking=false。

现存 C4 身份观测没有记录完整 tokenizer_identity。因此，本轮真实身份与真实窗口验收保持 BLOCKED。当前规则拒绝用自填 profile 补出这份历史证据。未来若取得另外经过核验的历史离线材料，需要审查其来源与绑定后扩展可信输入。本轮不采集远端身份或安装渲染依赖。

窗口预算继续使用 8,192 总窗口、1,024 输出预留和 512 安全余量。实际 Prompt 上限初值为 6,656，已证实的额外渲染开销必须容纳在该上限内。候选和最终请求都接受完整请求预算检查。真实计数缺失时保存 null，合成计数仅用于工程边界测试。

## 最终裁决

只有工程测试、七场景、证据 Hash、异常与步骤完整性、Evidence 往返、历史保护、可信 Tokenizer 身份、全部 12 请求校准和完整窗口检查同时通过，才能签发 `C5_OFFLINE_REPAIR_PASS_AWAITING_NEW_LIVE_AUTHORIZATION`。工程单元通过而身份或窗口未通过时，整体为 BLOCKED。研究数据资格继续为 false。
