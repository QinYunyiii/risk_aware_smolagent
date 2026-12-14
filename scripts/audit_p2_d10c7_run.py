"""Read-only audit requiring the C7 protocol and a real, verified Gate for exit 0."""
from audit_p2_d10c6_run import main
from risk_agent_epr.live.contracts import C7


if __name__ == "__main__":
    main(C7)
