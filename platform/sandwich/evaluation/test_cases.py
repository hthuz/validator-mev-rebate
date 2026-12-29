"""导出测试集上模型预测与标签对齐后的具体 case。"""

import json
import pickle
from pathlib import Path

from sandwich.graphs.transaction import signature_from_node


def _category(prediction, label):
    if prediction and label:
        return "tp"
    if prediction and not label:
        return "fp"
    if not prediction and label:
        return "fn"
    return "tn"


def _load_transaction_nodes(graph_path):
    with open(graph_path, "rb") as f:
        graph = pickle.load(f)
    # 与 GraphConverter.to_pyg_hetero 的 transaction 节点顺序保持一致
    return [
        (node_id, attrs)
        for node_id, attrs in graph.nodes(data=True)
        if attrs.get("node_type") == "transaction"
    ]


def export_test_cases(
    records,
    graph_dir,
    output_path,
    graph_threshold,
    node_threshold,
    dataset_dir,
    model_type,
):
    """将图级和交易级 TP/FP/FN 写入一个 JSON 文件。

    records 中每项对应一张测试图，包含预测分数、标签及 slot。TN 数量很多，
    因此只写入汇总计数，不展开为 case。
    """
    graph_dir = Path(graph_dir)
    output_path = Path(output_path)
    graph_cases = {"tp": [], "fp": [], "fn": []}
    node_cases = {"tp": [], "fp": [], "fn": []}
    graph_summary = {"tp": 0, "fp": 0, "fn": 0, "tn": 0}
    node_summary = {"tp": 0, "fp": 0, "fn": 0, "tn": 0, "unlabeled": 0}
    export_issues = []

    for record in records:
        slot = int(record["slot"])
        graph_label = int(record["graph_label"] > 0)
        graph_prediction = int(record["graph_score"] >= graph_threshold)
        graph_category = _category(graph_prediction, graph_label)
        graph_summary[graph_category] += 1
        if graph_category != "tn":
            graph_cases[graph_category].append({
                "slot": slot,
                "score": float(record["graph_score"]),
                "prediction": graph_prediction,
                "label": graph_label,
            })

        graph_path = graph_dir / f"slot_{slot}.pkl"
        transaction_nodes = []
        graph_issue = None
        try:
            transaction_nodes = _load_transaction_nodes(graph_path)
        except FileNotFoundError:
            graph_issue = "graph_missing"
            export_issues.append({"slot": slot, "reason": graph_issue})
        except (OSError, EOFError, pickle.UnpicklingError) as exc:
            graph_issue = "graph_load_error"
            export_issues.append({
                "slot": slot,
                "reason": graph_issue,
                "error": str(exc),
            })

        node_scores = record["node_scores"]
        node_labels = record["node_labels"]
        if len(node_scores) != len(node_labels):
            raise ValueError(f"slot {slot} 的交易预测数与标签数不一致")
        if transaction_nodes and len(transaction_nodes) != len(node_scores):
            raise ValueError(
                f"slot {slot} 的图交易节点数与 PyG 预测数不一致："
                f"{len(transaction_nodes)} != {len(node_scores)}"
            )

        for index, (score, raw_label) in enumerate(zip(node_scores, node_labels)):
            if int(raw_label) == -1:
                node_summary["unlabeled"] += 1
                continue

            label = int(raw_label > 0)
            prediction = int(score >= node_threshold)
            category = _category(prediction, label)
            node_summary[category] += 1
            if category == "tn":
                continue

            case = {
                "slot": slot,
                "signature": None,
                "transaction_index": index,
                "score": float(score),
                "prediction": prediction,
                "label": label,
            }
            if graph_issue:
                case["export_error"] = graph_issue
            elif index < len(transaction_nodes):
                node_id, attrs = transaction_nodes[index]
                case.update({
                    "signature": signature_from_node(str(node_id)),
                    "node_id": str(node_id),
                    "position_in_slot": attrs.get("position_in_slot"),
                    "signer": attrs.get("signer"),
                })
            else:
                case["export_error"] = "transaction_index_mismatch"
            node_cases[category].append(case)

    report = {
        "split": "test",
        "model_type": model_type,
        "dataset_dir": str(dataset_dir),
        "graph_dir": str(graph_dir),
        "thresholds": {
            "graph": float(graph_threshold),
            "node": float(node_threshold),
        },
        "summary": {
            "graph": graph_summary,
            "node": node_summary,
        },
        "export_issues": export_issues,
        "graph_cases": graph_cases,
        "node_cases": node_cases,
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    return report
