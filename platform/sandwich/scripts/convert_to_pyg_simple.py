"""
Simplified script to convert NetworkX graphs to PyTorch Geometric format
without using torch_geometric.data.Dataset (which has compatibility issues)

This script directly converts and saves HeteroData objects.
"""
import sys
import pickle
import json
from pathlib import Path
from typing import List, Tuple
import torch

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from sandwich.graph_converter import GraphConverter
from log import setup_logger

logger = setup_logger(__name__)


def convert_graphs(
    graph_dir: str,
    output_dir: str,
    train_ratio: float = 0.7,
    val_ratio: float = 0.15,
    test_ratio: float = 0.15,
    random_seed: int = 42
):
    """
    Convert NetworkX graphs to PyG HeteroData and save them

    Args:
        graph_dir: Directory containing NetworkX graph pickle files
        output_dir: Output directory for processed data
        train_ratio: Training set ratio
        val_ratio: Validation set ratio
        test_ratio: Test set ratio
        random_seed: Random seed for dataset split
    """
    graph_dir = Path(graph_dir)
    output_dir = Path(output_dir)
    processed_dir = output_dir / 'processed'
    processed_dir.mkdir(parents=True, exist_ok=True)

    # Find all graph files
    graph_files = sorted(list(graph_dir.glob('slot_*.pkl')))
    logger.info(f"Found {len(graph_files)} graph files")

    # Initialize converter
    converter = GraphConverter()

    # Convert and save graphs
    logger.info("Converting graphs...")
    stats = {
        'total': len(graph_files),
        'processed': 0,
        'failed': 0,
        'with_sandwich': 0,
        'without_sandwich': 0,
        'total_nodes': 0,
        'total_edges': 0,
        'node_counts': {},
        'edge_counts': {},
        'label_distribution': {0: 0, 1: 0, 2: 0, 3: 0}
    }

    successful_indices = []

    for idx, graph_file in enumerate(graph_files):
        try:
            # Load NetworkX graph
            with open(graph_file, 'rb') as f:
                G = pickle.load(f)

            # Convert to HeteroData
            data = converter.to_pyg_hetero(G)

            # Save
            output_file = processed_dir / f'data_{idx}.pt'
            torch.save(data, output_file)

            # Update stats
            stats['processed'] += 1
            successful_indices.append(idx)

            if data.has_sandwich:
                stats['with_sandwich'] += 1
            else:
                stats['without_sandwich'] += 1

            stats['total_nodes'] += data.num_nodes
            stats['total_edges'] += data.num_edges

            # Node counts
            for node_type in data.node_types:
                num = data[node_type].num_nodes
                stats['node_counts'][node_type] = stats['node_counts'].get(node_type, 0) + num

            # Edge counts
            for edge_type in data.edge_types:
                num = data[edge_type].edge_index.shape[1]
                key = f"{edge_type[0]}_{edge_type[1]}_{edge_type[2]}"
                stats['edge_counts'][key] = stats['edge_counts'].get(key, 0) + num

            # Label distribution
            if 'transaction' in data.node_types:
                for label in data['transaction'].y:
                    stats['label_distribution'][label.item()] += 1

            if (idx + 1) % 10 == 0:
                logger.info(f"Processed {idx + 1}/{len(graph_files)}")

        except Exception as e:
            logger.error(f"Failed to process {graph_file.name}: {e}")
            stats['failed'] += 1
            continue

    logger.info(f"\nConversion complete:")
    logger.info(f"  Processed: {stats['processed']}/{stats['total']}")
    logger.info(f"  Failed: {stats['failed']}")
    logger.info(f"  With sandwich: {stats['with_sandwich']}")
    logger.info(f"  Without sandwich: {stats['without_sandwich']}")

    # Split dataset
    logger.info("\nSplitting dataset...")
    train_idx, val_idx, test_idx = split_indices(
        successful_indices,
        train_ratio, val_ratio, test_ratio,
        random_seed
    )

    # Save split indices
    with open(output_dir / 'train_indices.txt', 'w') as f:
        f.write('\n'.join(map(str, train_idx)))

    with open(output_dir / 'val_indices.txt', 'w') as f:
        f.write('\n'.join(map(str, val_idx)))

    with open(output_dir / 'test_indices.txt', 'w') as f:
        f.write('\n'.join(map(str, test_idx)))

    logger.info(f"  Train: {len(train_idx)} ({len(train_idx)/len(successful_indices)*100:.1f}%)")
    logger.info(f"  Val: {len(val_idx)} ({len(val_idx)/len(successful_indices)*100:.1f}%)")
    logger.info(f"  Test: {len(test_idx)} ({len(test_idx)/len(successful_indices)*100:.1f}%)")

    # Save stats
    with open(output_dir / 'dataset_stats.json', 'w') as f:
        json.dump(stats, f, indent=2)

    # Print summary
    print_summary(stats, train_idx, val_idx, test_idx)

    return stats


def split_indices(
    indices: List[int],
    train_ratio: float,
    val_ratio: float,
    test_ratio: float,
    random_seed: int
) -> Tuple[List[int], List[int], List[int]]:
    """Split indices into train/val/test"""
    import random
    random.seed(random_seed)

    shuffled = indices.copy()
    random.shuffle(shuffled)

    n = len(shuffled)
    train_size = int(n * train_ratio)
    val_size = int(n * val_ratio)

    train_idx = shuffled[:train_size]
    val_idx = shuffled[train_size:train_size + val_size]
    test_idx = shuffled[train_size + val_size:]

    return train_idx, val_idx, test_idx


def print_summary(stats, train_idx, val_idx, test_idx):
    """Print dataset summary"""
    print("\n" + "="*70)
    print("DATASET STATISTICS")
    print("="*70)

    print(f"\nGraphs:")
    print(f"  Total processed: {stats['processed']}")
    print(f"  With sandwich: {stats['with_sandwich']} ({stats['with_sandwich']/stats['processed']*100:.1f}%)")
    print(f"  Without sandwich: {stats['without_sandwich']} ({stats['without_sandwich']/stats['processed']*100:.1f}%)")

    print(f"\nSplit:")
    print(f"  Train: {len(train_idx)}")
    print(f"  Val: {len(val_idx)}")
    print(f"  Test: {len(test_idx)}")

    print(f"\nNodes (total):")
    for node_type, count in sorted(stats['node_counts'].items(), key=lambda x: x[1], reverse=True):
        avg = count / stats['processed']
        print(f"  {node_type}: {count} (avg {avg:.1f} per graph)")

    print(f"\nEdges (total, top 10):")
    sorted_edges = sorted(stats['edge_counts'].items(), key=lambda x: x[1], reverse=True)[:10]
    for edge_type, count in sorted_edges:
        avg = count / stats['processed']
        print(f"  {edge_type}: {count} (avg {avg:.1f} per graph)")

    print(f"\nTransaction labels:")
    label_names = ['normal', 'frontrun', 'victim', 'backrun']
    total = sum(stats['label_distribution'].values())
    for label, count in stats['label_distribution'].items():
        pct = count / total * 100 if total > 0 else 0
        print(f"  {label_names[label]}: {count} ({pct:.2f}%)")

    print("="*70)


if __name__ == '__main__':
    import argparse

    parser = argparse.ArgumentParser(description='Convert NetworkX graphs to PyG format')
    parser.add_argument('--graph-dir', required=True, help='Directory with NetworkX graphs')
    parser.add_argument('--output', default='output/pyg_dataset', help='Output directory')
    parser.add_argument('--train-ratio', type=float, default=0.7)
    parser.add_argument('--val-ratio', type=float, default=0.15)
    parser.add_argument('--test-ratio', type=float, default=0.15)
    parser.add_argument('--seed', type=int, default=42)

    args = parser.parse_args()

    logger.info("="*70)
    logger.info("CONVERT NETWORKX TO PYTORCH GEOMETRIC")
    logger.info("="*70)
    logger.info(f"Graph dir: {args.graph_dir}")
    logger.info(f"Output dir: {args.output}")
    logger.info("="*70 + "\n")

    convert_graphs(
        args.graph_dir,
        args.output,
        args.train_ratio,
        args.val_ratio,
        args.test_ratio,
        args.seed
    )

    logger.info("\n✅ Conversion complete!")
    logger.info(f"Dataset saved to: {args.output}")
