"""GNN 与传统机器学习训练命令。"""

import time
from pathlib import Path


def register(subparsers):
    parser = subparsers.add_parser("train", help="训练并测试 GNN 或传统机器学习模型")
    actions = parser.add_subparsers(dest="action", required=True)

    gnn = actions.add_parser("gnn", help="训练 GraphSAGE、GCN、GAT、GIN 或 MLP")
    gnn.add_argument("--model-type", choices=["graphsage", "gcn", "gat", "gin", "mlp"],
                     default="graphsage")
    gnn.add_argument("--dataset-dir", default="output/pyg_dataset")
    gnn.add_argument("--graph-dir", default="output/graphs",
                     help="原始 slot 图目录，用于在 test_cases.json 中恢复交易签名")
    gnn.add_argument("--epochs", type=int, default=30)
    gnn.add_argument("--batch-size", type=int, default=8)
    gnn.add_argument("--hidden-dim", type=int, default=64)
    gnn.add_argument("--num-layers", type=int, default=2)
    gnn.add_argument("--dropout", type=float, default=0.3)
    gnn.add_argument("--lr", type=float, default=0.001)
    gnn.add_argument("--weight-decay", type=float, default=5e-4)
    gnn.add_argument("--graph-weight", type=float, default=3.0)
    gnn.add_argument("--node-weight", type=float, default=1.0)
    gnn.add_argument("--node-ohem", type=float, default=0.2,
                     help="保留全部正节点及指定比例的最难负节点；0 表示关闭")
    gnn.add_argument("--node-thr-objective",
                     choices=["f1", "fbeta", "precision_at_recall"],
                     default="precision_at_recall")
    gnn.add_argument("--node-min-recall", type=float, default=0.65)
    gnn.add_argument("--use-focal-loss", action="store_true")
    gnn.add_argument("--focal-gamma", type=float, default=2.0)
    gnn.add_argument("--pooling", choices=["mean", "max", "sum"], default="mean")
    gnn.add_argument("--gat-heads", type=int, default=4)
    gnn.add_argument("--output-dir", default="output/gnn_models_simple")
    gnn.add_argument("--device", default="cpu")
    gnn.set_defaults(handler=run_gnn)

    ml = actions.add_parser("ml", help="训练随机森林、XGBoost、LightGBM、逻辑回归或 SVM")
    ml.add_argument("--model-type", required=True,
                    choices=["random_forest", "xgboost", "lightgbm", "logistic", "svm"])
    ml.add_argument("--dataset-dir", default="output/pyg_dataset")
    ml.add_argument("--output-dir", default="output/traditional_ml")
    ml.add_argument("--n-estimators", type=int, default=100)
    ml.add_argument("--max-depth", type=int, default=10)
    ml.add_argument("--learning-rate", type=float, default=0.1)
    ml.add_argument("--C", type=float, default=1.0, help="SVM 正则化参数")
    ml.add_argument("--kernel", choices=["linear", "poly", "rbf", "sigmoid"], default="rbf")
    ml.add_argument("--max-iter", type=int, default=1000)
    ml.add_argument("--random-state", type=int, default=42)
    ml.set_defaults(handler=run_ml)


def run_gnn(args):
    from sandwich.models.training import train_gnn

    train_gnn(args)
    return 0


def run_ml(args):
    from sandwich.data.conversion import load_pyg_dataset
    from sandwich.models.traditional import train_traditional_ml

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    train_data, test_data = load_pyg_dataset(args.dataset_dir)
    if not train_data or not test_data:
        raise ValueError("Traditional ML training requires non-empty train and test splits")

    model_kwargs = {"random_state": args.random_state}
    if args.model_type in ["random_forest", "xgboost", "lightgbm"]:
        model_kwargs.update(n_estimators=args.n_estimators, max_depth=args.max_depth)
    if args.model_type in ["xgboost", "lightgbm"]:
        model_kwargs["learning_rate"] = args.learning_rate
    if args.model_type == "svm":
        model_kwargs.update(C=args.C, kernel=args.kernel)
    if args.model_type == "logistic":
        model_kwargs["max_iter"] = args.max_iter

    start_time = time.time()
    train_traditional_ml(args.model_type, train_data, test_data, output_dir, **model_kwargs)
    print(f"Training completed in {time.time() - start_time:.2f}s")
    print(f"Results saved to {output_dir}/")
    return 0
