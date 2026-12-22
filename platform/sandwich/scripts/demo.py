#!/usr/bin/env python3
"""
Simple demo script showing the sandwich detection pipeline with temp.json
"""
import sys
import json
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from sandwich.data_loader import TransactionDataLoader
from sandwich.transaction_parser import TransactionParser
from sandwich.graph_builder import TransactionGraphBuilder
from sandwich.visualizer import GraphVisualizer


def main():
    """Demo the pipeline with temp.json"""
    print("\n" + "="*70)
    print("SANDWICH DETECTION PIPELINE DEMO")
    print("="*70)

    # 1. Load transaction from temp.json
    temp_json_path = Path(__file__).parent.parent.parent / "ref" / "temp.json"

    print(f"\n1. Loading transaction from: {temp_json_path.name}")
    with open(temp_json_path, 'r') as f:
        tx = json.load(f)
    print(f"   ✓ Transaction loaded")

    # 2. Parse transaction
    print(f"\n2. Parsing transaction...")
    parser = TransactionParser()
    parsed_tx = parser.parse_transaction(tx)

    print(f"   ✓ Signature: {parsed_tx['signature'][:32]}...")
    print(f"   ✓ Slot: {parsed_tx['slot']}")
    print(f"   ✓ Token transfers found: {parsed_tx['num_transfers']}")

    if parsed_tx['num_transfers'] > 0:
        print(f"\n   Transfer details:")
        for i, transfer in enumerate(parsed_tx['transfers'], 1):
            print(f"     {i}. {transfer.source[:8]}... → {transfer.destination[:8]}...")
            print(f"        Mint: {transfer.mint[:8]}...")
            print(f"        Amount: {transfer.amount} (decimals: {transfer.decimals})")

    # 3. Build graph
    print(f"\n3. Building graph...")
    builder = TransactionGraphBuilder()
    graph = builder.build_graph(parsed_tx)

    stats = builder.get_node_statistics(graph)
    print(f"   ✓ Graph built:")
    print(f"     - Nodes: {stats['total_nodes']}")
    print(f"     - Edges: {stats['total_edges']}")
    print(f"     - Node types: {stats['node_types']}")

    # 4. Visualize
    print(f"\n4. Visualizing graph...")
    visualizer = GraphVisualizer()

    # Print summary
    visualizer.print_graph_summary(graph)

    # Save visualization
    output_path = Path(__file__).parent.parent / "tests" / "output" / "demo_graph.png"
    output_path.parent.mkdir(parents=True, exist_ok=True)

    visualizer.visualize(graph, output_path=str(output_path), layout='hierarchical')
    print(f"   ✓ Graph saved to: {output_path}")

    print("\n" + "="*70)
    print("✓ DEMO COMPLETED SUCCESSFULLY")
    print("="*70 + "\n")


if __name__ == "__main__":
    main()
