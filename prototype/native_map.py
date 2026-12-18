"""Approach A: the native notation.

The abstract syntax of the native notation is the Arazzo object model itself, so going from text
to model and back is a plain (de)serialisation. The diagram is derived from the model with the
rules of Table 3 of the paper; this module computes it as a graph so that its size can be
measured.
"""
import copy

from common import refs, resolve, effective_actions, has_unconditional, step_target_kind


def to_model(doc):
    return copy.deepcopy(doc)


def to_arazzo(model):
    return copy.deepcopy(model)


def diagram(doc, wf):
    """Return the nodes, edges and badges the native notation draws for one workflow."""
    steps = wf.get("steps") or []
    ids = [s.get("stepId") for s in steps]
    nodes = [("start", "start")]
    edges = []
    badges = []
    ext_workflows = set()
    for s in steps:
        nodes.append((s.get("stepId"), "step:" + step_target_kind(s)))
    nodes.append(("successEnd", "end-success"))
    failure_end_used = False

    def target_node(a):
        if a.get("stepId"):
            return a["stepId"]
        if a.get("workflowId"):
            ext_workflows.add(a["workflowId"])
            return "wf:" + str(a["workflowId"])
        return None

    for i, s in enumerate(steps):
        sid = s.get("stepId")
        nxt = ids[i + 1] if i + 1 < len(ids) else "successEnd"
        succ = effective_actions(doc, wf, s, "success")
        fail = effective_actions(doc, wf, s, "failure")
        # success side
        for a in (resolve(doc, x) for x in s.get("onSuccess") or []):
            if a.get("type") == "end":
                edges.append((sid, "successEnd", "success-action"))
            elif a.get("type") == "goto":
                edges.append((sid, target_node(a), "success-action"))
        if not has_unconditional(doc, succ, {"goto", "end"}):
            edges.append((sid, nxt, "next"))
        # failure side
        for a in (resolve(doc, x) for x in s.get("onFailure") or []):
            t = a.get("type")
            if t == "end":
                edges.append((sid, "failureEnd", "failure-action"))
                failure_end_used = True
            elif t == "goto":
                edges.append((sid, target_node(a), "failure-action"))
            elif t == "retry":
                badges.append((sid, "retry"))
                tgt = target_node(a)
                if tgt:
                    edges.append((sid, tgt, "retry-call"))
                    edges.append((tgt, sid, "retry-return"))
        if not has_unconditional(doc, fail, {"goto", "end"}):
            edges.append((sid, "failureEnd", "default-failure"))
            failure_end_used = True
        if "timeout" in s:
            badges.append((sid, "timeout"))
        deps = s.get("dependsOn") or []
        if deps:
            nodes.append(("join:" + sid, "join"))
            for d in deps:
                edges.append((str(d), "join:" + sid, "join-in"))
            edges.append(("join:" + sid, sid, "join-out"))
        # data flow: one arrow per (source, name) used by the step
        seen = set()
        for kind, src, out in refs({k: v for k, v in s.items() if k not in ("outputs", "onSuccess", "onFailure")}):
            key = (kind, src, out)
            if key in seen:
                continue
            seen.add(key)
            edges.append(("start" if kind == "input" else src, sid, "data"))
    # workflow-level actions are listed once on the start node: no extra edges
    if failure_end_used:
        nodes.append(("failureEnd", "end-failure"))
    for w in ext_workflows:
        nodes.append(("wf:" + str(w), "workflow-ref"))
    return {"nodes": nodes, "edges": edges, "badges": badges}
