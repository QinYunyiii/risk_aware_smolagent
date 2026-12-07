"""Public-only answer contracts and non-coercing JSON Schema subset validation.

This module deliberately imports no saved-case evaluator, fault or reference code.
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
import json
import math
from pathlib import Path
import re
from typing import Any, Mapping

from pydantic_core import SchemaValidator, ValidationError, core_schema as cs
from risk_agent.agent.agent_state_adapter import canonical_hash

REGISTRY = 'configs/answer_contracts_v1.json'
PROFILE = 'final-answer-typed-contract-v1'


@dataclass(frozen=True)
class PublicAnswerTask:
    task_id: str
    template_id: str
    domain: str
    prompt: str
    public_field_names: tuple[str, ...] = ()

    @classmethod
    def from_document(cls, doc: Mapping[str, Any]) -> PublicAnswerTask:
        fields=tuple(sorted({m.group(1) for f in doc.get('files',[]) for m in re.finditer(r'^([A-Za-z_][A-Za-z0-9_]*)=',f['content'],re.MULTILINE)}))
        return cls(**{k:doc[k] for k in ('task_id','template_id','domain','prompt')},public_field_names=fields)


@dataclass(frozen=True)
class AnswerValidation:
    valid: bool
    errors: tuple[dict, ...]


def _numeric(value: Any, *, integer: bool = False) -> Any:
    if type(value) not in (int,float) or (type(value) is float and not math.isfinite(value)):
        raise ValueError('finite JSON number required')
    if integer and type(value) is float and not value.is_integer():
        raise ValueError('JSON integer required')
    return value


def _compile(schema: dict) -> Any:
    allowed={'type','description','properties','required','additionalProperties','items','minItems','maxItems','propertyNames'}
    if set(schema)-allowed:raise ValueError('unsupported_answer_schema_keyword')
    kind=schema.get('type')
    if isinstance(kind,list):
        if not kind or len(set(kind))!=len(kind):raise ValueError('invalid_type_union')
        return cs.union_schema([_compile({**schema,'type':t}) for t in kind])
    if kind=='object':
        properties=schema.get('properties',{});required=schema.get('required',[])
        if (not isinstance(properties,dict) or not isinstance(required,list) or len(set(required))!=len(required)
                or not set(required)<=properties.keys()):raise ValueError('invalid_object_contract')
        additional=schema.get('additionalProperties')
        if additional is not False and not isinstance(additional,dict):raise ValueError('typed_additionalProperties_required')
        fields={k:cs.typed_dict_field(_compile(v),required=k in required) for k,v in properties.items()}
        result=cs.typed_dict_schema(fields,strict=True,extra_behavior='forbid' if additional is False else 'allow',
            extras_schema=_compile(additional) if isinstance(additional,dict) else None)
        if 'propertyNames' in schema:
            spec=schema['propertyNames']
            if set(spec)!={'pattern'}:raise ValueError('unsupported_propertyNames')
            pattern=re.compile(spec['pattern'])
            def names(value):
                if any(not pattern.search(k) for k in value):raise ValueError('public_key_format_mismatch')
                return value
            result=cs.no_info_after_validator_function(names,result)
        return result
    if kind=='array':
        if 'items' not in schema:raise ValueError('array_items_required')
        return cs.list_schema(_compile(schema['items']),strict=True,min_length=schema.get('minItems'),max_length=schema.get('maxItems'))
    if kind=='string':return cs.str_schema(strict=True)
    if kind=='boolean':return cs.bool_schema(strict=True)
    if kind=='null':return cs.none_schema()
    if kind=='number':return cs.no_info_plain_validator_function(_numeric)
    if kind=='integer':return cs.no_info_plain_validator_function(lambda v:_numeric(v,integer=True))
    raise ValueError('unknown_answer_root_or_field_type')


def validate_answer(value: Any, schema: dict) -> AnswerValidation:
    """Validate without decoding, casting or returning a replacement answer."""
    validator=SchemaValidator(_compile(schema))
    try:
        validator.validate_python(value)
        # Reject non-JSON Python values even if an upstream validator accepts them.
        json.dumps(value,allow_nan=False,ensure_ascii=False).encode("utf-8")
        return AnswerValidation(True,())
    except (ValidationError,ValueError,TypeError,UnicodeError) as exc:
        if isinstance(exc,ValidationError):
            errors=tuple({'path':list(e['loc']),'code':e['type']} for e in exc.errors(include_url=False,include_context=False))
        else:errors=({'path':[],'code':'invalid_native_json'},)
        return AnswerValidation(False,errors)


@dataclass(frozen=True)
class BoundAnswerContract:
    public_task: PublicAnswerTask
    schema_json: str
    template_contract_hash: str

    @property
    def schema(self) -> dict:return json.loads(self.schema_json)

    @property
    def digest(self) -> str:
        return canonical_hash({'profile':PROFILE,'public_task':vars(self.public_task),
            'schema':self.schema,'template_contract_hash':self.template_contract_hash})


class AnswerContracts:
    def __init__(self, root: Path):
        self.document=json.loads((root/REGISTRY).read_text())
        self.digest=canonical_hash(self.document)
        self.templates=self.document['templates']
        if len(self.templates)!=24:raise ValueError('24_public_template_contracts_required')
        for entry in self.templates.values():SchemaValidator(_compile(entry['schema']))

    def bind(self, task: PublicAnswerTask) -> BoundAnswerContract:
        if canonical_hash(self.document)!=self.digest:raise ValueError('answer_registry_changed')
        if self.document['task_bindings'].get(task.task_id)!=task.template_id:raise ValueError('public_task_template_binding_changed')
        entry=self.templates[task.template_id]
        if entry.get('required_public_field_labels') and not set(entry['required_public_field_labels'])<=set(task.public_field_names):
            raise ValueError('public_field_label_evidence_missing')
        schema=deepcopy(entry['schema'])
        # The two order identifiers are explicit in the public task prompt.
        if entry.get('instance_binding')=='public_order_ids_in_statuses':
            ids=list(dict.fromkeys(re.findall(r'order-\d+',task.prompt)))
            if len(ids)!=2:raise ValueError('ambiguous_public_order_id_binding')
            schema['properties']['statuses']={'type':'object','properties':{i:{'type':'string'} for i in ids},
                'required':ids,'additionalProperties':False}
        SchemaValidator(_compile(schema))
        return BoundAnswerContract(task,json.dumps(schema,sort_keys=True),canonical_hash(entry))
