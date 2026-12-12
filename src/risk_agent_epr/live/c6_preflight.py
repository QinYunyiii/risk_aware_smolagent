"""C6 extension of the same two SSH commands and one strict TLS GET."""
from __future__ import annotations

import ast
import inspect
from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent_d93.preflight import ContinuationEpoch
from risk_agent_d91.preflight_time import (build_remote_program_v2, validate_packet_v2,
                                         accept_packet_v2, SeparatedIdentityVerifierV2)
from risk_agent_epr.integration.harness import scoped
from .contracts import C6, require
from .c6_remote_identity import collect_context_identity


def build_c6_program(root, *, phase, binding, challenge, prepared_snapshot=None):
    source = build_remote_program_v2(root,phase=phase,binding=binding,challenge=challenge,
                                     prepared_snapshot=prepared_snapshot)
    tree = ast.parse(source)
    launch = next(n for n in tree.body if isinstance(n,ast.Try) and any(
        isinstance(s,ast.Assign) and isinstance(s.value,ast.Call) and
        isinstance(s.value.func,ast.Name) and s.value.func.id == 'collect_document' for s in n.body))
    stamp = next(s for s in launch.body if isinstance(s,ast.Assign) and isinstance(s.value,ast.Call)
                 and isinstance(s.value.func,ast.Name) and s.value.func.id == '_d91_stamp')
    launch.body.insert(launch.body.index(stamp),ast.parse(
        "document['context_identity']=collect_context_identity(document)").body[0])
    tree.body[tree.body.index(launch):tree.body.index(launch)] = ast.parse(inspect.getsource(collect_context_identity)).body
    return ast.unparse(ast.fix_missing_locations(tree)).encode()


def validate_c6_packet(packet, *, root, binding, challenge):
    doc = scoped(validate_packet_v2,build_remote_program_v2=build_c6_program)(
        packet,root=root,binding=binding,challenge=challenge)
    require(doc.get('context_identity',{}).get('schema') == 'p2_d10c6_current_context_identity_v1',
            'C6_current_context_evidence_missing')
    return doc


def accept_c6_packet(*args, **kwargs):
    return scoped(accept_packet_v2,validate_packet_v2=validate_c6_packet)(*args,**kwargs)


def validate_current_context(document, requirements):
    current = document['context_identity']; meta = document['metadata']
    profile = requirements['context_profile']
    expected = {k:profile[k] for k in ('files','chat_template_source','chat_template_sha256','content_format')}
    expected.update(worker_id='worker-0',model_id='Qwen/Qwen3-8B',context_window=8192,
        tokenizer_class='Qwen2Tokenizer',versions={**profile['versions'],'vllm':'0.34.0'},
        worker_process_identity_sha256=meta['worker_process_identity_sha256'],pid=meta['pid'],
        process_start_ticks=str(meta['process_start_ticks']),independent_server_attestation=False)
    require(all(current.get(k) == v for k,v in expected.items()),'C6_current_worker_context_mismatch')
    require(current.get('content_format_log') and meta['vllm_version'] == '0.34.0', 'C6_current_runtime_unproved')
    require(0 < current['tokenizer_bytes_read'] <= 15881072,'C6_tokenizer_bytes_limit')
    return current


class C6IdentityEpoch(ContinuationEpoch):
    def __init__(self,*args,**kwargs):
        from .admission import SingleTaskParent
        scoped(ContinuationEpoch.__init__,ContinuationBatch=SingleTaskParent)(self,*args,**kwargs)
        self.binding.update(approved_proposal_base=self.batch.protocol.base,protocol=self.batch.protocol.grant_schema,
            context_profile_hash=canonical_hash(self.batch.manifest['identity_requirements']['context_profile']))
        self.seal = canonical_hash(self.binding)

    def execute(self,phase,task=None):
        return scoped(ContinuationEpoch.execute,ContinuationEpoch=C6IdentityEpoch,
            build_remote_program_v2=build_c6_program,accept_packet_v2=accept_c6_packet)(self,phase,task)


class C6IdentityVerifier(SeparatedIdentityVerifierV2):
    def _validate(self):
        result = scoped(SeparatedIdentityVerifierV2._validate,validate_packet_v2=validate_c6_packet)(self)
        a = validate_current_context(self.first['packet']['document'],self.requirements)
        b = validate_current_context(self.second['packet']['document'],self.requirements)
        require(a == b,'C6_current_tokenizer_changed_between_phases')
        return result

    def __init__(self,*,requirements,**kwargs):
        self.requirements = requirements
        super().__init__(**kwargs)
