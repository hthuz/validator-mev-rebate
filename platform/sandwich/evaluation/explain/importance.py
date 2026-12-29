"""GNN 全局归因：特征置换重要性、节点类型与关系消融。

用置换而不是置零：position 等特征保留原始量级，置零会把输入推到训练分布之外，
在 BatchNorm 下指标反而可能变好，从而给出与事实相反的结论。具体做法是
- 单列特征：在图内打乱该列顺序，保持边缘分布不变；
- 节点类型：在图内打乱该类型的全部特征行，保留边缘分布、切断特征与节点/标签的对应；
- 边关系：直接删除该关系（训练时缺失边类型本来就用空边补齐）。
"""

import json
import time
from pathlib import Path

import numpy as np
import torch

from sandwich.evaluation.explain.inference import (
    load_scope_graphs,
    predict_batch,
    resolve_thresholds,
)
from sandwich.graphs.converter import NODE_FEATURE_NAMES


def _binary_metrics(probs, labels, threshold):
    from sklearn.metrics import average_precision_score, roc_auc_score

    probs = np.asarray(probs, dtype=float)
    labels = np.asarray(labels, dtype=int)
    metrics = {"count": int(labels.size), "positives": int(labels.sum())}

    if labels.size and len(np.unique(labels)) > 1:
        metrics["auc"] = float(roc_auc_score(labels, probs))
        metrics["ap"] = float(average_precision_score(labels, probs))

    predicted = probs >= threshold
    tp = int((predicted & (labels == 1)).sum())
    fp = int((predicted & (labels == 0)).sum())
    fn = int((~predicted & (labels == 1)).sum())
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    metrics.update({
        "precision": precision,
        "recall": recall,
        "f1": 2 * precision * recall / (precision + recall)
        if precision + recall else 0.0,
    })
    return metrics


def _summary(scores, thresholds):
    graph_probs, graph_labels, node_probs, node_labels = scores
    node_labels = np.asarray(node_labels, dtype=int)
    labeled = node_labels != -1
    return {
        "graph": _binary_metrics(graph_probs, graph_labels, thresholds["graph"]),
        "node": _binary_metrics(
            np.asarray(node_probs, dtype=float)[labeled],
            (node_labels[labeled] > 0).astype(int),
            thresholds["node"],
        ),
    }


def _delta(baseline, variant):
    """大于 0 表示该特征/结构对检测有正贡献。"""
    out = {}
    for level in ("graph", "node"):
        for key in ("auc", "ap", "f1"):
            if key in baseline[level] and key in variant[level]:
                out[f"{level}_{key}"] = baseline[level][key] - variant[level][key]
    return out


def _aggregate(rows):
    """多轮置换的 delta 均值与标准差。"""
    out = {}
    for key in rows[0]:
        values = np.asarray([row[key] for row in rows], dtype=float)
        out[f"delta_{key}_mean"] = float(values.mean())
        out[f"delta_{key}_std"] = float(values.std())
    return out


def _column_shuffler(graphs, node_type, column, seed):
    """在图内打乱某列特征；每轮换一个 seed 得到不同排列。"""
    rng = np.random.default_rng(seed)
    orders = []
    for data in graphs:
        if node_type in data.node_types and "x" in data[node_type]:
            orders.append(
                torch.from_numpy(rng.permutation(int(data[node_type].x.shape[0])))
            )
        else:
            # 某些 slot 图可能没有该节点类型（例如整 slot 没有 swap）
            orders.append(None)

    def mutate(index, x_dict, edge_index_dict):
        order = orders[index]
        if order is None or node_type not in x_dict:
            return
        features = x_dict[node_type]
        features[:, column] = features[order][:, column]

    return mutate


def _row_shuffler(graphs, node_type, seed):
    """在图内打乱某节点类型的全部特征行。

    不跨图置换整个特征块：各图节点数不同，换进别的图的特征块会让边索引越界。
    """
    rng = np.random.default_rng(seed)
    orders = []
    for data in graphs:
        if node_type in data.node_types and "x" in data[node_type]:
            orders.append(torch.from_numpy(rng.permutation(int(data[node_type].x.shape[0]))))
        else:
            orders.append(None)

    def mutate(index, x_dict, edge_index_dict):
        order = orders[index]
        if order is None or node_type not in x_dict:
            return
        x_dict[node_type] = x_dict[node_type][order]

    return mutate


def _edge_remover():
    def mutate(index, x_dict, edge_index_dict):
        for edge_type in list(edge_index_dict):
            edge_index_dict[edge_type] = edge_index_dict[edge_type][:, :0]

    return mutate


def _single_edge_remover(edge_type):
    def mutate(index, x_dict, edge_index_dict):
        edge_index_dict[edge_type] = edge_index_dict[edge_type][:, :0]

    return mutate


def _feature_names(node_type, dim):
    names = NODE_FEATURE_NAMES.get(node_type, [])
    if len(names) == dim:
        return names
    return [f"feature_{i}" for i in range(dim)]


def _feature_dim(graphs, node_type):
    for data in graphs:
        if node_type in data.node_types and "x" in data[node_type]:
            return int(data[node_type].x.shape[1])
    return 0


def _edge_name(edge_type):
    return f"{edge_type[0]}-[{edge_type[1]}]->{edge_type[2]}"


def analyze(args, ctx):
    graphs, skipped = load_scope_graphs(ctx)
    if args.limit:
        graphs = graphs[:args.limit]

    model = ctx["model"]
    edge_types = ctx["edge_types"]
    thresholds = resolve_thresholds(args, ctx)

    # 首轮包含 PyG 的 JIT 编译，用它估时会把总耗时高估数倍，因此预热后再计时
    predict_batch(model, graphs, edge_types)
    start = time.time()
    baseline = _summary(predict_batch(model, graphs, edge_types), thresholds)
    pass_seconds = time.time() - start

    feature_columns = sum(_feature_dim(graphs, node_type) for node_type in ctx["node_types"])
    variant_count = (
        feature_columns * args.repeat
        + len(ctx["node_types"]) * args.repeat
        + len(edge_types) + 1
    )
    print(
        f"[explain] {len(graphs)} 张图，共 {variant_count} 次全量推理，"
        f"单次约 {pass_seconds:.1f}s，预计 {pass_seconds * variant_count:.0f}s；"
        "可用 --limit 缩小批次、--repeat 1 降低重复次数",
        flush=True,
    )

    def measure(mutate):
        variant = _summary(predict_batch(model, graphs, edge_types, mutate=mutate), thresholds)
        return _delta(baseline, variant)

    features = []
    for node_type in ctx["node_types"]:
        dim = _feature_dim(graphs, node_type)
        names = _feature_names(node_type, dim)
        for column in range(dim):
            rows = [
                measure(_column_shuffler(graphs, node_type, column, args.seed + repeat))
                for repeat in range(args.repeat)
            ]
            features.append({
                "node_type": node_type,
                "index": column,
                "name": names[column],
                **_aggregate(rows),
            })
        print(
            f"  [features] {node_type}: {dim} 列完成（累计 {time.time() - start:.0f}s）",
            flush=True,
        )

    node_types = []
    for node_type in ctx["node_types"]:
        rows = [
            measure(_row_shuffler(graphs, node_type, args.seed + 1000 + repeat))
            for repeat in range(args.repeat)
        ]
        node_types.append({"node_type": node_type, **_aggregate(rows)})
    print(f"  [node-types] 完成（累计 {time.time() - start:.0f}s）", flush=True)

    edges = [{"edge_type": "ALL", **_aggregate([measure(_edge_remover())])}]
    for edge_type in edge_types:
        edges.append({
            "edge_type": _edge_name(edge_type),
            **_aggregate([measure(_single_edge_remover(edge_type))]),
        })
    print(f"  [edges] {len(edge_types)} 条关系完成（累计 {time.time() - start:.0f}s）", flush=True)

    payload = {
        "meta": {
            "model_dir": args.model_dir,
            "dataset_dir": args.dataset_dir,
            "scope": args.scope,
            "graphs": len(graphs),
            "skipped": skipped,
            "repeat": args.repeat,
            "seed": args.seed,
            "limit": args.limit,
            "thresholds": thresholds,
        },
        "baseline": baseline,
        "features": sorted(features, key=lambda row: -abs(row["delta_node_ap_mean"])),
        "node_types": sorted(
            node_types, key=lambda row: -abs(row["delta_graph_auc_mean"])
        ),
        "edge_types": sorted(edges, key=lambda row: -abs(row["delta_graph_auc_mean"])),
    }

    write(payload, Path(args.output_dir))
    return payload


def write(payload, output_dir):
    output_dir.mkdir(parents=True, exist_ok=True)
    with open(output_dir / "importance.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    _plot(payload, output_dir / "importance.png")


def _bars(ax, labels, values, errors, title):
    positions = np.arange(len(labels))
    ax.barh(positions, values, xerr=errors, color="#4c78a8")
    ax.set_yticks(positions)
    ax.set_yticklabels(labels, fontsize=8)
    ax.invert_yaxis()
    ax.axvline(0.0, color="black", linewidth=0.8)
    ax.set_title(title, fontsize=10)


def _plot(payload, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    top_features = payload["features"][:12]
    feature_labels = [
        f"{row['node_type']}:{row['name']}" for row in top_features
    ]
    edge_rows = payload["edge_types"][:12]

    figure, axes = plt.subplots(1, 3, figsize=(19, 6))
    _bars(
        axes[0], feature_labels,
        [row["delta_node_ap_mean"] for row in top_features],
        [row["delta_node_ap_std"] for row in top_features],
        "Node AP drop when a feature column is shuffled",
    )
    _bars(
        axes[1], [row["node_type"] for row in payload["node_types"]],
        [row["delta_graph_auc_mean"] for row in payload["node_types"]],
        [row["delta_graph_auc_std"] for row in payload["node_types"]],
        "Graph AUC drop when a node type's features are shuffled",
    )
    _bars(
        axes[2], [row["edge_type"] for row in edge_rows],
        [row["delta_graph_auc_mean"] for row in edge_rows],
        [row["delta_graph_auc_std"] for row in edge_rows],
        "Graph AUC drop when an edge type is removed",
    )

    figure.tight_layout()
    figure.savefig(path, dpi=150)
    plt.close(figure)


def format_summary(payload):
    baseline = payload["baseline"]
    meta = payload["meta"]
    lines = [
        f"图数={meta['graphs']}  节点样本={baseline['node']['count']}  "
        f"节点阈值={meta['thresholds']['node']:.2f}  图阈值={meta['thresholds']['graph']:.2f}",
        f"baseline: graph AUC={baseline['graph'].get('auc', float('nan')):.4f} "
        f"AP={baseline['graph'].get('ap', float('nan')):.4f} "
        f"F1={baseline['graph']['f1']:.4f} | "
        f"node AUC={baseline['node'].get('auc', float('nan')):.4f} "
        f"AP={baseline['node'].get('ap', float('nan')):.4f} "
        f"F1={baseline['node']['f1']:.4f}",
        "",
        "特征重要性（节点 AP 下降，取前 10）：",
    ]
    for row in payload["features"][:10]:
        lines.append(
            f"  {row['node_type']}:{row['name']:<24} "
            f"ΔnodeAP={row['delta_node_ap_mean']:+.4f}±{row['delta_node_ap_std']:.4f} "
            f"ΔgraphAUC={row['delta_graph_auc_mean']:+.4f}"
        )

    lines.append("")
    lines.append("节点类型整体置换（图 AUC 下降）：")
    for row in payload["node_types"]:
        lines.append(
            f"  {row['node_type']:<14} ΔgraphAUC={row['delta_graph_auc_mean']:+.4f} "
            f"ΔnodeAP={row['delta_node_ap_mean']:+.4f}"
        )

    lines.append("")
    lines.append("边关系消融（图 AUC 下降，取前 8）：")
    for row in payload["edge_types"][:8]:
        lines.append(
            f"  {row['edge_type']:<50} ΔgraphAUC={row['delta_graph_auc_mean']:+.4f} "
            f"ΔnodeAP={row['delta_node_ap_mean']:+.4f}"
        )
    return "\n".join(lines)
