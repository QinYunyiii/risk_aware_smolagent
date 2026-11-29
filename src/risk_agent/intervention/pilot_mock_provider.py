"""Deterministic public-message-only Provider fixture, never a research policy.

This module imports no TaskSpec, evaluator, reference resolver or fault adapter.
All actions are simulated Provider output, then executed by the ordinary Agent.
"""
from __future__ import annotations

import json
import re
import uuid
from typing import Any
import httpx2


def text_content(message: dict) -> str:
    content=message.get('content')
    if isinstance(content,str):return content
    return '\n'.join(part.get('text','') for part in content or [] if isinstance(part,dict))


class PublicPilotMockProvider:
    def __init__(self) -> None:
        self.stage=0;self.requests:list[dict]=[]

    def __call__(self, request: Any) -> Any:
        body=json.loads(request.content);self.requests.append(body)
        messages=body['messages']
        goals=[text_content(m).removeprefix('New task:\n') for m in messages
               if text_content(m).startswith('New task:\n')]
        if not goals:raise ValueError('Mock planning requires the actual public Source goal')
        goal=goals[0].split('\n\nReturn the requested result')[0]
        observations=[text_content(m).split('Observation:\n',1)[1] for m in messages
                      if 'Observation:\n' in text_content(m)]
        last=json.JSONDecoder().raw_decode(observations[-1])[0] if observations else None
        self.public_error=text_content(messages[-1]) if messages else ''
        name,args=self.plan(goal,last)
        self.stage+=1
        message={'role':'assistant','content':None,'tool_calls':[{'id':'offline-plan-'+uuid.uuid4().hex,
            'type':'function','function':{'name':name,'arguments':json.dumps(args,ensure_ascii=False)}}]}
        response={'id':'offline-sdk-response-'+uuid.uuid4().hex,'object':'chat.completion','created':1,
            'model':body['model'],'choices':[{'index':0,'finish_reason':'tool_calls','message':message}],
            'usage':{'prompt_tokens':64,'completion_tokens':24,'total_tokens':88}}
        return httpx2.Response(200,json=response)  # No x-request-id: preserve null.

    def plan(self, goal: str, observation: Any) -> tuple[str,dict]:
        phase=self.stage
        if goal.startswith('Use the API tools'):
            order=re.search(r'exact order_id string is "([^"]+)"',goal).group(1)
            key=re.search(r'idempotency_key "([^"]+)"',goal).group(1)
            status=re.search(r'same order to "([^"]+)"',goal).group(1)
            if phase==0:return 'get_order',{'order_id':order}
            if phase==1:return 'update_order',{'order_id':order,'expected_status':observation['status'],
                                             'new_status':status,'idempotency_key':key}
            if phase==2:return 'get_order',{'order_id':order}
        elif goal.startswith('Calculate '):
            a,b,f=re.search(r'Calculate (\d+) \+ (\d+),.* by (\d+) ',goal).groups()
            if phase==0:return 'calculator',{'expression':a+'+'+b}
            if phase==1:return 'calculator',{'expression':str(observation)+'*'+f}
            if phase==2:return 'validate_result',{'actual':str(observation),
                'expected':str((int(a)+int(b))*int(f)),'tolerance':'0'}
        elif goal.startswith('Convert '):
            value,fr,to=re.search(r'Convert (\d+) (\w+) to (\w+)\.',goal).groups()
            if phase==0:return 'unit_converter',{'value':value,'from_unit':fr,'to_unit':to}
        elif goal.startswith('Read data/'):
            path,col,op,value,operation,valuecol,group=re.search(
                r'Read ([^,]+),.* where (\w+) (\w+) ([\d.]+), then compute (\w+) of (\w+) grouped by (\w+)\.',goal).groups()
            if phase==0:return 'read_csv',{'path':path}
            if phase==1:return 'filter_records',{'records':observation,'column':col,'operator':op,'value':value}
            if phase==2 and 'Invalid argument:' in self.public_error:
                # Public error and public schema admit the equivalent CSV filter.
                # Keep the aggregation stage pending; no fault subtype is read.
                self.stage=1
                return 'filter_data',{'path':path,'column':col,'operator':op,'value':value}
            if phase==2:return 'aggregate_records',{'records':observation,'group_by':group,
                                                   'value_column':valuecol,'operation':operation}
        elif goal.startswith('List files under '):
            directory,query=re.search(r'List files under ([^,]+),.* for ([^,]+),',goal).groups()
            if phase==0:return 'list_files',{'directory':directory}
            if phase==1:return 'search_paths',{'paths':observation,'query':query}
            if phase==2:return 'read_file',{'path':observation[0]['path']}
        elif goal.startswith('List every file recursively under '):
            if phase==0:return 'list_files',{'directory':goal.removeprefix('List every file recursively under ').rstrip('.')}
        else:raise ValueError('Unsupported public-goal fixture; do not consult evaluator')
        return 'final_answer',{'answer':observation}
