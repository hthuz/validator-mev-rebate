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

# 延迟导入torch_geometric，避免初始化时的兼容性问题
try:
    from torch_geometric.data import HeteroData
except AttributeError:
    # torch.jit兼容性问题的临时解决方案
    import torch.jit
    if not hasattr(torch.jit, 'script'):
        # 添加一个临时的script属性
        torch.jit.script = lambda x: x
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

        Feature dimensions by node type:
        - transaction: [fee_norm, num_transfers, num_instructions, position_norm,
                        success, is_sandwich, role_frontrun, role_victim, role_backrun]
        - wallet: [num_tx, transfers_in, transfers_out, in_degree, out_degree, is_frequent]
        - token_account: [num_tx, transfers_in, transfers_out, in_degree]
        - program: [is_dex, is_builtin, invoke_count, one_hot_1, one_hot_2]
        - mint: [num_tx, num_holders, total_volume_norm]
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

    def _extract_transaction_features(self, G: nx.MultiDiGraph, node, data: Dict) -> List[float]:
        """Extract features for transaction nodes (9 dims)"""
        # Normalize fee (log scale)
        fee = data.get('fee', 0)
        fee_norm = np.log1p(fee) / 15.0  # Roughly normalize to [0, 1]

        # Number of transfers
        num_transfers = data.get('num_transfers', 0)

        # Position in slot (normalized)
        position = data.get('position_in_slot', 0)
        position_norm = min(position / 2000.0, 1.0)  # Assume max 2000 txs per slot

        # Success flag
        success = 1.0 if data.get('success', True) else 0.0

        # Sandwich labels
        is_sandwich = 1.0 if data.get('is_sandwich', False) else 0.0
        role = data.get('sandwich_role', '')
        role_frontrun = 1.0 if role == 'frontrun' else 0.0
        role_victim = 1.0 if role == 'victim' else 0.0
        role_backrun = 1.0 if role == 'backrun' else 0.0

        return [
            fee_norm,
            float(num_transfers),
            position_norm,
            success,
            is_sandwich,
            role_frontrun,
            role_victim,
            role_backrun
        ]

    def _extract_wallet_features(self, G: nx.MultiDiGraph, node, data: Dict) -> List[float]:
        """Extract features for wallet nodes (6 dims)"""
        num_tx = data.get('num_transactions', 0)
        transfers_in = data.get('transfers_in', 0)
        transfers_out = data.get('transfers_out', 0)

        # Degree
        in_degree = G.in_degree(node)
        out_degree = G.out_degree(node)

        # Is frequent (heuristic: >5 transactions)
        is_frequent = 1.0 if num_tx > 5 else 0.0

        return [
            float(num_tx),
            float(transfers_in),
            float(transfers_out),
            float(in_degree),
            float(out_degree),
            is_frequent
        ]

    def _extract_token_account_features(self, G: nx.MultiDiGraph, node, data: Dict) -> List[float]:
        """Extract features for token_account nodes (4 dims)"""
        num_tx = data.get('num_transactions', 0)
        transfers_in = data.get('transfers_in', 0)
        transfers_out = data.get('transfers_out', 0)
        in_degree = G.in_degree(node)

        return [
            float(num_tx),
            float(transfers_in),
            float(transfers_out),
            float(in_degree)
        ]

    def _extract_program_features(self, G: nx.MultiDiGraph, node, data: Dict) -> List[float]:
        """Extract features for program nodes (5 dims)"""
        is_dex = 1.0 if data.get('is_dex', False) else 0.0
        is_builtin = 1.0 if data.get('is_builtin', False) else 0.0

        # Count invocations
        invoke_count = G.in_degree(node)  # Number of times invoked

        # Simple one-hot (can be expanded)
        one_hot_1 = 1.0 if is_dex else 0.0
        one_hot_2 = 1.0 if is_builtin else 0.0

        return [
            is_dex,
            is_builtin,
            float(invoke_count),
            one_hot_1,
            one_hot_2
        ]

    def _extract_mint_features(self, G: nx.MultiDiGraph, node, data: Dict) -> List[float]:
        """Extract features for mint nodes (3 dims)"""
        num_tx = data.get('num_transactions', 0)

        # Count holders (token accounts pointing to this mint)
        num_holders = G.in_degree(node)

        # Total volume (placeholder - would need to aggregate transfer amounts)
        total_volume_norm = 0.0

        return [
            float(num_tx),
            float(num_holders),
            total_volume_norm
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
