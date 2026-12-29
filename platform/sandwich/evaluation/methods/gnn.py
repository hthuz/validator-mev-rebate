"""GNN 方法的推理 adapter：只读取训练好的 checkpoint，不做任何训练。"""

import json
import os
import pickle

import torch

from sandwich.evaluation.cases import Case
from sandwich.evaluation.methods.base import PreflightError
from sandwich.graphs.transaction import signature_from_node
from sandwich.models.gnn import create_model

CANONICAL_ORDER_KEY = "canonical_edge_order"


def _checkpoint_path(model_dir):
    return os.path.join(model_dir, "best_model.pt")


def _load_checkpoint(model_dir):
    path = _checkpoint_path(model_dir)
    if not os.path.exists(path):
        raise PreflightError(
            f"未找到 {path}。evaluate 只做推理，请先运行 "
            f"`sandwich.cli train gnn --output-dir {model_dir}`"
        )
    checkpoint = torch.load(path, map_location="cpu", weights_only=False)
    for key in ("model_state_dict", "args"):
        if key not in checkpoint:
            raise PreflightError(f"{path} 缺少字段 `{key}`，无法复现模型结构")
    return checkpoint


def _infer_architecture(state):
    """从 state_dict 还原节点类型、特征维度和边类型。

    顺序必须与训练时完全一致：
    - 节点 readout 按 `incoming_relations` 依次拼接邻居池化结果，
    - 图级统计特征按 `node_types` 顺序拼接,
    顺序不一致会让权重与特征错位，且 load_state_dict 不会报错。

    state_dict 中 `input_projs.*` 和 `convs.<...>` 的键顺序即 ModuleDict 的
    注册顺序，也就是训练时传入的 node_types / edge_types 顺序，因此直接按
    出现顺序还原，而不是重新排序。
    """
    node_feature_dims = {}
    node_types = []
    for key, value in state.items():
        if key.startswith("input_projs.") and key.endswith(".0.weight"):
            node_type = key.split(".")[1]
            node_feature_dims[node_type] = value.shape[1]
            node_types.append(node_type)

    edge_types = []
    for key in state:
        if ".convs.<" not in key:
            continue
        inner = key.split("<", 1)[1].split(">", 1)[0]
        for sep in ("___", "__"):
            parts = inner.split(sep)
            if len(parts) == 3:
                edge_type = tuple(parts)
                if edge_type not in edge_types:
                    edge_types.append(edge_type)
                break

    return node_types, edge_types, node_feature_dims


def _build_model(config, state):
    node_types, edge_types, node_feature_dims = _infer_architecture(state)
    model = create_model(
        model_type=config["model_type"],
        node_types=node_types,
        edge_types=edge_types,
        node_feature_dims=node_feature_dims,
        hidden_dim=config["hidden_dim"],
        num_layers=config["num_layers"],
        dropout=config["dropout"],
        pooling=config.get("pooling", "mean"),
        heads=config.get("gat_heads", 4),
    )
    model.load_state_dict(state)
    model.eval()
    return model, node_types, edge_types, node_feature_dims


def _resolve_threshold(args):
    """阈值优先级：命令行 > 训练时保存的 node 阈值 > 0.5。"""
    if getattr(args, "threshold", None) is not None:
        return float(args.threshold), "cli"

    results = os.path.join(args.model_dir, "test_results.json")
    if os.path.exists(results):
        with open(results, encoding="utf-8") as f:
            saved = json.load(f)
        if saved.get("node_threshold") is not None:
            return float(saved["node_threshold"]), "test_results.json"
    return 0.5, "default"


def _check_dataset(ids, processed_dir, node_types, edge_types, node_feature_dims, graph_dir):
    if not ids:
        raise PreflightError("split 为空，无法推理")

    sample_path = os.path.join(processed_dir, f"data_{ids[0]}.pt")
    if not os.path.exists(sample_path):
        raise PreflightError(f"未找到 {sample_path}，数据集可能未转换或 split 索引越界")

    data = torch.load(sample_path, weights_only=False)
    if "transaction" not in data.node_types:
        raise PreflightError(f"{sample_path} 不含 transaction 节点，不是预期的异构图")

    missing = [node for node in data.node_types if node not in node_feature_dims]
    extra = [node for node in node_feature_dims if node not in data.node_types]
    if missing or extra:
        raise PreflightError(
            f"模型与数据集的节点类型不一致：数据集多出 {missing}，模型多出 {extra}。"
            "请用同一份数据集重新训练"
        )

    missing_edges = [edge for edge in data.edge_types if edge not in edge_types]
    if missing_edges:
        raise PreflightError(
            f"模型缺少数据集中的边类型 {missing_edges[:3]}，请用同一份数据集重新训练"
        )

    for node in node_types:
        dim = data[node].x.shape[1]
        if dim != node_feature_dims[node]:
            raise PreflightError(
                f"节点 {node} 的特征维度 {dim} 与模型期望的 {node_feature_dims[node]} 不一致"
            )

    if not os.path.isdir(graph_dir):
        raise PreflightError(f"图目录不存在: {graph_dir}")


def preflight(args, scope):
    checkpoint = _load_checkpoint(args.model_dir)
    config = checkpoint["args"]
    for key in ("model_type", "hidden_dim", "num_layers", "dropout"):
        if key not in config:
            raise PreflightError(f"checkpoint 的 args 缺少 `{key}`，无法重建模型")

    model, node_types, edge_types, node_feature_dims = _build_model(
        config, checkpoint["model_state_dict"]
    )

    processed_dir = os.path.join(args.dataset_dir, "processed")
    split_file = os.path.join(processed_dir, "split.json")
    if not os.path.exists(split_file):
        raise PreflightError(f"未找到 {split_file}，请先运行 `sandwich.cli transform pyg`")

    with open(split_file, encoding="utf-8") as f:
        split = json.load(f)

    # pyg-test 模式只跑 test split；graph 模式覆盖所有已转换的图，再按 slot 过滤
    ids = list(split["test"]) if scope["mode"] == "pyg-test" else (
        list(split.get("train", [])) + list(split.get("test", []))
    )
    if not ids:
        raise PreflightError("split.json 中没有可用的数据索引")

    _check_dataset(ids, processed_dir, node_types, edge_types, node_feature_dims, args.graph_dir)

    threshold, threshold_source = _resolve_threshold(args)
    return {
        "model": model,
        "config": config,
        "ids": ids,
        "processed_dir": processed_dir,
        "graph_dir": args.graph_dir,
        "threshold": threshold,
        "threshold_source": threshold_source,
        "node_types": node_types,
        "edge_types": edge_types,
        "scope_slots": scope["slots"],
    }


@torch.no_grad()
def _node_probs(model, data, edge_types=None):
    x_dict = {node: data[node].x for node in data.node_types if "x" in data[node]}
    edge_index_dict = {edge: data[edge].edge_index for edge in data.edge_types}
    # 训练时 batch 里每条关系都存在（缺失的关系补空边），这里保持一致：
    # 否则 Conv 的 bias/root 项不参与计算，同一张图在训练与推理中的分数会不同。
    for edge_type in edge_types or []:
        if edge_type not in edge_index_dict:
            edge_index_dict[edge_type] = torch.zeros((2, 0), dtype=torch.long)
    batch_dict = {
        node: torch.zeros(data[node].x.shape[0], dtype=torch.long)
        for node in data.node_types
        if "x" in data[node]
    }
    _, node_logits = model(x_dict, edge_index_dict, batch_dict)
    return node_logits.softmax(dim=1)[:, 1].cpu().numpy()


def predict(args, ctx):
    cases = []
    skipped = []
    covered = set()
    scope_slots = ctx["scope_slots"]

    for idx in ctx["ids"]:
        path = os.path.join(ctx["processed_dir"], f"data_{idx}.pt")
        data = torch.load(path, weights_only=False)
        slot = int(data.slot)

        # graph 模式下数据集里可能有范围外的 slot，直接跳过
        if slot not in scope_slots:
            continue
        covered.add(slot)

        graph_path = os.path.join(ctx["graph_dir"], f"slot_{slot}.pkl")
        if not os.path.exists(graph_path):
            skipped.append({"slot": slot, "reason": "graph_missing"})
            continue

        with open(graph_path, "rb") as f:
            graph = pickle.load(f)

        tx_nodes = [
            node for node, attrs in graph.nodes(data=True)
            if attrs.get("node_type") == "transaction"
        ]
        sigs = [signature_from_node(node) for node in tx_nodes]
        dataset_rows = int(data["transaction"].x.shape[0])
        if len(sigs) != dataset_rows:
            skipped.append({
                "slot": slot,
                "reason": "signature_mismatch",
                "graph": len(sigs),
                "dataset": dataset_rows,
            })
            continue

        probs = _node_probs(ctx["model"], data, ctx["edge_types"])
        for node, sig, prob in zip(tx_nodes, sigs, probs):
            if prob < ctx["threshold"]:
                continue
            attrs = graph.nodes[node]
            cases.append(Case(
                method="gnn",
                slot=slot,
                sig=sig,
                score=round(float(prob), 6),
                position=int(attrs.get("position_in_slot", -1) or -1),
                signer=str(attrs.get("signer", "")),
            ))

    # 范围内的 slot 若没有对应的 PyG 数据，同样记录下来，避免静默少算
    for slot in sorted(scope_slots - covered):
        skipped.append({"slot": slot, "reason": "dataset_missing"})

    return cases, skipped
