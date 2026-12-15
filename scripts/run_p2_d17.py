"""Run the separate D17 roster with the frozen D16 planner."""
from run_p2_d11 import main
from risk_agent_epr.live.contracts import D17


if __name__ == "__main__":
    main(D17)
