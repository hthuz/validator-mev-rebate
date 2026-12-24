"""
Script to build and visualize merged slot graphs

This script demonstrates:
1. Loading transactions from a slot
2. Merging a subset of transactions (for visualization)
3. Merging full slot (for statistics)
4. Visualizing the merged graph
"""
import sys
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from sandwich.slot_graph_builder import SlotGraphBuilder
from sandwich.data_loader import TransactionDataLoader
from sandwich.visualizer import GraphVisualizer
from log import setup_logger

logger = setup_logger(__name__)


def main():
    """Main function to demonstrate slot graph building"""

    # Initialize components
    builder = SlotGraphBuilder()
    loader = TransactionDataLoader()
    visualizer = GraphVisualizer()

    # Configuration
    slot = 345600001  # Example slot with data
    tx_range_start = 0  # Start from first transaction
    tx_range_end = 10   # Merge first 10 transactions for visualization

    output_dir = Path(__file__).parent.parent / "tests" / "output"
    output_dir.mkdir(parents=True, exist_ok=True)

    logger.info("="*70)
    logger.info("SLOT GRAPH BUILDER DEMO")
    logger.info("="*70)

    # Step 1: Load transactions
    logger.info(f"\nStep 1: Loading transactions from slot {slot}")
    filename = f"block_{slot}.parquet"

    try:
        transactions = loader.load_transactions(filename)
        logger.info(f"Loaded {len(transactions)} transactions")
    except Exception as e:
        logger.error(f"Failed to load transactions: {e}")
        return

    # Step 2: Merge subset for visualization
    logger.info(f"\nStep 2: Merging transactions [{tx_range_start}, {tx_range_end}) for visualization")

    subset_graph = builder.merge_slot_range(
        transactions,
        start_idx=tx_range_start,
        end_idx=tx_range_end,
        slot=slot,
        include_instructions=True
    )

    if subset_graph.number_of_nodes() == 0:
        logger.warning("Subset graph is empty (all transactions filtered)")
    else:
        # Print summary
        builder.print_slot_summary(subset_graph)

        # Visualize subset
        logger.info(f"\nStep 3: Visualizing subset graph...")
        output_path = output_dir / f"slot_{slot}_subset_{tx_range_start}-{tx_range_end}.png"

        visualizer.visualize(
            subset_graph,
            output_path=str(output_path),
            figsize=(20, 16),
            show_labels=True,
            layout='spring',
            node_size=600,
            font_size=7
        )

        logger.info(f"Saved visualization to: {output_path}")

    # Step 4: Merge full slot (without instructions for speed)
    logger.info(f"\nStep 4: Merging full slot {slot} (without instructions)")

    full_graph = builder.merge_transactions(
        transactions,
        slot=slot,
        include_instructions=False  # Faster without instruction nodes
    )

    if full_graph.number_of_nodes() == 0:
        logger.warning("Full graph is empty")
    else:
        # Print full slot summary
        builder.print_slot_summary(full_graph)

        # Optionally visualize full graph (might be large)
        if full_graph.number_of_nodes() < 200:
            logger.info(f"\nStep 5: Visualizing full slot graph...")
            output_path_full = output_dir / f"slot_{slot}_full.png"

            visualizer.visualize(
                full_graph,
                output_path=str(output_path_full),
                figsize=(24, 20),
                show_labels=False,  # Too many labels for full graph
                layout='spring',
                node_size=300,
                font_size=6
            )

            logger.info(f"Saved full graph visualization to: {output_path_full}")
        else:
            logger.info(f"\nStep 5: Skipping full graph visualization (too large: {full_graph.number_of_nodes()} nodes)")

    # Step 5: Test with different transaction ranges
    logger.info(f"\nStep 6: Testing different transaction ranges")

    test_ranges = [
        (0, 5),    # First 5 transactions
        (10, 15),  # Transactions 10-15
        (20, 25),  # Transactions 20-25
    ]

    for start, end in test_ranges:
        if end > len(transactions):
            logger.info(f"  Range [{start}, {end}): out of bounds, skipping")
            continue

        g = builder.merge_slot_range(transactions, start, end, slot)
        logger.info(f"  Range [{start}, {end}): {g.number_of_nodes()} nodes, {g.number_of_edges()} edges")

    logger.info("\n" + "="*70)
    logger.info("DEMO COMPLETE")
    logger.info("="*70)


if __name__ == '__main__':
    main()
