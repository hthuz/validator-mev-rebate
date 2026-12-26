"""多任务交叉熵与 Focal Loss。"""

import torch
import torch.nn as nn
import torch.nn.functional as F


class MultiTaskLoss(nn.Module):
    """Combine graph-level and node-level classification losses."""

    def __init__(
        self,
        graph_weight=1.0,
        node_weight=1.0,
        graph_class_weights=None,
        node_class_weights=None,
        node_ohem_neg_ratio=0.0,
    ):
        super().__init__()
        self.graph_weight = graph_weight
        self.node_weight = node_weight
        self.node_ohem_neg_ratio = node_ohem_neg_ratio
        self.graph_loss_fn = nn.CrossEntropyLoss(weight=graph_class_weights)
        self.node_loss_fn = nn.CrossEntropyLoss(weight=node_class_weights)

    def forward(self, graph_logits, node_logits, graph_labels, node_labels):
        graph_loss = self.graph_loss_fn(graph_logits, graph_labels)

        mask = node_labels != -1
        if mask.sum() > 0:
            if self.node_ohem_neg_ratio > 0 and node_logits.size(1) == 2:
                idx = mask.nonzero(as_tuple=True)[0]
                labels_m = node_labels[idx]
                pos = idx[labels_m == 1]
                neg = idx[labels_m == 0]
                if neg.numel() > 0:
                    k = max(int(neg.numel() * self.node_ohem_neg_ratio), 1)
                    with torch.no_grad():
                        pos_prob = node_logits.softmax(dim=1)[:, 1]
                        k = min(k, neg.numel())
                        hard = neg[torch.topk(pos_prob[neg], k).indices]
                    sel = torch.cat([pos, hard])
                    node_loss = self.node_loss_fn(node_logits[sel], node_labels[sel])
                else:
                    node_loss = self.node_loss_fn(node_logits[idx], labels_m)
            else:
                node_loss = self.node_loss_fn(node_logits[mask], node_labels[mask])
        else:
            node_loss = torch.tensor(0.0, device=node_logits.device)

        total_loss = self.graph_weight * graph_loss + self.node_weight * node_loss
        return total_loss, graph_loss, node_loss


class FocalLoss(nn.Module):
    """Focal Loss for classification with class imbalance."""

    def __init__(self, alpha=None, gamma=2.0, reduction="mean"):
        super().__init__()
        self.alpha = alpha
        self.gamma = gamma
        self.reduction = reduction

    def forward(self, logits, targets):
        probs = F.softmax(logits, dim=1)
        targets_one_hot = F.one_hot(targets, num_classes=logits.shape[1]).float()
        pt = (probs * targets_one_hot).sum(dim=1)
        focal_weight = (1 - pt) ** self.gamma
        ce_loss = F.cross_entropy(logits, targets, reduction="none")
        loss = focal_weight * ce_loss

        if self.alpha is not None:
            if self.alpha.device != loss.device:
                self.alpha = self.alpha.to(loss.device)
            loss = self.alpha[targets] * loss

        if self.reduction == "mean":
            return loss.mean()
        if self.reduction == "sum":
            return loss.sum()
        return loss


class MultiTaskFocalLoss(nn.Module):
    """Apply Focal Loss to graph-level and node-level classification."""

    def __init__(
        self,
        graph_weight=1.0,
        node_weight=1.0,
        graph_alpha=None,
        node_alpha=None,
        gamma=2.0,
    ):
        super().__init__()
        self.graph_weight = graph_weight
        self.node_weight = node_weight
        self.graph_loss_fn = FocalLoss(alpha=graph_alpha, gamma=gamma)
        self.node_loss_fn = FocalLoss(alpha=node_alpha, gamma=gamma)

    def forward(self, graph_logits, node_logits, graph_labels, node_labels):
        graph_loss = self.graph_loss_fn(graph_logits, graph_labels)
        mask = node_labels != -1
        if mask.sum() > 0:
            node_loss = self.node_loss_fn(node_logits[mask], node_labels[mask])
        else:
            node_loss = torch.tensor(0.0, device=node_logits.device)

        total_loss = self.graph_weight * graph_loss + self.node_weight * node_loss
        return total_loss, graph_loss, node_loss
