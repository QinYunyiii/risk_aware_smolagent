"""Single production entry; no requests precede exact code/scope admission."""
from __future__ import annotations

import json
from pathlib import Path

from risk_agent.intervention.user_confirmed_admission import _open_local_ledger
from risk_agent.intervention.model_backed_runner import write_json, publish_manifest, exception_chain
from risk_agent.intervention.live_preflight import git_head,require_clean_worktree
from risk_agent_d91.time_evidence import require
from risk_agent.intervention.live_preflight import tls_metadata
from risk_agent_d9.d9_admission import settings_for_pilot
from risk_agent_d9.d9_admission import TransientServiceFailure
from risk_agent_d9.d9_live import audit_completed
from risk_agent_d9.d9_results import summarize
from .admission import open_batch, APPROVED_BASE, APPROVED_MANIFEST
from .runner import ContinuationRunner
from .preflight import ContinuationPreflight
from .connection import check_connection


def results(batch,runner,*,status,failure):
    result=summarize(batch,runner,status=status,failure=failure)
    result.update(planned_source_attempts=28,scope='EXPLORATORY_D9_CONTINUATION28_NOT_FORMAL_TRAIN_OR_TEST',
        approved_proposal_head=APPROVED_BASE,approved_proposal_manifest_sha256=APPROVED_MANIFEST,
        historical_parent_Run=batch.proposal['parent_run_id'],historical_parent_reservation_released=False,
        maximum_source_attempts=28,initial_six_group_capacity_is_not_task_cap=True,
        cross_Run_budget=dict(parent_actual=batch.budget['actual_consumed'],parent_reserved=batch.budget['reserved_in_failed_parent'],
            original_execution_total=batch.budget['original_execution_total'],
            new_continuation_limit=batch.budget['continuation_limit']),
        time_evidence_schema='separated_identity_time_evidence_v2',shared_time_domain_all_phases=True)
    return result


def collect(batch,runner,preflight):
    for binding in batch.bindings:
        allowed,reason=batch.can_start_next()
        if not allowed:
            batch.stop_reason=reason;batch.close(allow_partial=True);break
        batch.prepare_task(binding)
        proof=preflight(binding)
        try:runner.run_task(binding,proof)
        except TransientServiceFailure:
            batch.censor_task()
            for source in runner.sources:
                path=Path(source['directory'])
                if not (path/'artifact_manifest.json').exists():publish_manifest(path)
            for row in runner.results:
                path=Path(row['directory'])
                if not (path/'d9_result.json').exists():write_json(path/'d9_result.json',row)
                if not (path/'d9_artifact_manifest.json').exists():
                    from risk_agent.collection.day5_gate import checkpoint_inventory
                    write_json(path/'d9_artifact_manifest.json',checkpoint_inventory(path))
        if batch.index%6==0:
            write_json(batch.output.parent/f'boundary_{batch.index:02}_audit.json',audit_completed(batch,runner))
    if not batch.closed:batch.close()


def execute_live(*,root,output,approved_execution_commit,confirm_new_code_binding,
                 connection_record=None,connection_sha=None,confirm_additional_connection=False):
    # No convenience retry and no legacy 48-task factory or grant is invoked.
    # The factory checks the code binding before claiming the production nonce.
    from risk_agent_d92.budget_revision import MANIFEST_PATH
    require_clean_worktree(root)
    require(confirm_new_code_binding and git_head(root)==approved_execution_commit,
            'D93_EXPLICIT_PRODUCTION_CODE_HEAD_APPROVAL_REQUIRED')
    # Environment and local listener ownership are checked before claiming a
    # production nonce. No automatic tunnel restoration or credential creation.
    tls,_=tls_metadata(settings_for_pilot(root))
    connection=check_connection(root,record_path=connection_record,record_sha=connection_sha,
                                 confirm_additional_connection=confirm_additional_connection)
    proposal=json.loads((root/MANIFEST_PATH).read_text())
    batch=open_batch(root=root,output=output/'authorization',run_id=proposal['new_run_id'],
        ledger=_open_local_ledger(),offline=False,approved_execution_commit=approved_execution_commit,
        confirm_new_code_binding=confirm_new_code_binding)
    runner=None;status='BLOCKED';failure=None
    try:
        write_json(output/'authorization_record.json',dict(reference=batch.reference,
            approved_proposal_head=APPROVED_BASE,approved_manifest_sha256=APPROVED_MANIFEST,
            execution_commit=batch.commit,run_id=batch.run_id,manifest_sha256=batch.manifest_sha,
            budget=batch.budget,budget_revision_approved=True,real_execution_authorized=True,
            production_code_binding_confirmed=True,research_dataset_eligible=False))
        write_json(output/'existing_connection.json',connection)
        runner=ContinuationRunner(batch=batch,directory=output/'collection')
        preflight=ContinuationPreflight(batch,output/'preflight')
        collect(batch,runner,preflight)
        status='CONDITIONAL PASS'
    except BaseException as exc:
        failure=exception_chain(exc);batch.abort()
    finally:
        if runner is None:
            from types import SimpleNamespace
            runner=SimpleNamespace(sources=[],results=[])
        final=results(batch,runner,status=status,failure=failure)
        write_json(output/'results.json',final);publish_manifest(output)
    print(json.dumps(dict(status=status,source_attempts=final['source_attempts'],checkpoints=final['effective_checkpoints'])))
    return final
