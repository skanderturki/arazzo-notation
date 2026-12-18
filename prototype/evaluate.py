"""Run the evaluation on the corpus and write ../results/ (JSON, CSV and a chart).

Usage: python evaluate.py
Reads ../corpus/candidates.csv and the files fetched into ../corpus/raw/ by fetch_corpus.py.
Writes results/selection.csv (every candidate with its status), documents.csv, workflows.csv,
summary.json and diagram-size.png.
"""
import collections
import csv
import json
import os
import re
import sys

import arazzo_io
import native_map
import uml_map
from compare import classify

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CORPUS = os.path.join(ROOT, "corpus")
OUT = os.path.join(ROOT, "results")

# test fixtures of validators, linters and conformance suites are not real workflows
FIXTURE = re.compile(r"(^|/)(tests?|__tests__|fixtures?|testdata|test-data|conformance|invalid|spec/)(/|$)|"
                     r"conformance|invalid|negative", re.I)

CONSTRUCTS = {
    "step calls operation": lambda d, w, s: "operationId" in s or "operationPath" in s,
    "step calls workflow": lambda d, w, s: "workflowId" in s,
    "async step (1.1)": lambda d, w, s: "action" in s or "channelPath" in s,
    "success criteria": lambda d, w, s: bool(s.get("successCriteria")),
    "non-simple criterion": lambda d, w, s: any(isinstance(c, dict) and c.get("type") not in (None, "simple")
                                                for c in s.get("successCriteria") or []),
    "onSuccess goto": lambda d, w, s: any(isinstance(a, dict) and a.get("type") == "goto" for a in s.get("onSuccess") or []),
    "onSuccess end": lambda d, w, s: any(isinstance(a, dict) and a.get("type") == "end" for a in s.get("onSuccess") or []),
    "onFailure goto": lambda d, w, s: any(isinstance(a, dict) and a.get("type") == "goto" for a in s.get("onFailure") or []),
    "onFailure end": lambda d, w, s: any(isinstance(a, dict) and a.get("type") == "end" for a in s.get("onFailure") or []),
    "onFailure retry": lambda d, w, s: any(isinstance(a, dict) and a.get("type") == "retry" for a in s.get("onFailure") or []),
    "step outputs": lambda d, w, s: bool(s.get("outputs")),
    "step dependsOn (1.1)": lambda d, w, s: bool(s.get("dependsOn")),
    "timeout (1.1)": lambda d, w, s: "timeout" in s,
    "reusable reference": lambda d, w, s: any(isinstance(x, dict) and "reference" in x for k in ("parameters", "onSuccess", "onFailure") for x in s.get(k) or []),
}
WF_CONSTRUCTS = {
    "workflow-level actions": lambda d, w: bool(w.get("successActions") or w.get("failureActions")),
    "workflow-level parameters": lambda d, w: bool(w.get("parameters")),
    "workflow dependsOn": lambda d, w: bool(w.get("dependsOn")),
    "workflow outputs": lambda d, w: bool(w.get("outputs")),
}


def main():
    os.makedirs(OUT, exist_ok=True)
    candidates = list(csv.DictReader(open(os.path.join(CORPUS, "candidates.csv"), encoding="utf-8")))
    stages = collections.Counter()
    seen, docs, selection = {}, [], []

    def mark(m, status):
        stages[status] += 1
        selection.append({**{k: m[k] for k in ("repository", "path", "blob_sha", "url")}, "status": status})

    for c in candidates:
        m = {**c, "repo": c["repository"], "sha": c["blob_sha"]}
        m["file"] = os.path.join("raw", c["blob_sha"] + (os.path.splitext(c["path"])[1] or ".yaml"))
        if FIXTURE.search(m["repo"] + "/" + m["path"]):
            mark(m, "excluded: test fixture")
            continue
        if not os.path.exists(os.path.join(CORPUS, m["file"])):
            mark(m, "not fetched")
            continue
        try:
            doc = arazzo_io.load(os.path.join(CORPUS, m["file"]))
        except Exception:
            mark(m, "excluded: does not parse")
            continue
        mv, errors = arazzo_io.validate(doc)
        if errors:
            mark(m, "excluded: invalid against official schema")
            continue
        key = arazzo_io.canonical(doc)
        if key in seen:
            mark(m, "excluded: duplicate")
            continue
        seen[key] = m
        docs.append((m, mv, doc))
        mark(m, "included")
    stages["candidates"] = len(candidates)
    with open(os.path.join(OUT, "selection.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["repository", "path", "blob_sha", "url", "status"])
        w.writeheader(); w.writerows(selection)

    rows, wf_rows = [], []
    usage = collections.Counter()
    for m, mv, doc in docs:
        nat = native_map.to_arazzo(native_map.to_model(doc))
        a_class, _ = classify(doc, nat)
        uml = uml_map.to_uml(doc)
        b_class, b_why = classify(doc, uml_map.to_arazzo(uml))
        used = set()
        for wf in doc.get("workflows") or []:
            for name, f in WF_CONSTRUCTS.items():
                if f(doc, wf):
                    used.add(name)
            for s in wf.get("steps") or []:
                for name, f in CONSTRUCTS.items():
                    try:
                        if f(doc, wf, s):
                            used.add(name)
                    except Exception:
                        pass
        usage.update(used)
        rows.append({"repo": m["repo"], "path": m["path"], "url": m["url"], "version": mv,
                     "workflows": len(doc.get("workflows") or []),
                     "steps": sum(len(w.get("steps") or []) for w in doc.get("workflows") or []),
                     "native_roundtrip": a_class, "uml_roundtrip": b_class, "uml_reasons": "; ".join(b_why)})
        for wf, act in zip(doc.get("workflows") or [], uml["activities"]):
            d = native_map.diagram(doc, wf)
            u = uml_map.size(act)
            wf_rows.append({"repo": m["repo"], "path": m["path"], "workflowId": wf.get("workflowId"),
                            "steps": len(wf.get("steps") or []),
                            "native_nodes": len(d["nodes"]), "native_edges": len(d["edges"]),
                            "native_badges": len(d["badges"]),
                            "uml_nodes": u["nodes"], "uml_edges": u["edges"]})

    with open(os.path.join(OUT, "documents.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader(); w.writerows(rows)
    with open(os.path.join(OUT, "workflows.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(wf_rows[0]))
        w.writeheader(); w.writerows(wf_rows)

    def ratio(a, b):
        return round(sum(r[a] for r in wf_rows) / max(1, sum(r[b] for r in wf_rows)), 2)

    summary = {
        "stages": dict(stages),
        "versions": dict(collections.Counter(r["version"] for r in rows)),
        "repositories": len({r["repo"] for r in rows}),
        "workflows": len(wf_rows), "steps": sum(r["steps"] for r in wf_rows),
        "native_roundtrip": dict(collections.Counter(r["native_roundtrip"] for r in rows)),
        "uml_roundtrip": dict(collections.Counter(r["uml_roundtrip"] for r in rows)),
        "uml_equivalent_reasons": dict(collections.Counter(x for r in rows for x in r["uml_reasons"].split("; ") if x)),
        "construct_usage_documents": dict(usage.most_common()),
        "size_totals": {k: sum(r[k] for r in wf_rows) for k in ("native_nodes", "native_edges", "uml_nodes", "uml_edges")},
        "uml_to_native_node_ratio": ratio("uml_nodes", "native_nodes"),
        "uml_to_native_edge_ratio": ratio("uml_edges", "native_edges"),
        "median_steps_per_workflow": sorted(r["steps"] for r in wf_rows)[len(wf_rows) // 2] if wf_rows else 0,
    }
    json.dump(summary, open(os.path.join(OUT, "summary.json"), "w", encoding="utf-8"), indent=1)
    print(json.dumps(summary, indent=1))
    _chart(wf_rows)


def _chart(wf_rows):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    xs = [r["steps"] for r in wf_rows]
    fig, ax = plt.subplots(figsize=(5.2, 3.4), dpi=300)
    ax.scatter(xs, [r["uml_nodes"] + r["uml_edges"] for r in wf_rows], s=14, marker="s",
               color="#7a7a7a", label="UML activity diagram (B)", alpha=0.8)
    ax.scatter(xs, [r["native_nodes"] + r["native_edges"] for r in wf_rows], s=14, marker="o",
               color="#1f5fbf", label="Native notation (A)", alpha=0.8)
    ax.set_xlabel("Steps in the workflow")
    ax.set_ylabel("Diagram elements (nodes + edges)")
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(frameon=False, fontsize=8)
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, "diagram-size.png"))


if __name__ == "__main__":
    main()
