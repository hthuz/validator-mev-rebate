"""
Script to run batch processing of multiple slots with label integration

Usage:
    # Process first 10 slots
    python sandwich/scripts/batch_process.py --max-slots 10

    # Process specific range
    python sandwich/scripts/batch_process.py --start 345600000 --end 345600010

    # Process 100 slots (for dataset generation)
    python sandwich/scripts/batch_process.py --max-slots 100

    # With instructions (slower but more complete)
    python sandwich/scripts/batch_process.py --max-slots 10 --include-instructions
"""
import sys
import argparse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from sandwich.batch_processor import BatchProcessor
from sandwich.label_manager import LabelManager
from log import setup_logger

logger = setup_logger(__name__)


def parse_args():
    """Parse command line arguments"""
    parser = argparse.ArgumentParser(
        description='Batch process multiple slots with label integration',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Process first 10 available slots
  python sandwich/scripts/batch_process.py --max-slots 10

  # Process specific range
  python sandwich/scripts/batch_process.py --start 345600000 --end 345600010

  # Process 100 slots for dataset (default output: output/graphs/)
  python sandwich/scripts/batch_process.py --max-slots 100

  # Custom output directory
  python sandwich/scripts/batch_process.py --max-slots 10 --output data/processed

  # Include instruction nodes (slower)
  python sandwich/scripts/batch_process.py --max-slots 10 --include-instructions

  # Test labels only (first 5 slots)
  python sandwich/scripts/batch_process.py --max-slots 5 --test-labels
        """
    )

    parser.add_argument('--max-slots', type=int, default=10,
                        help='Maximum number of slots to process (default: 10)')
    parser.add_argument('--start', type=int, default=345600000,
                        help='Starting slot number (default: 345600000)')
    parser.add_argument('--end', type=int, default=None,
                        help='Ending slot number (exclusive, overrides --max-slots)')
    parser.add_argument('--output', type=str, default='output/graphs',
                        help='Output directory for saved graphs (default: output/graphs)')
    parser.add_argument('--include-instructions', action='store_true',
                        help='Include instruction/program nodes (default: True, use --no-instructions to disable)')
    parser.add_argument('--no-instructions', dest='include_instructions', action='store_false',
                        help='Exclude instruction/program nodes (faster)')
    parser.set_defaults(include_instructions=True)
    parser.add_argument('--workers', type=int, default=None,
                        help='Number of parallel worker processes '
                             '(default: one per CPU, capped at 8; use 1 for sequential)')
    parser.add_argument('--no-labels', action='store_true',
                        help='Skip loading labels from ClickHouse')
    parser.add_argument('--no-save', action='store_true',
                        help='Skip saving graphs (only print statistics)')
    parser.add_argument('--format', type=str, default='pickle',
                        choices=['pickle', 'json'],
                        help='Save format (default: pickle)')
    parser.add_argument('--test-labels', action='store_true',
                        help='Test label loading and print detailed info')

    return parser.parse_args()


def test_labels(start_slot: int, num_slots: int = 5):
    """Test label loading and print detailed information"""
    logger.info("="*70)
    logger.info("TESTING LABEL INTEGRATION")
    logger.info("="*70)

    label_manager = LabelManager()
    processor = BatchProcessor()

    for slot in range(start_slot, start_slot + num_slots):
        logger.info(f"\n--- Slot {slot} ---")

        # Load labels
        labels = label_manager.get_sandwich_labels(slot)

        if not labels:
            logger.info("  No sandwich labels found")
            continue

        # Print label summary
        label_manager.print_label_summary(labels)

        # Process slot
        result = processor.process_slot(slot, include_instructions=True, load_labels=True)

        if result is None:
            logger.warning("  Failed to process slot")
            continue

        graph, _ = result

        # Print graph info with labels
        logger.info(f"  Graph: {graph.number_of_nodes()} nodes, {graph.number_of_edges()} edges")
        logger.info(f"  Has sandwich: {graph.graph.get('has_sandwich', False)}")
        logger.info(f"  Sandwich txs: {graph.graph.get('num_sandwich_txs', 0)}")

        # Show labeled transaction nodes
        logger.info(f"  Labeled transaction nodes:")
        for node, data in graph.nodes(data=True):
            if data.get('is_sandwich', False):
                role = data.get('sandwich_role')
                pos = data.get('position_in_slot', '?')
                sig = data.get('signature', '')[:16]
                logger.info(f"    - {sig}... (role={role}, pos={pos})")

        del graph


def main():
    """Main function"""
    args = parse_args()

    logger.info("="*70)
    logger.info("BATCH PROCESSING")
    logger.info("="*70)
    logger.info(f"Configuration:")
    logger.info(f"  Output directory: {args.output}")
    logger.info(f"  Include instructions: {args.include_instructions}")
    logger.info(f"  Load labels: {not args.no_labels}")
    logger.info(f"  Save graphs: {not args.no_save}")
    logger.info(f"  Save format: {args.format}")
    logger.info(f"  Workers: {args.workers if args.workers else 'auto'}")
    logger.info("="*70 + "\n")

    # Test labels mode
    if args.test_labels:
        test_labels(args.start, min(args.max_slots, 5))
        return

    # Initialize processor
    processor = BatchProcessor(output_dir=args.output)

    # Process slots
    if args.end is not None:
        # Specific range
        logger.info(f"Processing slots {args.start} to {args.end-1}")
        stats = processor.process_slot_range(
            start_slot=args.start,
            end_slot=args.end,
            include_instructions=args.include_instructions,
            load_labels=not args.no_labels,
            save_graphs=not args.no_save,
            save_format=args.format,
            workers=args.workers
        )
    else:
        # Available slots up to max
        logger.info(f"Processing up to {args.max_slots} available slots from {args.start}")
        stats = processor.process_available_slots(
            max_slots=args.max_slots,
            start_from=args.start,
            include_instructions=args.include_instructions,
            load_labels=not args.no_labels,
            save_graphs=not args.no_save,
            save_format=args.format,
            workers=args.workers
        )

    # Print final summary
    logger.info("\n" + "="*70)
    logger.info("FINAL SUMMARY")
    logger.info("="*70)

    if stats['processed'] > 0:
        logger.info(f"Successfully processed: {stats['processed']} slots")
        logger.info(f"Skipped: {stats['skipped']} slots")
        logger.info(f"Slots with sandwich: {stats['with_sandwich']} ({stats['with_sandwich']/stats['processed']*100:.1f}%)")
        logger.info(f"Total sandwich transactions: {stats['total_sandwich_txs']}")
        logger.info(f"\nAverage per slot:")
        logger.info(f"  Nodes: {stats['total_nodes']/stats['processed']:.1f}")
        logger.info(f"  Edges: {stats['total_edges']/stats['processed']:.1f}")

        if not args.no_save:
            logger.info(f"\nGraphs saved to: {args.output}")
            logger.info(f"Summary saved to: {args.output}/processing_summary.json")

        # Show some example slots
        logger.info(f"\nExample processed slots:")
        for detail in stats['slot_details'][:5]:
            sandwich_str = "✓" if detail['has_sandwich'] else "✗"
            logger.info(
                f"  Slot {detail['slot']}: "
                f"{detail['num_nodes']} nodes, "
                f"{detail['num_edges']} edges, "
                f"{detail['num_transactions']} txs, "
                f"sandwich={sandwich_str}"
            )

    else:
        logger.warning("No slots were successfully processed")

    logger.info("="*70)


if __name__ == '__main__':
    main()
