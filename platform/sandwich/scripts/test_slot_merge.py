"""
Interactive script to test slot graph merging with different configurations

Usage:
    python sandwich/scripts/test_slot_merge.py --slot 345600001 --start 0 --end 10
    python sandwich/scripts/test_slot_merge.py --slot 345600001 --full
    python sandwich/scripts/test_slot_merge.py --slot 345600001 --start 0 --end 20 --no-viz
"""
import sys
import argparse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from sandwich.slot_graph_builder import SlotGraphBuilder
from sandwich.data_loader import TransactionDataLoader
from sandwich.visualizer import GraphVisualizer
from log import setup_logger

logger = setup_logger(__name__)


def parse_args():
    """Parse command line arguments"""
    parser = argparse.ArgumentParser(
        description='Test slot graph merging with different configurations',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Merge first 10 transactions and visualize
  python sandwich/scripts/test_slot_merge.py --slot 345600001 --start 0 --end 10

  # Merge full slot (no visualization if too large)
  python sandwich/scripts/test_slot_merge.py --slot 345600001 --full

  # Merge range without visualization
  python sandwich/scripts/test_slot_merge.py --slot 345600001 --start 0 --end 20 --no-viz

  # Merge with custom output path
  python sandwich/scripts/test_slot_merge.py --slot 345600001 --start 5 --end 15 --output custom.png
        """
    )

    parser.add_argument('--slot', type=int, required=True,
                        help='Slot number to process')
    parser.add_argument('--start', type=int, default=0,
                        help='Start transaction index (default: 0)')
    parser.add_argument('--end', type=int, default=None,
                        help='End transaction index (default: None, means full slot)')
    parser.add_argument('--full', action='store_true',
                        help='Merge full slot (overrides --start and --end)')
    parser.add_argument('--no-instructions', action='store_true',
                        help='Exclude instruction/program nodes (faster)')
    parser.add_argument('--no-viz', action='store_true',
                        help='Skip visualization')
    parser.add_argument('--output', type=str, default=None,
                        help='Output path for visualization (default: auto-generated)')
    parser.add_argument('--layout', type=str, default='spring',
                        choices=['spring', 'circular', 'hierarchical'],
                        help='Graph layout algorithm (default: spring)')
    parser.add_argument('--node-size', type=int, default=600,
                        help='Node size for visualization (default: 600)')
    parser.add_argument('--font-size', type=int, default=7,
                        help='Font size for labels (default: 7)')
    parser.add_argument('--figsize', type=str, default='20,16',
                        help='Figure size as "width,height" (default: 20,16)')

    return parser.parse_args()


def main():
    """Main function"""
    args = parse_args()

    # Initialize components
    builder = SlotGraphBuilder()
    loader = TransactionDataLoader()
    visualizer = GraphVisualizer()

    output_dir = Path(__file__).parent.parent / "tests" / "output"
    output_dir.mkdir(parents=True, exist_ok=True)

    logger.info("="*70)
    logger.info(f"SLOT GRAPH MERGE TEST - Slot {args.slot}")
    logger.info("="*70)

    # Load transactions
    logger.info(f"\nLoading transactions from slot {args.slot}...")
    filename = f"block_{args.slot}.parquet"

    try:
        transactions = loader.load_transactions(filename)
        logger.info(f"Loaded {len(transactions)} transactions")
    except FileNotFoundError:
        logger.error(f"Parquet file not found: {filename}")
        logger.error(f"Make sure the file exists in: {loader.data_path}")
        return
    except Exception as e:
        logger.error(f"Error loading transactions: {e}")
        return

    # Determine merge range
    if args.full:
        merge_type = "full slot"
        start_idx = 0
        end_idx = len(transactions)
    else:
        merge_type = f"range [{args.start}, {args.end or len(transactions)})"
        start_idx = args.start
        end_idx = args.end if args.end is not None else len(transactions)

    if end_idx > len(transactions):
        logger.warning(f"End index {end_idx} exceeds transaction count {len(transactions)}")
        end_idx = len(transactions)

    if start_idx >= end_idx:
        logger.error(f"Invalid range: start={start_idx}, end={end_idx}")
        return

    logger.info(f"\nMerging {merge_type}: {end_idx - start_idx} transactions")
    logger.info(f"Include instructions: {not args.no_instructions}")

    # Merge transactions
    if args.full:
        graph = builder.merge_transactions(
            transactions,
            slot=args.slot,
            include_instructions=not args.no_instructions
        )
    else:
        graph = builder.merge_slot_range(
            transactions,
            start_idx=start_idx,
            end_idx=end_idx,
            slot=args.slot,
            include_instructions=not args.no_instructions
        )

    # Print summary
    if graph.number_of_nodes() == 0:
        logger.warning("Graph is empty (all transactions filtered)")
        return

    builder.print_slot_summary(graph)

    # Visualization
    if not args.no_viz:
        # Determine output path
        if args.output:
            output_path = output_dir / args.output
        elif args.full:
            output_path = output_dir / f"slot_{args.slot}_full.png"
        else:
            output_path = output_dir / f"slot_{args.slot}_{start_idx}-{end_idx}.png"

        # Check if graph is too large
        if graph.number_of_nodes() > 500:
            logger.warning(f"Graph is large ({graph.number_of_nodes()} nodes), visualization may be slow")
            response = input("Continue with visualization? (y/n): ")
            if response.lower() != 'y':
                logger.info("Skipping visualization")
                return

        # Parse figsize
        try:
            width, height = map(int, args.figsize.split(','))
            figsize = (width, height)
        except:
            logger.warning(f"Invalid figsize '{args.figsize}', using default (20, 16)")
            figsize = (20, 16)

        logger.info(f"\nVisualizing graph...")
        logger.info(f"  Layout: {args.layout}")
        logger.info(f"  Node size: {args.node_size}")
        logger.info(f"  Font size: {args.font_size}")
        logger.info(f"  Figure size: {figsize}")

        try:
            visualizer.visualize(
                graph,
                output_path=str(output_path),
                figsize=figsize,
                show_labels=True,
                layout=args.layout,
                node_size=args.node_size,
                font_size=args.font_size
            )
            logger.info(f"\nVisualization saved to: {output_path}")
        except Exception as e:
            logger.error(f"Visualization failed: {e}")
    else:
        logger.info("\nVisualization skipped (--no-viz)")

    logger.info("\n" + "="*70)
    logger.info("TEST COMPLETE")
    logger.info("="*70)


if __name__ == '__main__':
    main()
