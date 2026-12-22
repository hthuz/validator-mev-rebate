#!/usr/bin/env python3
"""
Test script for the sandwich detection pipeline

Tests the complete flow:
1. Load transaction data from parquet
2. Parse token transfers
3. Build graph
4. Visualize
"""
import sys
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from sandwich.data_loader import TransactionDataLoader
from sandwich.transaction_parser import TransactionParser
from sandwich.graph_builder import TransactionGraphBuilder
from sandwich.visualizer import GraphVisualizer


def test_with_temp_json():
    """Test with the temp.json reference file"""
    print("\n" + "="*70)
    print("TEST 1: Testing with ref/temp.json")
    print("="*70)

    import json

    # Load temp.json
    temp_json_path = Path(__file__).parent.parent.parent / "ref" / "temp.json"

    if not temp_json_path.exists():
        print(f"ERROR: temp.json not found at {temp_json_path}")
        return

    with open(temp_json_path, 'r') as f:
        tx = json.load(f)

    # Parse transaction
    parser = TransactionParser()
    parsed_tx = parser.parse_transaction(tx)

    print(f"\n✓ Parsed transaction: {parsed_tx['signature']}")
    print(f"  Slot: {parsed_tx['slot']}")
    print(f"  Success: {parsed_tx['success']}")
    print(f"  Fee: {parsed_tx['fee']} lamports")
    print(f"  Transfers found: {parsed_tx['num_transfers']}")

    # Print transfer details
    print("\n  Transfer Details:")
    for i, transfer in enumerate(parsed_tx['transfers'], 1):
        print(f"    {i}. {transfer}")

    # Build graph
    builder = TransactionGraphBuilder()
    graph = builder.build_graph(parsed_tx)

    print(f"\n✓ Built graph:")
    stats = builder.get_node_statistics(graph)
    print(f"  Nodes: {stats['total_nodes']}")
    print(f"  Edges: {stats['total_edges']}")
    print(f"  Node types: {stats['node_types']}")

    # Visualize
    visualizer = GraphVisualizer()
    visualizer.print_graph_summary(graph)

    # Save visualization
    output_path = Path(__file__).parent.parent / "tests" / "output" / "temp_json_graph.png"
    output_path.parent.mkdir(parents=True, exist_ok=True)

    print(f"\n✓ Visualizing graph...")
    visualizer.visualize(graph, output_path=str(output_path), layout='hierarchical')
    print(f"  Saved to: {output_path}")


def test_with_parquet():
    """Test with parquet file"""
    print("\n" + "="*70)
    print("TEST 2: Testing with parquet file")
    print("="*70)

    # Load data
    loader = TransactionDataLoader()

    # Find first parquet file
    parquet_files = list(Path(loader.data_path).glob("*.parquet"))

    if not parquet_files:
        print(f"ERROR: No parquet files found in {loader.data_path}")
        return

    parquet_file = parquet_files[0]
    print(f"\n✓ Loading from: {parquet_file.name}")

    # Load transactions
    transactions = loader.load_transactions(parquet_file.name)
    print(f"  Total transactions: {len(transactions)}")

    if len(transactions) == 0:
        print("  No transactions to process")
        return

    # Parse first transaction with transfers
    parser = TransactionParser()

    for i, tx in enumerate(transactions[:100]):  # Check first 100
        parsed_tx = parser.parse_transaction(tx)

        if parsed_tx['num_transfers'] > 0:
            print(f"\n✓ Found transaction with transfers (index {i}):")
            print(f"  Signature: {parsed_tx['signature']}")
            print(f"  Transfers: {parsed_tx['num_transfers']}")

            # Build and visualize
            builder = TransactionGraphBuilder()
            graph = builder.build_graph(parsed_tx)

            visualizer = GraphVisualizer()
            visualizer.print_graph_summary(graph)

            # Save visualization
            output_path = Path(__file__).parent.parent / "tests" / "output" / f"tx_{i}_graph.png"
            output_path.parent.mkdir(parents=True, exist_ok=True)

            visualizer.visualize(graph, output_path=str(output_path), layout='hierarchical')
            print(f"  Saved visualization to: {output_path}")

            # Only process first transaction with transfers
            break
    else:
        print("\n  No transactions with token transfers found in first 100")


def main():
    """Run all tests"""
    print("\n" + "="*70)
    print("SANDWICH DETECTION PIPELINE TEST")
    print("="*70)

    try:
        # Test 1: temp.json
        test_with_temp_json()

        # Test 2: parquet file
        test_with_parquet()

        print("\n" + "="*70)
        print("✓ ALL TESTS COMPLETED")
        print("="*70 + "\n")

    except Exception as e:
        print(f"\n✗ ERROR: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
