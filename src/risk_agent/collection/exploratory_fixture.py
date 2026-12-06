"""Public-input engineering fixture, never a Qwen result or research planner.

Only goal strings, public schemas and the received public messages are available
to the handler. It deliberately does not solve tasks; verification failures are
useful engineering outcomes. No expected answers, reference steps or fault state.
"""
from __future__ import annotations
import json
import re
import httpx2


class PublicTrajectoryFixture:
    def __init__(self):
        self.calls: list[dict] = []
        self.index: dict[str,int] = {}

    def transport(self, goal: str, worker: str, task_id: str) -> httpx2.MockTransport:
        def handle(request):
            body = json.loads(request.content)
            i = self.index.get(task_id,0)
            self.index[task_id] = i+1
            names = {t['function']['name'] for t in body['tools']}
            if 'read_csv' in names:
                paths = list(dict.fromkeys(re.findall(r'data/[a-z]+\.csv',goal))) or ['data/a.csv']
                script = [('read_csv',{'path':p}) for p in paths]
                script += [('read_csv',{'path':paths[0]})]*3
            elif 'read_file' in names:
                script = [('list_files',{'directory':'docs'}),
                    ('search_files',{'directory':'docs','query':'ALPHA'}),
                    ('read_file',{'path':(re.findall(r'docs/[\w.]+',goal) or ['docs/index.txt'])[0]}),
                    ('list_files',{'directory':'docs'})]
            elif 'calculator' in names:
                script = [('calculator',{'expression':'1+1'}),('unit_converter',{'value':'1','from_unit':'km','to_unit':'m'}),
                    ('calculator',{'expression':'2+2'}),('calculator',{'expression':'1+1'})]
            else:
                orders = list(dict.fromkeys(re.findall(r'order-\d+',goal)))
                skus = list(dict.fromkeys(re.findall(r'sku-[\w-]+',goal)))
                script = [('get_order',{'order_id':orders[0]})]
                move = re.search(r'Move (order-\d+) to (\w+).*last known status is (\w+)',goal)
                if move:
                    script.append(('update_order',dict(order_id=move[1],expected_status=move[3],new_status=move[2],idempotency_key='fixture-public-key')))
                elif skus:script.append(('query_inventory',{'sku':skus[0]}))
                else:script.append(('get_order',{'order_id':orders[-1]}))
                script += [('get_order',{'order_id':orders[-1]}),('get_order',{'order_id':orders[0]})]
            name,args = script[i] if i < 4 else ('final_answer',{'answer':'explicit engineering fixture output'})
            self.calls.append(dict(worker=worker,body=body,tool=name,goal=goal))
            return httpx2.Response(200,json={'id':f'fixture-{len(self.calls)}','object':'chat.completion',
                'created':1800000000,'model':body['model'],
                'choices':[{'index':0,'message':{'role':'assistant','content':'','tool_calls':[
                    {'id':f'fixture-call-{len(self.calls)}','type':'function','function':{'name':name,'arguments':json.dumps(args)}}]},
                    'finish_reason':'tool_calls'}],
                'usage':{'prompt_tokens':40,'completion_tokens':10,'total_tokens':50}})
        return httpx2.MockTransport(handle)
