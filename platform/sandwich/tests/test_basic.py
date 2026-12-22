"""
Unit tests for sandwich detection module
"""
import sys
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

import json
from sandwich.data_loader import TransactionDataLoader
from sandwich.transaction_parser import TransactionParser
from sandwich.parser_agnostic import TokenTransfer, SolTransfer
from sandwich.parser_dex import SwapInfo
from sandwich.graph_builder import TransactionGraphBuilder
from sandwich.visualizer import GraphVisualizer


def test_data_loader():
    """Test data loader initialization"""
    print("Testing DataLoader...")
    loader = TransactionDataLoader()
    assert loader.data_path is not None
    print("  ✓ DataLoader initialized")


def test_transaction_parser():
    """Test transaction parser with temp.json"""
    print("Testing TransactionParser...")

    # Load temp.json
    temp_json_path = Path(__file__).parent.parent.parent / "ref" / "temp.json"
    with open(temp_json_path, 'r') as f:
        tx = json.load(f)

    parser = TransactionParser()
    parsed = parser.parse_transaction(tx)

    assert parsed['signature'] == 'rJxCJ4jdABjqymccWgiWY8UZdgy2Cv2k6i7oQbftjzU631eH3Eo6rQmEsCEqkBs5cWCiKAok77jYdvwnq3s5Hhq'
    assert parsed['slot'] == 343195980
    assert parsed['num_transfers'] == 4  # 3 token + 1 SOL
    assert parsed['num_token_transfers'] == 3
    assert parsed['num_sol_transfers'] == 1
    assert parsed['num_swaps'] == 1
    assert parsed['success'] is True

    # Verify token transfers
    token_transfers = parsed['token_transfers']
    assert len(token_transfers) == 3

    # Check first token transfer (WSOL)
    t1 = token_transfers[0]
    assert t1.mint == 'So11111111111111111111111111111111111111112'
    assert t1.amount == '128022176'
    assert t1.decimals == 9
    assert t1.transfer_type == 'transferChecked'

    # Verify SOL transfer
    sol_transfers = parsed['sol_transfers']
    assert len(sol_transfers) == 1
    s1 = sol_transfers[0]
    assert s1.lamports == '128022176'

    # Verify swap
    swaps = parsed['swaps']
    assert len(swaps) == 1
    swap = swaps[0]
    assert swap.dex_name == 'PumpSwap'
    assert swap.pool is not None

    print("  ✓ TransactionParser works correctly")


def test_graph_builder():
    """Test graph builder"""
    print("Testing GraphBuilder...")

    # Load and parse temp.json
    temp_json_path = Path(__file__).parent.parent.parent / "ref" / "temp.json"
    with open(temp_json_path, 'r') as f:
        tx = json.load(f)

    parser = TransactionParser()
    parsed = parser.parse_transaction(tx)

    # Build graph without invocation tree (simple view)
    builder = TransactionGraphBuilder()
    graph = builder.build_graph(parsed, include_instructions=False)

    # Verify graph structure (simple view)
    assert graph.number_of_nodes() == 11  # 3 wallets + 5 token accounts + 2 mints + 1 pool
    assert graph.number_of_edges() == 12  # 3 transfers + 1 SOL transfer + 1 swap + 2 own + 5 has_mint

    # Check node types
    stats = builder.get_node_statistics(graph)
    assert stats['node_types']['wallet'] == 3
    assert stats['node_types']['token_account'] == 5
    assert stats['node_types']['mint'] == 2
    assert stats['node_types']['pool'] == 1

    # Build graph with invocation tree (detailed view)
    graph_detailed = builder.build_graph(parsed, include_instructions=True)

    # Verify detailed graph has invocation tree
    assert graph_detailed.number_of_nodes() == 16  # +1 transaction + 4 programs
    assert graph_detailed.number_of_edges() == 25  # +13 invocation edges

    stats_detailed = builder.get_node_statistics(graph_detailed)
    assert stats_detailed['node_types']['transaction'] == 1
    assert stats_detailed['node_types']['program'] == 4

    # Check transfers
    transfer_summary = builder.get_transfer_summary(graph)
    assert len(transfer_summary) == 3  # Token transfers only

    print("  ✓ GraphBuilder works correctly")


def test_visualizer():
    """Test visualizer (without actually displaying)"""
    print("Testing Visualizer...")

    # Load and parse temp.json
    temp_json_path = Path(__file__).parent.parent.parent / "ref" / "temp.json"
    with open(temp_json_path, 'r') as f:
        tx = json.load(f)

    parser = TransactionParser()
    parsed = parser.parse_transaction(tx)

    # Build graph
    builder = TransactionGraphBuilder()
    graph = builder.build_graph(parsed)

    # Test visualizer
    visualizer = GraphVisualizer()

    # Test that visualization doesn't crash
    output_path = Path(__file__).parent.parent / "tests" / "output" / "test_graph.png"
    output_path.parent.mkdir(parents=True, exist_ok=True)

    visualizer.visualize(graph, output_path=str(output_path), layout='spring')
    assert output_path.exists()

    print("  ✓ Visualizer works correctly")


def main():
    """Run all tests"""
    print("\n" + "="*60)
    print("SANDWICH MODULE UNIT TESTS")
    print("="*60 + "\n")

    try:
        test_data_loader()
        test_transaction_parser()
        test_graph_builder()
        test_visualizer()

        print("\n" + "="*60)
        print("✓ ALL TESTS PASSED")
        print("="*60 + "\n")

    except AssertionError as e:
        print(f"\n✗ TEST FAILED: {e}")
        sys.exit(1)
    except Exception as e:
        print(f"\n✗ ERROR: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
