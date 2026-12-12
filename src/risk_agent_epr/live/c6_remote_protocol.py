"""Small stdlib-only protocol shared with the frozen SSH CPU program."""
from __future__ import annotations

import hashlib
import json

PROTOCOL = 'p2_d10c6_remote_cpu_jsonl_v1'
RENDERER_VERSION = 'c6-remote-cpu-r1'
REQUEST_BYTES = 2*1024*1024
RESPONSE_BYTES = 64*1024
RPC_SECONDS = 5
STARTUP_SECONDS = 150
MEASUREMENT_LIMIT = 38
LIVE_LIMIT = 21
CALIBRATION_LIMIT = 17


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()


def wire_hash(wire):
    # Preserve nested tool declaration order, exactly as C5 render_hash does.
    return hashlib.sha256(json.dumps([wire[k] for k in ('messages','tools','tool_choice','model',
        'max_tokens','chat_template_kwargs')],ensure_ascii=False,separators=(',',':')).encode()).hexdigest()


def encode_frame(value):
    return json.dumps(value,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()+b'\n'


def decode_frame(raw,limit=RESPONSE_BYTES):
    if not isinstance(raw,bytes) or len(raw) > limit or not raw.endswith(b'\n'):
        raise ValueError('remote_frame_incomplete_or_oversized')
    def unique(pairs):
        result = {}
        for key,value in pairs:
            if key in result:
                raise ValueError('remote_duplicate_JSON_key')
            result[key] = value
        return result
    def invalid(value):
        raise ValueError('remote_nonfinite_JSON')
    value = json.loads(raw,object_pairs_hook=unique,parse_constant=invalid)
    if type(value) is not dict:
        raise ValueError('remote_frame_object_required')
    return value


def identity_projection(spec):
    return {k:spec[k] for k in ('worker_id','model_id','files','versions','python_version',
        'tokenizer_class','chat_template_source','chat_template_sha256','content_format','context_window')}


def validate_measurement(response,request,identity):
    expected = dict(protocol=PROTOCOL,type='measurement',session_id=request['session_id'],
        request_id=request['request_id'],sequence=request['sequence'],wire_hash=wire_hash(request['wire']),
        measurement_status='PASS',renderer_version=RENDERER_VERSION,
        **{k:identity[k] for k in ('tokenizer_identity_hash','worker_process_identity_sha256',
            'chat_template_sha256','content_format','context_window','versions','python_version',
            'renderer_program_sha256','meter_process_identity_sha256')})
    if (set(response) != set(expected)|{'prompt_tokens','token_ids_sha256','rendered_utf8_sha256','cpu_ns'} or
            any(response.get(k) != v for k,v in expected.items()) or
            type(response['prompt_tokens']) is not int or response['prompt_tokens'] < 0 or
            type(response['cpu_ns']) is not int or response['cpu_ns'] < 0 or
            any(type(response[k]) is not str or len(response[k]) != 64 or
                any(c not in '0123456789abcdef' for c in response[k])
                for k in ('token_ids_sha256','rendered_utf8_sha256'))):
        raise ValueError('remote_measurement_binding_failed')
    return response
