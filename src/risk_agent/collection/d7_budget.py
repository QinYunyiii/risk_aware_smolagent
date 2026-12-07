"""Source/CONTINUE share one consumed task ledger; restore never grants credit."""
from dataclasses import dataclass
from typing import Any
from risk_agent.intervention.live_gate_authorization import LiveAdmissionDenied

SOURCE_CAPS={'model_requests':1,'joint_tokens':9216,'tool_calls':2,'wall_seconds':180}
CONTINUE_RESERVE={'model_requests':9,'joint_tokens':40784,'tool_calls':10,'wall_seconds':720}
TOTAL={'model_requests':10,'joint_tokens':50000,'tool_calls':12,'wall_seconds':900}


@dataclass
class PhaseBudget:
    session: Any
    phase: str='source'
    source_tools: int=0
    handoff: dict|None=None
    total_tools: int=0
    pending_tools: tuple|None=None

    def _spent(self) -> dict[str,float]:
        s=self.session
        return {'model_requests':s.model_requests,'joint_tokens':s.prompt_tokens+s.completion_tokens,
                'tool_calls':self.source_tools,'wall_seconds':s.clock()-s.started}

    def reserve_send(self) -> None:
        s=self.session;s.check()
        if self.phase=='source':
            spent=self._spent()
            if spent['model_requests']+1>SOURCE_CAPS['model_requests'] or spent['joint_tokens']+9216>SOURCE_CAPS['joint_tokens']:
                raise LiveAdmissionDenied('SOURCE_PHASE_LIMIT_EXHAUSTION')
            if spent['wall_seconds']>=180:
                raise LiveAdmissionDenied('SOURCE_PHASE_TIME_LIMIT_EXHAUSTION')

    def source_tool_batch(self,count: int,runtime_before: int|None=None) -> None:
        if type(count) is not int or count<0:raise LiveAdmissionDenied('invalid_tool_batch_count')
        if runtime_before is not None and runtime_before!=self.total_tools:
            raise LiveAdmissionDenied('RESTORED_TOOL_COUNTER_RESET_OR_MISMATCH')
        if self.total_tools+count>12:raise LiveAdmissionDenied('TOTAL_TOOL_LIMIT_EXHAUSTION')
        if self.phase=='source' and self.source_tools+count>2:
            raise LiveAdmissionDenied('SOURCE_PHASE_TOOL_LIMIT_EXHAUSTION')
        if runtime_before is not None:
            if self.pending_tools is not None:raise LiveAdmissionDenied('tool_batch_already_pending')
            self.pending_tools=(runtime_before,count)
        else:
            self.total_tools+=count
            if self.phase=='source':self.source_tools+=count

    def settle_tools(self,runtime_after: int) -> None:
        if self.pending_tools is None:raise LiveAdmissionDenied('tool_batch_reservation_missing')
        before,count=self.pending_tools
        if not before<=runtime_after<=before+count:raise LiveAdmissionDenied('tool_counter_reset_or_overspend')
        self.total_tools=runtime_after
        if self.phase=='source':self.source_tools+=runtime_after-before
        self.pending_tools=None

    def enter_continue(self) -> dict:
        if self.phase!='source':raise LiveAdmissionDenied('D7_PHASE_REPLAY')
        if self.pending_tools is not None:raise LiveAdmissionDenied('UNSETTLED_TOOL_BATCH_CANNOT_HANDOFF')
        if getattr(self.session,'_d7_pending',{}):raise LiveAdmissionDenied('UNSETTLED_SOURCE_REQUEST_CANNOT_HANDOFF')
        spent=self._spent();remaining={k:TOTAL[k]-spent[k] for k in TOTAL}
        if any(remaining[k]<CONTINUE_RESERVE[k] for k in TOTAL):
            raise LiveAdmissionDenied('CONTINUE_RESERVE_UNAVAILABLE')
        self.handoff={'source_spent':spent,'continue_remaining':remaining,'minimum_continue_reserve':CONTINUE_RESERVE,
                      'budget_reset':False}
        self.phase='reference_continue'
        return self.handoff
