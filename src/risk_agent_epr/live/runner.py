"""Single-task production entry. Reuse EPR and original engines, never a fallback."""
from __future__ import annotations

from dataclasses import asdict
import copy
import json
import time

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
from .admission import SingleTaskParent, open_live_parent
from .provider import SingleTaskProvider
from .preflight import SinglePreflight
from .contracts import ROLE, ORDER, require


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


class SingleTaskRunner:
    def __init__(self, parent, *, fixture_provider=None):
        require(type(parent) is SingleTaskParent and parent.offline == (fixture_provider is not None), 'runner_parent_and_transport')
        self.parent = self.batch = parent; self.root = parent.root
        self.directory = parent.output/'collection'
        self.directory.mkdir(mode=0o700, exist_ok=False)
        self.results, self.sources, self.retained, self.clients = [], [], [], []
        self.fixture_provider = fixture_provider
        self.branch_engine = engine.ModelBackedInterventionRunner(root=self.root, output_directory=self.directory/'branches')
        engine.write_json(self.directory/'task_private.json', task_to_dict(parent.task))
        engine.write_json(self.directory/'fault_private.json', parent.fault)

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
            kwargs['experiment_id'] = 'p2_d10c4_single_task'
            return CheckpointIdentityV2(**kwargs)
        method = harness.scoped(D9Runner.source,
            PublicSampler=lambda: FirstPublicBoundary(self), CheckpointIdentityV2=identity)
        checkpoint = method(self, self.parent.binding)
        self.sources = [{**row, 'evidence_role':ROLE if self.parent.offline else 'live_d10c_single_task_engineering',
                         'synthetic_fixture':self.parent.offline} for row in self.sources]
        if checkpoint is not None:
            # Use the exact Input object the trusted parent sealed.
            checkpoint = self.parent.checkpoint
        return checkpoint

    def branch(self, action):
        parent = self.parent; parent.begin_phase(action)
        adapter = self.adapter(parent.binding, action)
        lease = adapter.acquire(); state_box = {}
        before = parent.cp_inventory
        try:
            if action == 'EPR':
                def restore(checkpoint, contract, client, directory, root):
                    method = harness.scoped(harness.restore_branch, admit_offline=adapter.require_owned_client,
                        typed_builder=lambda contract, started: self.builder(adapter, bind_recorder=True))
                    state = method(checkpoint, contract, client, directory, root)
                    state_box['state'] = state
                    return state
                class RegisteredGenerator(epr_engine.PlanGenerator):
                    def generate(generator, **kwargs):
                        adapter.register_context(kwargs['context'], state_box['state'])
                        return super().generate(**kwargs)
                method = harness.scoped(epr_engine.run_epr, admit_offline=adapter.require_owned_client,
                    restore_branch=restore, PlanGenerator=RegisteredGenerator)
                result = method(root=self.root, directory=self.directory/'EPR', checkpoint=parent.checkpoint,
                    contract=parent.contract, client=lease.model)
                state = result.pop('_retained', state_box.get('state'))
                self.retained.append(state)
                agent, runtime = state.agent, state.runtime
                result['evidence_role'] = ROLE if parent.offline else 'live_d10c_single_task_engineering'
                result['real_qwen_calls'] = 0 if parent.offline else len(adapter.wire_records)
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
            cost = parent.finish_phase(runtime, agent, source_floor=floor, cleanup=lease.receipt())['cost']
            result.update(cost=cost, source_counted_again=False, research_dataset_eligible=False,
                          paired_budget_hash=parent.pair['paired_budget_hash'])
            self.results.append(result)
            engine.write_json(self.directory/(action+'_result.json'), result)
            return result
        except BaseException:
            parent.abort(); raise
        finally:
            lease.close()
            if lease.receipt()['cleanup_errors']: parent.abort()

    def run(self):
        checkpoint = self.source()
        if checkpoint is None:
            self.parent.close(no_checkpoint=True)
            return dict(status='NO_ELIGIBLE_CHECKPOINT', sources=self.sources, branches=[], research_dataset_eligible=False)
        for action in ORDER: self.branch(action)
        require(len({r['workspace'] for r in self.results}) == 3
            and len({r['sqlite_inode'] for r in self.results}) == 3, 'branch_workspace_or_SQLite_shared')
        adapters=self.clients[1:]
        require(len(adapters)==3 and all(len({id(value(a)) for a in adapters})==3 for value in (
            lambda a:a._agent, lambda a:a._recorder, lambda a:a._recorder.live_runtime,
            lambda a:a._recorder.live_runtime.budget, lambda a:a.models[0], lambda a:a.models[0].client,
            lambda a:a.session)), 'branch_mutable_object_or_session_shared')
        self.parent.close()
        return dict(status='PAIRED_SINGLE_TASK_COMPLETE', sources=self.sources, branches=self.results,
                    research_dataset_eligible=False)


def execute_live(*, root, grant_bytes, confirmation_witness):
    """Only a trusted interactive host can supply the independently witnessed event.

    No task/worker/action/budget/model/output CLI overrides, retries or defaults.
    """
    parent = open_live_parent(root=root, grant_bytes=grant_bytes, confirmation_witness=confirmation_witness)
    result = dict(status='BLOCKED', research_dataset_eligible=False)
    try:
        preflight = SinglePreflight(parent, parent.output/'preflight')
        proof = preflight(parent.binding); parent.accept_preflight(preflight, proof)
        result = SingleTaskRunner(parent).run()
        return result
    except BaseException as exc:
        parent.abort(); result['exception_chain'] = engine.exception_chain(exc)
        raise
    finally:
        engine.write_json(parent.output/'final_result.json', result)
        engine.publish_manifest(parent.output)
