"""Run the separate D12R1 roster with the frozen D11-B planner."""
from run_p2_d11 import main
from risk_agent_epr.live.contracts import D12R1


if __name__ == "__main__":
    main(D12R1)
