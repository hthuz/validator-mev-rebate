"""区块下载、Slot 图生成和标签检查命令。"""

import os


def register(subparsers):
    parser = subparsers.add_parser("collect", help="获取区块、生成 Slot 图或检查标签")
    actions = parser.add_subparsers(dest="action", required=True)

    blocks = actions.add_parser("blocks", help="通过 Solana RPC 下载区块 Parquet")
    blocks.add_argument("--start", type=int, required=True, help="起始 Slot（包含）")
    blocks.add_argument("--end", type=int, required=True, help="结束 Slot（包含）")
    blocks.add_argument(
        "--rpc",
        default=os.environ.get("SOLANA_RPC_URL", "https://api.mainnet-beta.solana.com"),
        help="Solana RPC URL，也可用 SOLANA_RPC_URL 配置",
    )
    blocks.add_argument("--output", default="data", help="区块输出目录")
    blocks.add_argument("--no-skip", action="store_true", help="重新下载已存在的区块")
    blocks.add_argument("--retries", type=int, default=3, help="失败重试次数")
    blocks.add_argument("--delay", type=float, default=0.1, help="请求间隔秒数")
    blocks.add_argument("--workers", type=int, default=4, help="并发请求数")
    blocks.add_argument("--checkpoint", help="不可用区块 checkpoint 路径")
    blocks.set_defaults(handler=run_blocks)

    graphs = actions.add_parser("graphs", help="从本地 Parquet 批量构建带标签的 Slot 图")
    graphs.add_argument("--max-slots", type=int, default=10, help="最多处理的可用 Slot 数")
    graphs.add_argument("--start", type=int, default=345600000, help="起始 Slot")
    graphs.add_argument("--end", type=int, help="结束 Slot（不包含），设置后忽略 --max-slots")
    graphs.add_argument("--output", default="output/graphs", help="图输出目录")
    graphs.add_argument("--no-instructions", dest="include_instructions", action="store_false",
                        help="不包含指令和程序节点")
    graphs.set_defaults(include_instructions=True)
    graphs.add_argument("--workers", type=int, help="并行进程数，1 表示串行")
    graphs.add_argument("--no-labels", action="store_true", help="跳过 ClickHouse 标签")
    graphs.add_argument("--no-save", action="store_true", help="只统计，不保存图")
    graphs.add_argument("--format", choices=["pickle", "json"], default="pickle", help="图保存格式")
    graphs.set_defaults(handler=run_graphs)

    labels = actions.add_parser("labels", help="检查 ClickHouse 标签及其图节点映射")
    labels.add_argument("--start", type=int, default=345600000, help="起始 Slot")
    labels.add_argument("--max-slots", type=int, default=5, help="检查的 Slot 数")
    labels.set_defaults(handler=run_labels)


def run_blocks(args):
    if args.start < 0 or args.end < args.start:
        print("Slot 必须非负，且 --end 不能小于 --start")
        return 1

    from sandwich.data.fetcher import SolanaBlockFetcher

    fetcher = SolanaBlockFetcher(
        rpc_url=args.rpc,
        output_dir=args.output,
        max_retries=args.retries,
        workers=args.workers,
        checkpoint_path=args.checkpoint,
    )
    fetcher.fetch_blocks(
        start_slot=args.start,
        end_slot=args.end,
        skip_existing=not args.no_skip,
        rate_limit_delay=args.delay,
    )
    return 0


def run_graphs(args):
    from sandwich.data.batch import BatchProcessor

    processor = BatchProcessor(output_dir=args.output)
    options = {
        "include_instructions": args.include_instructions,
        "load_labels": not args.no_labels,
        "save_graphs": not args.no_save,
        "save_format": args.format,
        "workers": args.workers,
    }
    if args.end is not None:
        if args.end <= args.start:
            print("--end 必须大于 --start")
            return 1
        stats = processor.process_slot_range(args.start, args.end, **options)
    else:
        if args.max_slots <= 0:
            print("--max-slots 必须大于 0")
            return 1
        stats = processor.process_available_slots(
            max_slots=args.max_slots,
            start_from=args.start,
            **options,
        )
    return 0 if stats.get("processed", 0) > 0 else 1


def run_labels(args):
    from log import setup_logger
    from sandwich.data.batch import BatchProcessor
    from sandwich.data.labels import LabelManager

    logger = setup_logger(__name__)
    label_manager = LabelManager()
    processor = BatchProcessor()
    found = 0
    for slot in range(args.start, args.start + args.max_slots):
        labels = label_manager.get_sandwich_labels(slot)
        if not labels:
            logger.info("Slot %s: no sandwich labels", slot)
            continue
        found += 1
        label_manager.print_label_summary(labels)
        result = processor.process_slot(slot, include_instructions=True, load_labels=True)
        if result is not None:
            graph, _ = result
            logger.info(
                "Slot %s: %s nodes, %s edges, %s sandwich transactions",
                slot,
                graph.number_of_nodes(),
                graph.number_of_edges(),
                graph.graph.get("num_sandwich_txs", 0),
            )
    return 0 if found else 1
