"""C10 offline only. No CPU SSH audit or live mode."""
from prepare_p2_d10c6_remote_r1 import main
from risk_agent_epr.live.contracts import C10


if __name__ == "__main__":
    main(C10)
