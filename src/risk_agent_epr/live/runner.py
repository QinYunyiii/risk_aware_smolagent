"""Single-task production entry. Reuse EPR and original engines, never a fallback."""
from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
import copy
import json
import time

from risk_agent.monitoring.provider_response_audit import sanitize_audit_value
from risk_agent.agent import AgentStateAdapter
from risk_agent.agent.agent_state_adapter import canonical_hash
from risk_agent.benchmark.task_generator import task_to_dict
from risk_agent.checkpoint import CheckpointIdentityV2
from risk_agent.intervention import model_backed_runner as engine
from risk_agent.intervention.model_backed_schema import Action
from risk_agent_d9.d9_runner import D9Runner
from risk_agent_epr.integration import branch as epr_engine, harness
from risk_agent_epr.integration.context import public_view, prefix_ledger
from risk_agent_epr.ledger import ObligationLedger
from risk_agent_epr.integration.context_budget import ContextMeter, fixture_meter
from risk_agent_epr.integration.outcomes import summarize
from risk_agent_epr.integration.recorder import CandidateAuditFailure
from .admission import SingleTaskParent, open_live_parent, open_c6_parent
from .provider import SingleTaskProvider
from .preflight import SinglePreflight
from .contracts import ROLE, ORDER, require, C4, D14, D15, D17, D18, D19, epr_phase, order_for, remote_protocol, c6_protocol, registered_protocol


class FirstPublicBoundary:
    def __init__(self, runner): self.runner, self.selected = runner, False

    def observe(self, event, history):
        if self.selected or not history or event.is_final_answer:
            return []
        runner = self.runner; p = runner.parent.active
        view = public_view(runner.parent.contract.public_task, list(p['agent'].tools.values()), runner.parent.slot)
        ledger = prefix_ledger(view, runner.parent.slot, p['agent'], p['runtime'])
        obligations = ObligationLedger(view).snapshot(ledger)
        if view.extraction_status == 'SUPPORTED_PUBLIC_FORM' and any(
                x['status'] in ('UNRESOLVED','PARTIALLY_SUPPORTED','UNKNOWN') for x in obligations):
            self.selected = True
            return ['first_public_unfinished_boundary']
        return []


class FirstPublicToolError(FirstPublicBoundary):
    """Decide once at the first settled public business tool error, before inspecting any fault."""
    def observe(self, event, history):
        from risk_agent.agent import ModelRequestRejected
        from .d15 import TRIGGER

        if self.selected or event.is_final_answer:
            return []
        if not (any(h.error_type is not None for h in history) or (event.error and event.tool_calls)):
            return []
        self.selected = True
        parent = self.runner.parent
        agent = parent.active["agent"]
        builder = public_view
        if parent.protocol is D19:
            from risk_agent_epr.integration.d19_view import view as builder
        view = builder(parent.contract.public_task, list(agent.tools.values()), parent.slot)
        ledger = prefix_ledger(view, parent.slot, agent, parent.active["runtime"])
        prior = any(e.available_at_step < event.step_number and e.metric_semantics in ("records", "filtered_records")
                    and e.status in ("TOOL_REPORTED", "PUBLIC_RELATION_CHECKED") and isinstance(e.payload, list)
                    for e in ledger.current.values())
        if not prior:
            raise ModelRequestRejected("D15_NO_PRIOR_PUBLIC_RECORDS")
        unfinished = any(o["status"] in ("UNRESOLVED", "PARTIALLY_SUPPORTED", "UNKNOWN")
                         for o in ObligationLedger(view).snapshot(ledger))
        if not unfinished or view.extraction_status != "SUPPORTED_PUBLIC_FORM":
            raise ModelRequestRejected("D15_NO_UNFINISHED_OBLIGATION")
        return [TRIGGER]


class SingleTaskRunner:
    def __init__(self, parent, *, fixture_provider=None):
        require(type(parent) is SingleTaskParent and parent.offline == (fixture_provider is not None), 'runner_parent_and_transport')
        self.parent = self.batch = parent; self.root = parent.root
        self.directory = parent.output/'collection'
        self.directory.mkdir(mode=0o700, exist_ok=False)
        self.results, self.sources, self.retained, self.clients = [], [], [], []
        self.failed_branch = None
        self.fixture_provider = fixture_provider
        self.branch_engine = engine.ModelBackedInterventionRunner(root=self.root, output_directory=self.directory/'branches')
        engine.write_json(self.directory/'task_private.json', task_to_dict(parent.task))
        engine.write_json(self.directory/'fault_private.json', parent.fault)

    def context_meter(self):
        if c6_protocol(self.parent.protocol):
            require(self.parent.context_meter is not None,'C6_dynamic_meter_required')
            return self.parent.context_meter
        if self.parent.offline:
            return fixture_meter()
        # The consumed C4 manifest has no approved local tokenizer profile.
        binding = self.parent.manifest.get("epr_context_identity")
        if binding is None:
            return ContextMeter("UNBOUND_TOKENIZER", None)
        from risk_agent_epr.integration.c4_replay import meter_from_profile
        return meter_from_profile(self.root, Path(binding["bundle"]), Path(binding["profile"]),
                                  binding["profile_sha256"])

    def adapter(self, binding, phase):
        transport = self.fixture_provider(phase) if self.fixture_provider else None
        adapter = SingleTaskProvider(parent=self.parent, phase=phase, transport=transport)
        self.clients.append(adapter)
        return adapter

    def builder(self, provider, *, source=False, bind_recorder=False):
        factory = harness.typed_builder(self.parent.contract, branch_started=provider.session.started,
                                        retained=self.retained, source=source)
        def build(**kwargs):
            kwargs['production_identity'] = provider.identity()
            agent, model = factory(**kwargs)
            self.current_stop = agent._d10c_answer_stop
            provider.bind_agent(agent, model)
            if bind_recorder: provider.bind_recorder(model)
            return agent, model
        return build

    def build(self, **kwargs):
        p = self.parent.active
        return self.builder(p['adapter'], source=p['name']=='source')(**kwargs)

    def write_features(self, *args):
        # Existing public features are not re-audited or used to select this CP.
        return None

    def source(self):
        def identity(**kwargs):
            kwargs['experiment_id'] = 'p2_d10c6_single_task' if c6_protocol(self.parent.protocol) else 'p2_d10c4_single_task'
            if remote_protocol(self.parent.protocol):
                kwargs['experiment_id'] = 'p2_'+self.parent.protocol.namespace
            return CheckpointIdentityV2(**kwargs)
        method = harness.scoped(D9Runner.source,
            PublicSampler=lambda: (FirstPublicToolError if self.parent.protocol in (D15, D17, D18, D19) else FirstPublicBoundary)(self), CheckpointIdentityV2=identity)
        checkpoint = method(self, self.parent.binding)
        self.sources = [{**row, 'evidence_role':ROLE if self.parent.offline else 'live_d10c_single_task_engineering',
                         'synthetic_fixture':self.parent.offline} for row in self.sources]
        if checkpoint is not None:
            # Use the exact Input object the trusted parent sealed.
            checkpoint = self.parent.checkpoint
        if c6_protocol(self.parent.protocol):
            from .c6_results import source_eligibility
            prefix = []
            if self.parent.checkpoint is not None:
                # The exact sealed request prefix is authoritative, not the full private state.
                from risk_agent.agent.agent_state_adapter import serialize_chat_message
                agent = self.clients[0]._agent
                prefix = [serialize_chat_message(m) for m in agent.write_memory_to_messages()]
            directory = Path(self.sources[0]['directory'])
            if self.parent.protocol in (D15, D17, D18, D19):
                from .d15 import eligibility
                self.eligibility = eligibility(directory, prefix, self.parent.pair, self.parent.fault,
                                               self.parent.grant["fault_config_hash"])
            elif self.parent.protocol is D14:
                from .d14 import eligibility
                events = json.loads((directory / "fault_events.json").read_bytes())
                self.eligibility = eligibility(events, prefix, self.parent.pair, self.parent.fault,
                                               self.parent.grant["fault_config_hash"])
            else:
                self.eligibility = source_eligibility(directory, prefix, self.parent.pair)
            engine.write_json(self.parent.output/'source_eligibility.json',self.eligibility)
            if not self.eligibility['eligible']:
                checkpoint = None
        return checkpoint

    def branch(self, action):
        parent = self.parent; parent.begin_phase(action)
        adapter = self.adapter(parent.binding, action)
        lease = adapter.acquire(); state_box = {}
        finalization = CandidateAuditFailure()
        result = None
        before = parent.cp_inventory
        try:
            if epr_phase(parent.protocol,action):
                def restore(checkpoint, contract, client, directory, root):
                    method = harness.scoped(harness.restore_branch, admit_offline=adapter.require_owned_client,
                        typed_builder=lambda contract, started: self.builder(adapter, bind_recorder=True))
                    state = method(checkpoint, contract, client, directory, root)
                    state_box['state'] = state
                    return state
                class RegisteredGenerator(adapter.planner_type):
                    def generate(generator, **kwargs):
                        adapter.register_context(kwargs['context'], state_box['state'])
                        return super().generate(**kwargs)
                method = harness.scoped(epr_engine.run_epr, admit_offline=adapter.require_owned_client,
                    restore_branch=restore, PlanGenerator=RegisteredGenerator, _epr_provenance=adapter.epr_provenance)
                if parent.protocol is D19:
                    from .d19_wire import adapt, policy_for
                    method = adapt(method,policy_for(action,parent.run_id))
                result = method(root=self.root, directory=self.directory/action, checkpoint=parent.checkpoint,
                    contract=parent.contract, client=lease.model, owned_lease=lease,
                    context_meter=self.context_meter(),before_dispatch=(lambda *_:parent.check())
                    if remote_protocol(parent.protocol) else None)
                state = result.pop('_retained', state_box.get('state'))
                self.retained.append(state)
                require(state is not None, 'EPR_restore_failed')
                agent, runtime = state.agent, state.runtime
                require(all(result[k] == v for k,v in adapter.epr_provenance().items()), 'EPR_provider_provenance')
            else:
                method = harness.scoped(self.branch_engine._run_checkpoint_engine.__func__, build_agent=self.builder(adapter))
                result = method(self.branch_engine, parent.checkpoint, Action(action), lease.model,
                                resources=lease, adapter=adapter)
                agent, _, runtime = self.retained[-1]
            require(result.get('initial_hashes') == parent.pair['six_hashes']
                and result.get('baseline_next_input_hash') == parent.pair['source_prefix_hash'], 'branch_restore_hashes')
            require(result.get('source_unchanged') and result['status'] != 'INFRASTRUCTURE_CENSORING', 'branch_integrity_or_infrastructure')
            b = result['initial_budget']; s = parent.source_runtime
            require(b['tokens_used'] == s['tokens_used'] and b['tool_calls_used'] == s['tool_calls_used']
                and result['initial_model_calls'] == s['model_calls_used'], 'restore_budget_reset')
            from risk_agent.collection.day5_gate import checkpoint_inventory
            require(checkpoint_inventory(parent.checkpoint.checkpoint_path) == before, 'checkpoint_immutability')
            lease.close()
            floor = dict(parent.source)
            # Wall has separate physical and native-runtime clocks; token/tool/
            # request/step floors are exact. Do not rewrite the snapshot clock.
            cost = parent.finish_phase(runtime, agent, source_floor=floor, cleanup=lease.receipt(),
                    epr_budget=result.get('budget') if epr_phase(parent.protocol,action) else None)['cost']
            if parent.protocol is D19 and epr_phase(parent.protocol,action):
                result.update(action=action)
            result.update(cost=cost, source_counted_again=False, research_dataset_eligible=False,
                          paired_budget_hash=parent.pair['paired_budget_hash'])
            self.results.append(result)
            engine.write_json(self.directory/(action+'_result.json'), result)
            return result
        except BaseException as exc:
            finalization.set_primary(exc)
            self.failed_branch = dict(action=action, status="INFRASTRUCTURE_CENSORING", y=None,
                reason=sanitize_audit_value(str(exc)), branch_result={k:v for k,v in (result or {}).items() if k != "_retained"})
            if hasattr(exc, "audit_errors"):
                self.failed_branch.update(primary_exception=exc.primary, audit_errors=exc.audit_errors)
            parent.abort()
            raise
        finally:
            finalization.attempt('runner.lease.close', lease.close)
            release = finalization.attempt('runner.lease.receipt', lease.receipt)
            if release is None or release['cleanup_errors'] or finalization.audit_errors:
                parent.abort()
            if finalization.audit_errors:
                self.failed_branch = dict(action=action, status='INFRASTRUCTURE_CENSORING', y=None,
                    primary_exception=finalization.primary, secondary_errors=finalization.audit_errors,
                    branch_result={k:v for k,v in (result or {}).items() if k != '_retained'})
                finalization.raise_if_failed()

    def run(self):
        checkpoint = self.source()
        if checkpoint is None:
            self.parent.close(no_checkpoint=True)
            return dict(summarize([], integrity=True), status="NO_ELIGIBLE_CHECKPOINT", sources=self.sources, branches=[])
        for action in order_for(self.parent.protocol,self.parent.manifest): self.branch(action)
        require(len({r['workspace'] for r in self.results}) == 3
            and len({r['sqlite_inode'] for r in self.results}) == 3, 'branch_workspace_or_SQLite_shared')
        adapters=self.clients[1:]
        require(len(adapters)==3 and all(len({id(value(a)) for a in adapters})==3 for value in (
            lambda a:a._agent, lambda a:a._recorder, lambda a:a._recorder.live_runtime,
            lambda a:a._recorder.live_runtime.budget, lambda a:a.models[0], lambda a:a.models[0].client,
            lambda a:a.session)), 'branch_mutable_object_or_session_shared')
        self.parent.close()
        if self.parent.protocol is D19:
            from .d19_reporting import summary
            return dict(summary(self.results),sources=self.sources,branches=self.results)
        return dict(summarize(self.results, integrity=True), sources=self.sources, branches=self.results)


def execute_live(*, root, grant_bytes, confirmation_witness, protocol=C4):
    """The trusted host supplies a terminal or locally delegated in-process witness.

    No task/worker/action/budget/model/output CLI overrides, retries or defaults.
    """
    registered_protocol(protocol)
    parent = None
    result = dict(status='BLOCKED', research_dataset_eligible=False)
    runner = None
    finalization = CandidateAuditFailure()
    try:
        if remote_protocol(protocol):
            from .c6_remote_proposal import open_remote_parent
            from functools import partial
            opener = partial(open_remote_parent, protocol=protocol)
        else:
            opener = open_c6_parent if c6_protocol(protocol) else open_live_parent
        parent = opener(root=root, grant_bytes=grant_bytes, confirmation_witness=confirmation_witness)
        preflight = SinglePreflight(parent, parent.output/'preflight')
        proof = preflight(parent.binding); parent.accept_preflight(preflight, proof)
        if protocol is D19:
            from .d19_roster import time_check
            from .c6_offline import read
            time_check(read(parent.output.parent.parent/'scope.json'), preflight=False)
        runner = SingleTaskRunner(parent)
        result = runner.run()
        return result
    except BaseException as exc:
        finalization.set_primary(exc)
        if parent is not None:
            finalization.attempt('parent.abort',parent.abort)
        if runner is not None:
            result.update(summarize(runner.results, integrity=False), sources=runner.sources,
                          branches=runner.results, failed_branch=runner.failed_branch,
                          failed_phase=parent.active['name'] if parent.active else None)
        result['exception_chain'] = sanitize_audit_value(engine.exception_chain(exc))
        raise
    finally:
        if parent is not None:
            if remote_protocol(protocol) and parent.renderer_lease is not None:
                finalization.attempt('remote_renderer.close',parent.renderer_lease.close)
                release = finalization.attempt('remote_renderer.receipt',parent.renderer_lease.receipt)
                if release is None or not release['closed'] or release['cleanup_errors']:
                    finalization.attempt('parent.abort_renderer_failure',parent.abort)
                if release is not None:
                    finalization.attempt('persist:renderer_release.json',lambda:engine.write_json(parent.output/'renderer_release.json',release))
            finalization.attempt('persist:final_result.json',lambda:engine.write_json(parent.output/'final_result.json',result))
            if c6_protocol(protocol):
                def accounting():
                    from .c6_audit import accounting_receipt
                    return accounting_receipt(parent,runner)
                receipt = finalization.attempt('parent.accounting',accounting)
                if receipt is not None:
                    finalization.attempt('persist:accounting.json',lambda:engine.write_json(parent.output/'accounting.json',receipt))
                    if runner is not None:
                        from .c6_results import strict_verdict
                        if protocol is D19:
                            from .d19_reporting import verdict as strict_verdict
                        verdict = strict_verdict(result,eligibility=getattr(runner,'eligibility',{}),
                            accounting_valid=receipt['valid'],isolation_valid=receipt['isolation_valid'],
                            cleanup_valid=receipt['cleanup_valid'])
                        finalization.attempt('persist:gate_verdict.json',lambda:engine.write_json(parent.output/'gate_verdict.json',verdict))
            finalization.attempt('persist:parent_manifest',lambda:engine.publish_manifest(parent.output))
            if finalization.audit_errors:
                finalization.attempt('parent.abort_after_audit',parent.abort)
                finalization.attempt('persist:parent_finalization_failure',lambda:engine.write_json(
                    parent.output.parent/(parent.run_id+'.finalization_failure.json'),dict(
                        status='BLOCKED',run_id=parent.run_id,primary_exception=finalization.primary,
                        secondary_errors=finalization.audit_errors,operations=finalization.operations,
                        authorization_reusable=False,research_dataset_eligible=False)))
            finalization.raise_if_failed()
