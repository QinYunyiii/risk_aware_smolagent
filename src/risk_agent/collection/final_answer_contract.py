"""Instance-local typed final answers; invalid output stops without a repair turn."""
from copy import deepcopy
from dataclasses import dataclass
import inspect,json,re,types
from importlib.resources import files
from typing import Any
import yaml
from smolagents.default_tools import FinalAnswerTool
from smolagents.models import get_tool_json_schema
from smolagents.agents import AgentToolExecutionError
from smolagents.memory import ToolCall
from .answer_contracts import BoundAnswerContract,PROFILE,validate_answer


class ContractFinalAnswerTool(FinalAnswerTool):
    def __init__(self, contract: BoundAnswerContract):
        super().__init__()
        self.inputs={'answer':{**contract.schema,'description':'Return the requested native JSON value matching this schema; do not encode a compound-value contract as a string.'}}
        self.description='Finish the task once with the exact public answer contract. No Markdown or extra text.'


def typed_wire_tools(tools,contract):
    output=[];count=0
    for tool in tools:
        schema=deepcopy(get_tool_json_schema(tool))
        if tool.name=='final_answer':
            count+=1
            public={k:v for k,v in tool.inputs['answer'].items() if k!='description'}
            if public!=contract.schema:raise ValueError('public_answer_contract_changed')
            schema['function']['parameters']['additionalProperties']=False
            actual={k:v for k,v in schema['function']['parameters']['properties']['answer'].items() if k!='description'}
            if actual!=contract.schema:raise ValueError('sdk_answer_contract_changed')
        output.append(schema)
    if count!=1:raise ValueError('one_final_answer_tool_required')
    return output


def install_typed_wire(model,contract):
    original=model._prepare_completion_kwargs;signature=inspect.signature(original)
    def prepare(this,*args,**kwargs):
        bound=signature.bind(*args,**kwargs).arguments;tools=bound.get('tools_to_call_from')
        body=original(*args,**kwargs)
        if tools:
            if body.get('tools')!=[get_tool_json_schema(t) for t in tools]:raise ValueError('sdk_tools_override')
            body['tools']=typed_wire_tools(tools,contract)
        return body
    method=types.MethodType(prepare,model)
    model._prepare_completion_kwargs=method;model._d7_wire_method=method
    return model


def prompt_templates(contract):
    prompts=yaml.safe_load(files('smolagents.prompts').joinpath('toolcalling_agent.yaml').read_text())
    text=prompts['system_prompt']
    pattern=r'Action:\s*\{\s*"name":\s*"final_answer",\s*"arguments":\s*(?:\{[^{}]*\}|"(?:[^"\\]|\\.)*")\s*\}'
    text,count=re.subn(pattern,'Finish using the final_answer contract for the current task.',text)
    if count!=4:raise ValueError('unknown_upstream_final_answer_examples')
    text=text.replace('So your final output should look like this:','The current task answer contract is authoritative:')
    text+='\n\nFINAL ANSWER CONTRACT '+PROFILE+'\n'
    text+='Call final_answer once. Put a native '+str(contract.schema['type'])+' under answer. '
    text+='When the schema requires an object/array, do not JSON-encode it as a string. No Markdown, no extra fields or explanatory text. '
    text+='Tool observations may be text; the final answer must match the following JSON Schema.\n'
    text+=json.dumps(contract.schema,sort_keys=True,ensure_ascii=False)
    prompts['system_prompt']=text
    return prompts


@dataclass
class AnswerStop:
    rejected: bool=False
    final_seen: bool=False
    candidate: Any=None
    candidate_present: bool=False
    errors: tuple=()


def bind_answer_guard(agent,model,contract,stop: AnswerStop,should_stop=None):
    process=agent.process_tool_calls
    def guarded(this,message,memory_step):
        calls=message.tool_calls or []
        final=[c for c in calls if c.function.name=='final_answer']
        if final:
            arguments=final[0].function.arguments
            envelope=isinstance(arguments,dict) and set(arguments)=={'answer'} and len(calls)==1
            candidate=arguments.get('answer') if isinstance(arguments,dict) else None
            stop.final_seen=True;stop.candidate=candidate
            stop.candidate_present=isinstance(arguments,dict) and 'answer' in arguments
            verdict=validate_answer(candidate,contract.schema)
            if not envelope or not verdict.valid:
                stop.rejected=True;stop.candidate=candidate
                stop.candidate_present=isinstance(arguments,dict) and 'answer' in arguments
                stop.errors=verdict.errors if envelope else ({'path':[],'code':'invalid_final_call_envelope'},)
                memory_step.tool_calls=[ToolCall(name=c.function.name,arguments=c.function.arguments,id=c.id) for c in calls]
                model.record_parsing_outcome(message,parsing_status='success',reason='answer_contract_rejected_before_execution')
                raise AgentToolExecutionError('D7 final answer contract rejected; no correction turn allowed',this.logger)
        yield from process(message,memory_step)
    agent.process_tool_calls=types.MethodType(guarded,agent)
    for name in ('run','resume'):
        original=getattr(agent,name)
        def stream(*args,_original=original,**kwargs):
            if kwargs.get('stream') is not True:raise ValueError('d7_requires_stream_consumption')
            events=_original(*args,**kwargs)
            try:
                for event in events:
                    yield event
                    if stop.rejected or (should_stop is not None and should_stop()):break
            finally:events.close()
        setattr(agent,name,stream)


def wire_for_domain(domain,contract):
    """Public descriptor rendering; no environment reset, tools or model send."""
    from types import SimpleNamespace
    from risk_agent.collection.benchmark_tools import TOOL_DEFINITIONS,DOMAIN_TOOL_NAMES
    tools=[SimpleNamespace(name=n,description=TOOL_DEFINITIONS[n].description,inputs=TOOL_DEFINITIONS[n].inputs)
           for n in DOMAIN_TOOL_NAMES[domain]]
    return typed_wire_tools([*tools,ContractFinalAnswerTool(contract)],contract)
