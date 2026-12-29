"""解释分析共用的模型推理与数据加载。

推理路径与 evaluation.methods.gnn 的预检结果对齐：给模型有而图里缺的边类型补空边，
并给 batch_dict 填零。否则同一张图在训练/测试 batch 里与单图推理的分数不一致，
归因结论会对不上 test_results.json。
"""

import json
import os

import torch

from sandwich.evaluation.methods.base import PreflightError


def load_scope_graphs(ctx):
    """按 preflight 的范围加载 PyG 图，跳过 predict 同样会跳过的缺图 slot。"""
    graphs = []
    skipped = []
    for index in ctx["ids"]:
        path = os.path.join(ctx["processed_dir"], f"data_{index}.pt")
        data = torch.load(path, weights_only=False)
        slot = int(data.slot)
        if slot not in ctx["scope_slots"]:
            continue
        if not os.path.exists(os.path.join(ctx["graph_dir"], f"slot_{slot}.pkl")):
            skipped.append({"slot": slot, "reason": "graph_missing"})
            continue
        graphs.append(data)

    if not graphs:
        raise PreflightError("范围内没有可解释的图")

    # 按 slot 排序，保证 --limit 取到的始终是同一批图
    graphs.sort(key=lambda data: int(data.slot))
    return graphs, skipped


def predict_batch(model, graphs, edge_types, mutate=None):
    """逐图推理，返回图级/节点级概率与原始标签。

    mutate(index, x_dict, edge_index_dict) 用于在推理前改写输入，是各类消融
    与置换分析的唯一入口。
    """
def graph_inputs(data, edge_types):
    """单张图的模型输入：给模型有而图里缺的边类型补空边，batch_dict 全零。"""
    x_dict = {
        node: data[node].x.clone()
        for node in data.node_types
        if "x" in data[node]
    }
    edge_index_dict = {
        edge_type: data[edge_type].edge_index
        for edge_type in data.edge_types
    }
    for edge_type in edge_types:
        edge_index_dict.setdefault(edge_type, torch.zeros((2, 0), dtype=torch.long))
    batch_dict = {
        node: torch.zeros(x_dict[node].shape[0], dtype=torch.long)
        for node in x_dict
    }
    return x_dict, edge_index_dict, batch_dict


def predict_batch(model, graphs, edge_types, mutate=None):
    """逐图推理，返回图级/节点级概率与原始标签。

    mutate(index, x_dict, edge_index_dict) 用于在推理前改写输入，是各类消融
    与置换分析的唯一入口。
    """
    graph_probs, graph_labels = [], []
    node_probs, node_labels = [], []

    with torch.no_grad():
        for index, data in enumerate(graphs):
            x_dict, edge_index_dict, batch_dict = graph_inputs(data, edge_types)

            if mutate is not None:
                mutate(index, x_dict, edge_index_dict)

            graph_logits, node_logits = model(x_dict, edge_index_dict, batch_dict)

            graph_probs.append(float(graph_logits.softmax(dim=1)[0, 1]))
            graph_labels.append(int(data.has_sandwich))
            node_probs.extend(node_logits.softmax(dim=1)[:, 1].tolist())
            node_labels.extend(data["transaction"].y.tolist())

    return graph_probs, graph_labels, node_probs, node_labels


def resolve_thresholds(args, ctx):
    """图级阈值取训练产物，节点阈值取 preflight 解析出的运行点。"""
    graph_threshold = 0.5
    results = os.path.join(args.model_dir, "test_results.json")
    if os.path.exists(results):
        with open(results, encoding="utf-8") as f:
            graph_threshold = json.load(f).get("graph_threshold", 0.5)
    return {"graph": float(graph_threshold), "node": float(ctx["threshold"])}
