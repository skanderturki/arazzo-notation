"""Loading, validating and normalising Arazzo documents.

The Arazzo specification (1.1.0) is the reference. Validation uses the official JSON Schemas
published by the OpenAPI Initiative (1.0: revision 2025-10-15, 1.1: revision 2026-04-15).
"""
import json
import os

import yaml
from jsonschema import Draft202012Validator

HERE = os.path.dirname(os.path.abspath(__file__))
SCHEMAS = {
    "1.0": os.path.join(HERE, "schemas", "arazzo-1.0-2025-10-15.json"),
    "1.1": os.path.join(HERE, "schemas", "arazzo-1.1-2026-04-15.json"),
}
_validators = {}


class _Loader(yaml.SafeLoader):
    """YAML loader that keeps keys as strings (Arazzo requires string keys)."""


def _no_dates(loader, node):  # keep timestamps as plain strings
    return loader.construct_scalar(node)


_Loader.add_constructor("tag:yaml.org,2002:timestamp", _no_dates)


def load(path):
    with open(path, "rb") as f:
        raw = f.read().decode("utf-8-sig", errors="replace")
    if path.endswith(".json"):
        return json.loads(raw)
    return yaml.load(raw, Loader=_Loader)


def minor_version(doc):
    v = str(doc.get("arazzo", ""))
    return v[:3] if v[:3] in SCHEMAS else None


def validate(doc):
    """Return (minor_version, list_of_errors). An empty list means valid."""
    if not isinstance(doc, dict):
        return None, ["not an object"]
    mv = minor_version(doc)
    if mv is None:
        return None, ["unknown arazzo version %r" % doc.get("arazzo")]
    if mv not in _validators:
        with open(SCHEMAS[mv], encoding="utf-8") as f:
            _validators[mv] = Draft202012Validator(json.load(f))
    errors = sorted(_validators[mv].iter_errors(doc), key=lambda e: list(e.path))
    return mv, ["%s: %s" % ("/".join(map(str, e.path)), e.message) for e in errors]


def canonical(doc):
    """Canonical JSON text: key order and formatting do not matter, list order does."""
    return json.dumps(doc, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
