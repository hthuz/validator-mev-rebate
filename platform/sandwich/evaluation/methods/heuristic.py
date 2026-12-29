"""启发式规则的推理 adapter。"""

import os
import pickle

from sandwich.evaluation.cases import Case
from sandwich.evaluation.scope import graph_files
from sandwich.graphs.transaction import signature_from_node
from sandwich.models.heuristic import detect_sandwich


def _slot_of(graph, path):
    slot = graph.graph.get("slot")
    if slot is None:
        stem = os.path.basename(path).split("_")[-1].split(".")[0]
        slot = int(stem)
    return int(slot)


def preflight(args, scope):
    files, missing = graph_files(args, scope)
    return {
        "files": files,
        "skipped": [{"slot": slot, "reason": "graph_missing"} for slot in missing],
    }


def predict(args, ctx):
    cases = []
    for path in ctx["files"]:
        with open(path, "rb") as f:
            graph = pickle.load(f)

        slot = _slot_of(graph, path)
        # detect_sandwich 返回命中交易的节点 ID
        for node in detect_sandwich(graph):
            attrs = graph.nodes[node]
            cases.append(Case(
                method="heuristic",
                slot=slot,
                sig=signature_from_node(node),
                score=1.0,
                position=int(attrs.get("position_in_slot", -1) or -1),
                signer=str(attrs.get("signer", "")),
            ))
    return cases, ctx["skipped"]
