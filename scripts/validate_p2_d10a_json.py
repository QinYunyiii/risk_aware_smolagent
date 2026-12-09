"""Read-only Draft 2020-12 validation; uses existing local jsonschema package."""
import json
import sys
from importlib.metadata import version


def offline(event,args):
    if event.startswith('socket.') and event not in ('socket.__new__',):
        raise RuntimeError('D10A validator forbids network access')


def main():
    sys.addaudithook(offline)
    from jsonschema import Draft202012Validator
    payload=json.load(sys.stdin)
    schema=payload['schema']
    Draft202012Validator.check_schema(schema)
    validator=Draft202012Validator(schema)
    for document in payload['documents']:
        validator.validate(document)
    print(json.dumps(dict(status='PASS',validated_documents=len(payload['documents']),
        jsonschema_version=version('jsonschema'),network_access=False)))


if __name__=='__main__':main()
