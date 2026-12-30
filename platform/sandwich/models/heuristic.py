"""Simple heuristic sandwich detector.

Intentionally simple rule (used as a baseline against the GNN):

For each token mint, look at swaps ordered by slot position.
If the *same signer* does a BUY at position i and a SELL at position k > i,
and there is at least one BUY by a *different* signer in between, then flag:
  - the buy at i        -> frontrun
  - the largest middle buy -> victim
  - the sell at k       -> backrun

Only explicit buy/sell swap kinds are considered; generic 'swap' events
(direction not decoded) are ignored, which is exactly the kind of complex
pattern a heuristic tends to miss and the GNN can learn.
"""

from typing import Dict, List, Set, Tuple

import networkx as nx

from sandwich.graphs.schema import EdgeType, NodeType

Event = Tuple[int, str, str, str, float]  # (position, tx_node, signer, kind, volume)


def _tx_swaps(G: nx.MultiDiGraph, tx: str) -> List[Tuple[str, float, Set[str]]]:
    """Return (swap_kind, token_volume, mints) for swaps executed by a tx."""
    result = []
    for _, swap, attrs in G.out_edges(tx, data=True):
        if attrs.get('edge_type') != EdgeType.EXECUTES:
            continue
        data = G.nodes[swap]
        kind = data.get('swap_kind', 'other')
        volume = float(data.get('token_volume', 0) or 0)
        mints = {
            dst for _, dst, a in G.out_edges(swap, data=True)
            if a.get('edge_type') == EdgeType.TOUCHES
            and G.nodes[dst].get('node_type') == NodeType.MINT
        }
        result.append((kind, volume, mints))
    return result


def detect_sandwich(G: nx.MultiDiGraph) -> Set[str]:
    """Return the set of transaction node ids flagged as sandwich parts."""
    events: Dict[str, List[Event]] = {}

    for tx, data in G.nodes(data=True):
        if data.get('node_type') != NodeType.TRANSACTION:
            continue
        signer = data.get('signer')
        if not signer:
            continue
        pos = int(data.get('position_in_slot', 0) or 0)
        for kind, volume, mints in _tx_swaps(G, tx):
            if kind not in ('buy', 'sell'):
                continue
            for mint in mints:
                events.setdefault(mint, []).append((pos, tx, signer, kind, volume))

    flagged: Set[str] = set()

    for mint, evs in events.items():
        buys = sorted([e for e in evs if e[3] == 'buy'])
        sells = sorted([e for e in evs if e[3] == 'sell'])
        if not buys or not sells:
            continue

        for frontrun in buys:
            for backrun in sells:
                if backrun[0] <= frontrun[0]:
                    continue
                if backrun[2] != frontrun[2]:  # same attacker signer
                    continue
                middle = [
                    e for e in buys
                    if frontrun[0] < e[0] < backrun[0] and e[2] != frontrun[2]
                ]
                if not middle:
                    continue
                victim = max(middle, key=lambda e: e[4])
                flagged.update({frontrun[1], victim[1], backrun[1]})

    return flagged
