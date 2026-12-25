"""Compare GNN predictions with the heuristic baseline and surface GNN-only cases.

Finds transactions that the GNN flags as sandwich but that are (a) not flagged by
the simple heuristic and (b) not labelled as sandwich in ClickHouse. These are the
candidates worth manual inspection — they may be complex sandwiches a rule misses.

Usage:
    uv run python -m sandwich.scripts.compare_gnn_heuristic \
        --model-dir output/gnn_models_simple \
        --dataset-dir output/pyg_dataset \
        --graph-dir output/graphs \
        --heuristic-json output/heuristic_predictions.json \
        --threshold 0.8 --top 10
"""

import argparse
import json
import os
import pickle

import torch

from log import setup_logger
from sandwich.models import create_model

logger = setup_logger(__name__)


def _load_model(model_dir):
    from sandwich.graph_converter import GraphConverter

    ckpt = torch.load(os.path.join(model_dir, 'best_model.pt'), map_location='cpu', weights_only=False)
    config = ckpt['args']
    state = ckpt['model_state_dict']

    # Reconstruct architecture from the checkpoint
    node_feature_dims = {}
    for key, value in state.items():
        if key.startswith('input_projs.') and key.endswith('.0.weight'):
            node_type = key.split('.')[1]
            node_feature_dims[node_type] = value.shape[1]

    present_edges = set()
    for key in state:
        if '.convs.<' in key:
            inner = key.split('<', 1)[1].split('>', 1)[0]
            for sep in ('___', '__'):
                parts = inner.split(sep)
                if len(parts) == 3:
                    present_edges.add(tuple(parts))
                    break

    # Use the canonical construction order, NOT an unordered set: the node readout
    # concatenates neighbours per incoming relation, so order must match training.
    canonical_edges = list(GraphConverter.EDGE_TYPES)
    for rev in GraphConverter.REVERSE_EDGE_MAP.values():
        if rev not in canonical_edges:
            canonical_edges.append(rev)
    edge_types = [et for et in canonical_edges if et in present_edges]
    node_types = [nt for nt in GraphConverter.NODE_TYPES if nt in node_feature_dims]

    model = create_model(
        model_type=config['model_type'],
        node_types=node_types,
        edge_types=edge_types,
        node_feature_dims=node_feature_dims,
        hidden_dim=config['hidden_dim'],
        num_layers=config['num_layers'],
        dropout=config['dropout'],
        pooling=config.get('pooling', 'mean'),
        heads=config.get('gat_heads', 4),
    )
    model.load_state_dict(state)
    model.eval()
    return model


@torch.no_grad()
def _node_probs(model, data):
    x_dict = {nt: data[nt].x for nt in data.node_types if 'x' in data[nt]}
    edge_index_dict = {et: data[et].edge_index for et in data.edge_types}
    batch_dict = {nt: torch.zeros(data[nt].x.shape[0], dtype=torch.long)
                  for nt in data.node_types if 'x' in data[nt]}
    _, node_logits = model(x_dict, edge_index_dict, batch_dict)
    return node_logits.softmax(dim=1)[:, 1].cpu().numpy()


def _swap_list(G, tx):
    out = []
    for _, swap, attrs in G.out_edges(tx, data=True):
        if attrs.get('edge_type') != 'executes':
            continue
        sd = G.nodes[swap]
        mints = {dst for _, dst, a in G.out_edges(swap, data=True)
                 if a.get('edge_type') == 'touches_mint'}
        out.append((sd.get('swap_kind', 'other'), float(sd.get('token_volume', 0) or 0), mints))
    return out


def _mint_events(G, mint, window, center_pos, sig_to_prob, ck_labels, heur_set):
    events = []
    for tx, d in G.nodes(data=True):
        if d.get('node_type') != 'transaction':
            continue
        pos = int(d.get('position_in_slot', 0) or 0)
        if abs(pos - center_pos) > window:
            continue
        for kind, vol, mints in _swap_list(G, tx):
            if mint not in mints:
                continue
            sig = d.get('signature', '')
            events.append({
                'pos': pos, 'sig': sig, 'signer': str(d.get('signer', ''))[:12],
                'kind': kind, 'volume': round(vol, 2),
                'ck': ck_labels.get(sig, 0), 'heur': sig in heur_set,
                'gnn_prob': round(float(sig_to_prob.get(sig, 0.0)), 4),
            })
    events.sort(key=lambda e: e['pos'])
    return events


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--model-dir', default='output/gnn_models_simple')
    parser.add_argument('--dataset-dir', default='output/pyg_dataset')
    parser.add_argument('--graph-dir', default='output/graphs')
    parser.add_argument('--heuristic-json', default='output/heuristic_predictions.json')
    parser.add_argument('--threshold', type=float, default=0.8)
    parser.add_argument('--top', type=int, default=10)
    parser.add_argument('--window', type=int, default=15)
    parser.add_argument('--split', default='test')
    parser.add_argument('--output-json', default='output/gnn_only_cases.json')
    args = parser.parse_args()

    proc = os.path.join(args.dataset_dir, 'processed')
    with open(os.path.join(proc, 'split.json')) as f:
        split = json.load(f)
    ids = split.get(args.split, split['test'])

    with open(args.heuristic_json) as f:
        heur = json.load(f)

    model = _load_model(args.model_dir)

    cases = []
    slot_cache = {}

    for idx in ids:
        d = torch.load(os.path.join(proc, f'data_{idx}.pt'), weights_only=False)
        slot = int(d.slot)
        graph_path = os.path.join(args.graph_dir, f'slot_{slot}.pkl')
        if not os.path.exists(graph_path):
            continue
        with open(graph_path, 'rb') as f:
            G = pickle.load(f)

        tx_nodes = [n for n, nd in G.nodes(data=True) if nd.get('node_type') == 'transaction']
        sigs = [G.nodes[n].get('signature', '') for n in tx_nodes]
        if len(sigs) != d['transaction'].x.shape[0]:
            continue

        probs = _node_probs(model, d)
        sig_to_prob = dict(zip(sigs, probs))
        ck_labels = {s: int(y) for s, y in zip(sigs, d['transaction'].y.tolist())}
        heur_set = set(heur.get(str(slot), []))
        slot_cache[slot] = (G, tx_nodes, sigs, sig_to_prob, ck_labels, heur_set)

        for node, sig in zip(tx_nodes, sigs):
            prob = float(sig_to_prob[sig])
            if prob < args.threshold:
                continue
            if ck_labels.get(sig, 0) == 1 or sig in heur_set:
                continue
            nd = G.nodes[node]
            cases.append({'slot': slot, 'sig': sig, 'prob': prob,
                          'pos': int(nd.get('position_in_slot', 0) or 0),
                          'signer': str(nd.get('signer', ''))[:12]})

    cases.sort(key=lambda c: c['prob'], reverse=True)
    print(f"GNN-only candidates (CK=0, heuristic=miss, prob>={args.threshold}): {len(cases)}")
    for c in cases[:args.top]:
        print(f"  slot={c['slot']} pos={c['pos']:4d} prob={c['prob']:.3f} "
              f"signer={c['signer']} sig={c['sig']}")

    details = []
    for c in cases[:args.top]:
        G, tx_nodes, sigs, sig_to_prob, ck_labels, heur_set = slot_cache[c['slot']]
        tx_node = next(n for n, nd in G.nodes(data=True)
                       if nd.get('node_type') == 'transaction' and nd.get('signature') == c['sig'])
        my_swaps = _swap_list(G, tx_node)
        mints = set().union(*[m for _, _, m in my_swaps]) if my_swaps else set()

        det = {'slot': c['slot'], 'sig': c['sig'], 'prob': round(c['prob'], 4),
               'pos': c['pos'], 'signer': c['signer'],
               'swaps': [{'kind': k, 'volume': round(v, 2), 'mints': sorted(m)[:3]}
                         for k, v, m in my_swaps],
               'mints': {}}
        for mint in list(mints)[:3]:
            det['mints'][mint] = _mint_events(
                G, mint, args.window, int(c['pos']), sig_to_prob, ck_labels, heur_set)[:40]
        details.append(det)

    os.makedirs(os.path.dirname(args.output_json) or '.', exist_ok=True)
    with open(args.output_json, 'w') as f:
        json.dump({'cases': cases, 'details': details}, f, indent=2)
    print(f"\nSaved detailed cases to {args.output_json}")


if __name__ == '__main__':
    main()
