"""交易图、Slot 图、训练历史与数据集分析命令。"""

import json
import os
from pathlib import Path


def _add_graph_options(parser):
    parser.add_argument("--output", help="输出 PNG 路径")
    parser.add_argument("--layout", choices=["spring", "circular", "hierarchical"], default="hierarchical")
    parser.add_argument("--node-size", type=int, default=800)
    parser.add_argument("--font-size", type=int, default=8)
    parser.add_argument("--no-labels", action="store_true", help="隐藏节点和边标签")


def register(subparsers):
    parser = subparsers.add_parser("visualize", help="可视化交易、Slot、训练历史或数据集")
    actions = parser.add_subparsers(dest="action", required=True)

    transaction = actions.add_parser("transaction", help="可视化单笔交易图，并导出同名 JSON 图数据")
    transaction.add_argument("--slot", type=int, required=True, help="交易所在 Slot")
    transaction.add_argument("--signature", required=True, help="交易签名")
    _add_graph_options(transaction)
    transaction.set_defaults(handler=run_transaction)

    slot = actions.add_parser("slot", help="可视化 Slot 内的交易子图，并导出同名 JSON 图数据")
    slot.add_argument("--slot", type=int, required=True)
    slot.add_argument("--start-index", type=int, default=0, help="起始交易下标（包含）")
    slot.add_argument("--end-index", type=int, default=10, help="结束交易下标（不包含）")
    slot.add_argument("--no-instructions", dest="include_instructions", action="store_false")
    slot.set_defaults(include_instructions=True)
    _add_graph_options(slot)
    slot.set_defaults(handler=run_slot)

    graph = actions.add_parser("graph", help="查看已构建图文件（pkl/json）的详细数据")
    graph.add_argument("--path", help="图文件路径，如 output/graphs/slot_345600014.pkl")
    graph.add_argument("--slot", type=int, help="按 slot 读取，需配合 --graph-dir")
    graph.add_argument("--graph-dir", default="output/graphs", help="--slot 使用的图目录")
    graph.add_argument("--nodes", type=int, default=5,
                       help="每种节点类型展示的样例数，0 表示全部")
    graph.add_argument("--edges", type=int, default=3,
                       help="每种边类型展示的样例数，0 表示全部")
    graph.add_argument("--json", dest="json_out", help="把结构化结果写入 JSON")
    graph.set_defaults(handler=run_graph)

    history = actions.add_parser("history", help="绘制 GNN 训练 Loss、指标和耗时曲线")
    history.add_argument("--history", type=Path,
                         default=Path("output/gnn_models_simple/history.json"))
    history.add_argument("--output-dir", type=Path, default=Path("output/training_plots"))
    history.add_argument("--prefix", default="training")
    history.set_defaults(handler=run_history)

    dataset = actions.add_parser("dataset", help="分析类别、特征区分度与图复杂度并绘图")
    dataset.add_argument("--dataset-dir", required=True)
    dataset.add_argument("--output-dir", default="output/dataset_analysis")
    dataset.set_defaults(handler=run_dataset)


def _draw(graph, args, default_output):
    from sandwich.visualization.graph import GraphVisualizer

    if graph.number_of_nodes() == 0:
        print("图为空，无法可视化")
        return 1
    visualizer = GraphVisualizer()
    visualizer.print_graph_summary(graph)
    output = args.output or default_output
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


def _dump_graph_json(graph, output, source):
    """详细图数据与 PNG 同目录，文件名同主名，便于对照图片检查构图"""
    from sandwich.visualization.inspect import dump_graph

    json_path = Path(output).with_suffix(".json")
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(
        json.dumps(dump_graph(graph, source), ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    print(f"Graph data saved to: {json_path}")


def run_transaction(args):
    from sandwich.data.loader import TransactionDataLoader
    from sandwich.graphs.transaction import TransactionGraphBuilder
    from sandwich.parsing.transaction import TransactionParser

    parquet = f"block_{args.slot}.parquet"
    tx = TransactionDataLoader().get_transaction_by_signature(parquet, args.signature)
    if tx is None:
        print(f"Transaction not found in slot {args.slot}: {args.signature}")
        return 1
    parsed = TransactionParser().parse_transaction(tx)
    graph = TransactionGraphBuilder().build_graph(parsed, include_instructions=True)

    output = args.output or f"{args.signature[:8]}.png"
    code = _draw(graph, args, output)
    if code != 0:
        return code

    _dump_graph_json(graph, output, f"{parquet}#{args.signature}")
    return 0


def run_slot(args):
    from sandwich.data.loader import TransactionDataLoader
    from sandwich.graphs.slot import SlotGraphBuilder

    transactions = TransactionDataLoader().load_transactions(f"block_{args.slot}.parquet")
    graph = SlotGraphBuilder().merge_slot_range(
        transactions,
        start_idx=args.start_index,
        end_idx=args.end_index,
        slot=args.slot,
        include_instructions=args.include_instructions,
    )
    output = args.output or f"slot_{args.slot}_{args.start_index}-{args.end_index}.png"
    code = _draw(graph, args, output)
    if code != 0:
        return code

    _dump_graph_json(
        graph, output,
        f"block_{args.slot}.parquet#tx[{args.start_index}:{args.end_index}]",
    )
    return 0


def run_graph(args):
    from sandwich.data.batch import BatchProcessor, load_graph_file
    from sandwich.visualization.inspect import describe, format_report

    if args.path:
        try:
            graph = load_graph_file(args.path)
        except FileNotFoundError as exc:
            print(exc)
            return 1
        source = args.path
    elif args.slot is not None:
        graph = BatchProcessor(output_dir=args.graph_dir).load_graph(args.slot)
        if graph is None:
            print(f"未找到 slot {args.slot} 的图文件（目录: {args.graph_dir}）")
            return 1
        source = str(Path(args.graph_dir) / f"slot_{args.slot}.pkl")
    else:
        print("请提供 --path，或用 --slot 配合 --graph-dir 读取")
        return 1

    report = describe(graph, source, node_limit=args.nodes, edge_limit=args.edges)
    print(format_report(report))

    if args.json_out:
        os.makedirs(os.path.dirname(args.json_out) or ".", exist_ok=True)
        Path(args.json_out).write_text(
            json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
        )
        print(f"\n结构化结果已保存: {args.json_out}")
    return 0


def run_history(args):
    from sandwich.visualization.history import plot_training_history

    plot_training_history(args)
    return 0


def run_dataset(args):
    from sandwich.visualization.dataset import analyze_dataset

    analyze_dataset(args)
    return 0
