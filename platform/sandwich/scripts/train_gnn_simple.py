"""
Simplified training script: Train + Test only (no validation set).

Supports multiple model architectures via --model_type:
- graphsage: GraphSAGE (default, mean aggregation)
- gcn: Graph Convolutional Network
- gat: Graph Attention Network
- gin: Graph Isomorphism Network
- mlp: Multi-Layer Perceptron (baseline, no graph structure)

Usage:
    # GraphSAGE (default)
    uv run python sandwich/scripts/train_gnn_simple.py \
        --dataset_dir output/pyg_dataset_balanced \
        --use_focal_loss \
        --epochs 30

    # Compare with GCN
    uv run python sandwich/scripts/train_gnn_simple.py \
        --model_type gcn \
        --dataset_dir output/pyg_dataset_balanced \
        --use_focal_loss \
        --epochs 30

    # MLP baseline (no graph)
    uv run python sandwich/scripts/train_gnn_simple.py \
        --model_type mlp \
        --dataset_dir output/pyg_dataset_balanced \
        --use_focal_loss \
        --epochs 30
"""

import argparse
import os
import sys
from pathlib import Path
import json
import time

import torch
from torch.utils.data import DataLoader
from torch_geometric.data import Batch

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from sandwich.models import create_model
from sandwich.hetero_gnn import compute_metrics, MultiTaskLoss
from sandwich.focal_loss import MultiTaskFocalLoss


def load_dataset(dataset_dir):
    """Load train/test splits (no validation)."""
    processed_dir = Path(dataset_dir) / 'processed'

    with open(processed_dir / 'split.json') as f:
        split = json.load(f)

    train_indices = split['train']
    test_indices = split['test']

    train_data = [torch.load(processed_dir / f'data_{i}.pt', weights_only=False) for i in train_indices]
    test_data = [torch.load(processed_dir / f'data_{i}.pt', weights_only=False) for i in test_indices]

    print(f"Loaded {len(train_data)} train, {len(test_data)} test graphs")

    return train_data, test_data


def collate_hetero(data_list):
    return Batch.from_data_list(data_list)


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
def evaluate(model, loader, criterion, device):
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

    metrics = compute_metrics(all_graph_logits, all_node_logits, all_graph_labels, all_node_labels)

    return avg_loss, avg_graph_loss, avg_node_loss, metrics


def main():
    parser = argparse.ArgumentParser(description='Train HeteroGNN (Train+Test only)')
    parser.add_argument('--model_type', type=str, default='graphsage',
                       choices=['graphsage', 'gcn', 'gat', 'gin', 'mlp'],
                       help='Model architecture (graphsage/gcn/gat/gin/mlp)')
    parser.add_argument('--dataset_dir', type=str, default='output/pyg_dataset')
    parser.add_argument('--epochs', type=int, default=30)
    parser.add_argument('--batch_size', type=int, default=8)
    parser.add_argument('--hidden_dim', type=int, default=64)
    parser.add_argument('--num_layers', type=int, default=2)
    parser.add_argument('--dropout', type=float, default=0.3)
    parser.add_argument('--lr', type=float, default=0.001)
    parser.add_argument('--weight_decay', type=float, default=5e-4)
    parser.add_argument('--graph_weight', type=float, default=3.0)
    parser.add_argument('--node_weight', type=float, default=1.0)
    parser.add_argument('--use_focal_loss', action='store_true')
    parser.add_argument('--focal_gamma', type=float, default=2.0)
    parser.add_argument('--pooling', type=str, default='mean',
                       choices=['mean', 'max', 'sum'],
                       help='Graph pooling method')
    parser.add_argument('--gat_heads', type=int, default=4,
                       help='Number of attention heads for GAT')
    parser.add_argument('--output_dir', type=str, default='output/gnn_models_simple')
    parser.add_argument('--device', type=str, default='cpu')

    args = parser.parse_args()

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    device = torch.device(args.device)
    print(f"Model Type: {args.model_type.upper()}")
    print(f"Device: {device}")
    print(f"Pooling: {args.pooling}")
    print(f"Focal Loss: {'Enabled' if args.use_focal_loss else 'Disabled'} (γ={args.focal_gamma})" if args.use_focal_loss else "Focal Loss: Disabled")
    print()

    # Load dataset
    train_data, test_data = load_dataset(args.dataset_dir)

    train_loader = DataLoader(train_data, batch_size=args.batch_size, shuffle=True, collate_fn=collate_hetero)
    test_loader = DataLoader(test_data, batch_size=args.batch_size, shuffle=False, collate_fn=collate_hetero)

    # Get metadata
    sample = train_data[0]
    node_types = list(sample.node_types)
    edge_types = list(sample.edge_types)

    node_feature_dims = {}
    for node_type in node_types:
        if hasattr(sample[node_type], 'x') and sample[node_type].x is not None:
            node_feature_dims[node_type] = sample[node_type].x.shape[1]

    print(f"Node types: {node_types}")
    print(f"Node feature dims: {node_feature_dims}")

    # Class weights
    graph_labels = [int(data.has_sandwich) for data in train_data]
    num_no_sandwich = graph_labels.count(0)
    num_has_sandwich = graph_labels.count(1)

    print(f"\nTrain set distribution: {num_has_sandwich} pos, {num_no_sandwich} neg (1:{num_no_sandwich/num_has_sandwich:.1f})")

    if args.use_focal_loss:
        graph_class_weights = torch.tensor([1.0, 2.0], device=device)
    else:
        graph_class_weights = torch.tensor([
            1.0 / num_no_sandwich if num_no_sandwich > 0 else 1.0,
            1.0 / num_has_sandwich if num_has_sandwich > 0 else 1.0
        ], device=device)
        graph_class_weights = graph_class_weights / graph_class_weights.sum() * 2

    print(f"Graph class weights: {graph_class_weights.tolist()}")

    # Node weights
    node_labels = []
    for data in train_data:
        if 'transaction' in data.node_types and hasattr(data['transaction'], 'y'):
            labels = data['transaction'].y
            node_labels.extend(labels[labels != -1].tolist())

    if len(node_labels) > 0:
        node_class_counts = [node_labels.count(i) for i in range(4)]
        if args.use_focal_loss:
            node_class_weights = torch.tensor([1.0, 3.0, 2.0, 3.0], device=device)
        else:
            node_class_weights = torch.tensor([
                1.0 / count if count > 0 else 1.0 for count in node_class_counts
            ], device=device)
            node_class_weights = node_class_weights / node_class_weights.sum() * 4
        print(f"Node class weights: {node_class_weights.tolist()}")
    else:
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
            node_class_weights=node_class_weights
        )

    optimizer = torch.optim.Adam(model.parameters(), lr=args.lr, weight_decay=args.weight_decay)

    # Training
    print(f"\nTraining for {args.epochs} epochs...")
    print("=" * 80)

    history = []
    best_train_f1 = 0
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
        print("  Node-level (transaction classification):")
        print(f"    Accuracy:        {train_metrics['node_acc']:.3f}")
        print(f"    Macro Precision: {train_metrics['node_precision']:.3f}")
        print(f"    Macro Recall:    {train_metrics['node_recall']:.3f}")
        print(f"    Macro F1 Score:  {train_metrics['node_f1']:.3f}")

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
                'args': vars(args)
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

    test_loss, test_graph_loss, test_node_loss, test_metrics = evaluate(
        model, test_loader, criterion, device
    )

    print(f"Test Loss: Total={test_loss:.4f}, Graph={test_graph_loss:.4f}, Node={test_node_loss:.4f}")
    print("Test Results:")
    print("  Graph-level (sandwich detection):")
    print(f"    Accuracy:  {test_metrics['graph_acc']:.3f}")
    print(f"    Precision: {test_metrics['graph_precision']:.3f}")
    print(f"    Recall:    {test_metrics['graph_recall']:.3f}")
    print(f"    F1 Score:  {test_metrics['graph_f1']:.3f}")
    print("  Node-level (transaction classification):")
    print(f"    Accuracy:        {test_metrics['node_acc']:.3f}")
    print(f"    Macro Precision: {test_metrics['node_precision']:.3f}")
    print(f"    Macro Recall:    {test_metrics['node_recall']:.3f}")
    print(f"    Macro F1 Score:  {test_metrics['node_f1']:.3f}")

    with open(output_dir / 'test_results.json', 'w') as f:
        json.dump(test_metrics, f, indent=2)

    print(f"\nResults saved to {output_dir}/")


if __name__ == '__main__':
    main()
