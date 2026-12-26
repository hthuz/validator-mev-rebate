"""图数据转换、负样本采样和数据增强命令。"""


def register(subparsers):
    parser = subparsers.add_parser("transform", help="转换 PyG 数据集或生成采样/增强数据集")
    actions = parser.add_subparsers(dest="action", required=True)

    pyg = actions.add_parser("pyg", help="将 NetworkX Slot 图转换为 PyG HeteroData")
    pyg.add_argument("--graph-dir", default="output/graphs", help="NetworkX 图目录")
    pyg.add_argument("--output", default="output/pyg_dataset", help="PyG 数据集输出目录")
    pyg.add_argument("--train-ratio", type=float, default=0.8, help="训练集比例")
    pyg.add_argument("--test-ratio", type=float, default=0.2, help="测试集比例")
    pyg.add_argument("--seed", type=int, default=42, help="随机种子")
    pyg.set_defaults(handler=run_pyg)

    balance = actions.add_parser("balance", help="按正负样本比例下采样负样本")
    balance.add_argument("--dataset-dir", default="output/pyg_dataset", help="原始 PyG 数据集")
    balance.add_argument("--output-dir", default="output/pyg_dataset_balanced", help="输出目录")
    balance.add_argument("--ratio", type=float, default=2.0, help="负样本:正样本比例")
    balance.add_argument("--seed", type=int, default=42, help="随机种子")
    balance.set_defaults(handler=run_balance)

    hard = actions.add_parser("hard", help="生成特征噪声、掩码或边移除等难样本数据集")
    hard.add_argument("--dataset-dir", required=True, help="原始 PyG 数据集")
    hard.add_argument("--output-dir", required=True, help="输出目录")
    hard.add_argument(
        "--strategy",
        choices=["feature_noise", "feature_masking", "edge_removal", "hard_negatives",
                 "stratified_split", "combined"],
        default="combined",
    )
    hard.add_argument("--noise-level", type=float, default=0.1)
    hard.add_argument("--mask-ratio", type=float, default=0.3)
    hard.add_argument("--edge-remove-ratio", type=float, default=0.2)
    hard.add_argument("--hard-negative-ratio", type=float, default=0.5)
    hard.set_defaults(handler=run_hard)


def run_pyg(args):
    from log import setup_logger
    from sandwich.data.conversion import convert_graphs

    logger = setup_logger(__name__)
    logger.info("Converting %s to %s", args.graph_dir, args.output)
    convert_graphs(args.graph_dir, args.output, args.train_ratio, args.test_ratio, args.seed)
    return 0


def run_balance(args):
    from sandwich.data.sampling import create_balanced_dataset

    create_balanced_dataset(args.dataset_dir, args.output_dir, args.ratio, args.seed)
    return 0


def run_hard(args):
    from sandwich.data.augmentation import create_hard_dataset

    create_hard_dataset(args)
    return 0
