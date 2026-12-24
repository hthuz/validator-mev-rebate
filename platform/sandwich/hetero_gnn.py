"""
Heterogeneous GNN for Sandwich Attack Detection

Architecture:
- 2-layer HeteroConv for message passing
- Graph-level classification: binary (has sandwich or not)
- Node-level classification: 4-class (normal/frontrun/victim/backrun)
"""

import torch
import torch.nn as nn
import torch.nn.functional as F
from torch_geometric.nn import HeteroConv, SAGEConv, Linear, global_mean_pool


class HeteroGNN(nn.Module):
    """
    Heterogeneous Graph Neural Network for sandwich attack detection.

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
        dropout=0.3
    ):
        """
        Args:
            node_types: List of node type names
            edge_types: List of (src, edge, dst) tuples
            node_feature_dims: Dict mapping node_type -> feature dimension
            hidden_dim: Hidden dimension for all layers
            num_layers: Number of HeteroConv layers
            dropout: Dropout rate
        """
        super().__init__()

        self.node_types = node_types
        self.edge_types = edge_types
        self.hidden_dim = hidden_dim
        self.num_layers = num_layers
        self.dropout = dropout

        # Input projection for each node type
        self.input_projs = nn.ModuleDict({
            node_type: Linear(node_feature_dims[node_type], hidden_dim)
            for node_type in node_types
        })

        # HeteroConv layers
        self.convs = nn.ModuleList()
        for _ in range(num_layers):
            conv_dict = {}
            for src, edge, dst in edge_types:
                conv_dict[(src, edge, dst)] = SAGEConv(
                    hidden_dim, hidden_dim, aggr='mean'
                )
            self.convs.append(HeteroConv(conv_dict, aggr='sum'))

        # Graph-level classification head (binary: has sandwich)
        self.graph_classifier = nn.Sequential(
            Linear(hidden_dim, hidden_dim // 2),
            nn.ReLU(),
            nn.Dropout(dropout),
            Linear(hidden_dim // 2, 2)  # 2 classes: no sandwich, has sandwich
        )

        # Node-level classification head (4-class: normal/frontrun/victim/backrun)
        self.node_classifier = nn.Sequential(
            Linear(hidden_dim, hidden_dim // 2),
            nn.ReLU(),
            nn.Dropout(dropout),
            Linear(hidden_dim // 2, 4)  # 4 classes
        )

    def forward(self, x_dict, edge_index_dict, batch_dict=None):
        """
        Forward pass.

        Args:
            x_dict: Dict of {node_type: feature tensor}
            edge_index_dict: Dict of {edge_type: edge_index tensor}
            batch_dict: Dict of {node_type: batch assignment} for graph pooling

        Returns:
            graph_logits: Graph-level predictions [batch_size, 2]
            node_logits: Node-level predictions for transaction nodes [num_tx_nodes, 4]
        """
        # Input projection
        h_dict = {}
        for node_type in self.node_types:
            if node_type in x_dict:
                h_dict[node_type] = self.input_projs[node_type](x_dict[node_type])

        # Message passing
        for conv in self.convs:
            # Filter edge_index_dict to only include edges where both src and dst nodes exist
            filtered_edge_index_dict = {}
            for edge_type in edge_index_dict:
                src_type, _, dst_type = edge_type
                if src_type in h_dict and dst_type in h_dict:
                    filtered_edge_index_dict[edge_type] = edge_index_dict[edge_type]

            # Save previous h_dict for residual/fallback
            h_dict_prev = h_dict.copy()

            # Apply convolution
            h_dict_new = conv(h_dict, filtered_edge_index_dict)

            # HeteroConv may not return all node types (only those with incoming edges)
            # Keep original embeddings for node types not updated
            for node_type in h_dict:
                if node_type in h_dict_new:
                    h_dict[node_type] = h_dict_new[node_type]
                # else: keep h_dict[node_type] from previous layer

            # Apply ReLU and dropout
            h_dict = {key: F.relu(h) for key, h in h_dict.items()}
            h_dict = {key: F.dropout(h, p=self.dropout, training=self.training)
                     for key, h in h_dict.items()}

        # Graph-level prediction
        # Pool transaction node features (they carry sandwich information)
        tx_embeddings = h_dict['transaction']

        if batch_dict is not None and 'transaction' in batch_dict:
            # Batched graphs: use global_mean_pool
            batch = batch_dict['transaction']
            graph_embedding = global_mean_pool(tx_embeddings, batch)
        else:
            # Single graph: mean over all transaction nodes
            graph_embedding = tx_embeddings.mean(dim=0, keepdim=True)

        graph_logits = self.graph_classifier(graph_embedding)

        # Node-level prediction (only for transaction nodes)
        node_logits = self.node_classifier(tx_embeddings)

        return graph_logits, node_logits


class MultiTaskLoss(nn.Module):
    """
    Multi-task loss combining graph-level and node-level classification.
    """

    def __init__(
        self,
        graph_weight=1.0,
        node_weight=1.0,
        graph_class_weights=None,
        node_class_weights=None
    ):
        """
        Args:
            graph_weight: Weight for graph-level loss
            node_weight: Weight for node-level loss
            graph_class_weights: Class weights for graph-level (imbalanced classes)
            node_class_weights: Class weights for node-level (imbalanced classes)
        """
        super().__init__()
        self.graph_weight = graph_weight
        self.node_weight = node_weight

        # Graph-level loss (binary classification)
        self.graph_loss_fn = nn.CrossEntropyLoss(weight=graph_class_weights)

        # Node-level loss (4-class classification)
        self.node_loss_fn = nn.CrossEntropyLoss(weight=node_class_weights)

    def forward(self, graph_logits, node_logits, graph_labels, node_labels):
        """
        Args:
            graph_logits: [batch_size, 2]
            node_logits: [num_nodes, 4]
            graph_labels: [batch_size]
            node_labels: [num_nodes]

        Returns:
            total_loss, graph_loss, node_loss
        """
        # Graph-level loss
        graph_loss = self.graph_loss_fn(graph_logits, graph_labels)

        # Node-level loss (only compute on labeled nodes)
        # node_labels == -1 means unlabeled (ignore)
        mask = node_labels != -1
        if mask.sum() > 0:
            node_loss = self.node_loss_fn(node_logits[mask], node_labels[mask])
        else:
            node_loss = torch.tensor(0.0, device=node_logits.device)

        # Combined loss
        total_loss = self.graph_weight * graph_loss + self.node_weight * node_loss

        return total_loss, graph_loss, node_loss


def compute_metrics(graph_logits, node_logits, graph_labels, node_labels):
    """
    Compute evaluation metrics.

    Returns:
        metrics: Dict of metric name -> value
    """
    metrics = {}

    # Graph-level metrics
    graph_preds = graph_logits.argmax(dim=1)
    graph_acc = (graph_preds == graph_labels).float().mean().item()
    metrics['graph_acc'] = graph_acc

    # Precision, Recall, F1 for positive class (has sandwich)
    tp = ((graph_preds == 1) & (graph_labels == 1)).sum().item()
    fp = ((graph_preds == 1) & (graph_labels == 0)).sum().item()
    fn = ((graph_preds == 0) & (graph_labels == 1)).sum().item()

    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) > 0 else 0.0

    metrics['graph_precision'] = precision
    metrics['graph_recall'] = recall
    metrics['graph_f1'] = f1

    # Node-level metrics (only on labeled nodes)
    metrics.update({
        'node_acc': 0.0,
        'node_precision': 0.0,
        'node_recall': 0.0,
        'node_f1': 0.0
    })
    mask = node_labels != -1
    if mask.sum() > 0:
        node_preds = node_logits[mask].argmax(dim=1)
        labeled_node_labels = node_labels[mask]
        metrics['node_acc'] = (node_preds == labeled_node_labels).float().mean().item()

        num_classes = node_logits.shape[1]
        precisions = []
        recalls = []
        f1_scores = []

        for class_id in range(num_classes):
            tp = ((node_preds == class_id) & (labeled_node_labels == class_id)).sum().item()
            fp = ((node_preds == class_id) & (labeled_node_labels != class_id)).sum().item()
            fn = ((node_preds != class_id) & (labeled_node_labels == class_id)).sum().item()

            precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
            recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
            f1 = 2 * precision * recall / (precision + recall) if (precision + recall) > 0 else 0.0

            precisions.append(precision)
            recalls.append(recall)
            f1_scores.append(f1)

        metrics['node_precision'] = sum(precisions) / num_classes
        metrics['node_recall'] = sum(recalls) / num_classes
        metrics['node_f1'] = sum(f1_scores) / num_classes

    return metrics
