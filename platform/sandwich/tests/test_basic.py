"""
Unit tests for sandwich detection module
"""
import sys
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

import json
from sandwich.data.loader import TransactionDataLoader
from sandwich.parsing.transaction import TransactionParser
from sandwich.graphs.transaction import TransactionGraphBuilder
from sandwich.visualization.graph import GraphVisualizer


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
    assert parsed['num_instructions'] > 0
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

    # Verify DEX instruction is decoded with the IDL
    sell_instructions = [
        i for i in parsed['instructions'] if i.instruction_name == 'PumpSwap::sell'
    ]
    assert len(sell_instructions) == 1
    assert sell_instructions[0].args['base_amount_in'] == 128022176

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
    # Nodes: wallets + token accounts + mints
    assert graph.number_of_nodes() >= 10
    assert graph.number_of_edges() >= 10

    # Check node types exist
    stats = builder.get_node_statistics(graph)
    assert 'wallet' in stats['node_types']
    assert 'token_account' in stats['node_types']
    assert 'mint' in stats['node_types']

    # Build graph with invocation tree (detailed view)
    graph_detailed = builder.build_graph(parsed, include_instructions=True)

    # Verify detailed graph has invocation tree
    assert graph_detailed.number_of_nodes() > graph.number_of_nodes()
    assert graph_detailed.number_of_edges() > graph.number_of_edges()

    stats_detailed = builder.get_node_statistics(graph_detailed)
    assert stats_detailed['node_types']['transaction'] == 1
    assert stats_detailed['node_types']['program'] >= 1

    # Check transfers
    transfer_summary = builder.get_transfer_summary(graph)
    assert len(transfer_summary) >= 2  # At least 2 token transfers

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


def test_cli():
    """Test unified command groups and kebab-case arguments"""
    from sandwich.cli import build_parser

    parser = build_parser()
    commands = [
        ['collect', 'graphs', '--max-slots', '1'],
        ['transform', 'pyg', '--graph-dir', 'graphs'],
        ['train', 'gnn', '--dataset-dir', 'dataset', '--use-focal-loss'],
        ['visualize', 'history', '--history', 'history.json'],
        ['visualize', 'graph', '--path', 'graphs/slot_1.pkl'],
        ['evaluate', 'predict', '--method', 'gnn', '--out', 'cases/gnn.jsonl'],
        ['evaluate', 'compare', '--cases', 'a.jsonl', 'b.jsonl', '--only', 'gnn', '--without', 'ck'],
        ['evaluate', 'report', '--compare', 'compare.json'],
        ['explain', 'importance', '--scope', 'pyg-test', '--limit', '20'],
        ['explain', 'distribution', '--scope', 'pyg-test'],
        ['explain', 'gnnexplainer', '--slot', '1'],
    ]
    for command in commands:
        args = parser.parse_args(command)
        assert callable(args.handler)

    args = parser.parse_args(['train', 'ml', '--model-type', 'random_forest'])
    assert args.model_type == 'random_forest'
    print("  ✓ Unified CLI parses all command groups")


def test_case_pipeline():
    """Test that cases can round-trip and be compared across methods"""
    import tempfile

    from sandwich.evaluation.cases import Case, read_cases, write_cases
    from sandwich.evaluation.compare import compare

    with tempfile.TemporaryDirectory() as tmp:
        gnn_path = write_cases(
            Path(tmp) / "gnn.jsonl", "gnn", "test",
            [Case(method="gnn", slot=1, sig="A", score=0.9),
             Case(method="gnn", slot=1, sig="B", score=0.8)],
        )
        ck_path = write_cases(
            Path(tmp) / "ck.jsonl", "ck", "all",
            [Case(method="ck", slot=1, sig="B")],
        )

        cases, meta = read_cases(gnn_path)
        assert len(cases) == 2 and meta["method"] == "gnn"

        payload = compare([gnn_path, ck_path], only=["gnn"], without=["ck"])
        assert payload["count"] == 1
        assert payload["selection"][0]["sig"] == "A"

        payload = compare([gnn_path, ck_path], reference="ck")
        assert payload["versus"]["gnn"]["tp"] == 1
        assert payload["versus"]["gnn"]["fp"] == 1

    print("  ✓ Case pipeline compares methods correctly")


def test_graph_inspect():
    """Test that a saved graph can be described without reparsing"""
    import networkx as nx

    from sandwich.visualization.inspect import describe, format_report

    graph = nx.MultiDiGraph()
    graph.graph.update({'graph_type': 'slot_merged', 'slot': 1, 'has_sandwich': True})
    graph.add_node('tx:1', node_type='transaction', signature='A' * 88,
                   is_sandwich=True, position_in_slot=0)
    graph.add_node('wallet:1', node_type='wallet', address='W' * 44)
    graph.add_edge('tx:1', 'wallet:1', key=0, edge_type='signer')

    report = describe(graph, 'slot_1.pkl', node_limit=1, edge_limit=1)
    assert report['node_counts'] == {'transaction': 1, 'wallet': 1}
    assert report['edge_counts'] == {'signer': 1}
    assert report['transaction_labels']['sandwich'] == 1
    assert 'slot_1.pkl' in format_report(report)
    print("  ✓ Graph inspect reports structure and labels")


def test_metrics_confusion():
    """Test confusion-matrix counts reported by compute_metrics"""
    import torch

    from sandwich.models.metrics import compute_metrics

    graph_logits = torch.tensor([[2.0, -1.0], [-1.0, 2.0], [-1.0, 2.0], [2.0, -1.0]])
    graph_labels = torch.tensor([0, 1, 0, 1])
    node_logits = torch.tensor([[-1.0, 2.0], [2.0, -1.0], [-1.0, 2.0]])
    node_labels = torch.tensor([1, 0, 1])

    metrics = compute_metrics(graph_logits, node_logits, graph_labels, node_labels)

    assert (metrics['graph_tp'], metrics['graph_fp'],
            metrics['graph_tn'], metrics['graph_fn']) == (1, 1, 1, 1)
    assert abs(metrics['graph_acc'] - 0.5) < 1e-6

    assert (metrics['node_tp'], metrics['node_fp'],
            metrics['node_tn'], metrics['node_fn']) == (2, 0, 1, 0)
    assert abs(metrics['node_acc'] - 1.0) < 1e-6
    print("  ✓ Confusion-matrix counts are correct")


def test_scope():
    """Test that predict scope resolves graph slots and rejects mixed modes"""
    import pickle
    import tempfile

    import networkx as nx

    from sandwich.evaluation.methods.base import PreflightError
    from sandwich.evaluation.scope import resolve

    class Args:
        pass

    with tempfile.TemporaryDirectory() as tmp:
        graph_dir = Path(tmp) / "graphs"
        graph_dir.mkdir()
        for slot in (1, 2, 3):
            with open(graph_dir / f"slot_{slot}.pkl", "wb") as f:
                pickle.dump(nx.MultiDiGraph(), f)

        args = Args()
        args.scope = "graph"
        args.graph_dir = str(graph_dir)
        args.slots = [2]
        args.slot_start = None
        args.slot_end = None
        scope = resolve(args)
        assert scope["slots"] == {2}
        assert len(scope["graph_files"]) == 1

        args.slots = []
        args.slot_start = 2
        args.slot_end = 3
        assert resolve(args)["slots"] == {2, 3}

        args.scope = "pyg-test"
        args.slots = [1]
        try:
            resolve(args)
            raise AssertionError("pyg-test 与 --slots 应互斥")
        except PreflightError:
            pass

    print("  ✓ Predict scope resolves slots and enforces exclusive modes")


def test_dataset_schema():
    """Schema must be the union over all graphs, not just the first one"""
    import torch
    from torch_geometric.data import HeteroData

    from sandwich.models.training import dataset_schema

    common = HeteroData()
    common['transaction'].x = torch.randn(2, 3)
    common['wallet'].x = torch.randn(2, 4)
    common['transaction', 'initiates', 'wallet'].edge_index = torch.tensor([[0], [0]])

    rare = HeteroData()
    rare['transaction'].x = torch.randn(1, 3)
    rare['wallet'].x = torch.randn(2, 4)
    rare['token_account'].x = torch.randn(2, 5)
    rare['transaction', 'initiates', 'wallet'].edge_index = torch.tensor([[0], [0]])
    rare['wallet', 'own', 'token_account'].edge_index = torch.tensor([[0], [1]])

    node_types, edge_types, dims = dataset_schema([common, rare])

    assert node_types == ['token_account', 'transaction', 'wallet']
    assert ('wallet', 'own', 'token_account') in edge_types
    assert len(edge_types) == 2
    assert dims == {'transaction': 3, 'wallet': 4, 'token_account': 5}
    print("  ✓ Dataset schema is the union across graphs")


def test_test_case_export():
    """Test JSON export of graph/node TP, FP and FN cases"""
    import pickle
    import tempfile

    import networkx as nx

    from sandwich.evaluation.test_cases import export_test_cases

    with tempfile.TemporaryDirectory() as tmp:
        graph_dir = Path(tmp) / "graphs"
        graph_dir.mkdir()
        graph = nx.MultiDiGraph(slot=1)
        for index, signature in enumerate(("sig-tp", "sig-fp", "sig-fn", "sig-tn")):
            graph.add_node(
                f"tx:{signature}",
                node_type="transaction",
                signature=signature,
                position_in_slot=index,
                signer="signer-a",
            )
        with open(graph_dir / "slot_1.pkl", "wb") as f:
            pickle.dump(graph, f)

        records = [
            {
                "slot": 1,
                "graph_score": 0.9,
                "graph_label": 1,
                "node_scores": [0.9, 0.8, 0.2, 0.1],
                "node_labels": [1, 0, 1, 0],
            },
            {
                "slot": 2,
                "graph_score": 0.8,
                "graph_label": 0,
                "node_scores": [0.1],
                "node_labels": [1],
            },
        ]
        output_path = Path(tmp) / "test_cases.json"
        report = export_test_cases(
            records=records,
            graph_dir=graph_dir,
            output_path=output_path,
            graph_threshold=0.5,
            node_threshold=0.5,
            dataset_dir="dataset",
            model_type="graphsage",
        )

        assert report["summary"]["node"] == {
            "tp": 1, "fp": 1, "fn": 2, "tn": 1, "unlabeled": 0,
        }
        assert report["node_cases"]["tp"][0]["signature"] == "sig-tp"
        assert report["node_cases"]["fp"][0]["signature"] == "sig-fp"
        assert report["node_cases"]["fn"][0]["signature"] == "sig-fn"
        assert report["node_cases"]["fn"][1]["export_error"] == "graph_missing"
        assert report["summary"]["graph"]["tp"] == 1
        assert report["summary"]["graph"]["fp"] == 1

        saved = json.loads(output_path.read_text())
        assert saved["thresholds"]["node"] == 0.5
        assert len(saved["node_cases"]["fn"]) == 2
        assert "tn" not in saved["node_cases"]
    print("  ✓ Test TP/FP/FN cases are exported with signatures")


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
        test_cli()
        test_case_pipeline()
        test_graph_inspect()
        test_metrics_confusion()
        test_scope()
        test_dataset_schema()
        test_test_case_export()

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
