"""
Graph converter for converting NetworkX graphs to PyTorch Geometric HeteroData

This module handles:
1. Node type mapping and indexing
2. Edge type mapping and conversion
3. Feature extraction for nodes and edges
4. Label conversion for supervised learning
"""
from typing import Any, Dict, List, Tuple, Optional, Set
import torch
import networkx as nx
import numpy as np

from torch_geometric.data import HeteroData

from sandwich.parsing.programs import DEX_PROGRAMS
from log import setup_logger

logger = setup_logger(__name__)

# Stable integer id per known DEX program (used as the swap node dex_id feature)
DEX_INDEX = {program_id: idx for idx, program_id in enumerate(DEX_PROGRAMS)}
SWAP_KIND_INDEX = {'buy': 0, 'sell': 1, 'swap': 2, 'other': 3}

# 各节点类型的特征列名，顺序必须与下方 _extract_*_features 的返回值一致。
# 解释分析（evaluation/explain）用它把特征下标翻译成可读名字。
NODE_FEATURE_NAMES = {
    'transaction': [
        'fee_log', 'position', 'num_transfers', 'num_token_transfers',
        'num_sol_transfers', 'num_instructions', 'num_swaps', 'num_unique_mints',
        'num_initiated_programs', 'success', 'signer_tx_count',
        'signer_prev_gap', 'signer_next_gap', 'mint_tx_count',
    ],
    'swap': [
        'dex_id', 'kind_buy', 'kind_sell', 'kind_swap', 'kind_other', 'is_inner',
        'stack_height', 'outer_index', 'inner_index', 'token_volume', 'sol_volume',
        'num_transfers', 'num_sol_transfers', 'num_accounts', 'arg_amount_total',
        'arg_amount_max',
    ],
    'wallet': [
        'num_transactions', 'transfers_in', 'transfers_out', 'in_degree', 'out_degree',
        'sol_in_volume', 'sol_out_volume', 'token_in_volume', 'token_out_volume',
        'num_token_accounts_owned',
    ],
    'token_account': [
        'num_transactions', 'transfers_in', 'transfers_out', 'in_degree', 'out_degree',
        'token_in_volume', 'token_out_volume', 'num_owner_wallets',
    ],
    'program': ['is_dex', 'is_builtin', 'invoke_count', 'cpi_out_count', 'num_transactions'],
    'mint': ['num_transactions', 'num_holders', 'num_holder_wallets'],
}


class GraphConverter:
    """Convert NetworkX MultiDiGraph to PyG HeteroData"""

    # Node types in order
    NODE_TYPES = ['transaction', 'swap', 'wallet', 'token_account', 'program', 'mint']

    # Edge types as (source_type, edge_type, dest_type)
    EDGE_TYPES = [
        # Transaction initiates program
        ('transaction', 'initiates', 'program'),

        # Transaction executes a DEX swap event
        ('transaction', 'executes', 'swap'),
        ('swap', 'via', 'program'),

        # Transaction / swap directly touch the entities they involve
        ('transaction', 'touches_wallet', 'wallet'),
        ('transaction', 'touches_token_account', 'token_account'),
        ('transaction', 'touches_mint', 'mint'),
        ('swap', 'touches_token_account', 'token_account'),
        ('swap', 'touches_mint', 'mint'),

        # Transaction signer (fee payer). Attacker frontrun/backrun share a signer,
        # which is a real signal the GNN can exploit through message passing.
        ('transaction', 'signer', 'wallet'),

        # Transaction ordering within a slot
        ('transaction', 'precedes', 'transaction'),

        # Program invokes program (CPI)
        ('program', 'invoke', 'program'),

        # Token transfers (most common: token_account to token_account)
        ('token_account', 'transfer', 'token_account'),
        ('wallet', 'transfer', 'token_account'),
        ('token_account', 'transfer', 'wallet'),

        # SOL transfers
        ('wallet', 'sol_transfer', 'wallet'),
        ('wallet', 'sol_transfer', 'token_account'),

        # Ownership
        ('wallet', 'own', 'token_account'),
        ('token_account', 'own', 'token_account'),

        # Mint relationships
        ('token_account', 'has_mint', 'mint'),
    ]

    # Reverse edges so that transaction/swap nodes actually receive messages.
    # Without these, no edge ever points *into* a transaction node and the GNN's
    # transaction embeddings stay at their input projection (i.e. it degenerates
    # into an MLP).
    REVERSE_EDGE_MAP = {
        ('transaction', 'initiates', 'program'): ('program', 'initiates', 'transaction'),
        ('transaction', 'executes', 'swap'): ('swap', 'executes', 'transaction'),
        ('swap', 'via', 'program'): ('program', 'via', 'swap'),
        ('transaction', 'touches_wallet', 'wallet'): ('wallet', 'touches_wallet', 'transaction'),
        ('transaction', 'touches_token_account', 'token_account'):
            ('token_account', 'touches_token_account', 'transaction'),
        ('transaction', 'touches_mint', 'mint'): ('mint', 'touches_mint', 'transaction'),
        ('transaction', 'signer', 'wallet'): ('wallet', 'signer', 'transaction'),
    }

    # Self-relation that should be made bidirectional (order both ways)
    BIDIRECTIONAL_EDGE_TYPES = [('transaction', 'precedes', 'transaction')]

    def __init__(self):
        logger.info("Initialized GraphConverter")

    def to_pyg_hetero(
        self,
        G: nx.MultiDiGraph,
        include_node_features: bool = True,
        include_edge_features: bool = True
    ) -> HeteroData:
        """
        Convert NetworkX graph to PyG HeteroData

        Args:
            G: NetworkX MultiDiGraph with node and edge attributes
            include_node_features: Whether to extract node features
            include_edge_features: Whether to extract edge features

        Returns:
            PyG HeteroData object ready for GNN
        """
        data = HeteroData()

        # Store graph metadata
        data.slot = G.graph.get('slot')
        data.has_sandwich = G.graph.get('has_sandwich', False)
        data.num_sandwich_txs = G.graph.get('num_sandwich_txs', 0)

        # Build node mappings: node_id -> index for each type
        node_mappings = self._build_node_mappings(G)

        # Add nodes and features
        for node_type in self.NODE_TYPES:
            nodes = node_mappings[node_type]['nodes']
            node_to_idx = node_mappings[node_type]['mapping']

            if len(nodes) == 0:
                logger.debug(f"No nodes of type '{node_type}' in graph")
                continue

            # Node features
            if include_node_features:
                features = self._extract_node_features(G, nodes, node_type)
                data[node_type].x = torch.tensor(features, dtype=torch.float)
            else:
                # Placeholder features (all zeros)
                data[node_type].x = torch.zeros((len(nodes), 1), dtype=torch.float)

            data[node_type].num_nodes = len(nodes)

            # Node labels (for transaction nodes)
            if node_type == 'transaction':
                node_labels = self._extract_node_labels(G, nodes)
                data[node_type].y = torch.tensor(node_labels, dtype=torch.long)

            logger.debug(f"Added {len(nodes)} {node_type} nodes")

        # Add edges and features
        for src_type, edge_type, dst_type in self.EDGE_TYPES:
            # Skip if either node type doesn't exist
            if src_type not in node_mappings or dst_type not in node_mappings:
                continue

            if len(node_mappings[src_type]['nodes']) == 0 or len(node_mappings[dst_type]['nodes']) == 0:
                continue

            edges = self._extract_edges(G, src_type, edge_type, dst_type, node_mappings)

            if len(edges) == 0:
                logger.debug(f"No edges of type ({src_type}, {edge_type}, {dst_type})")
                continue

            # Convert to edge_index (COO format)
            edge_index, edge_attrs = self._convert_edges_to_coo(edges)
            data[src_type, edge_type, dst_type].edge_index = edge_index

            # Edge features
            if include_edge_features and edge_attrs:
                edge_features = self._extract_edge_features(edge_attrs, edge_type)
                if edge_features is not None:
                    data[src_type, edge_type, dst_type].edge_attr = torch.tensor(
                        edge_features, dtype=torch.float
                    )

            logger.debug(f"Added {len(edges)} ({src_type}, {edge_type}, {dst_type}) edges")

        # Add reverse edges so transaction/swap nodes receive message-passing updates
        for forward, reverse in self.REVERSE_EDGE_MAP.items():
            if forward in data.edge_types and reverse not in data.edge_types:
                data[reverse].edge_index = data[forward].edge_index.flip(0)

        # Make ordering relations bidirectional
        for edge_type in self.BIDIRECTIONAL_EDGE_TYPES:
            if edge_type in data.edge_types:
                ei = data[edge_type].edge_index
                data[edge_type].edge_index = torch.cat([ei, ei.flip(0)], dim=1)

        # Graph-level label
        data.y = torch.tensor([1 if data.has_sandwich else 0], dtype=torch.long)

        logger.info(f"Converted graph: {data.num_nodes} total nodes, {data.num_edges} total edges")

        return data

    def _build_node_mappings(self, G: nx.MultiDiGraph) -> Dict[str, Dict]:
        """
        Build node mappings for each node type

        Returns:
            Dict mapping node_type -> {'nodes': [...], 'mapping': {node_id: idx}}
        """
        mappings = {}

        for node_type in self.NODE_TYPES:
            nodes = [
                n for n, d in G.nodes(data=True)
                if d.get('node_type') == node_type
            ]
            node_to_idx = {node: i for i, node in enumerate(nodes)}

            mappings[node_type] = {
                'nodes': nodes,
                'mapping': node_to_idx
            }

        return mappings

    def _extract_node_features(
        self,
        G: nx.MultiDiGraph,
        nodes: List,
        node_type: str
    ) -> np.ndarray:
        """
        Extract features for nodes of a specific type

        Feature dimensions by node type (no label-derived fields allowed):
        - transaction: [fee_log, position, num_transfers, num_token_transfers,
                        num_sol_transfers, num_instructions, num_swaps,
                        num_unique_mints, num_initiated_programs, success,
                        signer_tx_count, signer_prev_gap, signer_next_gap, mint_tx_count]
        - swap: [dex_id, kind_onehot(4), is_inner, stack_height, outer_index,
                 inner_index, token_volume, sol_volume, num_transfers,
                 num_sol_transfers, num_accounts, arg_amount_total, arg_amount_max]
        - wallet: [num_transactions, transfers_in, transfers_out, in_degree, out_degree,
                   sol_in_volume, sol_out_volume, token_in_volume, token_out_volume,
                   num_token_accounts_owned]
        - token_account: [num_transactions, transfers_in, transfers_out, in_degree,
                          out_degree, token_in_volume, token_out_volume, num_owner_wallets]
        - program: [is_dex, is_builtin, invoke_count, cpi_out_count, num_transactions]
        - mint: [num_transactions, num_holders, num_holder_wallets]
        """
        features = []

        # Precompute per-slot transaction context (signer / mint adjacency) once
        tx_context = self._build_tx_context(G) if node_type == 'transaction' else None

        for node in nodes:
            data = G.nodes[node]

            if node_type == 'transaction':
                feat = self._extract_transaction_features(G, node, data, tx_context)
            elif node_type == 'swap':
                feat = self._extract_swap_features(G, node, data)
            elif node_type == 'wallet':
                feat = self._extract_wallet_features(G, node, data)
            elif node_type == 'token_account':
                feat = self._extract_token_account_features(G, node, data)
            elif node_type == 'program':
                feat = self._extract_program_features(G, node, data)
            elif node_type == 'mint':
                feat = self._extract_mint_features(G, node, data)
            else:
                feat = [0.0]  # Fallback

            features.append(feat)

        return np.array(features, dtype=np.float32)

    @staticmethod
    def _log_norm(value, scale: float = 1.0, cap: Optional[float] = None) -> float:
        """log1p-based normalization so large counts/volumes stay in a small range."""
        x = np.log1p(max(float(value or 0), 0.0)) / scale
        if cap is not None:
            x = min(x, cap)
        return float(x)

    @staticmethod
    def _edge_amount_stats(G: nx.MultiDiGraph, node) -> Dict[str, float]:
        """
        Aggregate incident edge amounts/counts for a node.

        Only walks this node's own edges, so the cost is O(degree) per node.
        """
        stats = {
            'sol_in': 0.0, 'sol_out': 0.0,
            'token_in': 0.0, 'token_out': 0.0,
            'own_in': 0, 'own_out': 0,
            'has_mint_in': 0, 'has_mint_out': 0,
            'invoke_in': 0, 'invoke_out': 0,
            'initiates_out': 0,
        }

        for _, _, attrs in G.in_edges(node, data=True):
            et = attrs.get('edge_type')
            if et == 'sol_transfer':
                stats['sol_in'] += float(attrs.get('amount') or 0)
            elif et == 'transfer':
                stats['token_in'] += float(attrs.get('amount') or 0)
            elif et == 'own':
                stats['own_in'] += 1
            elif et == 'has_mint':
                stats['has_mint_in'] += 1
            elif et == 'invoke':
                stats['invoke_in'] += 1

        for _, _, attrs in G.out_edges(node, data=True):
            et = attrs.get('edge_type')
            if et == 'sol_transfer':
                stats['sol_out'] += float(attrs.get('amount') or 0)
            elif et == 'transfer':
                stats['token_out'] += float(attrs.get('amount') or 0)
            elif et == 'own':
                stats['own_out'] += 1
            elif et == 'has_mint':
                stats['has_mint_out'] += 1
            elif et == 'invoke':
                stats['invoke_out'] += 1
            elif et == 'initiates':
                stats['initiates_out'] += 1

        return stats

    def _build_tx_context(self, G: nx.MultiDiGraph) -> Dict[str, Any]:
        """
        Precompute slot-level adjacency used by transaction node features:
        - signer -> sorted positions of transactions signed by that wallet
        - mint   -> sorted positions of transactions touching that mint

        These are derived purely from existing graph structure (signer edges and
        touches_mint edges), no synthetic values.
        """
        signers: Dict[str, List[int]] = {}
        mints: Dict[str, List[int]] = {}

        for node, d in G.nodes(data=True):
            if d.get('node_type') != 'transaction':
                continue
            pos = d.get('position_in_slot', 0) or 0

            signer = d.get('signer')
            if signer:
                signers.setdefault(signer, []).append(pos)

            for _, dst, attrs in G.out_edges(node, data=True):
                if attrs.get('edge_type') == 'touches_mint':
                    mints.setdefault(dst, []).append(pos)

        for positions in signers.values():
            positions.sort()
        for positions in mints.values():
            positions.sort()

        return {'signers': signers, 'mints': mints}

    def _extract_transaction_features(self, G: nx.MultiDiGraph, node, data: Dict,
                                      ctx: Optional[Dict[str, Any]] = None) -> List[float]:
        """Structural features for a transaction node (14 dims, label-free).

        `position_in_slot` is intentionally kept raw (not normalized) so the model
        sees the true ordering distance between transactions. The extra tail
        features encode sandwich-relevant adjacency: how many transactions share
        this signer / mint and how far the nearest same-signer neighbours are.
        """
        stats = self._edge_amount_stats(G, node)
        pos = int(data.get('position_in_slot', 0) or 0)

        # Signer adjacency
        signer_count = 0
        prev_gap = -1.0
        next_gap = -1.0
        signer = data.get('signer')
        if ctx and signer and signer in ctx['signers']:
            positions = ctx['signers'][signer]
            signer_count = len(positions)
            idx = positions.index(pos) if pos in positions else None
            if idx is not None:
                if idx > 0:
                    prev_gap = float(pos - positions[idx - 1])
                if idx + 1 < len(positions):
                    next_gap = float(positions[idx + 1] - pos)

        # Mint co-occurrence: how crowded is the busiest mint this tx touches
        mint_count = 0
        if ctx:
            for _, dst, attrs in G.out_edges(node, data=True):
                if attrs.get('edge_type') == 'touches_mint' and dst in ctx['mints']:
                    mint_count = max(mint_count, len(ctx['mints'][dst]))

        return [
            self._log_norm(data.get('fee', 0), scale=15.0, cap=1.0),
            float(pos),                                       # raw position
            float(data.get('num_transfers', 0) or 0),
            float(data.get('num_token_transfers', 0) or 0),
            float(data.get('num_sol_transfers', 0) or 0),
            float(data.get('num_instructions', 0) or 0),
            float(data.get('num_swaps', 0) or 0),
            float(data.get('num_unique_mints', 0) or 0),
            float(stats['initiates_out']),
            1.0 if data.get('success', True) else 0.0,
            self._log_norm(signer_count, scale=3.0),          # txs sharing this signer
            prev_gap,                                         # gap to previous same-signer tx
            next_gap,                                         # gap to next same-signer tx
            self._log_norm(mint_count, scale=5.0),            # busiest shared-mint crowd size
        ]

    def _extract_swap_features(self, G: nx.MultiDiGraph, node, data: Dict) -> List[float]:
        """Features for a DEX swap event node (16 dims)."""
        dex_id = float(DEX_INDEX.get(data.get('program_id'), -1))
        kind = SWAP_KIND_INDEX.get(data.get('swap_kind', 'other'), 3)
        kind_onehot = [1.0 if kind == k else 0.0 for k in range(4)]

        return [
            dex_id,
            *kind_onehot,
            1.0 if data.get('is_inner') else 0.0,
            float(data.get('stack_height', 1) or 1),
            float(data.get('outer_index', 0) or 0),
            float(data.get('inner_index', -1)),
            self._log_norm(data.get('token_volume', 0), scale=30.0, cap=1.0),
            self._log_norm(data.get('sol_volume', 0), scale=15.0, cap=1.0),
            float(data.get('num_transfers', 0) or 0),
            float(data.get('num_sol_transfers', 0) or 0),
            float(data.get('num_accounts', 0) or 0),
            self._log_norm(data.get('arg_amount_total', 0), scale=30.0, cap=1.0),
            self._log_norm(data.get('arg_amount_max', 0), scale=30.0, cap=1.0),
        ]

    def _extract_wallet_features(self, G: nx.MultiDiGraph, node, data: Dict) -> List[float]:
        """Structural features for a wallet node (10 dims)."""
        stats = self._edge_amount_stats(G, node)

        return [
            self._log_norm(data.get('num_transactions', 0), scale=3.0),
            self._log_norm(data.get('transfers_in', 0), scale=3.0),
            self._log_norm(data.get('transfers_out', 0), scale=3.0),
            self._log_norm(G.in_degree(node), scale=3.0),
            self._log_norm(G.out_degree(node), scale=3.0),
            self._log_norm(stats['sol_in'], scale=15.0, cap=1.0),
            self._log_norm(stats['sol_out'], scale=15.0, cap=1.0),
            self._log_norm(stats['token_in'], scale=30.0, cap=1.0),
            self._log_norm(stats['token_out'], scale=30.0, cap=1.0),
            self._log_norm(stats['own_out'], scale=3.0),
        ]

    def _extract_token_account_features(self, G: nx.MultiDiGraph, node, data: Dict) -> List[float]:
        """Structural features for a token account node (8 dims)."""
        stats = self._edge_amount_stats(G, node)

        return [
            self._log_norm(data.get('num_transactions', 0), scale=3.0),
            self._log_norm(data.get('transfers_in', 0), scale=3.0),
            self._log_norm(data.get('transfers_out', 0), scale=3.0),
            self._log_norm(G.in_degree(node), scale=3.0),
            self._log_norm(G.out_degree(node), scale=3.0),
            self._log_norm(stats['token_in'], scale=30.0, cap=1.0),
            self._log_norm(stats['token_out'], scale=30.0, cap=1.0),
            self._log_norm(stats['own_in'], scale=3.0),
        ]

    def _extract_program_features(self, G: nx.MultiDiGraph, node, data: Dict) -> List[float]:
        """Structural features for a program node (5 dims)."""
        stats = self._edge_amount_stats(G, node)

        return [
            1.0 if data.get('is_dex', False) else 0.0,
            1.0 if data.get('is_builtin', False) else 0.0,
            self._log_norm(G.in_degree(node), scale=3.0),
            self._log_norm(stats['invoke_out'], scale=3.0),
            self._log_norm(data.get('num_transactions', 0), scale=3.0),
        ]

    def _extract_mint_features(self, G: nx.MultiDiGraph, node, data: Dict) -> List[float]:
        """Structural features for a mint node (3 dims)."""
        # Distinct wallets owning token accounts that hold this mint
        holder_wallets = set()
        for ta in G.predecessors(node):
            for wallet in G.predecessors(ta):
                if G.nodes[wallet].get('node_type') == 'wallet':
                    holder_wallets.add(wallet)

        return [
            self._log_norm(data.get('num_transactions', 0), scale=3.0),
            self._log_norm(G.in_degree(node), scale=3.0),
            self._log_norm(len(holder_wallets), scale=3.0),
        ]

    def _extract_node_labels(self, G: nx.MultiDiGraph, nodes: List) -> List[int]:
        """
        Extract node-level labels for transaction nodes.

        Binary task:
        0 = normal transaction
        1 = sandwich transaction (frontrun / victim / backrun)

        Role detail is intentionally collapsed; 4-class role labels are too rare
        and not identifiable from per-node structure. The role is still available
        on the graph node attributes if a finer task is needed later.
        """
        labels = []

        for node in nodes:
            data = G.nodes[node]
            labels.append(1 if data.get('is_sandwich', False) else 0)

        return labels

    def _extract_edges(
        self,
        G: nx.MultiDiGraph,
        src_type: str,
        edge_type: str,
        dst_type: str,
        node_mappings: Dict
    ) -> List[Tuple]:
        """Extract edges of a specific type with attributes"""
        edges = []

        src_mapping = node_mappings[src_type]['mapping']
        dst_mapping = node_mappings[dst_type]['mapping']

        for u, v, key, attrs in G.edges(keys=True, data=True):
            if attrs.get('edge_type') != edge_type:
                continue

            # Check if nodes are of correct types
            u_type = G.nodes[u].get('node_type')
            v_type = G.nodes[v].get('node_type')

            if u_type == src_type and v_type == dst_type:
                if u in src_mapping and v in dst_mapping:
                    src_idx = src_mapping[u]
                    dst_idx = dst_mapping[v]
                    edges.append((src_idx, dst_idx, attrs))

        return edges

    def _convert_edges_to_coo(self, edges: List[Tuple]) -> Tuple[torch.Tensor, List[Dict]]:
        """Convert edge list to COO format (edge_index)"""
        if len(edges) == 0:
            return torch.empty((2, 0), dtype=torch.long), []

        src_indices = [e[0] for e in edges]
        dst_indices = [e[1] for e in edges]
        edge_attrs = [e[2] for e in edges]

        edge_index = torch.tensor([src_indices, dst_indices], dtype=torch.long)

        return edge_index, edge_attrs

    def _extract_edge_features(self, edge_attrs: List[Dict], edge_type: str) -> Optional[np.ndarray]:
        """
        Extract features for edges

        Feature dimensions by edge type:
        - transfer: [log_amount, decimals, is_inner, stack_height]
        - sol_transfer: [log_lamports, is_inner, stack_height]
        - invoke: [depth, stack_height]
        - others: None (no features)
        """
        if edge_type in ['transfer', 'sol_transfer']:
            features = []
            for attrs in edge_attrs:
                amount = attrs.get('amount', 0)
                log_amount = np.log1p(float(amount)) / 30.0  # Normalize

                decimals = attrs.get('decimals', 9)
                decimals = 9 if decimals is None else decimals
                is_inner = 1.0 if attrs.get('is_inner', False) else 0.0
                stack_height = attrs.get('stack_height', 1)
                stack_height = float(stack_height) if stack_height is not None else 1.0

                if edge_type == 'transfer':
                    feat = [log_amount, float(decimals), is_inner, stack_height]
                else:  # sol_transfer
                    feat = [log_amount, is_inner, stack_height]

                features.append(feat)

            return np.array(features, dtype=np.float32)

        elif edge_type == 'invoke':
            features = []
            for attrs in edge_attrs:
                depth = attrs.get('depth', 1)
                depth = float(depth) if depth is not None else 1.0
                stack_height = attrs.get('stack_height', 1)
                stack_height = float(stack_height) if stack_height is not None else 1.0
                feat = [depth, stack_height]
                features.append(feat)

            return np.array(features, dtype=np.float32)

        else:
            # No features for own, has_mint, initiates
            return None
