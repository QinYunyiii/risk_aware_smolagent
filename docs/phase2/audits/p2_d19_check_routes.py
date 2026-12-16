"""Review the frozen final_01 evidence with strict support for the routes array."""
from pathlib import Path
import json
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[3]/"scripts"))
import audit_p2_d19_offline as audit
from risk_agent.intervention.operator_trust_store import unique_object
from risk_agent_epr.integration.harness import scoped


def document(path):
    base = audit.ROOT/"runs/phase2_p2_d19_offline"
    if path != base/"routes_01/routes.json":
        return audit.read(path)
    data = audit.checked_path(base,"routes_01/routes.json").read_bytes()
    audit.require(len(data)<=8*1024*1024,"route_size")
    def reject(value):
        raise ValueError("nonfinite route record")
    rows = json.loads(data,object_pairs_hook=unique_object,parse_constant=reject)
    audit.require(type(rows) is list and len(rows)==216 and all(type(r) is dict and
        r["verified_complete_route"] is True for r in rows),"invalid_route_evidence")
    return rows


if __name__=="__main__":
    audit.require(sys.argv[1:]==["final_01"],"unknown_freeze")
    audit.checked(audit.ROOT,"runs/phase2_p2_d19_offline/final_01/freeze/freeze.json",
                  "d9254152a0a1d95a3f4a048801db80769424b4de7ba767b2ed2f00c44ab5329a")
    scoped(audit.main,read=document)()
