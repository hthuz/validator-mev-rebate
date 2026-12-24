"""
Focal Loss implementation for handling class imbalance.

Focal Loss: FL(p_t) = -α_t * (1 - p_t)^γ * log(p_t)
- Focuses on hard examples by down-weighting easy ones
- γ controls the down-weighting strength (typical: 2.0)
- α balances class importance (like class weights)
"""

import torch
import torch.nn as nn
import torch.nn.functional as F


class FocalLoss(nn.Module):
    """
    Focal Loss for classification with class imbalance.

    Reference: Lin et al. "Focal Loss for Dense Object Detection" (ICCV 2017)
    """

    def __init__(self, alpha=None, gamma=2.0, reduction='mean'):
        """
        Args:
            alpha: Class weights tensor or None
            gamma: Focusing parameter (default: 2.0)
            reduction: 'mean', 'sum', or 'none'
        """
        super().__init__()
        self.alpha = alpha
        self.gamma = gamma
        self.reduction = reduction

    def forward(self, logits, targets):
        """
        Args:
            logits: [N, C] raw model outputs
            targets: [N] class indices

        Returns:
            loss: scalar or tensor depending on reduction
        """
        # Get class probabilities
        probs = F.softmax(logits, dim=1)

        # Get probability of true class
        targets_one_hot = F.one_hot(targets, num_classes=logits.shape[1]).float()
        pt = (probs * targets_one_hot).sum(dim=1)  # p_t for each sample

        # Focal weight: (1 - p_t)^gamma
        focal_weight = (1 - pt) ** self.gamma

        # Cross entropy loss
        ce_loss = F.cross_entropy(logits, targets, reduction='none')

        # Focal loss
        loss = focal_weight * ce_loss

        # Apply alpha if provided
        if self.alpha is not None:
            if self.alpha.device != loss.device:
                self.alpha = self.alpha.to(loss.device)
            alpha_t = self.alpha[targets]
            loss = alpha_t * loss

        # Reduction
        if self.reduction == 'mean':
            return loss.mean()
        elif self.reduction == 'sum':
            return loss.sum()
        else:
            return loss


class MultiTaskFocalLoss(nn.Module):
    """
    Multi-task loss with Focal Loss for both graph and node classification.
    """

    def __init__(
        self,
        graph_weight=1.0,
        node_weight=1.0,
        graph_alpha=None,
        node_alpha=None,
        gamma=2.0
    ):
        """
        Args:
            graph_weight: Weight for graph-level loss
            node_weight: Weight for node-level loss
            graph_alpha: Class weights for graph-level
            node_alpha: Class weights for node-level
            gamma: Focusing parameter for both tasks
        """
        super().__init__()
        self.graph_weight = graph_weight
        self.node_weight = node_weight

        # Graph-level focal loss
        self.graph_loss_fn = FocalLoss(alpha=graph_alpha, gamma=gamma)

        # Node-level focal loss
        self.node_loss_fn = FocalLoss(alpha=node_alpha, gamma=gamma)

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

        # Node-level loss (only on labeled nodes)
        mask = node_labels != -1
        if mask.sum() > 0:
            node_loss = self.node_loss_fn(node_logits[mask], node_labels[mask])
        else:
            node_loss = torch.tensor(0.0, device=node_logits.device)

        # Combined loss
        total_loss = self.graph_weight * graph_loss + self.node_weight * node_loss

        return total_loss, graph_loss, node_loss
