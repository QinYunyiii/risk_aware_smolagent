"""Freeze, test and prepare one immutable D11B proposal without network access."""
from prepare_p2_d10c6_remote_r1 import main
from risk_agent_epr.live.contracts import D11B


if __name__ == "__main__":
    main(D11B)
