"""Approach B: UML activity diagrams with an Arazzo profile, and a model-to-text transformation.

to_uml() builds a UML activity model (as plain Python objects that mirror the UML metaclasses,
stereotypes and tagged values) following the mapping of Table 4 of the paper.
to_arazzo() is the model-to-text direction: it regenerates an Arazzo document from the UML model
alone. It never reads the original document, and it does not use any stored step index: the
order of the steps is recovered from the control flow, because a UML activity has no document
order.
"""
import copy
import itertools

from common import refs, resolve, effective_actions, has_unconditional, step_target_kind, action_name

ACTION_KIND = {"operation": "CallOperationAction", "workflow": "CallBehaviorAction",
               "send": "SendSignalAction", "receive": "AcceptEventAction"}
WF_FIELDS = ("summary", "description", "inputs", "dependsOn")
STEP_TAGS = ("description", "operationId", "operationPath", "channelPath", "workflowId",
             "requestBody", "timeout", "correlationId", "action")


class Activity:
    def __init__(self, name):
        self.name = name
        self.stereotypes = ["ArazzoWorkflow"]
        self.tags = {}
        self.nodes = {}          # id -> dict(kind, name, stereotypes, tags, pins)
        self.edges = []          # dict(kind, source, target, guard, name, stereotypes, tags)
        self._ids = itertools.count(1)

    def node(self, kind, name="", stereotypes=(), **tags):
        nid = "n%d" % next(self._ids)
        self.nodes[nid] = {"kind": kind, "name": name, "stereotypes": list(stereotypes), "tags": tags}
        return nid

    def edge(self, kind, source, target, guard=None, name=None, stereotypes=(), **tags):
        e = {"kind": kind, "source": source, "target": target, "guard": guard, "name": name,
             "stereotypes": list(stereotypes), "tags": tags}
        self.edges.append(e)
        return e

    def out(self, nid):
        return [e for e in self.edges if e["source"] == nid and e["kind"] == "ControlFlow"]


def _guard_text(criteria):
    parts = []
    for c in criteria or []:
        if isinstance(c, dict):
            t = c.get("type", "simple")
            t = t.get("type") if isinstance(t, dict) else t
            parts.append(str(c.get("condition")) if t in (None, "simple")
                         else "%s matches %s" % (c.get("context"), c.get("condition")) if t == "regex"
                         else "%s(%s, %s)" % (t, c.get("context"), c.get("condition")))
    return " and ".join(parts) if parts else None


# --------------------------------------------------------------------------- Arazzo -> UML
def to_uml(doc):
    model = {"stereotypes": ["ArazzoDocument"],
             "tags": {k: copy.deepcopy(v) for k, v in doc.items() if k != "workflows"},
             "activities": []}
    for wf in doc.get("workflows") or []:
        model["activities"].append(_workflow_to_activity(doc, wf))
    return model


def _workflow_to_activity(doc, wf):
    act = Activity(wf.get("workflowId"))
    act.tags = {k: copy.deepcopy(v) for k, v in wf.items()
                if k in WF_FIELDS or k.startswith("x-")}
    act.tags["workflowId"] = wf.get("workflowId")
    steps = wf.get("steps") or []
    init = act.node("InitialNode")
    succ_final = act.node("ActivityFinalNode", stereotypes=["success"])
    fail_final = act.node("ActivityFinalNode", stereotypes=["failure"])
    # workflow inputs and outputs: activity parameter nodes
    in_params = {}
    props = ((wf.get("inputs") or {}).get("properties") or {}) if isinstance(wf.get("inputs"), dict) else {}
    for name in props:
        in_params[name] = act.node("ActivityParameterNode", name, direction="in")
    for name, expr in (wf.get("outputs") or {}).items():
        act.node("ActivityParameterNode", name, direction="out", expression=copy.deepcopy(expr))
    # one action per step, with pins
    actions, out_pins = {}, {}
    for s in steps:
        sid = s.get("stepId")
        a = act.node(ACTION_KIND[step_target_kind(s)], sid, ["ArazzoStep"],
                     stepId=sid, **{k: copy.deepcopy(s[k]) for k in STEP_TAGS if k in s},
                     **{k: copy.deepcopy(v) for k, v in s.items() if k.startswith("x-")})
        act.nodes[a]["pins"] = []
        for p in s.get("parameters") or []:
            pin = act.node("InputPin", str(resolve(doc, p).get("name", "")), ["ArazzoParameter"],
                           parameter=copy.deepcopy(p), owner=a)
            act.nodes[a]["pins"].append(pin)
        for p in wf.get("parameters") or []:      # inherited, marked so that M2T can restore them
            pin = act.node("InputPin", str(resolve(doc, p).get("name", "")), ["ArazzoParameter", "inherited"],
                           parameter=copy.deepcopy(p), owner=a)
            act.nodes[a]["pins"].append(pin)
        payload = (s.get("requestBody") or {}).get("payload") if isinstance(s.get("requestBody"), dict) else None
        if isinstance(payload, dict):            # one input pin per body field that takes a value
            for field, val in payload.items():
                if refs(val):
                    pin = act.node("InputPin", str(field), ["ArazzoBodyField"], owner=a)
                    act.nodes[a]["pins"].append(pin)
        for name, expr in (s.get("outputs") or {}).items():
            pin = act.node("OutputPin", name, ["ArazzoOutput"], expression=copy.deepcopy(expr), owner=a)
            act.nodes[a]["pins"].append(pin)
            out_pins[(sid, name)] = pin
        if "timeout" in s:    # interruptible region with an accept time event
            region = act.node("InterruptibleActivityRegion", stereotypes=["timeout"], owner=a)
            timer = act.node("AcceptEventAction", stereotypes=["timeout"], owner=a)
            act.edge("ControlFlow", timer, fail_final, stereotypes=["interrupting"], region=region)
        actions[sid] = a
    ext = {}

    def target(a_dict):
        if a_dict.get("stepId") in actions:
            return actions[a_dict["stepId"]]
        if a_dict.get("workflowId"):
            w = a_dict["workflowId"]
            if w not in ext:
                ext[w] = act.node("CallBehaviorAction", str(w), ["ArazzoGoto"], workflowId=w)
                act.edge("ControlFlow", ext[w], succ_final, role="after-goto")
            return ext[w]
        return None

    if steps:
        act.edge("ControlFlow", init, actions[steps[0].get("stepId")], role="start")
    else:
        act.edge("ControlFlow", init, succ_final, role="start")
    for i, s in enumerate(steps):
        sid = s.get("stepId")
        a = actions[sid]
        nxt = actions[steps[i + 1].get("stepId")] if i + 1 < len(steps) else succ_final
        crit = s.get("successCriteria")
        succ = effective_actions(doc, wf, s, "success")
        fail = effective_actions(doc, wf, s, "failure")
        own_s = list(s.get("onSuccess") or [])
        own_f = list(s.get("onFailure") or [])
        inherited_s = [x for x in succ if x not in own_s]
        inherited_f = [x for x in fail if x not in own_f]
        d = act.node("DecisionNode", stereotypes=["ArazzoCriteria"], owner=a)
        act.edge("ControlFlow", a, d, role="to-decision")
        # success branch
        guard = _guard_text(crit)
        if succ:
            ds = act.node("DecisionNode", stereotypes=["ArazzoSuccessActions"], owner=a)
            act.edge("ControlFlow", d, ds, guard=guard, role="success", criteria=copy.deepcopy(crit))
            for x in succ:
                r = resolve(doc, x)
                t = succ_final if r.get("type") == "end" else target(r)
                act.edge("ControlFlow", ds, t if t else succ_final, guard=_guard_text(r.get("criteria")),
                         name=r.get("name"), stereotypes=["ArazzoSuccessAction"] + (["inherited"] if x in inherited_s else []),
                         role="success-action", action=copy.deepcopy(x))
            if not has_unconditional(doc, succ, {"goto", "end"}):
                act.edge("ControlFlow", ds, nxt, guard="else", role="next")
        else:
            act.edge("ControlFlow", d, nxt, guard=guard, role="next", criteria=copy.deepcopy(crit))
        # failure branch
        if fail:
            df = act.node("DecisionNode", stereotypes=["ArazzoFailureActions"], owner=a)
            act.edge("ControlFlow", d, df, guard="else", role="failure")
            for x in fail:
                r = resolve(doc, x)
                st = ["ArazzoFailureAction"] + (["inherited"] if x in inherited_f else [])
                if r.get("type") == "end":
                    tgt = fail_final
                elif r.get("type") == "goto":
                    tgt = target(r) or fail_final
                elif r.get("type") == "retry":
                    via = target(r)
                    if via:
                        act.edge("ControlFlow", df, via, guard=_guard_text(r.get("criteria")), name=r.get("name"),
                                 stereotypes=st + ["ArazzoRetryVia"], role="failure-action", action=copy.deepcopy(x))
                        act.edge("ControlFlow", via, a, stereotypes=["ArazzoRetryReturn"], role="retry-return")
                        continue
                    tgt = a
                    st = st + ["ArazzoRetry"]
                else:
                    tgt = fail_final
                act.edge("ControlFlow", df, tgt, guard=_guard_text(r.get("criteria")), name=r.get("name"),
                         stereotypes=st, role="failure-action", action=copy.deepcopy(x))
            if not has_unconditional(doc, fail, {"goto", "end"}):
                act.edge("ControlFlow", df, fail_final, guard="else", role="default-failure")
        else:
            act.edge("ControlFlow", d, fail_final, guard="else", role="default-failure")
        # step dependsOn: join node
        deps = s.get("dependsOn") or []
        if deps:
            j = act.node("JoinNode", owner=a, dependsOn=copy.deepcopy(deps))
            for dep in deps:
                if dep in actions:
                    act.edge("ControlFlow", actions[dep], j, role="join-in")
            act.edge("ControlFlow", j, a, role="join-out")
        # object flows for data references
        for kind, src, out in refs({k: v for k, v in s.items() if k not in ("outputs", "onSuccess", "onFailure")}):
            if kind == "step" and (src, out) in out_pins:
                act.edge("ObjectFlow", out_pins[(src, out)], a)
            elif kind == "input" and src in in_params:
                act.edge("ObjectFlow", in_params[src], a)
    return act


# --------------------------------------------------------------------------- UML -> Arazzo (M2T)
def to_arazzo(model):
    doc = copy.deepcopy(model["tags"])
    doc["workflows"] = [_activity_to_workflow(act) for act in model["activities"]]
    order = ["arazzo", "$self", "info", "sourceDescriptions", "workflows", "components"]
    return {k: doc[k] for k in order if k in doc} | {k: v for k, v in doc.items() if k not in order}


def _actions(act):
    return {nid: n for nid, n in act.nodes.items() if "ArazzoStep" in n["stereotypes"]}


def _activity_to_workflow(act):
    nodes = act.nodes
    steps_nodes = _actions(act)
    init = next(nid for nid, n in nodes.items() if n["kind"] == "InitialNode")

    def default_next(a):
        """Where control goes after a, when no action redirects it."""
        d = next(e["target"] for e in act.out(a) if e["tags"].get("role") == "to-decision")
        for e in act.out(d):
            if e["tags"].get("role") == "next":
                return e["target"]
            if e["tags"].get("role") == "success":
                for e2 in act.out(e["target"]):
                    if e2["tags"].get("role") == "next":
                        return e2["target"]
        return None

    def jump_targets(a):
        d = next(e["target"] for e in act.out(a) if e["tags"].get("role") == "to-decision")
        tgts = []
        for e in act.out(d):
            if e["target"] in steps_nodes:
                tgts.append(e["target"])
            for e2 in act.out(e["target"]):
                if e2["target"] in steps_nodes:
                    tgts.append(e2["target"])
        return tgts

    # recover a step order by following the control flow from the initial node
    order, stack = [], []
    first = next((e["target"] for e in act.out(init)), None)
    if first in steps_nodes:
        stack.append(first)
    while stack:
        a = stack.pop(0)
        chain = []
        while a in steps_nodes and a not in order and a not in chain:
            chain.append(a)
            n = default_next(a)
            a = n
        order.extend(chain)
        for c in chain:
            for t in jump_targets(c):
                if t not in order and t not in stack:
                    stack.append(t)
    order += [nid for nid in steps_nodes if nid not in order]      # unreachable steps last

    wf = {"workflowId": act.tags.get("workflowId")}
    for k in ("summary", "description", "inputs", "dependsOn"):
        if k in act.tags:
            wf[k] = copy.deepcopy(act.tags[k])
    steps, wf_params, wf_succ, wf_fail = [], [], [], []
    for pos, a in enumerate(order):
        n = nodes[a]
        s = {"stepId": n["tags"]["stepId"]}
        for k in ("description", "operationId", "operationPath", "channelPath", "workflowId"):
            if k in n["tags"]:
                s[k] = copy.deepcopy(n["tags"][k])
        pins = [nodes[p] for p in n.get("pins", [])]
        params = [copy.deepcopy(p["tags"]["parameter"]) for p in pins
                  if "ArazzoParameter" in p["stereotypes"] and "inherited" not in p["stereotypes"]]
        for p in pins:
            if "ArazzoParameter" in p["stereotypes"] and "inherited" in p["stereotypes"]:
                if p["tags"]["parameter"] not in wf_params:
                    wf_params.append(copy.deepcopy(p["tags"]["parameter"]))
        if params:
            s["parameters"] = params
        for k in ("requestBody",):
            if k in n["tags"]:
                s[k] = copy.deepcopy(n["tags"][k])
        d = next(e["target"] for e in act.out(a) if e["tags"].get("role") == "to-decision")
        succ_actions, fail_actions, crit = [], [], None
        expected_next = nodes[order[pos + 1]] if pos + 1 < len(order) else None
        fallthrough = None
        for e in act.out(d):
            role = e["tags"].get("role")
            if role in ("success", "next"):
                crit = e["tags"].get("criteria")
            if role == "next":
                fallthrough = e["target"]
            if role == "success":
                for e2 in act.out(e["target"]):
                    if e2["tags"].get("role") == "success-action":
                        (wf_succ if "inherited" in e2["stereotypes"] else succ_actions).append(e2["tags"]["action"])
                    elif e2["tags"].get("role") == "next":
                        fallthrough = e2["target"]
            if role == "failure":
                for e2 in act.out(e["target"]):
                    if e2["tags"].get("role") == "failure-action":
                        (wf_fail if "inherited" in e2["stereotypes"] else fail_actions).append(e2["tags"]["action"])
        if crit:
            s["successCriteria"] = copy.deepcopy(crit)
        # if the default successor is not the next step in the recovered order, make it explicit
        if fallthrough is not None:
            ft = nodes[fallthrough]
            if ft["kind"] == "ActivityFinalNode" and expected_next is not None:
                succ_actions.append({"name": "end", "type": "end"})
            elif fallthrough in steps_nodes and (expected_next is None or fallthrough != order[pos + 1]):
                succ_actions.append({"name": "goto-" + ft["tags"]["stepId"], "type": "goto",
                                     "stepId": ft["tags"]["stepId"]})
        if succ_actions:
            s["onSuccess"] = succ_actions
        if fail_actions:
            s["onFailure"] = fail_actions
        outs = {p["name"]: copy.deepcopy(p["tags"]["expression"]) for p in pins if p["kind"] == "OutputPin"}
        if outs:
            s["outputs"] = outs
        for k in ("timeout", "correlationId", "action"):
            if k in n["tags"]:
                s[k] = copy.deepcopy(n["tags"][k])
        joins = [m for m in nodes.values() if m["kind"] == "JoinNode" and m["tags"].get("owner") == a]
        if joins:
            s["dependsOn"] = copy.deepcopy(joins[0]["tags"]["dependsOn"])
        for k, v in n["tags"].items():
            if k.startswith("x-"):
                s[k] = copy.deepcopy(v)
        steps.append(s)
    wf["steps"] = steps
    dedup = lambda xs: [x for i, x in enumerate(xs) if x not in xs[:i]]
    if wf_succ:
        wf["successActions"] = dedup(wf_succ)
    if wf_fail:
        wf["failureActions"] = dedup(wf_fail)
    outs = {n["name"]: copy.deepcopy(n["tags"]["expression"]) for n in nodes.values()
            if n["kind"] == "ActivityParameterNode" and n["tags"].get("direction") == "out"}
    if outs:
        wf["outputs"] = outs
    if wf_params:
        wf["parameters"] = wf_params
    for k, v in act.tags.items():
        if k.startswith("x-"):
            wf[k] = copy.deepcopy(v)
    return wf


def size(act):
    """Diagram size: UML nodes (including pins and parameter nodes) and edges."""
    return {"nodes": len(act.nodes), "edges": len(act.edges)}
