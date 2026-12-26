"""
Command line interface for the sandwich module

Usage:
    uv run python -m sandwich.cli visualize \
        --parquet block_346464000.parquet \
        --signature 2mm2gS8cL89NY9oUYj5bPFEMLVu3Pr5eHA6AEM8AYtj5otTcUh9Eou3abzEspg24PL15xctoNPtCCmqT53t5YnQ4 \
        --output 2mm.png
"""
import argparse
import sys
from pathlib import Path
from typing import Optional

from sandwich.data_loader import TransactionDataLoader
from sandwich.transaction_parser import TransactionParser
from sandwich.graph_builder import TransactionGraphBuilder
from sandwich.visualizer import GraphVisualizer
from log import setup_logger

logger = setup_logger(__name__)


def _resolve_parquet(parquet: str) -> str:
    """
    Accept either a parquet path or a filename inside the configured block directory.

    Existing paths are passed through as absolute paths; otherwise the value is
    treated as a filename relative to SANDWICH_BLOCK_PATH (handled by the loader).
    """
    path = Path(parquet)
    if path.exists():
        return str(path.resolve())
    return parquet


def cmd_visualize(args: argparse.Namespace) -> int:
    """Build a transaction graph and save its visualization as PNG"""
    parquet = _resolve_parquet(args.parquet)

    loader = TransactionDataLoader()
    tx = loader.get_transaction_by_signature(parquet, args.signature)
    if tx is None:
        logger.error(f"Transaction not found in {args.parquet}: {args.signature}")
        return 1

    parser = TransactionParser()
    parsed_tx = parser.parse_transaction(tx)

    builder = TransactionGraphBuilder()
    graph = builder.build_graph(parsed_tx, include_instructions=True)

    visualizer = GraphVisualizer()
    visualizer.print_graph_summary(graph)

    output = args.output or f"{args.signature[:8]}.png"
    visualizer.visualize(
        graph,
        output_path=output,
        show_labels=not args.no_labels,
        layout=args.layout,
        node_size=args.node_size,
        font_size=args.font_size,
    )
    print(f"Saved visualization to: {output}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog='sandwich',
        description='Sandwich detection toolkit CLI',
    )
    subparsers = parser.add_subparsers(dest='command', required=True)

    viz = subparsers.add_parser('visualize', help='Visualize a transaction graph as PNG')
    viz.add_argument('--parquet', required=True,
                     help='Parquet file name (relative to SANDWICH_BLOCK_PATH) or path')
    viz.add_argument('--signature', required=True,
                     help='Transaction signature to visualize')
    viz.add_argument('--output', default=None,
                     help='Output PNG path (default: <signature[:8]>.png)')
    viz.add_argument('--layout', default='spring',
                     choices=['spring', 'circular', 'hierarchical'],
                     help='Graph layout algorithm (default: spring)')
    viz.add_argument('--node-size', type=int, default=800,
                     help='Node size (default: 800)')
    viz.add_argument('--font-size', type=int, default=8,
                     help='Label font size (default: 8)')
    viz.add_argument('--no-labels', action='store_true',
                     help='Hide node and edge labels')
    viz.set_defaults(func=cmd_visualize)

    return parser


def main(argv: Optional[list] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == '__main__':
    sys.exit(main())
