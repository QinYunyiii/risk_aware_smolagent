"""Use the already installed local jsonschema package; never resolve remote refs."""
import json
import sys


def offline_guard(event, args):
    if event.startswith("socket."):
        raise RuntimeError("D10B JSON Schema validation is offline")


sys.addaudithook(offline_guard)

from jsonschema import Draft202012Validator

payload = json.load(sys.stdin)
schema = payload["schema"]


def local_refs(node):
    if isinstance(node, dict):
        if "$ref" in node and not node["$ref"].startswith("#/"):
            raise ValueError("Only local JSON Schema references are permitted")
        for value in node.values():
            local_refs(value)
    elif isinstance(node, list):
        for value in node:
            local_refs(value)


local_refs(schema)
Draft202012Validator.check_schema(schema)
validator = Draft202012Validator(schema)
for document in payload["documents"]:
    errors = list(validator.iter_errors(document))
    if errors:
        index = next((i for i, s in enumerate(schema.get("oneOf", [])) if s.get("properties", {}).get("document_type", {}).get("const") == document.get("document_type")), None)
        relevant = [child for error in errors for child in error.context if child.schema_path and child.schema_path[0] == index]
        selected = relevant or errors
        sys.stderr.write(json.dumps({"document_type": document.get("document_type"), "errors": [
            {"path": list(e.absolute_path), "message": e.message[:500]} for e in selected[:12]]})+"\n")
        sys.exit(1)
print(json.dumps(dict(status="PASS", documents=len(payload["documents"]), draft="2020-12", external_requests=0)))
