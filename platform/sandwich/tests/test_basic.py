"""
Unit tests for sandwich detection module
"""
import sys
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

import json
from sandwich.data_loader import TransactionDataLoader
from sandwich.transaction_parser import TransactionParser, TokenTransfer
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
    assert parsed['num_transfers'] == 3
    assert parsed['success'] is True

    # Verify transfer details
    transfers = parsed['transfers']
    assert len(transfers) == 3
    assert all(isinstance(t, TokenTransfer) for t in transfers)

    # Check first transfer (WSOL)
    t1 = transfers[0]
    assert t1.mint == 'So11111111111111111111111111111111111111112'
    assert t1.amount == '128022176'
    assert t1.decimals == 9
    assert t1.transfer_type == 'transferChecked'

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

    # Build graph
    builder = TransactionGraphBuilder()
    graph = builder.build_graph(parsed)

    # Verify graph structure
    assert graph.number_of_nodes() == 9
    assert graph.number_of_edges() == 10

    # Check node types
    stats = builder.get_node_statistics(graph)
    assert stats['node_types']['wallet'] == 2
    assert stats['node_types']['token_account'] == 5
    assert stats['node_types']['mint'] == 2

    # Check transfers
    transfer_summary = builder.get_transfer_summary(graph)
    assert len(transfer_summary) == 3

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
