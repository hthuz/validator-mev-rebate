"""把比较结果渲染成可人工检查的明细。"""

import json
import os
import pickle

from sandwich.graphs.transaction import signature_from_node


def _swap_list(graph, tx_node):
    swaps = []
    for _, swap, attrs in graph.out_edges(tx_node, data=True):
        if attrs.get("edge_type") != "executes":
            continue
        swap_attrs = graph.nodes[swap]
        mints = {
            target for _, target, edge in graph.out_edges(swap, data=True)
            if edge.get("edge_type") == "touches"
            and graph.nodes[target].get("node_type") == "mint"
        }
        swaps.append({
            "kind": swap_attrs.get("swap_kind", "other"),
            "volume": round(float(swap_attrs.get("token_volume", 0) or 0), 2),
            "mints": mints,
        })
    return swaps


def _mint_events(graph, mint, window, center_pos, flags):
    events = []
    for tx_node, attrs in graph.nodes(data=True):
        if attrs.get("node_type") != "transaction":
            continue
        position = int(attrs.get("position_in_slot", 0) or 0)
        if abs(position - center_pos) > window:
            continue
        for swap in _swap_list(graph, tx_node):
            if mint not in swap["mints"]:
                continue
            sig = signature_from_node(tx_node)
            events.append({
                "pos": position,
                "sig": sig,
                "signer": str(attrs.get("signer", ""))[:12],
                "kind": swap["kind"],
                "volume": swap["volume"],
                "methods": flags.get(f"{graph.graph.get('slot')}:{sig}", []),
            })
    events.sort(key=lambda event: event["pos"])
    return events


def build(compare_payload, graph_dir, top=10, window=15):
    """按 compare 的筛选结果生成明细。"""
    flags = compare_payload.get("flags", {})
    selection = compare_payload.get("selection", [])[:top]
    cache = {}
    details = []

    for case in selection:
        slot = case["slot"]
        if slot not in cache:
            path = os.path.join(graph_dir, f"slot_{slot}.pkl")
            if not os.path.exists(path):
                cache[slot] = None
            else:
                with open(path, "rb") as f:
                    cache[slot] = pickle.load(f)

        graph = cache[slot]
        if graph is None:
            details.append({**case, "error": "graph_missing"})
            continue

        tx_node = next(
            (
                node for node, attrs in graph.nodes(data=True)
                if attrs.get("node_type") == "transaction" and signature_from_node(node) == case["sig"]
            ),
            None,
        )
        if tx_node is None:
            details.append({**case, "error": "signature_not_in_graph"})
            continue

        swaps = _swap_list(graph, tx_node)
        mints = set().union(*[swap["mints"] for swap in swaps]) if swaps else set()
        position = int(graph.nodes[tx_node].get("position_in_slot", 0) or 0)

        detail = {
            "slot": slot,
            "sig": case["sig"],
            "methods": case["methods"],
            "pos": position,
            "swaps": [
                {"kind": swap["kind"], "volume": swap["volume"], "mints": sorted(swap["mints"])[:3]}
                for swap in swaps
            ],
            "mints": {},
        }
        for mint in list(mints)[:3]:
            detail["mints"][mint] = _mint_events(graph, mint, window, position, flags)[:40]
        details.append(detail)

    return details


def write(details, path):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"details": details}, f, ensure_ascii=False, indent=2)
    return path
