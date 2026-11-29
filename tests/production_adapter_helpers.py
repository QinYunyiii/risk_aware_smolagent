from dataclasses import replace
from pathlib import Path
import copy
import shutil
import httpx2

from risk_agent.agent.worker_router import RemoteModelSettings
from risk_agent.intervention.train_task_binding import load_pilot_bindings
from risk_agent.intervention.production_adapter import ProductionAdapter,MockProductionExecutionConfig
from risk_agent.intervention.model_backed_runner import ModelBackedInterventionRunner
from risk_agent.intervention.pilot_mock_provider import PublicPilotMockProvider

ROOT=Path(__file__).resolve().parents[1]


def local_binding(directory, binding):
    target=directory/'sources'/binding.checkpoint.checkpoint_id
    target.parent.mkdir(parents=True,exist_ok=True)
    shutil.copytree(binding.checkpoint.checkpoint_path,target)
    return replace(binding,checkpoint=replace(binding.checkpoint,checkpoint_path=target,
                   task=copy.deepcopy(binding.checkpoint.task)),record=copy.deepcopy(binding.record))


def setup(directory,binding,handler=None):
    local=local_binding(directory,binding)
    provider=PublicPilotMockProvider() if handler is None else handler
    settings=RemoteModelSettings.from_yaml(ROOT/'configs/remote_model_continue_v2_2.yaml')
    adapter=ProductionAdapter(settings=settings,worker_id=local.record['worker_id'],transport=httpx2.MockTransport(provider))
    runner=ModelBackedInterventionRunner(root=ROOT,output_directory=directory/'runner')
    return local,adapter,runner,provider
