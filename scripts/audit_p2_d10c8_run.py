"""Read-only audit requiring the C8 protocol and a real, verified Gate for exit 0."""
from audit_p2_d10c6_run import main
from risk_agent_epr.live.contracts import C8


if __name__ == "__main__":
    main(C8)
