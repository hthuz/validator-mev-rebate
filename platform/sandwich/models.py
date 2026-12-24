"""
Multi-Model Architecture Support for Sandwich Attack Detection

Supports:
- GNN variants: GraphSAGE (default), GCN, GAT, GIN
- MLP baseline (no graph structure)
- Traditional ML: Random Forest, XGBoost (feature-based)
"""

import torch
import torch.nn as nn
import torch.nn.functional as F
from torch_geometric.nn import (
    HeteroConv, SAGEConv, GCNConv, GATConv, GINConv,
    Linear, global_mean_pool, global_max_pool, global_add_pool
)


class BaseHeteroGNN(nn.Module):
    """
    Base class for heterogeneous GNN models.

    Multi-task learning:
    1. Graph-level: binary classification (has_sandwich)
    2. Node-level: 4-class classification on transaction nodes (role)
    """

    def __init__(
        self,
        node_types,
        edge_types,
        node_feature_dims,
        hidden_dim=64,
        num_layers=2,
        dropout=0.3,
        pooling='mean'
    ):
        super().__init__()

        self.node_types = node_types
        self.edge_types = edge_types
        self.hidden_dim = hidden_dim
        self.num_layers = num_layers
        self.dropout = dropout
        self.pooling = pooling

        # Input projection for each node type
        self.input_projs = nn.ModuleDict({
            node_type: Linear(node_feature_dims[node_type], hidden_dim)
            for node_type in node_types
        })

        # Graph-level classification head
        self.graph_classifier = nn.Sequential(
            Linear(hidden_dim, hidden_dim // 2),
            nn.ReLU(),
            nn.Dropout(dropout),
            Linear(hidden_dim // 2, 2)
        )

        # Node-level classification head
        self.node_classifier = nn.Sequential(
            Linear(hidden_dim, hidden_dim // 2),
            nn.ReLU(),
            nn.Dropout(dropout),
            Linear(hidden_dim // 2, 4)
        )

    def _pool_graph(self, tx_embeddings, batch_dict):
        """Graph pooling for graph-level prediction."""
        if batch_dict is not None and 'transaction' in batch_dict:
            batch = batch_dict['transaction']
            if self.pooling == 'mean':
                return global_mean_pool(tx_embeddings, batch)
            elif self.pooling == 'max':
                return global_max_pool(tx_embeddings, batch)
            elif self.pooling == 'sum':
                return global_add_pool(tx_embeddings, batch)
            else:
                return global_mean_pool(tx_embeddings, batch)
        else:
            return tx_embeddings.mean(dim=0, keepdim=True)

    def forward(self, x_dict, edge_index_dict, batch_dict=None):
        raise NotImplementedError


class HeteroGraphSAGE(BaseHeteroGNN):
    """GraphSAGE-based heterogeneous GNN (original model)."""

    def __init__(self, node_types, edge_types, node_feature_dims,
                 hidden_dim=64, num_layers=2, dropout=0.3, pooling='mean'):
        super().__init__(node_types, edge_types, node_feature_dims,
                        hidden_dim, num_layers, dropout, pooling)

        # HeteroConv layers with SAGEConv
        self.convs = nn.ModuleList()
        for _ in range(num_layers):
            conv_dict = {}
            for src, edge, dst in edge_types:
                conv_dict[(src, edge, dst)] = SAGEConv(
                    hidden_dim, hidden_dim, aggr='mean'
                )
            self.convs.append(HeteroConv(conv_dict, aggr='sum'))

    def forward(self, x_dict, edge_index_dict, batch_dict=None):
        # Input projection
        h_dict = {
            node_type: self.input_projs[node_type](x_dict[node_type])
            for node_type in self.node_types if node_type in x_dict
        }

        # Message passing
        for conv in self.convs:
            filtered_edge_index_dict = {
                et: edge_index_dict[et]
                for et in edge_index_dict
                if et[0] in h_dict and et[2] in h_dict
            }

            h_dict_new = conv(h_dict, filtered_edge_index_dict)

            for node_type in h_dict:
                if node_type in h_dict_new:
                    h_dict[node_type] = h_dict_new[node_type]

            h_dict = {key: F.relu(h) for key, h in h_dict.items()}
            h_dict = {key: F.dropout(h, p=self.dropout, training=self.training)
                     for key, h in h_dict.items()}

        # Predictions
        tx_embeddings = h_dict['transaction']
        graph_embedding = self._pool_graph(tx_embeddings, batch_dict)
        graph_logits = self.graph_classifier(graph_embedding)
        node_logits = self.node_classifier(tx_embeddings)

        return graph_logits, node_logits


class HeteroGCN(BaseHeteroGNN):
    """GCN-based heterogeneous GNN."""

    def __init__(self, node_types, edge_types, node_feature_dims,
                 hidden_dim=64, num_layers=2, dropout=0.3, pooling='mean'):
        super().__init__(node_types, edge_types, node_feature_dims,
                        hidden_dim, num_layers, dropout, pooling)

        # HeteroConv layers with GCNConv
        # Note: add_self_loops=False for heterogeneous graphs
        self.convs = nn.ModuleList()
        for _ in range(num_layers):
            conv_dict = {}
            for src, edge, dst in edge_types:
                conv_dict[(src, edge, dst)] = GCNConv(
                    hidden_dim, hidden_dim, add_self_loops=False
                )
            self.convs.append(HeteroConv(conv_dict, aggr='sum'))

    def forward(self, x_dict, edge_index_dict, batch_dict=None):
        h_dict = {
            node_type: self.input_projs[node_type](x_dict[node_type])
            for node_type in self.node_types if node_type in x_dict
        }

        for conv in self.convs:
            filtered_edge_index_dict = {
                et: edge_index_dict[et]
                for et in edge_index_dict
                if et[0] in h_dict and et[2] in h_dict
            }

            h_dict_new = conv(h_dict, filtered_edge_index_dict)

            for node_type in h_dict:
                if node_type in h_dict_new:
                    h_dict[node_type] = h_dict_new[node_type]

            h_dict = {key: F.relu(h) for key, h in h_dict.items()}
            h_dict = {key: F.dropout(h, p=self.dropout, training=self.training)
                     for key, h in h_dict.items()}

        tx_embeddings = h_dict['transaction']
        graph_embedding = self._pool_graph(tx_embeddings, batch_dict)
        graph_logits = self.graph_classifier(graph_embedding)
        node_logits = self.node_classifier(tx_embeddings)

        return graph_logits, node_logits


class HeteroGAT(BaseHeteroGNN):
    """GAT-based heterogeneous GNN with attention."""

    def __init__(self, node_types, edge_types, node_feature_dims,
                 hidden_dim=64, num_layers=2, dropout=0.3, pooling='mean',
                 heads=4):
        super().__init__(node_types, edge_types, node_feature_dims,
                        hidden_dim, num_layers, dropout, pooling)

        self.heads = heads

        # HeteroConv layers with GATConv
        # Note: add_self_loops=False for heterogeneous graphs
        self.convs = nn.ModuleList()
        for i in range(num_layers):
            conv_dict = {}
            # Last layer: concat=False to get hidden_dim output
            is_last = (i == num_layers - 1)
            out_dim = hidden_dim if is_last else hidden_dim // heads

            for src, edge, dst in edge_types:
                conv_dict[(src, edge, dst)] = GATConv(
                    hidden_dim, out_dim, heads=heads,
                    concat=not is_last, dropout=dropout,
                    add_self_loops=False
                )
            self.convs.append(HeteroConv(conv_dict, aggr='sum'))

    def forward(self, x_dict, edge_index_dict, batch_dict=None):
        h_dict = {
            node_type: self.input_projs[node_type](x_dict[node_type])
            for node_type in self.node_types if node_type in x_dict
        }

        for conv in self.convs:
            filtered_edge_index_dict = {
                et: edge_index_dict[et]
                for et in edge_index_dict
                if et[0] in h_dict and et[2] in h_dict
            }

            h_dict_new = conv(h_dict, filtered_edge_index_dict)

            for node_type in h_dict:
                if node_type in h_dict_new:
                    h_dict[node_type] = h_dict_new[node_type]

            h_dict = {key: F.elu(h) for key, h in h_dict.items()}
            h_dict = {key: F.dropout(h, p=self.dropout, training=self.training)
                     for key, h in h_dict.items()}

        tx_embeddings = h_dict['transaction']
        graph_embedding = self._pool_graph(tx_embeddings, batch_dict)
        graph_logits = self.graph_classifier(graph_embedding)
        node_logits = self.node_classifier(tx_embeddings)

        return graph_logits, node_logits


class HeteroGIN(BaseHeteroGNN):
    """GIN-based heterogeneous GNN."""

    def __init__(self, node_types, edge_types, node_feature_dims,
                 hidden_dim=64, num_layers=2, dropout=0.3, pooling='mean'):
        super().__init__(node_types, edge_types, node_feature_dims,
                        hidden_dim, num_layers, dropout, pooling)

        # HeteroConv layers with GINConv
        self.convs = nn.ModuleList()
        for _ in range(num_layers):
            conv_dict = {}
            for src, edge, dst in edge_types:
                # GINConv uses an MLP
                mlp = nn.Sequential(
                    Linear(hidden_dim, hidden_dim),
                    nn.ReLU(),
                    Linear(hidden_dim, hidden_dim)
                )
                conv_dict[(src, edge, dst)] = GINConv(mlp, train_eps=True)
            self.convs.append(HeteroConv(conv_dict, aggr='sum'))

    def forward(self, x_dict, edge_index_dict, batch_dict=None):
        h_dict = {
            node_type: self.input_projs[node_type](x_dict[node_type])
            for node_type in self.node_types if node_type in x_dict
        }

        for conv in self.convs:
            filtered_edge_index_dict = {
                et: edge_index_dict[et]
                for et in edge_index_dict
                if et[0] in h_dict and et[2] in h_dict
            }

            h_dict_new = conv(h_dict, filtered_edge_index_dict)

            for node_type in h_dict:
                if node_type in h_dict_new:
                    h_dict[node_type] = h_dict_new[node_type]

            h_dict = {key: F.relu(h) for key, h in h_dict.items()}
            h_dict = {key: F.dropout(h, p=self.dropout, training=self.training)
                     for key, h in h_dict.items()}

        tx_embeddings = h_dict['transaction']
        graph_embedding = self._pool_graph(tx_embeddings, batch_dict)
        graph_logits = self.graph_classifier(graph_embedding)
        node_logits = self.node_classifier(tx_embeddings)

        return graph_logits, node_logits


class HeteroMLP(BaseHeteroGNN):
    """
    MLP baseline - ignores graph structure, only uses node features.

    Uses mean-pooled features across all node types as input.
    """

    def __init__(self, node_types, edge_types, node_feature_dims,
                 hidden_dim=64, num_layers=2, dropout=0.3, pooling='mean'):
        super().__init__(node_types, edge_types, node_feature_dims,
                        hidden_dim, num_layers, dropout, pooling)

        # MLP layers (no message passing)
        self.mlp_layers = nn.ModuleList()
        for _ in range(num_layers):
            self.mlp_layers.append(nn.Sequential(
                Linear(hidden_dim, hidden_dim),
                nn.ReLU(),
                nn.Dropout(dropout)
            ))

    def forward(self, x_dict, edge_index_dict, batch_dict=None):
        # Input projection (ignore graph structure)
        h_dict = {
            node_type: self.input_projs[node_type](x_dict[node_type])
            for node_type in self.node_types if node_type in x_dict
        }

        # Apply MLP layers to each node type independently
        for mlp in self.mlp_layers:
            h_dict = {key: mlp(h) for key, h in h_dict.items()}

        # Predictions
        tx_embeddings = h_dict['transaction']
        graph_embedding = self._pool_graph(tx_embeddings, batch_dict)
        graph_logits = self.graph_classifier(graph_embedding)
        node_logits = self.node_classifier(tx_embeddings)

        return graph_logits, node_logits


# Model factory
def create_model(
    model_type,
    node_types,
    edge_types,
    node_feature_dims,
    hidden_dim=64,
    num_layers=2,
    dropout=0.3,
    pooling='mean',
    **kwargs
):
    """
    Factory function to create models.

    Args:
        model_type: One of ['graphsage', 'gcn', 'gat', 'gin', 'mlp']
        node_types: List of node type names
        edge_types: List of (src, edge, dst) tuples
        node_feature_dims: Dict mapping node_type -> feature dimension
        hidden_dim: Hidden dimension
        num_layers: Number of layers
        dropout: Dropout rate
        pooling: Graph pooling method ('mean', 'max', 'sum')
        **kwargs: Additional model-specific arguments (e.g., heads for GAT)

    Returns:
        Model instance
    """
    model_type = model_type.lower()

    if model_type == 'graphsage':
        return HeteroGraphSAGE(
            node_types, edge_types, node_feature_dims,
            hidden_dim, num_layers, dropout, pooling
        )
    elif model_type == 'gcn':
        return HeteroGCN(
            node_types, edge_types, node_feature_dims,
            hidden_dim, num_layers, dropout, pooling
        )
    elif model_type == 'gat':
        heads = kwargs.get('heads', 4)
        return HeteroGAT(
            node_types, edge_types, node_feature_dims,
            hidden_dim, num_layers, dropout, pooling, heads
        )
    elif model_type == 'gin':
        return HeteroGIN(
            node_types, edge_types, node_feature_dims,
            hidden_dim, num_layers, dropout, pooling
        )
    elif model_type == 'mlp':
        return HeteroMLP(
            node_types, edge_types, node_feature_dims,
            hidden_dim, num_layers, dropout, pooling
        )
    else:
        raise ValueError(f"Unknown model type: {model_type}. "
                        f"Choose from ['graphsage', 'gcn', 'gat', 'gin', 'mlp']")


# Export original HeteroGNN as alias to GraphSAGE for backward compatibility
HeteroGNN = HeteroGraphSAGE
