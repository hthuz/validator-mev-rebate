"""ClickHouse 标签的推理 adapter。

标签在构图阶段已写入图节点，这里只做导出，不访问 ClickHouse。
"""

import os
import pickle

from sandwich.evaluation.cases import Case
from sandwich.evaluation.methods.base import PreflightError


def _graph_files(args, scope):
    """按范围拿到待处理的图文件。"""
    if scope["mode"] == "graph":
        return scope["graph_files"], []

    files, missing = [], []
    for slot in scope["slot_list"]:
        path = os.path.join(args.graph_dir, f"slot_{slot}.pkl")
        if os.path.exists(path):
            files.append(path)
        else:
            missing.append(slot)
    if not files:
        raise PreflightError(
            f"test split 的 slot 在 {args.graph_dir} 下都没有图文件，"
            "请确认 graph-dir 与 dataset-dir 来自同一批数据"
        )
    return files, missing


def _slot_of(graph, path):
    slot = graph.graph.get("slot")
    if slot is None:
        stem = os.path.basename(path).split("_")[-1].split(".")[0]
        slot = int(stem)
    return int(slot)


def preflight(args, scope):
    files, missing = _graph_files(args, scope)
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
                sig=attrs.get("signature", ""),
                score=1.0,
                position=int(attrs.get("position_in_slot", -1) or -1),
                signer=str(attrs.get("signer", "")),
            ))
    return cases, ctx["skipped"]
