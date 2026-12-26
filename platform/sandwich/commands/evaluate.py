"""启发式评估、模型对比和 GNN 独有候选检查命令。"""


def register(subparsers):
    parser = subparsers.add_parser("evaluate", help="评估启发式方法或对比模型")
    actions = parser.add_subparsers(dest="action", required=True)

    heuristic = actions.add_parser("heuristic", help="评估基于规则的 sandwich 检测基线")
    heuristic.add_argument("--graph-dir", default="output/graphs")
    heuristic.add_argument("--output", help="可选的逐 Slot 预测 JSON")
    heuristic.add_argument("--max-graphs", type=int, default=0)
    heuristic.set_defaults(handler=run_heuristic)

    models = actions.add_parser("models", help="训练多个模型并生成对比报告")
    models.add_argument("--models", nargs="+", default=["graphsage", "gcn", "gat", "gin", "mlp"],
                        choices=["graphsage", "gcn", "gat", "gin", "mlp", "random_forest",
                                 "xgboost", "lightgbm", "logistic", "svm"])
    models.add_argument("--dataset-dir", default="output/pyg_dataset_balanced")
    models.add_argument("--output-base", default="output/model_comparison")
    models.add_argument("--epochs", type=int, default=30)
    models.add_argument("--batch-size", type=int, default=8)
    models.add_argument("--hidden-dim", type=int, default=64)
    models.add_argument("--num-layers", type=int, default=2)
    models.add_argument("--dropout", type=float, default=0.3)
    models.add_argument("--lr", type=float, default=0.001)
    models.add_argument("--weight-decay", type=float, default=5e-4)
    models.add_argument("--graph-weight", type=float, default=3.0)
    models.add_argument("--node-weight", type=float, default=1.0)
    models.add_argument("--use-focal-loss", action="store_true")
    models.add_argument("--focal-gamma", type=float, default=2.0)
    models.add_argument("--pooling", choices=["mean", "max", "sum"], default="mean")
    models.add_argument("--gat-heads", type=int, default=4)
    models.add_argument("--device", default="cpu")
    models.add_argument("--n-estimators", type=int, default=100)
    models.add_argument("--max-depth", type=int, default=10)
    models.add_argument("--learning-rate", type=float, default=0.1)
    models.add_argument("--random-state", type=int, default=42)
    models.set_defaults(handler=run_models)

    inspect = actions.add_parser("inspect", help="列出 GNN 检出但标签和启发式均未覆盖的交易")
    inspect.add_argument("--model-dir", default="output/gnn_models_simple")
    inspect.add_argument("--dataset-dir", default="output/pyg_dataset")
    inspect.add_argument("--graph-dir", default="output/graphs")
    inspect.add_argument("--heuristic-json", default="output/heuristic_predictions.json")
    inspect.add_argument("--threshold", type=float, default=0.8)
    inspect.add_argument("--top", type=int, default=10)
    inspect.add_argument("--window", type=int, default=15)
    inspect.add_argument("--split", default="test", choices=["train", "test"])
    inspect.add_argument("--output-json", default="output/gnn_only_cases.json")
    inspect.set_defaults(handler=run_inspection)


def run_heuristic(args):
    from sandwich.evaluation.heuristic import run_heuristic as evaluate

    return evaluate(args)


def run_models(args):
    from sandwich.evaluation.comparison import compare_models

    return 0 if compare_models(args) else 1


def run_inspection(args):
    from sandwich.evaluation.inspection import inspect_gnn_only

    inspect_gnn_only(args)
    return 0
