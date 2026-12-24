"""
Training script for HeteroGNN sandwich attack detection model.

Usage:
    uv run python sandwich/scripts/train_gnn.py --epochs 15 --batch_size 8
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

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from sandwich.hetero_gnn import HeteroGNN, MultiTaskLoss, compute_metrics


def load_dataset(dataset_dir):
    """
    Load train/val/test splits.

    Returns:
        train_data, val_data, test_data: Lists of HeteroData objects
    """
    processed_dir = Path(dataset_dir) / 'processed'

    # Load split indices
    with open(processed_dir / 'split.json') as f:
        split = json.load(f)

    train_indices = split['train']
    val_indices = split['val']
    test_indices = split['test']

    # Load graphs (weights_only=False for HeteroData)
    train_data = [torch.load(processed_dir / f'data_{i}.pt', weights_only=False) for i in train_indices]
    val_data = [torch.load(processed_dir / f'data_{i}.pt', weights_only=False) for i in val_indices]
    test_data = [torch.load(processed_dir / f'data_{i}.pt', weights_only=False) for i in test_indices]

    print(f"Loaded {len(train_data)} train, {len(val_data)} val, {len(test_data)} test graphs")

    return train_data, val_data, test_data


def collate_hetero(data_list):
    """
    Collate function for batching HeteroData objects.
    """
    return Batch.from_data_list(data_list)


def prepare_batch(batch, device):
    """
    Prepare batch for model input.

    Returns:
        x_dict, edge_index_dict, batch_dict, graph_labels, node_labels
    """
    # Move to device
    batch = batch.to(device)

    # Extract node features
    x_dict = {
        node_type: batch[node_type].x
        for node_type in batch.node_types
        if 'x' in batch[node_type]
    }

    # Extract edge indices
    edge_index_dict = {
        edge_type: batch[edge_type].edge_index
        for edge_type in batch.edge_types
    }

    # Extract batch assignment for each node type
    batch_dict = {
        node_type: batch[node_type].batch
        for node_type in batch.node_types
    }

    # Graph-level labels (from has_sandwich attribute)
    # has_sandwich is a list of booleans when batched
    if hasattr(batch, 'has_sandwich'):
        graph_labels = torch.tensor([int(x) for x in batch.has_sandwich], dtype=torch.long, device=device)
    else:
        # Fallback: all zeros
        # Determine batch size from transaction batch assignment
        batch_size = batch['transaction'].batch.max().item() + 1
        graph_labels = torch.zeros(batch_size, dtype=torch.long, device=device)

    # Node-level labels (transaction nodes only)
    if 'transaction' in batch.node_types and 'y' in batch['transaction']:
        node_labels = batch['transaction'].y
    else:
        # Create dummy labels if not present
        node_labels = torch.full(
            (batch['transaction'].x.shape[0],), -1, dtype=torch.long, device=device
        )

    return x_dict, edge_index_dict, batch_dict, graph_labels, node_labels


def train_epoch(model, loader, optimizer, criterion, device):
    """
    Train for one epoch.

    Returns:
        avg_loss, avg_graph_loss, avg_node_loss, metrics
    """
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

        # Forward pass
        graph_logits, node_logits = model(x_dict, edge_index_dict, batch_dict)

        # Compute loss
        loss, graph_loss, node_loss = criterion(
            graph_logits, node_logits, graph_labels, node_labels
        )

        # Backward pass
        loss.backward()
        optimizer.step()

        # Accumulate
        total_loss += loss.item()
        total_graph_loss += graph_loss.item()
        total_node_loss += node_loss.item()

        all_graph_logits.append(graph_logits.detach())
        all_node_logits.append(node_logits.detach())
        all_graph_labels.append(graph_labels.detach())
        all_node_labels.append(node_labels.detach())

    # Average losses
    num_batches = len(loader)
    avg_loss = total_loss / num_batches
    avg_graph_loss = total_graph_loss / num_batches
    avg_node_loss = total_node_loss / num_batches

    # Compute metrics
    all_graph_logits = torch.cat(all_graph_logits, dim=0)
    all_node_logits = torch.cat(all_node_logits, dim=0)
    all_graph_labels = torch.cat(all_graph_labels, dim=0)
    all_node_labels = torch.cat(all_node_labels, dim=0)

    metrics = compute_metrics(all_graph_logits, all_node_logits, all_graph_labels, all_node_labels)

    return avg_loss, avg_graph_loss, avg_node_loss, metrics


@torch.no_grad()
def evaluate(model, loader, criterion, device):
    """
    Evaluate on validation/test set.

    Returns:
        avg_loss, avg_graph_loss, avg_node_loss, metrics
    """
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

        # Forward pass
        graph_logits, node_logits = model(x_dict, edge_index_dict, batch_dict)

        # Compute loss
        loss, graph_loss, node_loss = criterion(
            graph_logits, node_logits, graph_labels, node_labels
        )

        # Accumulate
        total_loss += loss.item()
        total_graph_loss += graph_loss.item()
        total_node_loss += node_loss.item()

        all_graph_logits.append(graph_logits)
        all_node_logits.append(node_logits)
        all_graph_labels.append(graph_labels)
        all_node_labels.append(node_labels)

    # Average losses
    num_batches = len(loader)
    avg_loss = total_loss / num_batches
    avg_graph_loss = total_graph_loss / num_batches
    avg_node_loss = total_node_loss / num_batches

    # Compute metrics
    all_graph_logits = torch.cat(all_graph_logits, dim=0)
    all_node_logits = torch.cat(all_node_logits, dim=0)
    all_graph_labels = torch.cat(all_graph_labels, dim=0)
    all_node_labels = torch.cat(all_node_labels, dim=0)

    metrics = compute_metrics(all_graph_logits, all_node_logits, all_graph_labels, all_node_labels)

    return avg_loss, avg_graph_loss, avg_node_loss, metrics


def main():
    parser = argparse.ArgumentParser(description='Train HeteroGNN for sandwich attack detection')
    parser.add_argument('--dataset_dir', type=str, default='output/pyg_dataset',
                       help='Path to PyG dataset directory')
    parser.add_argument('--epochs', type=int, default=15,
                       help='Number of training epochs (default: 15 for CPU)')
    parser.add_argument('--batch_size', type=int, default=8,
                       help='Batch size (default: 8)')
    parser.add_argument('--hidden_dim', type=int, default=64,
                       help='Hidden dimension (default: 64)')
    parser.add_argument('--num_layers', type=int, default=2,
                       help='Number of HeteroConv layers (default: 2)')
    parser.add_argument('--dropout', type=float, default=0.3,
                       help='Dropout rate (default: 0.3)')
    parser.add_argument('--lr', type=float, default=0.001,
                       help='Learning rate (default: 0.001)')
    parser.add_argument('--weight_decay', type=float, default=5e-4,
                       help='Weight decay (default: 5e-4)')
    parser.add_argument('--graph_weight', type=float, default=1.0,
                       help='Weight for graph-level loss (default: 1.0)')
    parser.add_argument('--node_weight', type=float, default=1.0,
                       help='Weight for node-level loss (default: 1.0)')
    parser.add_argument('--output_dir', type=str, default='output/gnn_models',
                       help='Output directory for models')
    parser.add_argument('--device', type=str, default='cpu',
                       help='Device (cpu or cuda)')

    args = parser.parse_args()

    # Create output directory
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    # Device
    device = torch.device(args.device)
    print(f"Using device: {device}")

    # Load dataset
    print(f"Loading dataset from {args.dataset_dir}...")
    train_data, val_data, test_data = load_dataset(args.dataset_dir)

    # Create data loaders
    train_loader = DataLoader(train_data, batch_size=args.batch_size, shuffle=True, collate_fn=collate_hetero)
    val_loader = DataLoader(val_data, batch_size=args.batch_size, shuffle=False, collate_fn=collate_hetero)
    test_loader = DataLoader(test_data, batch_size=args.batch_size, shuffle=False, collate_fn=collate_hetero)

    # Get metadata from first graph
    sample = train_data[0]
    node_types = list(sample.node_types)
    edge_types = list(sample.edge_types)

    # Node feature dimensions
    node_feature_dims = {}
    for node_type in node_types:
        if hasattr(sample[node_type], 'x') and sample[node_type].x is not None:
            node_feature_dims[node_type] = sample[node_type].x.shape[1]

    print(f"\nNode types: {node_types}")
    print(f"Edge types: {len(edge_types)} types")
    print(f"Node feature dims: {node_feature_dims}")

    # Compute class weights for imbalanced classes
    # Graph-level: count has_sandwich
    graph_labels = [int(data.has_sandwich) for data in train_data]
    num_no_sandwich = graph_labels.count(0)
    num_has_sandwich = graph_labels.count(1)
    graph_class_weights = torch.tensor([
        1.0 / num_no_sandwich if num_no_sandwich > 0 else 1.0,
        1.0 / num_has_sandwich if num_has_sandwich > 0 else 1.0
    ], device=device)
    graph_class_weights = graph_class_weights / graph_class_weights.sum() * 2

    print(f"\nGraph-level class distribution: no_sandwich={num_no_sandwich}, has_sandwich={num_has_sandwich}")
    print(f"Graph-level class weights: {graph_class_weights.tolist()}")

    # Node-level: count roles (normal=0, frontrun=1, victim=2, backrun=3)
    node_labels = []
    for data in train_data:
        if 'transaction' in data.node_types and hasattr(data['transaction'], 'y'):
            labels = data['transaction'].y
            node_labels.extend(labels[labels != -1].tolist())

    if len(node_labels) > 0:
        node_class_counts = [node_labels.count(i) for i in range(4)]
        node_class_weights = torch.tensor([
            1.0 / count if count > 0 else 1.0 for count in node_class_counts
        ], device=device)
        node_class_weights = node_class_weights / node_class_weights.sum() * 4
        print(f"Node-level class distribution: {node_class_counts}")
        print(f"Node-level class weights: {node_class_weights.tolist()}")
    else:
        node_class_weights = None

    # Create model
    print(f"\nInitializing model...")
    model = HeteroGNN(
        node_types=node_types,
        edge_types=edge_types,
        node_feature_dims=node_feature_dims,
        hidden_dim=args.hidden_dim,
        num_layers=args.num_layers,
        dropout=args.dropout
    ).to(device)

    # Count parameters
    num_params = sum(p.numel() for p in model.parameters() if p.requires_grad)
    print(f"Model parameters: {num_params:,}")

    # Loss and optimizer
    criterion = MultiTaskLoss(
        graph_weight=args.graph_weight,
        node_weight=args.node_weight,
        graph_class_weights=graph_class_weights,
        node_class_weights=node_class_weights
    )

    optimizer = torch.optim.Adam(
        model.parameters(),
        lr=args.lr,
        weight_decay=args.weight_decay
    )

    # Training loop
    print(f"\nStarting training for {args.epochs} epochs...")
    print("=" * 80)

    best_val_f1 = 0
    best_epoch = 0
    history = []

    for epoch in range(1, args.epochs + 1):
        start_time = time.time()

        # Train
        train_loss, train_graph_loss, train_node_loss, train_metrics = train_epoch(
            model, train_loader, optimizer, criterion, device
        )

        # Validate
        val_loss, val_graph_loss, val_node_loss, val_metrics = evaluate(
            model, val_loader, criterion, device
        )

        epoch_time = time.time() - start_time

        # Print progress
        print(f"Epoch {epoch:02d}/{args.epochs} ({epoch_time:.1f}s)")
        print(f"  Train Loss: {train_loss:.4f} (G: {train_graph_loss:.4f}, N: {train_node_loss:.4f})")
        print(f"  Train Metrics: Acc={train_metrics['graph_acc']:.3f}, "
              f"P={train_metrics['graph_precision']:.3f}, "
              f"R={train_metrics['graph_recall']:.3f}, "
              f"F1={train_metrics['graph_f1']:.3f}")
        print(f"  Val Loss: {val_loss:.4f} (G: {val_graph_loss:.4f}, N: {val_node_loss:.4f})")
        print(f"  Val Metrics: Acc={val_metrics['graph_acc']:.3f}, "
              f"P={val_metrics['graph_precision']:.3f}, "
              f"R={val_metrics['graph_recall']:.3f}, "
              f"F1={val_metrics['graph_f1']:.3f}")

        # Save history
        history.append({
            'epoch': epoch,
            'train_loss': train_loss,
            'train_metrics': train_metrics,
            'val_loss': val_loss,
            'val_metrics': val_metrics,
            'time': epoch_time
        })

        # Save best model (use val_loss if F1 is always 0)
        save_model = False
        if val_metrics['graph_f1'] > best_val_f1:
            best_val_f1 = val_metrics['graph_f1']
            best_epoch = epoch
            save_model = True
        elif epoch == 1:  # Always save first model as fallback
            save_model = True

        if save_model:
            torch.save({
                'epoch': epoch,
                'model_state_dict': model.state_dict(),
                'optimizer_state_dict': optimizer.state_dict(),
                'val_metrics': val_metrics,
                'args': vars(args)
            }, output_dir / 'best_model.pt')
            print(f"  → Model saved (F1={val_metrics['graph_f1']:.3f})")

    print("=" * 80)
    print(f"Training complete! Best epoch: {best_epoch} (Val F1={best_val_f1:.3f})")

    # Save training history
    with open(output_dir / 'history.json', 'w') as f:
        json.dump(history, f, indent=2)

    # Test on best model
    print("\nEvaluating best model on test set...")
    checkpoint = torch.load(output_dir / 'best_model.pt')
    model.load_state_dict(checkpoint['model_state_dict'])

    test_loss, test_graph_loss, test_node_loss, test_metrics = evaluate(
        model, test_loader, criterion, device
    )

    print(f"Test Loss: {test_loss:.4f} (G: {test_graph_loss:.4f}, N: {test_node_loss:.4f})")
    print(f"Test Metrics:")
    print(f"  Graph Accuracy: {test_metrics['graph_acc']:.3f}")
    print(f"  Graph Precision: {test_metrics['graph_precision']:.3f}")
    print(f"  Graph Recall: {test_metrics['graph_recall']:.3f}")
    print(f"  Graph F1: {test_metrics['graph_f1']:.3f}")
    print(f"  Node Accuracy: {test_metrics['node_acc']:.3f}")

    # Save test results
    with open(output_dir / 'test_results.json', 'w') as f:
        json.dump(test_metrics, f, indent=2)

    print(f"\nResults saved to {output_dir}/")


if __name__ == '__main__':
    main()
