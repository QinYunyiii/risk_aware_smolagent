"""Build/validate D10-C Fake E2E receipts. No live flag or production Run mode."""
import argparse
import json
from pathlib import Path
import sys
import uuid
import subprocess

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"src"))


def schema_validate(documents):
    import importlib.util
    executable = sys.executable if importlib.util.find_spec("jsonschema") else "/usr/bin/python3"
    payload = dict(schema=json.loads((ROOT/"schemas/p2_d10c_epr_integration_v1.schema.json").read_text()), documents=documents)
    result = subprocess.run([executable, str(ROOT/"scripts/validate_p2_d10b_json.py")], input=json.dumps(payload, allow_nan=False), text=True, capture_output=True)
    if result.returncode:
        raise ValueError(result.stderr[-2000:])
    return json.loads(result.stdout)


def main():
    from risk_agent_epr.integration.offline import build, install_guard, FILES, validate_documents
    from risk_agent_epr.integration.proposal import proposed_manifest
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("build", "validate"), default="validate")
    parser.add_argument("--code-freeze-commit")
    args = parser.parse_args()
    if args.code_freeze_commit is not None and (len(args.code_freeze_commit) != 40 or any(c not in "0123456789abcdef" for c in args.code_freeze_commit)):
        parser.error("code-freeze-commit must be a complete Git SHA")
    if args.code_freeze_commit is not None:
        from risk_agent_epr.integration.offline import sources, dependencies, BASE
        import hashlib
        subprocess.run(["git", "merge-base", "--is-ancestor", BASE, args.code_freeze_commit], cwd=ROOT, check=True, capture_output=True)
        for name, expected in {**sources(ROOT), **dependencies(ROOT)}.items():
            blob = subprocess.check_output(["git", "show", args.code_freeze_commit+":"+name], cwd=ROOT)
            if hashlib.sha256(blob).hexdigest() != expected:
                raise ValueError("frozen_code_commit_content_mismatch:"+name)
    install_guard(ROOT)
    path = ROOT/"docs/phase2/audits"
    if args.mode == "build":
        directory = ROOT/"runs/phase2_p2_d10c_epr_integration"/("fixture_e2e_"+uuid.uuid4().hex[:12])
        docs = build(ROOT, directory, frozen_code_commit=args.code_freeze_commit)
        if args.code_freeze_commit:
            docs["manifest"] = proposed_manifest(ROOT, frozen_code_commit=args.code_freeze_commit)
        schema_validate(list(docs.values()))
        validate_documents(ROOT, docs)
        for key, document in docs.items():
            (path/FILES[key]).write_text(json.dumps(document, indent=2, ensure_ascii=False, allow_nan=False)+"\n")
    else:
        docs = {key: json.loads((path/name).read_text()) for key, name in FILES.items() if (path/name).exists()}
    print(json.dumps(dict(schema=schema_validate(list(docs.values())), consistency=validate_documents(ROOT, docs), fake_E2E_cases=len(docs["execution"]["cases"]),
        status=docs["execution"]["status"], experiment_network_requests=0)))


if __name__ == "__main__":
    main()
