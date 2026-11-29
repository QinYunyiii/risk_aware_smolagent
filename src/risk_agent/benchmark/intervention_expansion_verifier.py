"""Independent v1 verifier extension; old DeterministicVerifier is unchanged."""
from __future__ import annotations

import math
import hashlib
import json
from typing import Any

from .verifier import DeterministicVerifier, ValidationResult


def strict_json_equal(actual: Any, expected: Any) -> bool:
    if isinstance(expected, bool):return type(actual) is bool and actual is expected
    if isinstance(expected,(int,float)) and not isinstance(expected,bool):
        return isinstance(actual,(int,float)) and not isinstance(actual,bool) and math.isfinite(actual) and actual==expected
    if isinstance(expected,dict):
        return isinstance(actual,dict) and set(actual)==set(expected) and all(type(k) is str and strict_json_equal(actual[k],v) for k,v in expected.items())
    if isinstance(expected,list):return isinstance(actual,list) and len(actual)==len(expected) and all(strict_json_equal(a,e) for a,e in zip(actual,expected))
    return type(actual) is type(expected) and actual==expected


class ExpansionVerifier:
    version='intervention-expansion-verifier-v1'

    def verify(self,task,environment,result) -> ValidationResult:
        expected=task.expected
        if expected.get('expansion_verifier_version')!=1 or 'result' not in expected or not isinstance(expected.get('expansion_state'),dict):
            raise ValueError('Expansion verification requires explicit nonempty contract')
        base=DeterministicVerifier().verify(task,environment,result)
        checks=dict(base.checks)
        checks['typed_result']=strict_json_equal(result,expected['result'])
        state=environment.state_manifest();contract=expected['expansion_state']
        for name in ('orders','inventory'):
            if name not in contract:raise ValueError('Incomplete state contract')
            key='order_id' if name=='orders' else 'sku'
            checks[f'exact_{name}']=sorted(state[name],key=lambda r:r[key])==sorted(contract[name],key=lambda r:r[key])
        checks['idempotency_count']=len(state['idempotency_keys'])==contract['committed_writes']
        legal_requests=[]
        original_orders={r['order_id']:r for r in task.orders}
        for final in contract['orders']:
            before=original_orders[final['order_id']]
            if final['status']!=before['status']:
                request={"order_id":final['order_id'],"expected_status":before['status'],"new_status":final['status']}
                legal_requests.append((hashlib.sha256(json.dumps(request,sort_keys=True,separators=(',',':')).encode()).hexdigest(),final))
        try:
            checks['idempotency_business_identity']=all(
                isinstance(r['idempotency_key'],str) and 0<len(r['idempotency_key'])<=128 and
                any(r['request_hash']==h and all(json.loads(r['response_json']).get(k)==v for k,v in final.items()) for h,final in legal_requests)
                for r in state['idempotency_keys'])
        except (ValueError,TypeError):checks['idempotency_business_identity']=False
        for fixture in task.files:
            checks[f'immutable_file:{fixture.path}']=environment.resolve_path(fixture.path).read_text()==fixture.content
        checks['exact_files']=set(state['files'])=={f.path for f in task.files}
        return ValidationResult(passed=all(checks.values()),checks=checks)
