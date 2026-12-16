"""Run the separate D19 roster with the constrained public planner."""
from run_p2_d11 import main
from risk_agent_epr.live.contracts import D19


if __name__ == "__main__":
    main(D19)
