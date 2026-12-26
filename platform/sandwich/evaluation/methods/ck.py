"""ClickHouse 标签的推理 adapter。

标签在构图阶段已写入图节点，这里只做导出，不访问 ClickHouse。
"""

import glob
import os
import pickle

from sandwich.evaluation.cases import Case
from sandwich.evaluation.methods.base import PreflightError


def _graph_files(args):
    files = sorted(glob.glob(os.path.join(args.graph_dir, "slot_*.pkl")))
    if args.max_graphs:
        files = files[:args.max_graphs]
    if not files:
        raise PreflightError(f"未在 {args.graph_dir} 找到 slot_*.pkl 图")
    return files


def _slot_of(graph, path):
    slot = graph.graph.get("slot")
    if slot is None:
        stem = os.path.basename(path).split("_")[-1].split(".")[0]
        slot = int(stem)
    return int(slot)


def preflight(args):
    return {"files": _graph_files(args)}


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
                sig=attrs.get("signature", ""),
                score=1.0,
                position=int(attrs.get("position_in_slot", -1) or -1),
                signer=str(attrs.get("signer", "")),
            ))
    return cases, []
