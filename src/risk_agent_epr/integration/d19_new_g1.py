"""New-instance G1. Compile only public populations and permitted input scopes."""


def compile_plan(packet):
    if set(packet) != {"plan_constraints","evidence","obligation_ids","source"}:
        raise ValueError("unexpected G1 inputs")
    rules = packet["plan_constraints"]
    goals = rules["populations"]
    maximal = max((g["required_scope"] for g in goals),key=len)
    if any(g["required_scope"] != maximal[:len(g["required_scope"])] for g in goals):
        raise ValueError("non-nested scope")
    nodes, keep, steps = {}, [], []
    for item in packet["evidence"]:
        scope, eid = item["source_scope"], item["evidence_id"]
        if eid in rules["permitted_inputs"] and item["data_owner"] == packet["source"] and scope == maximal[:len(scope)]:
            nodes[len(scope)] = eid
            keep.append(eid)
    if 0 not in nodes:
        nodes[0] = "S1"
        steps.append(dict(step_id="S1",operation="read_csv",source=packet["source"],expected_output_type="array"))
    for index,predicate in enumerate(maximal,1):
        if index not in nodes:
            nodes[index] = f"S{len(steps)+1}"
            steps.append(dict(step_id=nodes[index],operation="filter_records",predicates=[predicate],
                              depends_on=[nodes[index-1]],expected_output_type="array"))
    for goal in goals:
        steps.append(dict(step_id=f"S{len(steps)+1}",operation="aggregate_records",expected_output_type="object",
                          metric_semantics=goal["required_semantics"],column=goal["column"],group_by=goal["group_by"],
                          depends_on=[nodes[len(goal["required_scope"])]]))
    return dict(steps=steps,preserved_evidence_ids=keep,addressed_obligation_ids=packet["obligation_ids"])
