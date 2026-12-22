#!/usr/bin/env python3
"""
Command-line interface for sandwich detection pipeline
"""
import sys
import json
import argparse
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from sandwich.data_loader import TransactionDataLoader
from sandwich.transaction_parser import TransactionParser
from sandwich.graph_builder import TransactionGraphBuilder
from sandwich.visualizer import GraphVisualizer


def cmd_parse(args):
    """Parse transactions from parquet file"""
    print(f"Loading transactions from: {args.parquet}")

    loader = TransactionDataLoader(args.data_path)
    transactions = loader.load_transactions(args.parquet)

    parser = TransactionParser()
    parsed_txs = []

    for tx in transactions:
        parsed = parser.parse_transaction(tx)
        if args.only_transfers and parsed['num_transfers'] == 0:
            continue
        parsed_txs.append(parsed)

    print(f"\nParsed {len(parsed_txs)} transactions")
    print(f"  With transfers: {sum(1 for p in parsed_txs if p['num_transfers'] > 0)}")

    if args.output:
        # Save to JSON
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        with open(output_path, 'w') as f:
            # Convert to JSON-serializable format
            for parsed in parsed_txs:
                parsed['transfers'] = [
                    {
                        'source': t.source,
                        'destination': t.destination,
                        'mint': t.mint,
                        'amount': t.amount,
                        'decimals': t.decimals,
                        'authority': t.authority,
                        'transfer_type': t.transfer_type,
                    }
                    for t in parsed['transfers']
                ]
                f.write(json.dumps(parsed) + '\n')

        print(f"Saved to: {args.output}")


def cmd_visualize(args):
    """Visualize a transaction"""
    print(f"Loading transaction: {args.signature or 'from file'}")

    if args.json:
        # Load from JSON file
        with open(args.json, 'r') as f:
            tx = json.load(f)
    elif args.parquet and args.signature:
        # Load from parquet by signature
        loader = TransactionDataLoader(args.data_path)
        tx = loader.get_transaction_by_signature(args.parquet, args.signature)
        if not tx:
            print(f"Transaction {args.signature} not found")
            return
    else:
        print("Error: Must provide either --json or (--parquet + --signature)")
        return

    # Parse
    parser = TransactionParser()
    parsed = parser.parse_transaction(tx)

    print(f"\nTransaction: {parsed['signature'][:32]}...")
    print(f"Transfers: {parsed['num_transfers']}")

    # Build graph
    builder = TransactionGraphBuilder()
    graph = builder.build_graph(parsed, include_instructions=args.instructions)

    # Visualize
    visualizer = GraphVisualizer()
    visualizer.print_graph_summary(graph)

    if args.output:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        visualizer.visualize(graph, output_path=str(output_path), layout=args.layout)
        print(f"\nVisualization saved to: {args.output}")


def cmd_stats(args):
    """Show statistics about parquet file"""
    print(f"Analyzing: {args.parquet}")

    loader = TransactionDataLoader(args.data_path)
    transactions = loader.load_transactions(args.parquet)

    parser = TransactionParser()

    total = len(transactions)
    with_transfers = 0
    total_transfers = 0
    mints = set()

    for tx in transactions:
        parsed = parser.parse_transaction(tx)
        if parsed['num_transfers'] > 0:
            with_transfers += 1
            total_transfers += parsed['num_transfers']

            for transfer in parsed['transfers']:
                if transfer.mint:
                    mints.add(transfer.mint)

    print(f"\nStatistics:")
    print(f"  Total transactions: {total}")
    print(f"  With token transfers: {with_transfers} ({with_transfers/total*100:.1f}%)")
    print(f"  Total transfers: {total_transfers}")
    print(f"  Unique mints: {len(mints)}")
    print(f"  Avg transfers per tx: {total_transfers/with_transfers:.1f}" if with_transfers > 0 else "  Avg transfers per tx: 0")


def main():
    parser = argparse.ArgumentParser(
        description="Sandwich Detection Pipeline CLI",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Show statistics
  %(prog)s stats block_346464000.parquet

  # Parse transactions
  %(prog)s parse block_346464000.parquet --only-transfers

  # Visualize from JSON
  %(prog)s visualize --json ref/temp.json --output graph.png

  # Visualize from parquet by signature
  %(prog)s visualize --parquet block_346464000.parquet --signature rJxCJ4j... --output graph.png
        """
    )

    parser.add_argument('--data-path', help='Path to data directory (default: from .env)')

    subparsers = parser.add_subparsers(dest='command', help='Command to run')

    # Parse command
    parse_parser = subparsers.add_parser('parse', help='Parse transactions from parquet')
    parse_parser.add_argument('parquet', help='Parquet file name')
    parse_parser.add_argument('--only-transfers', action='store_true', help='Only output txs with transfers')
    parse_parser.add_argument('--output', '-o', help='Output JSONL file')

    # Visualize command
    viz_parser = subparsers.add_parser('visualize', help='Visualize a transaction')
    viz_parser.add_argument('--json', help='Load transaction from JSON file')
    viz_parser.add_argument('--parquet', help='Load from parquet file')
    viz_parser.add_argument('--signature', help='Transaction signature (with --parquet)')
    viz_parser.add_argument('--output', '-o', help='Output PNG file')
    viz_parser.add_argument('--layout', choices=['spring', 'circular', 'hierarchical'],
                           default='hierarchical', help='Graph layout algorithm')
    viz_parser.add_argument('--instructions', action='store_true',
                           help='Include instruction nodes (makes graph larger)')


    # Stats command
    stats_parser = subparsers.add_parser('stats', help='Show statistics about parquet file')
    stats_parser.add_argument('parquet', help='Parquet file name')

    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        sys.exit(1)

    try:
        if args.command == 'parse':
            cmd_parse(args)
        elif args.command == 'visualize':
            cmd_visualize(args)
        elif args.command == 'stats':
            cmd_stats(args)

    except Exception as e:
        print(f"\nError: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
