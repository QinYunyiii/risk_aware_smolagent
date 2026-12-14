"""D11-B uses a separate batch, planner, ledger namespace and confirmation."""
from run_p2_d11 import main
from risk_agent_epr.live.contracts import D11B


if __name__ == "__main__":
    main(D11B)
