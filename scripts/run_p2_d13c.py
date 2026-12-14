"""Run the separate D13C roster with the frozen D11-B planner."""
from run_p2_d11 import main
from risk_agent_epr.live.contracts import D13C


if __name__ == "__main__":
    main(D13C)
