"""用 PyG 2.7 的异构 GNNExplainer 解释单个 slot 的图级判定。

GNNExplainer 会同时优化节点特征 mask 和每条边的 mask，回答"模型判这个 slot 是三明治
时，主要看了哪些特征、依赖哪些关系"。两个和本仓库模型相关的约束：
1. GNNExplainer 要求模型只返回单个张量，因此包一层只暴露图级 logits；
2. 必须把 batch_dict 传进模型，否则 `_graph_stats` 全为 0、解释出来的分数与
   test_results.json 对不上。
"""

import json
from pathlib import Path

import torch

from sandwich.evaluation.explain.inference import (
    graph_inputs,
    load_scope_graphs,
    resolve_thresholds,
)
from sandwich.evaluation.methods.base import PreflightError
from sandwich.graphs.converter import NODE_FEATURE_NAMES


class _GraphHead(torch.nn.Module):
    """只输出图级 logits，并把 batch_dict 固定下来。"""

    def __init__(self, model, batch_dict):
        super().__init__()
        self.model = model
        self.batch_dict = batch_dict

    def forward(self, x_dict, edge_index_dict):
        graph_logits, _ = self.model(x_dict, edge_index_dict, self.batch_dict)
        return graph_logits


def _feature_names(node_type, dim):
    names = NODE_FEATURE_NAMES.get(node_type, [])
    if len(names) == dim:
        return names
    return [f"feature_{i}" for i in range(dim)]


def _edge_name(edge_type):
    return f"{edge_type[0]}-[{edge_type[1]}]->{edge_type[2]}"


def analyze(args, ctx):
    from torch_geometric.explain import Explainer, GNNExplainer

    graphs, _ = load_scope_graphs(ctx)
    matches = [data for data in graphs if int(data.slot) == args.slot]
    if not matches:
        raise PreflightError(f"slot {args.slot} 不在当前 scope 内")
    data = matches[0]

    model = ctx["model"]
    x_dict, edge_index_dict, batch_dict = graph_inputs(data, ctx["edge_types"])
    with torch.no_grad():
        graph_logits, _ = model(x_dict, edge_index_dict, batch_dict)
    graph_score = float(graph_logits.softmax(dim=1)[0, 1])
    graph_threshold = resolve_thresholds(args, ctx)["graph"]

    explainer = Explainer(
        model=_GraphHead(model, batch_dict),
        algorithm=GNNExplainer(epochs=args.epochs),
        explanation_type="model",
        node_mask_type="attributes",
        edge_mask_type="object",
        model_config=dict(
            mode="binary_classification", task_level="graph", return_type="raw"
        ),
    )
    # explanation_type="model" 解释的是模型自己预测的类别，不能传 target
    explanation = explainer(x_dict, edge_index_dict)

    features = []
    for node_type, mask in explanation.node_mask_dict.items():
        importance = mask.mean(dim=0)
        names = _feature_names(node_type, importance.numel())
        for index, value in enumerate(importance.tolist()):
            features.append({
                "node_type": node_type,
                "index": index,
                "name": names[index],
                "importance": value,
            })
    features.sort(key=lambda row: -row["importance"])

    edges = []
    for edge_type, mask in explanation.edge_mask_dict.items():
        edges.append({
            "edge_type": _edge_name(edge_type),
            "count": int(mask.numel()),
            "mean_importance": float(mask.mean()),
            "max_importance": float(mask.max()),
        })
    edges.sort(key=lambda row: -row["mean_importance"])

    payload = {
        "meta": {
            "model_dir": args.model_dir,
            "dataset_dir": args.dataset_dir,
            "scope": args.scope,
            "epochs": args.epochs,
            "top": args.top,
        },
        "graph": {
            "slot": int(data.slot),
            "label": int(data.has_sandwich),
            "score": graph_score,
            "threshold": graph_threshold,
            "prediction": int(graph_score >= graph_threshold),
            "transactions": int(data["transaction"].x.shape[0]),
        },
        "features": features,
        "edges": edges,
    }

    write(payload, Path(args.output_dir))
    return payload


def write(payload, output_dir):
    output_dir.mkdir(parents=True, exist_ok=True)
    slot = payload["graph"]["slot"]
    with open(output_dir / f"slot_{slot}.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    _plot(payload, output_dir / f"slot_{slot}.png")


def _plot(payload, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    top_features = payload["features"][:payload["meta"]["top"]]
    top_edges = payload["edges"][:payload["meta"]["top"]]

    figure, axes = plt.subplots(1, 2, figsize=(15, 5))
    labels = [f"{row['node_type']}:{row['name']}" for row in top_features]
    axes[0].barh(range(len(labels)), [row["importance"] for row in top_features])
    axes[0].set_yticks(range(len(labels)))
    axes[0].set_yticklabels(labels, fontsize=8)
    axes[0].invert_yaxis()
    axes[0].set_title("Node feature mask importance")

    edge_labels = [row["edge_type"] for row in top_edges]
    axes[1].barh(range(len(edge_labels)), [row["mean_importance"] for row in top_edges])
    axes[1].set_yticks(range(len(edge_labels)))
    axes[1].set_yticklabels(edge_labels, fontsize=8)
    axes[1].invert_yaxis()
    axes[1].set_title("Edge mask importance (per relation)")

    graph = payload["graph"]
    figure.suptitle(
        f"slot {graph['slot']}  label={graph['label']}  score={graph['score']:.3f}",
        fontsize=11,
    )
    figure.tight_layout()
    figure.savefig(path, dpi=150)
    plt.close(figure)


def format_summary(payload):
    graph = payload["graph"]
    lines = [
        f"slot={graph['slot']} 标签={graph['label']} 图分={graph['score']:.4f} "
        f"阈值={graph['threshold']:.2f} 预测={graph['prediction']} "
        f"交易数={graph['transactions']} "
        f"(GNNExplainer epochs={payload['meta']['epochs']})",
        "",
        "最重要的节点特征：",
    ]
    for row in payload["features"][:payload["meta"]["top"]]:
        lines.append(
            f"  {row['node_type']}:{row['name']:<24} importance={row['importance']:.4f}"
        )

    lines.append("")
    lines.append("最重要的边关系：")
    for row in payload["edges"][:payload["meta"]["top"]]:
        lines.append(
            f"  {row['edge_type']:<50} mean={row['mean_importance']:.4f} "
            f"max={row['max_importance']:.4f} (n={row['count']})"
        )
    return "\n".join(lines)
