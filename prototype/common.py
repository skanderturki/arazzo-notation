"""Helpers shared by both mappings: references, reusable objects, effective actions."""
import copy
import re

STEP_REF = re.compile(r"\$steps\.([A-Za-z0-9_\-]+)\.outputs\.([A-Za-z0-9_.\-]+)")
INPUT_REF = re.compile(r"\$inputs\.([A-Za-z0-9_.\-]+)")


def strings(value):
    """All strings inside a JSON value (recursively)."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for k, v in value.items():
            yield from strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from strings(v)


def refs(value):
    """Data references in a value: ('step', stepId, output) and ('input', name, None)."""
    found = []
    for s in strings(value):
        for m in STEP_REF.finditer(s):
            found.append(("step", m.group(1), m.group(2).split(".")[0].split("#")[0]))
        for m in INPUT_REF.finditer(s):
            found.append(("input", m.group(1).split(".")[0].split("#")[0], None))
    return found


def resolve(doc, item):
    """Resolve a Reusable Object ({reference: $components.x.y}) to the component it names."""
    if isinstance(item, dict) and "reference" in item and len(set(item) - {"reference", "value"}) == 0:
        ref = str(item["reference"])
        m = re.match(r"\$components\.(parameters|successActions|failureActions)\.(.+)$", ref)
        if m:
            comp = (doc.get("components") or {}).get(m.group(1)) or {}
            target = comp.get(m.group(2))
            if isinstance(target, dict):
                t = copy.deepcopy(target)
                if "value" in item:
                    t["value"] = item["value"]
                return t
        return {"name": ref, "type": "unresolved"}
    return item


def action_name(doc, a):
    r = resolve(doc, a)
    return str(r.get("name", "")) if isinstance(r, dict) else ""


def effective_actions(doc, wf, step, kind):
    """Actions that apply to a step: its own, then workflow-level ones it does not override.

    The specification says workflow-level actions 'can be overridden at the step level but cannot
    be removed there'. It does not define the order of the combined list; we put the step's own
    actions first. Override is by action name.
    """
    own = list(step.get("onSuccess" if kind == "success" else "onFailure") or [])
    wf_level = list(wf.get("successActions" if kind == "success" else "failureActions") or [])
    own_names = {action_name(doc, a) for a in own}
    return own + [a for a in wf_level if action_name(doc, a) not in own_names]


def has_unconditional(doc, actions, types):
    for a in actions:
        r = resolve(doc, a)
        if isinstance(r, dict) and r.get("type") in types and not r.get("criteria"):
            return True
    return False


def step_target_kind(step):
    if "workflowId" in step:
        return "workflow"
    if step.get("action") == "send":
        return "send"
    if step.get("action") == "receive":
        return "receive"
    return "operation"
