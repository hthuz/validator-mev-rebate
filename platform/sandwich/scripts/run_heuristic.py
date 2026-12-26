"""Run the simple heuristic sandwich detector and evaluate it against labels.

Usage:
    uv run python -m sandwich.scripts.run_heuristic --graph-dir output/graphs
"""

import argparse
import glob
import json
import os
import pickle

from log import setup_logger
from sandwich.heuristic import detect_sandwich

logger = setup_logger(__name__)


def _prf(tp: int, fp: int, fn: int):
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
    return precision, recall, f1


def main():
    parser = argparse.ArgumentParser(description="Heuristic sandwich detector baseline")
    parser.add_argument('--graph-dir', default='output/graphs')
    parser.add_argument('--output', default=None, help='Optional JSON output for per-slot predictions')
    parser.add_argument('--max-graphs', type=int, default=0)
    args = parser.parse_args()

    files = sorted(glob.glob(os.path.join(args.graph_dir, 'slot_*.pkl')))
    if args.max_graphs:
        files = files[:args.max_graphs]
    if not files:
        logger.error("No graphs found in %s", args.graph_dir)
        return

    # Node level (only labeled tx nodes) and graph level counters
    node_tp = node_fp = node_fn = node_tn = 0
    graph_tp = graph_fp = graph_fn = graph_tn = 0
    predictions = {}
    flagged_tx_total = 0

    for path in files:
        with open(path, 'rb') as f:
            G = pickle.load(f)

        slot = G.graph.get('slot', os.path.basename(path))
        flagged = detect_sandwich(G)
        flagged_tx_total += len(flagged)

        # Gold: labeled transaction nodes
        gold = set()
        for tx, data in G.nodes(data=True):
            if data.get('node_type') == 'transaction' and data.get('is_sandwich'):
                gold.add(tx)

        node_tp += len(flagged & gold)
        node_fp += len(flagged - gold)
        node_fn += len(gold - flagged)
        node_tn += sum(
            1 for n, d in G.nodes(data=True)
            if d.get('node_type') == 'transaction' and not d.get('is_sandwich')
            and n not in flagged
        )

        pred_pos = len(flagged) > 0
        true_pos = bool(G.graph.get('has_sandwich', False))
        if pred_pos and true_pos:
            graph_tp += 1
        elif pred_pos and not true_pos:
            graph_fp += 1
        elif not pred_pos and true_pos:
            graph_fn += 1
        else:
            graph_tn += 1

        if args.output:
            predictions[str(slot)] = sorted(
                G.nodes[n].get('signature', n) for n in flagged
            )

    n_prec, n_rec, n_f1 = _prf(node_tp, node_fp, node_fn)
    g_prec, g_rec, g_f1 = _prf(graph_tp, graph_fp, graph_fn)
    n_acc = (node_tp + node_tn) / (node_tp + node_fp + node_fn + node_tn)
    g_acc = (graph_tp + graph_tn) / (graph_tp + graph_fp + graph_fn + graph_tn)

    print(f"Graphs evaluated: {len(files)}")
    print(f"Flagged transactions: {flagged_tx_total}")
    print()
    print("Node-level (sandwich transaction):")
    print(f"  TP={node_tp} FP={node_fp} FN={node_fn} TN={node_tn}")
    print(f"  Accuracy={n_acc:.4f} Precision={n_prec:.3f} Recall={n_rec:.3f} F1={n_f1:.3f}")
    print()
    print("Graph-level (slot contains sandwich):")
    print(f"  TP={graph_tp} FP={graph_fp} FN={graph_fn} TN={graph_tn}")
    print(f"  Accuracy={g_acc:.4f} Precision={g_prec:.3f} Recall={g_rec:.3f} F1={g_f1:.3f}")

    if args.output:
        os.makedirs(os.path.dirname(args.output) or '.', exist_ok=True)
        with open(args.output, 'w') as f:
            json.dump(predictions, f, indent=2)
        print(f"\nPredictions saved to {args.output}")


if __name__ == '__main__':
    main()
