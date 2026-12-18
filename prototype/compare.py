"""Round-trip comparison: identical, equivalent, or different.

identical  - the regenerated document equals the original (key order and formatting ignored).
equivalent - it differs only in ways that do not change behaviour under the specification:
             step order, explicit actions that replace the default next step, and workflow-level
             actions or parameters that are equivalent to the per-step ones.
different  - anything else.
"""
import json

from arazzo_io import canonical
from common import resolve, effective_actions

TERMINAL = {"goto", "end"}


def _transitions(doc, wf, steps, i, kind):
    s = steps[i]
    out = []
    for a in effective_actions(doc, wf, s, kind):
        r = resolve(doc, a)
        key = (canonical(r.get("criteria") or []), r.get("type"), r.get("stepId"), r.get("workflowId"),
               r.get("retryAfter"), r.get("retryLimit"), canonical(r.get("parameters") or []))
        out.append(key)
        if r.get("type") in TERMINAL and not r.get("criteria"):
            return [_as_default(k, steps, i, kind) if j == len(out) - 1 else k for j, k in enumerate(out)]
    nxt = steps[i + 1].get("stepId") if (kind == "success" and i + 1 < len(steps)) else None
    out.append(("*", "next" if kind == "success" else "default-end", nxt))
    return out


def _as_default(key, steps, i, kind):
    """An unconditional goto to the next step, or end at the last step, equals the default."""
    crit, typ, step_id, wf_id = key[0], key[1], key[2], key[3]
    nxt = steps[i + 1].get("stepId") if i + 1 < len(steps) else None
    if kind == "success" and typ == "goto" and step_id is not None and step_id == nxt:
        return ("*", "next", nxt)
    if kind == "success" and typ == "end" and nxt is None:
        return ("*", "next", None)
    if kind == "success" and typ == "goto" and step_id is not None:
        return ("*", "goto", step_id)
    if kind == "success" and typ == "end":
        return ("*", "end", None)
    return key


def _strip_empty(v):
    """An empty map or list means the same as an absent field."""
    if isinstance(v, dict):
        return {k: _strip_empty(x) for k, x in v.items() if x not in ({}, [], None)}
    if isinstance(v, list):
        return [_strip_empty(x) for x in v]
    return v


def _semantic(doc):
    doc = _strip_empty(doc)
    sem = {k: canonical(v) for k, v in doc.items() if k != "workflows"}
    wfs = {}
    for wf in doc.get("workflows") or []:
        steps = wf.get("steps") or []
        w = {k: canonical(v) for k, v in wf.items()
             if k not in ("steps", "successActions", "failureActions", "parameters")}
        st = {}
        for i, s in enumerate(steps):
            body = {k: v for k, v in s.items() if k not in ("onSuccess", "onFailure", "parameters")}
            params = list(s.get("parameters") or []) + list(wf.get("parameters") or [])
            st[s.get("stepId")] = (canonical(body), canonical(sorted(canonical(p) for p in params)),
                                   json.dumps(_transitions(doc, wf, steps, i, "success")),
                                   json.dumps(_transitions(doc, wf, steps, i, "failure")))
        w["steps"] = st
        w["first"] = steps[0].get("stepId") if steps else None
        wfs[wf.get("workflowId")] = w
    sem["workflows"] = wfs
    return sem


def classify(original, regenerated):
    if canonical(original) == canonical(regenerated):
        return "identical", []
    a, b = _semantic(original), _semantic(regenerated)
    if a == b:
        return "equivalent", _why(original, regenerated)
    diffs = []
    for k in set(a) | set(b):
        if a.get(k) != b.get(k):
            diffs.append(k)
    return "different", diffs


def _why(o, r):
    reasons = set()
    if canonical(_strip_empty(o)) == canonical(_strip_empty(r)):
        reasons.add("empty field dropped")
    for wo, wr in zip(o.get("workflows") or [], r.get("workflows") or []):
        so = [s.get("stepId") for s in wo.get("steps") or []]
        sr = [s.get("stepId") for s in wr.get("steps") or []]
        if so != sr:
            reasons.add("step order")
        for x, y in zip(wo.get("steps") or [], wr.get("steps") or []):
            if x.get("onSuccess") != y.get("onSuccess"):
                reasons.add("explicit next-step actions")
        for k in ("successActions", "failureActions", "parameters"):
            if wo.get(k) != wr.get(k):
                reasons.add("workflow-level " + k)
    return sorted(reasons)
