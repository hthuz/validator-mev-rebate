"""
Create harder evaluation scenarios to better distinguish model performance.

Usage:
    uv run python sandwich/scripts/create_hard_dataset.py \
        --dataset_dir output/pyg_dataset \
        --output_dir output/pyg_dataset_hard \
        --strategy feature_masking
"""

import argparse
import sys
from pathlib import Path
import json
import torch
import numpy as np
import shutil
from sklearn.model_selection import train_test_split

sys.path.insert(0, str(Path(__file__).parent.parent.parent))


def add_feature_noise(data, noise_level=0.1):
    """Add Gaussian noise to node features."""
    data_copy = data.clone()

    for node_type in data.node_types:
        if hasattr(data[node_type], 'x') and data[node_type].x is not None:
            noise = torch.randn_like(data[node_type].x) * noise_level
            data_copy[node_type].x = data[node_type].x + noise

    return data_copy


def mask_discriminative_features(data, mask_ratio=0.3):
    """Mask (zero out) a portion of features to make task harder."""
    data_copy = data.clone()

    for node_type in data.node_types:
        if hasattr(data[node_type], 'x') and data[node_type].x is not None:
            feat = data[node_type].x
            num_features = feat.shape[1]
            num_to_mask = int(num_features * mask_ratio)

            # Randomly select features to mask
            mask_indices = np.random.choice(num_features, num_to_mask, replace=False)
            data_copy[node_type].x[:, mask_indices] = 0

    return data_copy


def remove_discriminative_edges(data, remove_ratio=0.2):
    """Randomly remove edges to reduce graph structure information."""
    data_copy = data.clone()

    for edge_type in data.edge_types:
        edge_index = data[edge_type].edge_index
        num_edges = edge_index.shape[1]
        num_to_keep = int(num_edges * (1 - remove_ratio))

        # Randomly select edges to keep
        keep_indices = np.random.choice(num_edges, num_to_keep, replace=False)
        keep_indices = sorted(keep_indices)

        data_copy[edge_type].edge_index = edge_index[:, keep_indices]

    return data_copy


def create_hard_negatives(positive_data, num_negatives=1):
    """
    Create hard negative examples by slightly perturbing positive examples.

    These are examples that look like sandwich attacks but aren't.
    """
    hard_negatives = []

    for _ in range(num_negatives):
        data_copy = positive_data.clone()

        # Modify to make it a negative example
        # 1. Add noise to features
        data_copy = add_feature_noise(data_copy, noise_level=0.2)

        # 2. Remove some edges
        data_copy = remove_discriminative_edges(data_copy, remove_ratio=0.3)

        # 3. Change label
        data_copy.has_sandwich = False

        # 4. Modify node labels (make all normal)
        if 'transaction' in data_copy.node_types and hasattr(data_copy['transaction'], 'y'):
            data_copy['transaction'].y = torch.zeros_like(data_copy['transaction'].y)

        hard_negatives.append(data_copy)

    return hard_negatives


def stratified_split_by_difficulty(data_list, graph_complexity_scores):
    """
    Split data ensuring both easy and hard examples in train/test.

    Args:
        data_list: List of graphs
        graph_complexity_scores: Complexity score for each graph (higher = harder)
    """
    # Categorize as easy/medium/hard based on complexity
    complexity_array = np.array(graph_complexity_scores)
    q33, q67 = np.percentile(complexity_array, [33, 67])

    easy_indices = [i for i, score in enumerate(graph_complexity_scores) if score < q33]
    medium_indices = [i for i, score in enumerate(graph_complexity_scores) if q33 <= score < q67]
    hard_indices = [i for i, score in enumerate(graph_complexity_scores) if score >= q67]

    print(f"\nDifficulty distribution:")
    print(f"  Easy: {len(easy_indices)}")
    print(f"  Medium: {len(medium_indices)}")
    print(f"  Hard: {len(hard_indices)}")

    # Stratified split within each difficulty level
    train_indices = []
    test_indices = []

    for indices in [easy_indices, medium_indices, hard_indices]:
        if len(indices) > 1:
            train_idx, test_idx = train_test_split(
                indices, test_size=0.2, random_state=42
            )
            train_indices.extend(train_idx)
            test_indices.extend(test_idx)
        elif len(indices) == 1:
            train_indices.extend(indices)

    return train_indices, test_indices


def compute_graph_complexity(data):
    """Compute a complexity score for a graph."""
    # Simple heuristic: more nodes and edges = more complex
    num_nodes = sum(data[node_type].x.shape[0] for node_type in data.node_types
                    if hasattr(data[node_type], 'x'))
    num_edges = sum(data[et].edge_index.shape[1] for et in data.edge_types)

    # Normalize
    complexity = np.log1p(num_nodes) + np.log1p(num_edges)

    return complexity


def main():
    parser = argparse.ArgumentParser(description='Create harder evaluation dataset')
    parser.add_argument('--dataset_dir', type=str, required=True)
    parser.add_argument('--output_dir', type=str, required=True)
    parser.add_argument('--strategy', type=str,
                       choices=['feature_noise', 'feature_masking', 'edge_removal',
                               'hard_negatives', 'stratified_split', 'combined'],
                       default='combined')
    parser.add_argument('--noise_level', type=float, default=0.1)
    parser.add_argument('--mask_ratio', type=float, default=0.3)
    parser.add_argument('--edge_remove_ratio', type=float, default=0.2)
    parser.add_argument('--hard_negative_ratio', type=float, default=0.5,
                       help='Ratio of hard negatives to positive examples')

    args = parser.parse_args()

    # Load original dataset
    processed_dir = Path(args.dataset_dir) / 'processed'

    with open(processed_dir / 'split.json') as f:
        split = json.load(f)

    all_indices = split['train'] + split['test']
    all_data = [torch.load(processed_dir / f'data_{i}.pt', weights_only=False)
                for i in all_indices]

    print(f"\nLoaded {len(all_data)} graphs from {args.dataset_dir}")

    # Apply strategy
    output_dir = Path(args.output_dir)
    output_processed = output_dir / 'processed'
    output_processed.mkdir(parents=True, exist_ok=True)

    new_data = []

    if args.strategy == 'feature_noise':
        print(f"\nAdding feature noise (level={args.noise_level})...")
        new_data = [add_feature_noise(data, args.noise_level) for data in all_data]

    elif args.strategy == 'feature_masking':
        print(f"\nMasking features (ratio={args.mask_ratio})...")
        new_data = [mask_discriminative_features(data, args.mask_ratio) for data in all_data]

    elif args.strategy == 'edge_removal':
        print(f"\nRemoving edges (ratio={args.edge_remove_ratio})...")
        new_data = [remove_discriminative_edges(data, args.edge_remove_ratio) for data in all_data]

    elif args.strategy == 'hard_negatives':
        print(f"\nCreating hard negatives (ratio={args.hard_negative_ratio})...")
        positive_data = [data for data in all_data if data.has_sandwich]
        num_hard_negatives = int(len(positive_data) * args.hard_negative_ratio)

        hard_negatives = []
        for i in range(num_hard_negatives):
            pos_idx = i % len(positive_data)
            hard_neg = create_hard_negatives(positive_data[pos_idx], num_negatives=1)[0]
            hard_negatives.append(hard_neg)

        new_data = all_data + hard_negatives
        print(f"  Added {len(hard_negatives)} hard negative examples")

    elif args.strategy == 'stratified_split':
        print(f"\nCreating stratified split by difficulty...")
        new_data = all_data

    elif args.strategy == 'combined':
        print(f"\nApplying combined strategy...")
        # 1. Add some noise
        new_data = [add_feature_noise(data, args.noise_level * 0.5) for data in all_data]
        # 2. Mask some features
        new_data = [mask_discriminative_features(data, args.mask_ratio * 0.5) for data in new_data]
        # 3. Add hard negatives
        positive_data = [data for data in new_data if data.has_sandwich]
        num_hard_negatives = int(len(positive_data) * args.hard_negative_ratio)
        hard_negatives = []
        for i in range(num_hard_negatives):
            pos_idx = i % len(positive_data)
            hard_neg = create_hard_negatives(positive_data[pos_idx], num_negatives=1)[0]
            hard_negatives.append(hard_neg)
        new_data = new_data + hard_negatives
        print(f"  Added {len(hard_negatives)} hard negative examples")

    # Compute complexity scores
    complexity_scores = [compute_graph_complexity(data) for data in new_data]

    # Create stratified split
    if args.strategy == 'stratified_split' or args.strategy == 'combined':
        train_indices, test_indices = stratified_split_by_difficulty(new_data, complexity_scores)
    else:
        # Random split
        indices = list(range(len(new_data)))
        train_indices, test_indices = train_test_split(
            indices, test_size=0.2, random_state=42
        )

    # Save data
    print(f"\nSaving {len(new_data)} graphs to {output_processed}/")
    for i, data in enumerate(new_data):
        torch.save(data, output_processed / f'data_{i}.pt')

    # Save split
    split_info = {
        'train': train_indices,
        'test': test_indices
    }

    with open(output_processed / 'split.json', 'w') as f:
        json.dump(split_info, f, indent=2)

    # Save metadata
    metadata = {
        'source_dataset': args.dataset_dir,
        'strategy': args.strategy,
        'num_graphs': len(new_data),
        'num_original': len(all_data),
        'train_size': len(train_indices),
        'test_size': len(test_indices),
        'parameters': {
            'noise_level': args.noise_level,
            'mask_ratio': args.mask_ratio,
            'edge_remove_ratio': args.edge_remove_ratio,
            'hard_negative_ratio': args.hard_negative_ratio
        }
    }

    with open(output_dir / 'metadata.json', 'w') as f:
        json.dump(metadata, f, indent=2)

    print(f"\n{'='*80}")
    print(f"Hard dataset created successfully!")
    print(f"  Total graphs: {len(new_data)}")
    print(f"  Train: {len(train_indices)}, Test: {len(test_indices)}")
    print(f"  Output: {output_dir}/")
    print(f"{'='*80}")


if __name__ == '__main__':
    main()
