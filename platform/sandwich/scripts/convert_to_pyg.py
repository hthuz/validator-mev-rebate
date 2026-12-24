"""
Script to convert NetworkX graphs to PyTorch Geometric dataset

Usage:
    python sandwich/scripts/convert_to_pyg.py --graph-dir output/graphs_100_with_instructions
    python sandwich/scripts/convert_to_pyg.py --graph-dir output/graphs_100_with_instructions --output output/pyg_dataset
"""
import sys
import argparse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from sandwich.dataset import SandwichDataset, split_dataset
from log import setup_logger

logger = setup_logger(__name__)


def parse_args():
    """Parse command line arguments"""
    parser = argparse.ArgumentParser(
        description='Convert NetworkX graphs to PyTorch Geometric dataset',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Convert graphs to PyG dataset
  python sandwich/scripts/convert_to_pyg.py --graph-dir output/graphs_100_with_instructions

  # Custom output directory
  python sandwich/scripts/convert_to_pyg.py --graph-dir output/graphs_100_with_instructions --output output/pyg_dataset

  # Force reprocess
  python sandwich/scripts/convert_to_pyg.py --graph-dir output/graphs_100_with_instructions --force-reload
        """
    )

    parser.add_argument('--graph-dir', type=str, required=True,
                        help='Directory containing NetworkX graph pickle files')
    parser.add_argument('--output', type=str, default='output/pyg_dataset',
                        help='Output directory for PyG dataset (default: output/pyg_dataset)')
    parser.add_argument('--train-ratio', type=float, default=0.7,
                        help='Training set ratio (default: 0.7)')
    parser.add_argument('--val-ratio', type=float, default=0.15,
                        help='Validation set ratio (default: 0.15)')
    parser.add_argument('--test-ratio', type=float, default=0.15,
                        help='Test set ratio (default: 0.15)')
    parser.add_argument('--random-seed', type=int, default=42,
                        help='Random seed for dataset split (default: 42)')
    parser.add_argument('--force-reload', action='store_true',
                        help='Force reload and reprocess all graphs')

    return parser.parse_args()


def main():
    """Main function"""
    args = parse_args()

    logger.info("="*70)
    logger.info("CONVERT NETWORKX GRAPHS TO PYTORCH GEOMETRIC DATASET")
    logger.info("="*70)
    logger.info(f"Graph directory: {args.graph_dir}")
    logger.info(f"Output directory: {args.output}")
    logger.info(f"Train/Val/Test: {args.train_ratio:.1%}/{args.val_ratio:.1%}/{args.test_ratio:.1%}")
    logger.info(f"Random seed: {args.random_seed}")
    logger.info("="*70 + "\n")

    # Create dataset
    logger.info("Creating dataset...")
    dataset = SandwichDataset(
        root=args.output,
        graph_dir=args.graph_dir,
        force_reload=args.force_reload
    )

    logger.info(f"\nDataset created: {len(dataset)} graphs")

    # Print statistics
    dataset.print_statistics()

    # Split dataset
    logger.info("\nSplitting dataset...")
    train_indices, val_indices, test_indices = split_dataset(
        dataset,
        train_ratio=args.train_ratio,
        val_ratio=args.val_ratio,
        test_ratio=args.test_ratio,
        random_seed=args.random_seed
    )

    # Save split indices
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    train_file = output_dir / 'train_indices.txt'
    val_file = output_dir / 'val_indices.txt'
    test_file = output_dir / 'test_indices.txt'

    with open(train_file, 'w') as f:
        f.write('\n'.join(map(str, train_indices)))
    logger.info(f"Saved train indices to: {train_file}")

    with open(val_file, 'w') as f:
        f.write('\n'.join(map(str, val_indices)))
    logger.info(f"Saved val indices to: {val_file}")

    with open(test_file, 'w') as f:
        f.write('\n'.join(map(str, test_indices)))
    logger.info(f"Saved test indices to: {test_file}")

    # Print sample data
    logger.info("\n" + "="*70)
    logger.info("SAMPLE DATA")
    logger.info("="*70)

    sample_idx = train_indices[0]
    sample_data = dataset.get(sample_idx)

    logger.info(f"\nSample graph (train_indices[0] = {sample_idx}):")
    logger.info(f"  Slot: {sample_data.slot}")
    logger.info(f"  Has sandwich: {sample_data.has_sandwich}")
    logger.info(f"  Graph label: {sample_data.y.item()}")
    logger.info(f"  Total nodes: {sample_data.num_nodes}")
    logger.info(f"  Total edges: {sample_data.num_edges}")

    logger.info(f"\n  Node types:")
    for node_type in sample_data.node_types:
        logger.info(f"    {node_type}: {sample_data[node_type].num_nodes} nodes, "
                   f"feature dim={sample_data[node_type].x.shape[1]}")

    logger.info(f"\n  Edge types (sample):")
    for i, edge_type in enumerate(list(sample_data.edge_types)[:5]):
        src, rel, dst = edge_type
        num_edges = sample_data[edge_type].edge_index.shape[1]
        logger.info(f"    ({src}, {rel}, {dst}): {num_edges} edges")

    # Summary
    logger.info("\n" + "="*70)
    logger.info("CONVERSION COMPLETE")
    logger.info("="*70)
    logger.info(f"Dataset location: {args.output}")
    logger.info(f"Processed graphs: {len(dataset)}")
    logger.info(f"Train/Val/Test: {len(train_indices)}/{len(val_indices)}/{len(test_indices)}")
    logger.info("\nNext steps:")
    logger.info("  1. Implement GNN model (sandwich/model.py)")
    logger.info("  2. Implement training loop (sandwich/trainer.py)")
    logger.info("  3. Train the model")
    logger.info("="*70)


if __name__ == '__main__':
    main()
