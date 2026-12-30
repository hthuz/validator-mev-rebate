"""查看已构建图文件（pkl/json）的详细数据。"""

from collections import Counter

from sandwich.graphs.schema import NodeType

NODE_FIELDS = {
    NodeType.TRANSACTION: [
        "signer", "position_in_slot", "is_sandwich",
        "sandwich_role", "num_swaps", "num_transfers", "success",
    ],
    NodeType.SWAP: [
        "swap_kind", "program_name", "outer_index", "inner_index",
        "is_inner", "token_volume", "sol_volume",
    ],
    NodeType.PROGRAM: ["address", "program_name", "is_dex", "num_transactions"],
    NodeType.WALLET: ["address", "label", "num_transactions"],
    NodeType.TOKEN_ACCOUNT: [
        "address", "label", "num_transactions", "transfers_in", "transfers_out",
    ],
    NodeType.MINT: ["address", "label", "num_transactions"],
}
DEFAULT_NODE_FIELDS = ["address", "label"]
EDGE_FIELDS = [
    "amount", "gap", "instruction_type", "instruction_name",
    "outer_index", "depth",
]


def _pick(attrs, fields):
    return {field: attrs[field] for field in fields if field in attrs}


def describe(graph, source, node_limit=5, edge_limit=3):
    """汇总图的属性、类型分布、标签与样例。

    node_limit / edge_limit 表示每种类型展示的样例数，0 表示全部。
    """
    node_types = Counter()
    labels = Counter()
    node_samples = {}

    for node, attrs in graph.nodes(data=True):
        node_type = attrs.get("node_type", "unknown")
        node_types[node_type] += 1

        if node_type == NodeType.TRANSACTION:
            labels["sandwich" if attrs.get("is_sandwich") else "non_sandwich"] += 1
            labels["total"] += 1

        bucket = node_samples.setdefault(node_type, [])
        if node_limit == 0 or len(bucket) < node_limit:
            fields = NODE_FIELDS.get(node_type, DEFAULT_NODE_FIELDS)
            bucket.append({"id": node, **_pick(attrs, fields)})

    edge_types = Counter()
    edge_samples = {}
    for start, end, _, attrs in graph.edges(keys=True, data=True):
        edge_type = attrs.get("edge_type", "unknown")
        edge_types[edge_type] += 1

        bucket = edge_samples.setdefault(edge_type, [])
        if edge_limit == 0 or len(bucket) < edge_limit:
            bucket.append({
                "from": start,
                "to": end,
                **_pick(attrs, EDGE_FIELDS),
            })

    return {
        "path": str(source),
        "graph_type": graph.graph.get("graph_type", "unknown"),
        "slot": graph.graph.get("slot"),
        "num_nodes": graph.number_of_nodes(),
        "num_edges": graph.number_of_edges(),
        "attributes": dict(graph.graph),
        "node_counts": dict(node_types.most_common()),
        "edge_counts": dict(edge_types.most_common()),
        "transaction_labels": dict(labels),
        "node_samples": node_samples,
        "edge_samples": edge_samples,
    }


def dump_graph(graph, source):
    """导出完整图数据：图属性 + 全部节点/边的原始属性，便于离线分析。"""
    return {
        "path": str(source),
        "attributes": dict(graph.graph),
        "num_nodes": graph.number_of_nodes(),
        "num_edges": graph.number_of_edges(),
        "nodes": [
            {"id": node, **attrs} for node, attrs in graph.nodes(data=True)
        ],
        "edges": [
            {"from": start, "to": end, "key": key, **attrs}
            for start, end, key, attrs in graph.edges(keys=True, data=True)
        ],
    }


def format_report(report):
    """把 describe 的结果整理成可直接打印的文本。"""
    lines = [
        f"图文件: {report['path']}",
        f"类型: {report['graph_type']} | slot={report['slot']} | "
        f"节点={report['num_nodes']} 边={report['num_edges']}",
        "",
        "图属性:",
    ]
    for key, value in report["attributes"].items():
        lines.append(f"  {key} = {value}")

    lines.append("")
    lines.append(f"节点类型 ({len(report['node_counts'])} 类):")
    for node_type, count in report["node_counts"].items():
        lines.append(f"  {node_type:<16} {count}")

    labels = report["transaction_labels"]
    if labels.get("total"):
        lines.append("")
        lines.append(
            f"交易标签: sandwich={labels.get('sandwich', 0)} / {labels['total']}"
        )

    lines.append("")
    lines.append(f"边类型 ({len(report['edge_counts'])} 类):")
    for edge_type, count in report["edge_counts"].items():
        lines.append(f"  {edge_type:<20} {count}")

    lines.append("")
    lines.append("节点样例:")
    for node_type, samples in report["node_samples"].items():
        lines.append(f"  [{node_type}]")
        for sample in samples:
            body = " ".join(
                f"{key}={value}" for key, value in sample.items() if key != "id"
            )
            lines.append(f"    {sample['id']} {body}")

    lines.append("")
    lines.append("边样例:")
    for edge_type, samples in report["edge_samples"].items():
        lines.append(f"  [{edge_type}]")
        for sample in samples:
            body = " ".join(
                f"{key}={value}" for key, value in sample.items()
                if key not in ("from", "to")
            )
            lines.append(f"    {sample['from']} -> {sample['to']} {body}")

    return "\n".join(lines)
