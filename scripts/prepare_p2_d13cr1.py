"""Freeze, test and prepare one immutable D13CR1 proposal without network access."""
from prepare_p2_d10c6_remote_r1 import main
from risk_agent_epr.live.contracts import D13CR1


if __name__ == "__main__":
    main(D13CR1)
