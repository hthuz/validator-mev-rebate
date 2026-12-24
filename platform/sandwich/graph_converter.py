"""
Graph converter for converting NetworkX graphs to PyTorch Geometric HeteroData

This module handles:
1. Node type mapping and indexing
2. Edge type mapping and conversion
3. Feature extraction for nodes and edges
4. Label conversion for supervised learning
"""
from typing import Dict, List, Tuple, Optional, Set
import torch
import networkx as nx
import numpy as np

from torch_geometric.data import HeteroData

from log import setup_logger

logger = setup_logger(__name__)


class GraphConverter:
    """Convert NetworkX MultiDiGraph to PyG HeteroData"""

    # Node types in order
    NODE_TYPES = ['transaction', 'wallet', 'token_account', 'program', 'mint']

    # Edge types as (source_type, edge_type, dest_type)
    # Based on actual graph structure analysis
    EDGE_TYPES = [
        # Transaction initiates program
        ('transaction', 'initiates', 'program'),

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
        - transaction: [fee_norm, num_transfers, num_instructions, position_norm,
                        success, num_initiated_programs]
        - wallet: [num_transactions, transfers_in, transfers_out, in_degree, out_degree,
                   sol_in_volume, sol_out_volume, token_in_volume, token_out_volume,
                   num_token_accounts_owned]
        - token_account: [num_transactions, transfers_in, transfers_out, in_degree,
                          out_degree, token_in_volume, token_out_volume, num_owner_wallets]
        - program: [is_dex, is_builtin, invoke_count, cpi_out_count, num_transactions]
        - mint: [num_transactions, num_holders, num_holder_wallets]
        """
        features = []

        for node in nodes:
            data = G.nodes[node]

            if node_type == 'transaction':
                feat = self._extract_transaction_features(G, node, data)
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

    def _extract_transaction_features(self, G: nx.MultiDiGraph, node, data: Dict) -> List[float]:
        """Structural features for a transaction node (6 dims, label-free)."""
        position = data.get('position_in_slot', 0) or 0
        position_norm = min(position / 2000.0, 1.0)

        stats = self._edge_amount_stats(G, node)

        return [
            self._log_norm(data.get('fee', 0), scale=15.0, cap=1.0),
            self._log_norm(data.get('num_transfers', 0), scale=5.0, cap=1.0),
            self._log_norm(data.get('num_instructions', 0), scale=5.0, cap=1.0),
            position_norm,
            1.0 if data.get('success', True) else 0.0,
            self._log_norm(stats['initiates_out'], scale=3.0, cap=1.0),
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
        Extract node-level labels for transaction nodes

        Labels:
        0 = normal transaction
        1 = frontrun
        2 = victim
        3 = backrun
        """
        labels = []

        for node in nodes:
            data = G.nodes[node]

            if data.get('is_sandwich', False):
                role = data.get('sandwich_role', '')
                if role == 'frontrun':
                    labels.append(1)
                elif role == 'victim':
                    labels.append(2)
                elif role == 'backrun':
                    labels.append(3)
                else:
                    labels.append(0)  # Unknown sandwich role
            else:
                labels.append(0)  # Normal transaction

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
