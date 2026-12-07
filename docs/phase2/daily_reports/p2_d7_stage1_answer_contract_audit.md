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
