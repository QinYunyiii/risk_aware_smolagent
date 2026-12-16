"""Assemble the public JSON result only from this branch's new aggregate outputs."""


def assemble(goal: str, outputs: list[tuple[str, dict]]) -> dict:
    values = dict(outputs)
    if len(values) != len(outputs) or any(type(v) is not dict for v in values.values()):
        raise ValueError("duplicate or non-object aggregate")
    if "mean value" in goal and set(values) == {"mean"}:
        return values["mean"]
    if "totals and counts" in goal and set(values) == {"sum", "row_count"}:
        return dict(totals=values["sum"], counts=values["row_count"])
    raise ValueError("unknown public answer form or missing metric")
