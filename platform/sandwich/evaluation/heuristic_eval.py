"""单独运行启发式规则，并与图内标签对比打印指标。

这里只做评估，不落盘；需要 cases 文件时用 `evaluate predict --method heuristic`。
"""

import pickle

from sandwich.evaluation.methods import heuristic
from sandwich.graphs.transaction import signature_from_node


def _prf(tp, fp, fn):
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
    return precision, recall, f1


def _accuracy(tp, fp, fn, tn):
    total = tp + fp + fn + tn
    return (tp + tn) / total if total else 0.0


def run(args, scope):
    ctx = heuristic.preflight(args, scope)
    cases, skipped = heuristic.predict(args, ctx)

    flagged_by_slot = {}
    for case in cases:
        flagged_by_slot.setdefault(case.slot, set()).add(case.sig)

    node = {"tp": 0, "fp": 0, "fn": 0, "tn": 0}
    graph_counts = {"tp": 0, "fp": 0, "fn": 0, "tn": 0}

    for path in ctx["files"]:
        with open(path, "rb") as f:
            graph = pickle.load(f)

        slot = heuristic._slot_of(graph, path)
        flagged = flagged_by_slot.get(slot, set())

        gold = set()
        flagged_nodes = set()
        tx_total = 0
        for node_id, attrs in graph.nodes(data=True):
            if attrs.get("node_type") != "transaction":
                continue
            tx_total += 1
            if attrs.get("is_sandwich"):
                gold.add(node_id)
            if signature_from_node(node_id) in flagged:
                flagged_nodes.add(node_id)

        node["tp"] += len(flagged_nodes & gold)
        node["fp"] += len(flagged_nodes - gold)
        node["fn"] += len(gold - flagged_nodes)
        node["tn"] += tx_total - len(gold | flagged_nodes)

        predicted_positive = len(flagged) > 0
        actual_positive = bool(graph.graph.get("has_sandwich", False))
        if predicted_positive and actual_positive:
            graph_counts["tp"] += 1
        elif predicted_positive and not actual_positive:
            graph_counts["fp"] += 1
        elif not predicted_positive and actual_positive:
            graph_counts["fn"] += 1
        else:
            graph_counts["tn"] += 1

    print(f"范围: {scope['mode']}")
    print(f"图数量: {len(ctx['files'])}")
    print(f"触发交易数: {len(cases)}")
    if skipped:
        print(f"跳过 slot: {len(skipped)}（缺图）")

    node_precision, node_recall, node_f1 = _prf(node["tp"], node["fp"], node["fn"])
    print()
    print("节点级（交易是否 sandwich，对比图内标签）:")
    print(f"  TP={node['tp']} FP={node['fp']} FN={node['fn']} TN={node['tn']}")
    print(f"  Accuracy={_accuracy(**node):.4f} Precision={node_precision:.3f} "
          f"Recall={node_recall:.3f} F1={node_f1:.3f}")

    graph_precision, graph_recall, graph_f1 = _prf(
        graph_counts["tp"], graph_counts["fp"], graph_counts["fn"]
    )
    print()
    print("图级（slot 是否含 sandwich，对比图内标签）:")
    print(f"  TP={graph_counts['tp']} FP={graph_counts['fp']} "
          f"FN={graph_counts['fn']} TN={graph_counts['tn']}")
    print(f"  Accuracy={_accuracy(**graph_counts):.4f} Precision={graph_precision:.3f} "
          f"Recall={graph_recall:.3f} F1={graph_f1:.3f}")
    return 0
