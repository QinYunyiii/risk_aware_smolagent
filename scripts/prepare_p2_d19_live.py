"""Freeze and validate the D19 runner separately from D19-A."""
from prepare_p2_d10c6_remote_r1 import main, run_test
from prepare_p2_d19 import receipt
from risk_agent_epr.integration.harness import scoped
from risk_agent_epr.live.contracts import D19


if __name__ == "__main__":
    scoped(main,run_test=scoped(run_test,write_new=receipt))(D19)
