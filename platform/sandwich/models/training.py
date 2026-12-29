"""GNN 训练、验证阈值选择和测试评估。"""

from pathlib import Path
import json
import time

import torch
from torch.utils.data import DataLoader
from torch_geometric.data import Batch

from sandwich.data.conversion import load_pyg_dataset
from sandwich.models.gnn import create_model
from sandwich.models.losses import MultiTaskFocalLoss, MultiTaskLoss
from sandwich.models.metrics import compute_metrics


def collate_hetero(data_list):
    """Batch 异构子图，并保留 batch 内并非所有图都有的边类型。

    PyG 的 Batch.from_data_list 只用第一张图的 store 建 batch：缺少某边类型的图
    会被跳过，其边随后被丢弃（节点索引增量还会错位），导致同一张图在 batch 内
    外的推理结果不同，训练/测试指标与单图推理对不上。
    这里先给缺该边类型的图补一条 0->0 的占位边（索引增量只依赖节点数，与边数
    无关），batch 之后再删除这些占位列并还原数据对象。
    """
    all_edge_types = {edge_type for data in data_list for edge_type in data.edge_types}
    references = {}
    for data in data_list:
        for edge_type in data.edge_types:
            references.setdefault(edge_type, data[edge_type])

    padded = {}
    for index, data in enumerate(data_list):
        for edge_type in all_edge_types:
            if edge_type in data.edge_types:
                continue
            src, _, dst = edge_type
            if src not in data.node_types or dst not in data.node_types:
                continue
            for key, value in references[edge_type].items():
                if not torch.is_tensor(value):
                    continue
                if key == 'edge_index':
                    data[edge_type][key] = torch.zeros((2, 1), dtype=value.dtype)
                else:
                    data[edge_type][key] = value.new_zeros((1, *value.shape[1:]))
            padded.setdefault(edge_type, []).append(index)

    batch = Batch.from_data_list(data_list)

    for edge_type, indices in padded.items():
        counts = [data[edge_type].edge_index.size(1) for data in data_list]
        keep = torch.ones(sum(counts), dtype=torch.bool)
        start = 0
        for index, count in enumerate(counts):
            if index in indices:
                keep[start + count - 1] = False
            start += count
        for key, value in batch[edge_type].items():
            if not torch.is_tensor(value):
                continue
            dim = 1 if key == 'edge_index' else 0
            batch[edge_type][key] = value.index_select(dim, keep.nonzero().view(-1))
        for index in indices:
            del data_list[index][edge_type]

    return batch


def prepare_batch(batch, device):
    batch = batch.to(device)

    x_dict = {
        node_type: batch[node_type].x
        for node_type in batch.node_types
        if 'x' in batch[node_type]
    }

    edge_index_dict = {
        edge_type: batch[edge_type].edge_index
        for edge_type in batch.edge_types
    }

    batch_dict = {
        node_type: batch[node_type].batch
        for node_type in batch.node_types
    }

    if hasattr(batch, 'has_sandwich'):
        graph_labels = torch.tensor([int(x) for x in batch.has_sandwich], dtype=torch.long, device=device)
    else:
        batch_size = batch['transaction'].batch.max().item() + 1
        graph_labels = torch.zeros(batch_size, dtype=torch.long, device=device)

    if 'transaction' in batch.node_types and 'y' in batch['transaction']:
        node_labels = batch['transaction'].y
        # Node task is binary (normal vs sandwich); collapse legacy role labels
        if node_labels.numel() > 0 and int(node_labels.max()) > 1:
            node_labels = (node_labels > 0).long()
    else:
        node_labels = torch.full(
            (batch['transaction'].x.shape[0],), -1, dtype=torch.long, device=device
        )

    return x_dict, edge_index_dict, batch_dict, graph_labels, node_labels


def train_epoch(model, loader, optimizer, criterion, device):
    model.train()

    total_loss = 0
    total_graph_loss = 0
    total_node_loss = 0
    all_graph_logits = []
    all_node_logits = []
    all_graph_labels = []
    all_node_labels = []

    for batch in loader:
        x_dict, edge_index_dict, batch_dict, graph_labels, node_labels = prepare_batch(batch, device)

        optimizer.zero_grad()
        graph_logits, node_logits = model(x_dict, edge_index_dict, batch_dict)
        loss, graph_loss, node_loss = criterion(graph_logits, node_logits, graph_labels, node_labels)
        loss.backward()
        optimizer.step()

        total_loss += loss.item()
        total_graph_loss += graph_loss.item()
        total_node_loss += node_loss.item()

        all_graph_logits.append(graph_logits.detach())
        all_node_logits.append(node_logits.detach())
        all_graph_labels.append(graph_labels.detach())
        all_node_labels.append(node_labels.detach())

    num_batches = len(loader)
    avg_loss = total_loss / num_batches
    avg_graph_loss = total_graph_loss / num_batches
    avg_node_loss = total_node_loss / num_batches

    all_graph_logits = torch.cat(all_graph_logits, dim=0)
    all_node_logits = torch.cat(all_node_logits, dim=0)
    all_graph_labels = torch.cat(all_graph_labels, dim=0)
    all_node_labels = torch.cat(all_node_labels, dim=0)

    metrics = compute_metrics(all_graph_logits, all_node_logits, all_graph_labels, all_node_labels)

    return avg_loss, avg_graph_loss, avg_node_loss, metrics


@torch.no_grad()
def evaluate(model, loader, criterion, device, graph_threshold=0.5, node_threshold=0.5):
    model.eval()

    total_loss = 0
    total_graph_loss = 0
    total_node_loss = 0
    all_graph_logits = []
    all_node_logits = []
    all_graph_labels = []
    all_node_labels = []

    for batch in loader:
        x_dict, edge_index_dict, batch_dict, graph_labels, node_labels = prepare_batch(batch, device)
        graph_logits, node_logits = model(x_dict, edge_index_dict, batch_dict)
        loss, graph_loss, node_loss = criterion(graph_logits, node_logits, graph_labels, node_labels)

        total_loss += loss.item()
        total_graph_loss += graph_loss.item()
        total_node_loss += node_loss.item()

        all_graph_logits.append(graph_logits)
        all_node_logits.append(node_logits)
        all_graph_labels.append(graph_labels)
        all_node_labels.append(node_labels)

    num_batches = len(loader)
    avg_loss = total_loss / num_batches
    avg_graph_loss = total_graph_loss / num_batches
    avg_node_loss = total_node_loss / num_batches

    all_graph_logits = torch.cat(all_graph_logits, dim=0)
    all_node_logits = torch.cat(all_node_logits, dim=0)
    all_graph_labels = torch.cat(all_graph_labels, dim=0)
    all_node_labels = torch.cat(all_node_labels, dim=0)

    metrics = compute_metrics(all_graph_logits, all_node_logits, all_graph_labels,
                              all_node_labels, graph_threshold, node_threshold)

    return avg_loss, avg_graph_loss, avg_node_loss, metrics


@torch.no_grad()
def collect_predictions(model, loader, device):
    """Collect graph/node probabilities and labels for threshold tuning."""
    model.eval()
    g_probs, g_labels, n_probs, n_labels = [], [], [], []
    for batch in loader:
        x_dict, edge_index_dict, batch_dict, graph_labels, node_labels = prepare_batch(batch, device)
        graph_logits, node_logits = model(x_dict, edge_index_dict, batch_dict)
        g_probs.append(graph_logits.softmax(dim=1)[:, 1].cpu())
        g_labels.append(graph_labels.cpu())
        n_probs.append(node_logits.softmax(dim=1)[:, 1].cpu())
        n_labels.append(((node_labels > 0).long()).cpu())
    return (torch.cat(g_probs).numpy(), torch.cat(g_labels).numpy(),
            torch.cat(n_probs).numpy(), torch.cat(n_labels).numpy())


@torch.no_grad()
def collect_case_predictions(model, loader, device):
    """按测试 DataLoader 收集预测，保证 case 与评估指标使用同一批 logits。"""
    model.eval()
    records = []
    for batch in loader:
        x_dict, edge_index_dict, batch_dict, graph_labels, node_labels = prepare_batch(batch, device)
        graph_logits, node_logits = model(x_dict, edge_index_dict, batch_dict)
        graph_scores = graph_logits.softmax(dim=1)[:, 1].cpu().tolist()
        node_scores = node_logits.softmax(dim=1)[:, 1].cpu().tolist()
        node_labels = node_labels.cpu().tolist()
        slots = [int(slot) for slot in batch.slot]
        transaction_ptr = batch['transaction'].ptr.cpu().tolist()

        for index, slot in enumerate(slots):
            start, end = transaction_ptr[index:index + 2]
            records.append({
                'slot': slot,
                'graph_score': graph_scores[index],
                'graph_label': int(graph_labels[index].cpu()),
                'node_scores': node_scores[start:end],
                'node_labels': node_labels[start:end],
            })
    return records


def best_threshold(probs, labels, objective='f1', min_recall=0.0):
    """Choose a decision threshold on validation probabilities.

    objective:
      - 'f1': maximise positive-class F1 (recall-friendly)
      - 'fbeta': maximise F0.5 (precision-weighted)
      - 'precision_at_recall': maximise precision subject to recall >= min_recall
    """
    import numpy as np
    if len(set(labels.tolist())) < 2:
        return 0.5

    best_t, best_score, best_recall = 0.5, -1.0, -1.0
    for t in np.linspace(0.05, 0.95, 91):
        pred = (probs >= t).astype(int)
        tp = int(((pred == 1) & (labels == 1)).sum())
        fp = int(((pred == 1) & (labels == 0)).sum())
        fn = int(((pred == 0) & (labels == 1)).sum())
        p = tp / (tp + fp) if (tp + fp) else 0.0
        r = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = 2 * p * r / (p + r) if (p + r) else 0.0

        if objective == 'fbeta':
            beta2 = 0.25  # beta=0.5
            score = (1 + beta2) * p * r / (beta2 * p + r) if (beta2 * p + r) else 0.0
        elif objective == 'precision_at_recall':
            score = p if r >= min_recall else -1.0
        else:
            score = f1

        # Tie-break on recall so we do not give up positives for free
        if score > best_score or (score == best_score and r > best_recall):
            best_score, best_t, best_recall = score, t, r

    # Fallback to F1 if the recall constraint is infeasible
    if objective == 'precision_at_recall' and best_score < 0:
        return best_threshold(probs, labels, 'f1')
    return best_t


def print_confusion_matrix(metrics, prefix, threshold):
    """打印二分类混淆矩阵。"""
    tp = metrics.get(f'{prefix}_tp', 0)
    fp = metrics.get(f'{prefix}_fp', 0)
    tn = metrics.get(f'{prefix}_tn', 0)
    fn = metrics.get(f'{prefix}_fn', 0)
    print(f"    Threshold: {threshold:.2f} (samples: {tp + fp + tn + fn})")
    print("                pred=1     pred=0")
    print(f"    true=1      {tp:>6}     {fn:>6}")
    print(f"    true=0      {fp:>6}     {tn:>6}")


def dataset_schema(data_list):
    """取整个数据集的节点/边类型并集与特征维度。

    不能只看第一张图：稀有边类型可能只在部分图里出现，漏掉会让模型静默失去该关系。
    """
    node_types = sorted({node for data in data_list for node in data.node_types})
    edge_types = sorted({edge for data in data_list for edge in data.edge_types})

    node_feature_dims = {}
    for data in data_list:
        for node_type in data.node_types:
            if node_type in node_feature_dims:
                continue
            features = getattr(data[node_type], 'x', None)
            if features is not None:
                node_feature_dims[node_type] = features.shape[1]
        if len(node_feature_dims) == len(node_types):
            break

    return node_types, edge_types, node_feature_dims


def train_gnn(args):
    """Train and evaluate a GNN using an argparse-compatible configuration."""
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    device = torch.device(args.device)
    print(f"Model Type: {args.model_type.upper()}")
    print(f"Device: {device}")
    print(f"Pooling: {args.pooling}")
    print(f"Focal Loss: {'Enabled' if args.use_focal_loss else 'Disabled'} (γ={args.focal_gamma})" if args.use_focal_loss else "Focal Loss: Disabled")
    print()

    # Load dataset
    train_data, test_data = load_pyg_dataset(args.dataset_dir)
    if len(train_data) < 2 or not test_data:
        raise ValueError("GNN training requires at least two train graphs and one test graph")

    # Hold out a validation split from train for threshold tuning
    import random as _random
    _random.seed(42)
    _shuffled = train_data[:]
    _random.shuffle(_shuffled)
    n_val = max(1, int(0.15 * len(_shuffled)))
    val_data = _shuffled[:n_val]
    train_data = _shuffled[n_val:]
    print(f"Split: {len(train_data)} train / {len(val_data)} val / {len(test_data)} test")

    train_loader = DataLoader(train_data, batch_size=args.batch_size, shuffle=True, collate_fn=collate_hetero)
    val_loader = DataLoader(val_data, batch_size=args.batch_size, shuffle=False, collate_fn=collate_hetero)
    test_loader = DataLoader(test_data, batch_size=args.batch_size, shuffle=False, collate_fn=collate_hetero)

    # Schema 取自完整数据集（train + val + test），避免稀有边类型被漏掉
    node_types, edge_types, node_feature_dims = dataset_schema(train_data + val_data + test_data)

    print(f"Node types: {node_types}")
    print(f"Node feature dims: {node_feature_dims}")

    # Class weights
    graph_labels = [int(data.has_sandwich) for data in train_data]
    num_no_sandwich = graph_labels.count(0)
    num_has_sandwich = graph_labels.count(1)

    if num_has_sandwich == 0 or num_no_sandwich == 0:
        raise ValueError("The post-validation training split must contain both graph classes")
    print(f"\nTrain set distribution: {num_has_sandwich} pos, {num_no_sandwich} neg "
          f"(1:{num_no_sandwich / num_has_sandwich:.1f})")

    # Class weights (sqrt-inverse: gentler than inverse-frequency, avoids the model
    # collapsing to "predict minority everywhere" when positive signal is weak)
    def balanced_weights(counts, power=0.5):
        weights = [1.0 / (c ** power) if c > 0 else 1.0 for c in counts]
        mean_w = sum(weights) / len(weights)
        return torch.tensor([w / mean_w for w in weights], device=device, dtype=torch.float)

    # Graph weights: inverse-frequency (stronger, graph task is 1:6)
    graph_class_weights = balanced_weights([num_no_sandwich, num_has_sandwich], power=1.0)
    print(f"Graph class weights: {[round(w, 3) for w in graph_class_weights.tolist()]}")

    # Node weights (binary: normal vs sandwich)
    node_labels = []
    for data in train_data:
        if 'transaction' in data.node_types and hasattr(data['transaction'], 'y'):
            labels = data['transaction'].y
            node_labels.extend(labels[labels != -1].tolist())

    if len(node_labels) > 0:
        # Collapse to binary (normal=0, sandwich=1) even for legacy role labels
        node_labels = [1 if v > 0 else 0 for v in node_labels]
        num_node_classes = 2
        node_class_counts = [node_labels.count(i) for i in range(num_node_classes)]
        node_class_weights = balanced_weights(node_class_counts)
        print(f"Node class counts: {node_class_counts}")
        print(f"Node class weights: {[round(w, 3) for w in node_class_weights.tolist()]}")
    else:
        num_node_classes = 2
        node_class_weights = None

    # Model
    print(f"\nInitializing model...")
    model = create_model(
        model_type=args.model_type,
        node_types=node_types,
        edge_types=edge_types,
        node_feature_dims=node_feature_dims,
        hidden_dim=args.hidden_dim,
        num_layers=args.num_layers,
        dropout=args.dropout,
        pooling=args.pooling,
        heads=args.gat_heads  # Only used by GAT
    ).to(device)

    num_params = sum(p.numel() for p in model.parameters() if p.requires_grad)
    print(f"Parameters: {num_params:,}")

    # Loss
    if args.use_focal_loss:
        criterion = MultiTaskFocalLoss(
            graph_weight=args.graph_weight,
            node_weight=args.node_weight,
            graph_alpha=graph_class_weights,
            node_alpha=node_class_weights,
            gamma=args.focal_gamma
        )
    else:
        criterion = MultiTaskLoss(
            graph_weight=args.graph_weight,
            node_weight=args.node_weight,
            graph_class_weights=graph_class_weights,
            node_class_weights=node_class_weights,
            node_ohem_neg_ratio=args.node_ohem
        )

    optimizer = torch.optim.Adam(model.parameters(), lr=args.lr, weight_decay=args.weight_decay)

    # Training
    print(f"\nTraining for {args.epochs} epochs...")
    print("=" * 80)

    history = []
    best_train_f1 = -1.0
    best_epoch = 0

    for epoch in range(1, args.epochs + 1):
        start_time = time.time()

        train_loss, train_graph_loss, train_node_loss, train_metrics = train_epoch(
            model, train_loader, optimizer, criterion, device
        )

        epoch_time = time.time() - start_time

        print(f"Epoch {epoch:02d}/{args.epochs} ({epoch_time:.1f}s)")
        print(f"  Loss: Total={train_loss:.4f}, Graph={train_graph_loss:.4f}, Node={train_node_loss:.4f}")
        print("  Graph-level (sandwich detection):")
        print(f"    Accuracy:  {train_metrics['graph_acc']:.3f}")
        print(f"    Precision: {train_metrics['graph_precision']:.3f}")
        print(f"    Recall:    {train_metrics['graph_recall']:.3f}")
        print(f"    F1 Score:  {train_metrics['graph_f1']:.3f}")
        print(f"    Confusion: TP={train_metrics['graph_tp']} FP={train_metrics['graph_fp']} "
              f"TN={train_metrics['graph_tn']} FN={train_metrics['graph_fn']}")
        print("  Node-level (sandwich transaction classification):")
        print(f"    Accuracy:        {train_metrics['node_acc']:.3f}")
        print(f"    Precision:       {train_metrics['node_precision']:.3f}")
        print(f"    Recall:          {train_metrics['node_recall']:.3f}")
        print(f"    F1 Score:        {train_metrics['node_f1']:.3f}")
        print(f"    Confusion:       TP={train_metrics['node_tp']} FP={train_metrics['node_fp']} "
              f"TN={train_metrics['node_tn']} FN={train_metrics['node_fn']}")
        if 'node_pr_auc' in train_metrics:
            print(f"    PR-AUC:          {train_metrics['node_pr_auc']:.3f}")
            print(f"    ROC-AUC:         {train_metrics['node_auc']:.3f}")

        history.append({
            'epoch': epoch,
            'train_loss': train_loss,
            'train_metrics': train_metrics,
            'time': epoch_time
        })

        # Save best model based on training F1
        if train_metrics['graph_f1'] > best_train_f1:
            best_train_f1 = train_metrics['graph_f1']
            best_epoch = epoch
            torch.save({
                'epoch': epoch,
                'model_type': args.model_type,
                'model_state_dict': model.state_dict(),
                'optimizer_state_dict': optimizer.state_dict(),
                'train_metrics': train_metrics,
                'args': {
                    key: value for key, value in vars(args).items()
                    if key not in {'handler', 'command', 'action'}
                }
            }, output_dir / 'best_model.pt')
            print(f"  → Best model saved (Train Graph F1={best_train_f1:.3f})")

    print("=" * 80)
    print(f"Training complete! Best epoch: {best_epoch} (Train Graph F1={best_train_f1:.3f})")

    # Save history
    with open(output_dir / 'history.json', 'w') as f:
        json.dump(history, f, indent=2)

    # Test
    print("\nEvaluating on test set...")
    checkpoint = torch.load(output_dir / 'best_model.pt', weights_only=False)
    model.load_state_dict(checkpoint['model_state_dict'])

    # Tune thresholds on validation set (argmax@0.5 is biased to the majority class)
    g_val_prob, g_val_lab, n_val_prob, n_val_lab = collect_predictions(model, val_loader, device)
    graph_thr = best_threshold(g_val_prob, g_val_lab)
    node_thr = best_threshold(n_val_prob, n_val_lab, args.node_thr_objective, args.node_min_recall)
    print(f"\nTuned thresholds on val: graph={graph_thr:.2f}, node={node_thr:.2f} "
          f"(node objective={args.node_thr_objective}, min_recall={args.node_min_recall})")

    # Report the chosen node operating point on validation
    _pred = (n_val_prob >= node_thr).astype(int)
    _tp = int(((_pred == 1) & (n_val_lab == 1)).sum())
    _fp = int(((_pred == 1) & (n_val_lab == 0)).sum())
    _fn = int(((_pred == 0) & (n_val_lab == 1)).sum())
    _p = _tp / (_tp + _fp) if (_tp + _fp) else 0.0
    _r = _tp / (_tp + _fn) if (_tp + _fn) else 0.0
    print(f"Val node operating point: precision={_p:.3f}, recall={_r:.3f}")

    test_loss, test_graph_loss, test_node_loss, test_metrics = evaluate(
        model, test_loader, criterion, device, graph_thr, node_thr
    )

    print(f"Test Loss: Total={test_loss:.4f}, Graph={test_graph_loss:.4f}, Node={test_node_loss:.4f}")
    print(f"Test Results (threshold graph={graph_thr:.2f}, node={node_thr:.2f}):")
    print("  Graph-level (sandwich detection):")
    print(f"    Accuracy:  {test_metrics['graph_acc']:.3f}")
    print(f"    Precision: {test_metrics['graph_precision']:.3f}")
    print(f"    Recall:    {test_metrics['graph_recall']:.3f}")
    print(f"    F1 Score:  {test_metrics['graph_f1']:.3f}")
    print(f"    Confusion: TP={test_metrics['graph_tp']} FP={test_metrics['graph_fp']} "
          f"TN={test_metrics['graph_tn']} FN={test_metrics['graph_fn']}")
    if 'graph_pr_auc' in test_metrics:
        print(f"    PR-AUC:    {test_metrics['graph_pr_auc']:.3f}")
        print(f"    ROC-AUC:   {test_metrics['graph_auc']:.3f}")
    print("  Node-level (sandwich transaction classification):")
    print(f"    Accuracy:        {test_metrics['node_acc']:.3f}")
    print(f"    Precision:       {test_metrics['node_precision']:.3f}")
    print(f"    Recall:          {test_metrics['node_recall']:.3f}")
    print(f"    F1 Score:        {test_metrics['node_f1']:.3f}")
    print(f"    Confusion:       TP={test_metrics['node_tp']} FP={test_metrics['node_fp']} "
          f"TN={test_metrics['node_tn']} FN={test_metrics['node_fn']}")
    if 'node_pr_auc' in test_metrics:
        print(f"    PR-AUC:          {test_metrics['node_pr_auc']:.3f}")
        print(f"    ROC-AUC:         {test_metrics['node_auc']:.3f}")

    print("\n  Graph-level Confusion Matrix:")
    print_confusion_matrix(test_metrics, 'graph', graph_thr)
    print("\n  Node-level Confusion Matrix:")
    print_confusion_matrix(test_metrics, 'node', node_thr)

    # Export concrete test cases using the same thresholds as the reported metrics
    from sandwich.evaluation.test_cases import export_test_cases

    case_records = collect_case_predictions(model, test_loader, device)
    case_output = output_dir / 'test_cases.json'
    case_report = export_test_cases(
        records=case_records,
        graph_dir=args.graph_dir,
        output_path=case_output,
        graph_threshold=graph_thr,
        node_threshold=node_thr,
        dataset_dir=args.dataset_dir,
        model_type=args.model_type,
    )
    node_case_summary = case_report['summary']['node']
    print(f"\nTest cases saved to {case_output}")
    print(f"  Node cases: TP={node_case_summary['tp']} "
          f"FP={node_case_summary['fp']} FN={node_case_summary['fn']}")
    if case_report['export_issues']:
        print(f"  Export issues: {len(case_report['export_issues'])} slots, see test_cases.json")

    # Persist the tuned thresholds so evaluate predict can reuse the same operating point
    test_metrics['graph_threshold'] = graph_thr
    test_metrics['node_threshold'] = node_thr
    with open(output_dir / 'test_results.json', 'w') as f:
        json.dump(test_metrics, f, indent=2)

    print(f"\nResults saved to {output_dir}/")
    return test_metrics
