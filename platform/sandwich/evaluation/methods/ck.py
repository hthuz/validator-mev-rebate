"""ClickHouse 标签的推理 adapter。

标签在构图阶段已写入图节点，这里只做导出，不访问 ClickHouse。
"""

import os
import pickle

from sandwich.evaluation.cases import Case
from sandwich.evaluation.scope import graph_files
from sandwich.graphs.transaction import signature_from_node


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
        for node, attrs in graph.nodes(data=True):
            if attrs.get("node_type") != "transaction":
                continue
            if not attrs.get("is_sandwich", False):
                continue
            cases.append(Case(
                method="ck",
                slot=int(slot),
                sig=signature_from_node(node),
                score=1.0,
                position=int(attrs.get("position_in_slot", -1) or -1),
                signer=str(attrs.get("signer", "")),
            ))
    return cases, ctx["skipped"]
