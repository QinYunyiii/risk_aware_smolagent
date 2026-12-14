"""Run the separate D12 roster with the frozen D11-B planner."""
from run_p2_d11 import main
from risk_agent_epr.live.contracts import D12


if __name__ == "__main__":
    main(D12)
