"""图级和交易节点级二分类指标。"""


def compute_metrics(
    graph_logits,
    node_logits,
    graph_labels,
    node_labels,
    graph_threshold=0.5,
    node_threshold=0.5,
):
    metrics = {}

    graph_probs = graph_logits.softmax(dim=1)
    if graph_probs.shape[1] == 2:
        graph_preds = (graph_probs[:, 1] >= graph_threshold).long()
    else:
        graph_preds = graph_logits.argmax(dim=1)
    metrics["graph_acc"] = (graph_preds == graph_labels).float().mean().item()

    tp = ((graph_preds == 1) & (graph_labels == 1)).sum().item()
    fp = ((graph_preds == 1) & (graph_labels == 0)).sum().item()
    fn = ((graph_preds == 0) & (graph_labels == 1)).sum().item()
    tn = ((graph_preds == 0) & (graph_labels == 0)).sum().item()
    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    metrics["graph_precision"] = precision
    metrics["graph_recall"] = recall
    metrics["graph_f1"] = (
        2 * precision * recall / (precision + recall) if (precision + recall) > 0 else 0.0
    )
    metrics["graph_tp"] = tp
    metrics["graph_fp"] = fp
    metrics["graph_tn"] = tn
    metrics["graph_fn"] = fn

    try:
        from sklearn.metrics import average_precision_score, roc_auc_score

        graph_prob = graph_probs[:, 1].detach().cpu().numpy()
        graph_true = graph_labels.detach().cpu().numpy()
        if len(set(graph_true.tolist())) > 1:
            metrics["graph_auc"] = float(roc_auc_score(graph_true, graph_prob))
            metrics["graph_pr_auc"] = float(average_precision_score(graph_true, graph_prob))
    except Exception:
        metrics["graph_auc"] = 0.0
        metrics["graph_pr_auc"] = 0.0

    metrics.update({
        "node_acc": 0.0,
        "node_precision": 0.0,
        "node_recall": 0.0,
        "node_f1": 0.0,
        "node_tp": 0,
        "node_fp": 0,
        "node_tn": 0,
        "node_fn": 0,
    })
    mask = node_labels != -1
    if mask.sum() == 0:
        return metrics

    num_classes = node_logits.shape[1]
    if num_classes == 2:
        node_probs = node_logits[mask].softmax(dim=1)
        node_preds = (node_probs[:, 1] >= node_threshold).long()
    else:
        node_preds = node_logits[mask].argmax(dim=1)
    labeled_node_labels = node_labels[mask]
    metrics["node_acc"] = (node_preds == labeled_node_labels).float().mean().item()

    if num_classes == 2:
        tp = ((node_preds == 1) & (labeled_node_labels == 1)).sum().item()
        fp = ((node_preds == 1) & (labeled_node_labels == 0)).sum().item()
        fn = ((node_preds == 0) & (labeled_node_labels == 1)).sum().item()
        tn = ((node_preds == 0) & (labeled_node_labels == 0)).sum().item()
        precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        metrics["node_precision"] = precision
        metrics["node_recall"] = recall
        metrics["node_f1"] = (
            2 * precision * recall / (precision + recall) if (precision + recall) > 0 else 0.0
        )
        metrics["node_tp"] = tp
        metrics["node_fp"] = fp
        metrics["node_tn"] = tn
        metrics["node_fn"] = fn

        try:
            from sklearn.metrics import average_precision_score, roc_auc_score

            prob = node_probs[:, 1].detach().cpu().numpy()
            truth = labeled_node_labels.detach().cpu().numpy()
            if len(set(truth.tolist())) > 1:
                metrics["node_auc"] = float(roc_auc_score(truth, prob))
                metrics["node_pr_auc"] = float(average_precision_score(truth, prob))
            else:
                metrics["node_auc"] = 0.0
                metrics["node_pr_auc"] = 0.0
        except Exception:
            metrics["node_auc"] = 0.0
            metrics["node_pr_auc"] = 0.0
    else:
        precisions, recalls, f1_scores = [], [], []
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
        metrics["node_precision"] = sum(precisions) / num_classes
        metrics["node_recall"] = sum(recalls) / num_classes
        metrics["node_f1"] = sum(f1_scores) / num_classes

    return metrics
