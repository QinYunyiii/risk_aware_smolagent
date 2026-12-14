"""C10 permits an explicit empty input list only for the CSV reader."""
from typing import Annotated, Literal

from pydantic import Field, TypeAdapter

from .c7_planner import (
    _AggregateData, _AggregateRecords, _FilterData, _FilterRecords, _Read, _ReadFile,
)
from .c9_planner import C9PlanGenerator


class _ReadCSV(_Read):
    operation: Literal["read_csv"]
    # Only the validation model has a default. Parsing, hashing and execution
    # still consume the original payload, including whether this key was present.
    depends_on: list[str] = Field(default_factory=list, max_length=0)


class _ListFiles(_Read):
    operation: Literal["list_files"]


class C10PlanGenerator(C9PlanGenerator):
    # Keep dependency cardinality inside the closed operation variants. The same
    # discriminated union supplies the wire schema and strict local validation.
    variant_fields = C9PlanGenerator.variant_fields | {"depends_on"}
    step_adapter = TypeAdapter(Annotated[
        _ReadCSV | _ListFiles | _ReadFile | _FilterData | _FilterRecords | _AggregateData | _AggregateRecords,
        Field(discriminator="operation")])
