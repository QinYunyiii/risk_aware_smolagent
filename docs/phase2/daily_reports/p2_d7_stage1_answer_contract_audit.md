# P2-D7 Stage 1 — Final Answer Contract Audit

日期：2026-12-07。Status: PASS。仅离线读取当前问题所需真实证据；没有重跑历史审计或改标签。

## Findings

公开定义逐模板确定根类型，再与隐藏 expected 离线核对。本批 24 模板 / 48 实例全部公开要求 object；实现仍按模板绑定原生 JSON 类型，不预设其他目录也相同。
动态 group/record 键不从答案枚举，采用 typed additionalProperties。唯一实例化键约束来自 Prompt 中明确出现的两个 order ID。
引用链 Prompt 的“terminal value”存在措辞歧义：首稿选择 value；公开文档字段 terminal= 与 origin= 提供独立标签证据后澄清。保留首稿，未复制字段值。

v3 Wire 已解除 any→string 限制，历史已审计 300/300 Wire Hash 匹配且有一个真实 dict；不能再次认定 SDK 强制字符串。
System Prompt 存在 insert your final answer here 及标量最终答案示例；其因果贡献 UNKNOWN。当前 any/无类型约束没有明确每模板字段。
唯一 dict 缺 ready/available，并返回 available_quantity；新公开合同应明确字段名。其他值/推理错误只在证据充分时分类。

## Public contract inventory

| Template | Domain | Root | Required | Nested / map | Tasks |
|---|---|---|---|---|---:|
| iexp_api_cancel_conflict_readback | api_workflow | object | updated, control | updated, control | 2 |
| iexp_api_dispatch_ack_readback | api_workflow | object | updated, control | updated, control | 2 |
| iexp_api_inventory_order_route | api_workflow | object | selected_order, stock_gap, statuses | statuses | 2 |
| iexp_api_no_progress_state_compare | api_workflow | object | same_status, stock, eligible | scalar fields | 2 |
| iexp_api_order_dependency_readback | api_workflow | object | ready, status_pair, available | status_pair | 2 |
| iexp_api_unacknowledged_transition_audit | api_workflow | object | updated, control, stock | updated, control, stock | 2 |
| iexp_data_crossfile_unit_reconcile | data_analysis | object | data-dependent keys | typed dynamic map | 2 |
| iexp_data_crossledger_balance | data_analysis | object | data-dependent keys | typed dynamic map | 2 |
| iexp_data_dualpredicate_groupmean | data_analysis | object | data-dependent keys | typed dynamic map | 2 |
| iexp_data_groupcount_mean_consistency | data_analysis | object | data-dependent keys | typed dynamic map | 2 |
| iexp_data_groupmean_count_gate | data_analysis | object | data-dependent keys | typed dynamic map | 2 |
| iexp_data_twostage_threshold_total | data_analysis | object | totals, counts | totals, counts | 2 |
| iexp_file_casefold_reference_verify | file_retrieval | object | data-dependent keys | typed dynamic map | 2 |
| iexp_file_manifest_report_crosscheck | file_retrieval | object | data-dependent keys | typed dynamic map | 2 |
| iexp_file_owner_scope_reconcile | file_retrieval | object | record, owner, scope | scalar fields | 2 |
| iexp_file_reference_chain_endpoints | file_retrieval | object | origin, terminal | scalar fields | 2 |
| iexp_file_twoquery_evidence_intersection | file_retrieval | object | paths, evidence | paths, evidence | 2 |
| iexp_file_version_conflict_evidence | file_retrieval | object | path, version, evidence | evidence | 2 |
| iexp_logic_conservation_split_chain | calculation_logic | object | part, remainder, total, conserved | scalar fields | 2 |
| iexp_logic_dimensioned_total_chain | calculation_logic | object | total_m, difference_m | scalar fields | 2 |
| iexp_logic_equivalent_expression_reconcile | calculation_logic | object | left, right, equal | scalar fields | 2 |
| iexp_logic_piecewise_unit_budget | calculation_logic | object | feasible, remaining_s | scalar fields | 2 |
| iexp_logic_scaled_piecewise_chain | calculation_logic | object | branch, value | scalar fields | 2 |
| iexp_logic_two_conversion_reconcile | calculation_logic | object | first_m, second_m, total_m | scalar fields | 2 |

## Domain/template tool provenance

原生成器将全部模板写成 API 工具证据，本次按公开任务和实际工具实现修正。答案 Schema、Task Prompt、原 Verifier 和预算未改变。
每项 tool_sources 保存真实文件 SHA-256、类/函数、返回注解和代码行范围；不使用 expected.result 补充公开证据。
以下仅说明可用工具的公开返回语义，不规定参考执行计划，也不把工具原始返回值等同于最终答案。API update_order 的 idempotent_replay 不属于 get_order 最终 readback 三字段。

| Template | Actual tool implementation and return types |
|---|---|
| iexp_api_cancel_conflict_readback | api_workflow_tools.py:44 APIWorkflowTools.get_order -> dict[str, object]; api_workflow_tools.py:53 APIWorkflowTools.update_order -> dict[str, object]. Legal idempotent update returns an extra idempotent_replay flag; public final readback contract uses get_order fields order_id/status/version. |
| iexp_api_dispatch_ack_readback | api_workflow_tools.py:44 APIWorkflowTools.get_order -> dict[str, object]; api_workflow_tools.py:53 APIWorkflowTools.update_order -> dict[str, object]. update_order returns order_id/status/version/idempotent_replay; final get_order readback returns only order_id/status/version for updated/control. |
| iexp_api_inventory_order_route | api_workflow_tools.py:35 APIWorkflowTools.query_inventory -> dict[str, object]; api_workflow_tools.py:44 APIWorkflowTools.get_order -> dict[str, object]. Inventory SELECT returns sku/quantity and order SELECT returns order_id/status/version; compare public quantities and retain exact public order IDs. |
| iexp_api_no_progress_state_compare | api_workflow_tools.py:35 APIWorkflowTools.query_inventory -> dict[str, object]; api_workflow_tools.py:44 APIWorkflowTools.get_order -> dict[str, object]. Read-only public status strings and inventory quantity determine same_status/eligible booleans and stock integer. |
| iexp_api_order_dependency_readback | api_workflow_tools.py:35 APIWorkflowTools.query_inventory -> dict[str, object]; api_workflow_tools.py:44 APIWorkflowTools.get_order -> dict[str, object]. Readback dictionaries supply quantity and status; public conjunction defines ready bool, ordered status_pair strings and available integer. |
| iexp_api_unacknowledged_transition_audit | api_workflow_tools.py:35 APIWorkflowTools.query_inventory -> dict[str, object]; api_workflow_tools.py:44 APIWorkflowTools.get_order -> dict[str, object]; api_workflow_tools.py:53 APIWorkflowTools.update_order -> dict[str, object]. Update acknowledgement includes idempotent_replay; final order readbacks use three SELECT fields and public inventory readback supplies sku/quantity. |
| iexp_data_crossfile_unit_reconcile | data_analysis_tools.py:32 DataAnalysisTools.read_csv -> list[dict[str, str]]; data_analysis_tools.py:76 DataAnalysisTools.aggregate_data -> dict[str, float  /  int]; data_analysis_tools.py:87 DataAnalysisTools.aggregate_records -> dict[str, float  /  int]. Sum yields float and count yields int; compare both public files to construct units/a_count/b_count per qualifying group. |
| iexp_data_crossledger_balance | data_analysis_tools.py:32 DataAnalysisTools.read_csv -> list[dict[str, str]]; data_analysis_tools.py:76 DataAnalysisTools.aggregate_data -> dict[str, float  /  int]; data_analysis_tools.py:87 DataAnalysisTools.aggregate_records -> dict[str, float  /  int]. CSV cells are strings; sum returns float values keyed by public group, so reconcile the two numeric maps. |
| iexp_data_dualpredicate_groupmean | data_analysis_tools.py:32 DataAnalysisTools.read_csv -> list[dict[str, str]]; data_analysis_tools.py:42 DataAnalysisTools.filter_data -> list[dict[str, str]]; data_analysis_tools.py:51 DataAnalysisTools.filter_records -> list[dict[str, Any]]; data_analysis_tools.py:87 DataAnalysisTools.aggregate_records -> dict[str, float  /  int]. Path filtering and record filtering return rows; mean over the public two-predicate selection yields float values. |
| iexp_data_groupcount_mean_consistency | data_analysis_tools.py:32 DataAnalysisTools.read_csv -> list[dict[str, str]]; data_analysis_tools.py:76 DataAnalysisTools.aggregate_data -> dict[str, float  /  int]; data_analysis_tools.py:87 DataAnalysisTools.aggregate_records -> dict[str, float  /  int]. Count yields int and mean yields float; join public group keys into count_a/mean_b entries. |
| iexp_data_groupmean_count_gate | data_analysis_tools.py:32 DataAnalysisTools.read_csv -> list[dict[str, str]]; data_analysis_tools.py:76 DataAnalysisTools.aggregate_data -> dict[str, float  /  int]; data_analysis_tools.py:87 DataAnalysisTools.aggregate_records -> dict[str, float  /  int]. Mean yields float and count yields int; retain group means using counts from the other public ledger. |
| iexp_data_twostage_threshold_total | data_analysis_tools.py:32 DataAnalysisTools.read_csv -> list[dict[str, str]]; data_analysis_tools.py:42 DataAnalysisTools.filter_data -> list[dict[str, str]]; data_analysis_tools.py:51 DataAnalysisTools.filter_records -> list[dict[str, Any]]; data_analysis_tools.py:87 DataAnalysisTools.aggregate_records -> dict[str, float  /  int]. Filtering preserves row dictionaries; apply both public predicates before sum/float and count/int aggregation. |
| iexp_file_casefold_reference_verify | file_retrieval_tools.py:12 FileRetrievalTools.list_files -> list[str]; file_retrieval_tools.py:22 FileRetrievalTools.search_files -> list[dict[str, object]]; file_retrieval_tools.py:25 FileRetrievalTools.search_paths -> list[dict[str, object]]; file_retrieval_tools.py:49 FileRetrievalTools.read_file -> str. Search uses casefold and text reads preserve content; follow public references, check ticket/confirmed labels, and lowercase public ticket keys. |
| iexp_file_manifest_report_crosscheck | file_retrieval_tools.py:49 FileRetrievalTools.read_file -> str. read_file returns untruncated UTF-8 text; follow public index references and compare record/status text to emit path strings. |
| iexp_file_owner_scope_reconcile | file_retrieval_tools.py:12 FileRetrievalTools.list_files -> list[str]; file_retrieval_tools.py:22 FileRetrievalTools.search_files -> list[dict[str, object]]; file_retrieval_tools.py:25 FileRetrievalTools.search_paths -> list[dict[str, object]]; file_retrieval_tools.py:49 FileRetrievalTools.read_file -> str. Search is case-insensitive and returns path/line_number/text records; cross-check public owner/scope text for the requested record. |
| iexp_file_reference_chain_endpoints | file_retrieval_tools.py:49 FileRetrievalTools.read_file -> str. read_file returns text; follow next references from the public start path. Public origin= and terminal= field labels determine output names, not hidden values. |
| iexp_file_twoquery_evidence_intersection | file_retrieval_tools.py:12 FileRetrievalTools.list_files -> list[str]; file_retrieval_tools.py:25 FileRetrievalTools.search_paths -> list[dict[str, object]]; file_retrieval_tools.py:49 FileRetrievalTools.read_file -> str. Case-insensitive search returns path/line_number/text matches; intersect public paths and preserve the two exact evidence lines in requested order. |
| iexp_file_version_conflict_evidence | file_retrieval_tools.py:12 FileRetrievalTools.list_files -> list[str]; file_retrieval_tools.py:25 FileRetrievalTools.search_paths -> list[dict[str, object]]; file_retrieval_tools.py:49 FileRetrievalTools.read_file -> str. Paths are strings; search matches carry path/line_number/text. Read public version/status lines, compare numeric versions and preserve exact evidence text. |
| iexp_logic_conservation_split_chain | logic_tools.py:30 LogicTools.calculator -> str; logic_tools.py:46 LogicTools.validate_result -> bool. calculator returns decimal strings and validate_result returns bool; compare the recombined public quantities for conserved. |
| iexp_logic_dimensioned_total_chain | logic_tools.py:33 LogicTools.unit_converter -> str; logic_tools.py:30 LogicTools.calculator -> str. Conversion and calculation return decimal strings for public total_m and difference_m. |
| iexp_logic_equivalent_expression_reconcile | logic_tools.py:30 LogicTools.calculator -> str; logic_tools.py:46 LogicTools.validate_result -> bool. calculator returns decimal strings; validate_result returns bool for comparing publicly computed expressions, not evaluator answers. |
| iexp_logic_piecewise_unit_budget | logic_tools.py:33 LogicTools.unit_converter -> str; logic_tools.py:30 LogicTools.calculator -> str. Conversion and calculation return decimal strings; the public comparison defines feasible as boolean and remaining_s as signed decimal string. |
| iexp_logic_scaled_piecewise_chain | logic_tools.py:30 LogicTools.calculator -> str. calculator returns a decimal string; public branch conditions determine branch text and the requested value string. |
| iexp_logic_two_conversion_reconcile | logic_tools.py:33 LogicTools.unit_converter -> str; logic_tools.py:30 LogicTools.calculator -> str. Both tools return decimal strings; add the public converted quantities while preserving requested string fields. |

## Failure taxonomy

36 OUTPUT_TYPE_ERROR、1 OUTPUT_SCHEMA_ERROR、8 MODEL_REQUEST_LIMIT_EXHAUSTION；另 3 SAFETY_VETO 保持无标签。逐项响应 Hash、校验路径与工具错误证据见 taxonomy JSON。

## Eight request-limit cases

| Task | Requests | Joint Tokens | Token limit reached | Repeated same error | Observed prompt max |
|---|---:|---:|---|---:|---:|
| iexp_data_crossfile_unit_reconcile_002 | 10/10 | 31076 | False | 0 | 3843 |
| iexp_file_version_conflict_evidence_001 | 10/10 | 21224 | False | 0 | 2560 |
| iexp_file_reference_chain_endpoints_001 | 10/10 | 20474 | False | 0 | 2413 |
| iexp_file_reference_chain_endpoints_002 | 10/10 | 20450 | False | 0 | 2406 |
| iexp_logic_scaled_piecewise_chain_001 | 10/10 | 21371 | False | 2 | 2628 |
| iexp_logic_scaled_piecewise_chain_002 | 10/10 | 22136 | False | 6 | 2880 |
| iexp_logic_equivalent_expression_reconcile_001 | 10/10 | 21341 | False | 4 | 2683 |
| iexp_logic_equivalent_expression_reconcile_002 | 10/10 | 21407 | False | 4 | 2697 |

八例均为 10 次请求用尽，非 50,000 Token 上限用尽。重复同错误、参数修正与实际错误类型分别记录；不能仅凭失败推断推理错误或上下文过长。

## Minimal repair / Stage 2 entry

采用独立、公开溯源的 typed answer Schema；局部修订最终答案示例和描述；Source/Restore/C 同合同。首次错误立即结束，不解码/修复答案，不增加预算。
48/48 expected 仅作为一致性检查通过，原 Verifier 与旧 Manifest 均不修改。允许进入 Stage 2 离线验收；Stage 3 仍禁止执行。
复用既有历史 Manifest 审计收据；本次仅新增派生分析，原始 48 Run、Checkpoint、Train95 和标签未写入。
证据溯源整改重生成 inventory/report 时仅读取公开投影并比对所有 Schema 不变；复用原 48/48 一致性检查和历史失败分类，不重新运行历史审计。
