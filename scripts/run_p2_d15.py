"""Run the separate D15 roster with the frozen D11-B planner."""
from run_p2_d11 import main
from risk_agent_epr.live.contracts import D15


if __name__ == "__main__":
    main(D15)
