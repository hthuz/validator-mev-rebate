"""
Compare different model architectures on the same dataset.

Trains multiple models (GNN + Traditional ML) and generates a comparison report.

Usage:
    # Compare all GNN models
    uv run python sandwich/scripts/compare_models.py \
        --dataset_dir output/pyg_dataset_balanced \
        --models graphsage gcn gat gin mlp \
        --epochs 30 \
        --use_focal_loss

    # Compare GNN + Traditional ML
    uv run python sandwich/scripts/compare_models.py \
        --dataset_dir output/pyg_dataset_balanced \
        --models graphsage mlp random_forest xgboost \
        --epochs 30 \
        --use_focal_loss

    # Traditional ML only
    uv run python sandwich/scripts/compare_models.py \
        --dataset_dir output/pyg_dataset_balanced \
        --models random_forest xgboost lightgbm logistic svm
"""

import argparse
import sys
from pathlib import Path
import json
import time
import subprocess

sys.path.insert(0, str(Path(__file__).parent.parent.parent))


# Define model categories
GNN_MODELS = ['graphsage', 'gcn', 'gat', 'gin', 'mlp']
TRADITIONAL_ML_MODELS = ['random_forest', 'xgboost', 'lightgbm', 'logistic', 'svm']
ALL_MODELS = GNN_MODELS + TRADITIONAL_ML_MODELS


def is_traditional_ml(model_type):
    """Check if model is traditional ML."""
    return model_type in TRADITIONAL_ML_MODELS


def run_training(model_type, args):
    """Run training for a single model (GNN or Traditional ML)."""
    output_dir = Path(args.output_base) / f"model_{model_type}"
    output_dir.mkdir(parents=True, exist_ok=True)

    if is_traditional_ml(model_type):
        # Traditional ML training
        cmd = [
            sys.executable, "-m", "sandwich.scripts.train_traditional_ml",
            "--model_type", model_type,
            "--dataset_dir", args.dataset_dir,
            "--output_dir", str(output_dir),
            "--n_estimators", str(args.n_estimators),
            "--max_depth", str(args.max_depth),
            "--random_state", str(args.random_state)
        ]

        if model_type in ['xgboost', 'lightgbm']:
            cmd.extend(["--learning_rate", str(args.learning_rate)])
    else:
        # GNN training
        cmd = [
            sys.executable, "-m", "sandwich.scripts.train_gnn_simple",
            "--model_type", model_type,
            "--dataset_dir", args.dataset_dir,
            "--epochs", str(args.epochs),
            "--batch_size", str(args.batch_size),
            "--hidden_dim", str(args.hidden_dim),
            "--num_layers", str(args.num_layers),
            "--dropout", str(args.dropout),
            "--lr", str(args.lr),
            "--weight_decay", str(args.weight_decay),
            "--graph_weight", str(args.graph_weight),
            "--node_weight", str(args.node_weight),
            "--pooling", args.pooling,
            "--output_dir", str(output_dir),
            "--device", args.device
        ]

        if args.use_focal_loss:
            cmd.extend(["--use_focal_loss", "--focal_gamma", str(args.focal_gamma)])

        if model_type == "gat":
            cmd.extend(["--gat_heads", str(args.gat_heads)])

    print(f"\n{'='*80}")
    print(f"Training {model_type.upper()}")
    print(f"{'='*80}")

    start_time = time.time()
    result = subprocess.run(cmd, capture_output=False)
    duration = time.time() - start_time

    if result.returncode != 0:
        print(f"❌ Training failed for {model_type}")
        return None

    # Load test results
    test_results_path = output_dir / "test_results.json"
    if test_results_path.exists():
        with open(test_results_path) as f:
            test_metrics = json.load(f)

        return {
            "model_type": model_type,
            "duration": duration,
            "test_metrics": test_metrics,
            "category": "Traditional ML" if is_traditional_ml(model_type) else "GNN"
        }
    else:
        print(f"⚠️  No test results found for {model_type}")
        return None


def generate_comparison_report(results, output_path):
    """Generate a comparison report."""
    report = {
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "models": results,
        "comparison": {}
    }

    # Find best model for each metric
    metrics_to_compare = [
        "graph_f1", "graph_precision", "graph_recall", "graph_acc",
        "node_f1", "node_precision", "node_recall", "node_acc"
    ]

    for metric in metrics_to_compare:
        best_value = -1
        best_model = None

        for r in results:
            value = r["test_metrics"].get(metric, 0)
            if value > best_value:
                best_value = value
                best_model = r["model_type"]

        report["comparison"][f"best_{metric}"] = {
            "model": best_model,
            "value": best_value
        }

    # Save report
    with open(output_path, 'w') as f:
        json.dump(report, f, indent=2)

    return report


def print_comparison_table(results):
    """Print a comparison table."""
    print(f"\n{'='*110}")
    print("MODEL COMPARISON RESULTS")
    print(f"{'='*110}\n")

    # Header
    print(f"{'Model':<15} {'Category':<15} {'Time(s)':<10} {'Graph F1':<10} {'Graph Prec':<12} "
          f"{'Graph Rec':<11} {'Node F1':<10}")
    print("-" * 110)

    # Sort by graph F1
    sorted_results = sorted(results, key=lambda x: x["test_metrics"]["graph_f1"], reverse=True)

    for r in sorted_results:
        m = r["test_metrics"]
        category = r.get("category", "GNN")
        print(f"{r['model_type'].upper():<15} "
              f"{category:<15} "
              f"{r['duration']:<10.1f} "
              f"{m['graph_f1']:<10.3f} "
              f"{m['graph_precision']:<12.3f} "
              f"{m['graph_recall']:<11.3f} "
              f"{m['node_f1']:<10.3f}")

    print("-" * 110)

    # Find best overall (by graph F1)
    best = sorted_results[0]
    print(f"\n🏆 Best Model: {best['model_type'].upper()} ({best.get('category', 'GNN')}) "
          f"(Graph F1={best['test_metrics']['graph_f1']:.3f})")

    # Find best in each category
    gnn_results = [r for r in results if r.get("category") != "Traditional ML"]
    ml_results = [r for r in results if r.get("category") == "Traditional ML"]

    if gnn_results:
        best_gnn = max(gnn_results, key=lambda x: x["test_metrics"]["graph_f1"])
        print(f"🥇 Best GNN: {best_gnn['model_type'].upper()} "
              f"(Graph F1={best_gnn['test_metrics']['graph_f1']:.3f})")

    if ml_results:
        best_ml = max(ml_results, key=lambda x: x["test_metrics"]["graph_f1"])
        print(f"🥇 Best Traditional ML: {best_ml['model_type'].upper()} "
              f"(Graph F1={best_ml['test_metrics']['graph_f1']:.3f})")


def main():
    parser = argparse.ArgumentParser(description='Compare multiple model architectures')

    # Models to compare
    parser.add_argument('--models', nargs='+',
                       default=['graphsage', 'gcn', 'gat', 'gin', 'mlp'],
                       help='Models to compare (GNN or Traditional ML)')

    # Dataset and output
    parser.add_argument('--dataset_dir', type=str, default='output/pyg_dataset_balanced')
    parser.add_argument('--output_base', type=str, default='output/model_comparison')

    # GNN training hyperparameters
    parser.add_argument('--epochs', type=int, default=30)
    parser.add_argument('--batch_size', type=int, default=8)
    parser.add_argument('--hidden_dim', type=int, default=64)
    parser.add_argument('--num_layers', type=int, default=2)
    parser.add_argument('--dropout', type=float, default=0.3)
    parser.add_argument('--lr', type=float, default=0.001)
    parser.add_argument('--weight_decay', type=float, default=5e-4)
    parser.add_argument('--graph_weight', type=float, default=3.0)
    parser.add_argument('--node_weight', type=float, default=1.0)
    parser.add_argument('--use_focal_loss', action='store_true')
    parser.add_argument('--focal_gamma', type=float, default=2.0)
    parser.add_argument('--pooling', type=str, default='mean')
    parser.add_argument('--gat_heads', type=int, default=4)
    parser.add_argument('--device', type=str, default='cpu')

    # Traditional ML hyperparameters
    parser.add_argument('--n_estimators', type=int, default=100,
                       help='Number of trees (RF, XGBoost, LightGBM)')
    parser.add_argument('--max_depth', type=int, default=10,
                       help='Max tree depth')
    parser.add_argument('--learning_rate', type=float, default=0.1,
                       help='Learning rate (XGBoost, LightGBM)')
    parser.add_argument('--random_state', type=int, default=42)

    args = parser.parse_args()

    # Validate models
    invalid_models = [m for m in args.models if m not in ALL_MODELS]
    if invalid_models:
        print(f"❌ Invalid models: {invalid_models}")
        print(f"Available models: {ALL_MODELS}")
        return

    print(f"Comparing {len(args.models)} models: {', '.join(args.models)}")
    print(f"Dataset: {args.dataset_dir}")
    print(f"Output: {args.output_base}\n")

    # Categorize models
    gnn_models = [m for m in args.models if not is_traditional_ml(m)]
    ml_models = [m for m in args.models if is_traditional_ml(m)]

    if gnn_models:
        print(f"GNN models: {', '.join(gnn_models)}")
        print(f"  Epochs: {args.epochs}")
    if ml_models:
        print(f"Traditional ML models: {', '.join(ml_models)}")
        print(f"  Trees: {args.n_estimators}, Max depth: {args.max_depth}")
    print()

    # Create output directory
    output_base = Path(args.output_base)
    output_base.mkdir(parents=True, exist_ok=True)

    # Train each model
    results = []
    for model_type in args.models:
        result = run_training(model_type, args)
        if result:
            results.append(result)

    if not results:
        print("\n❌ No models completed successfully")
        return

    # Generate and save comparison report
    report_path = output_base / "comparison_report.json"
    report = generate_comparison_report(results, report_path)
    print(f"\n📊 Comparison report saved to: {report_path}")

    # Print comparison table
    print_comparison_table(results)

    # Save summary
    summary_path = output_base / "summary.txt"
    with open(summary_path, 'w') as f:
        f.write("MODEL COMPARISON SUMMARY\n")
        f.write("=" * 80 + "\n\n")
        f.write(f"Dataset: {args.dataset_dir}\n")
        if gnn_models:
            f.write(f"GNN Epochs: {args.epochs}\n")
        if ml_models:
            f.write(f"ML Trees: {args.n_estimators}\n")
        f.write(f"Models: {', '.join(args.models)}\n\n")

        f.write(f"{'Model':<20} {'Category':<15} {'Graph F1':<12} {'Node F1':<12} {'Time(s)':<10}\n")
        f.write("-" * 80 + "\n")

        sorted_results = sorted(results, key=lambda x: x["test_metrics"]["graph_f1"], reverse=True)
        for r in sorted_results:
            m = r["test_metrics"]
            category = r.get("category", "GNN")
            f.write(f"{r['model_type']:<20} "
                   f"{category:<15} "
                   f"{m['graph_f1']:<12.3f} "
                   f"{m['node_f1']:<12.3f} "
                   f"{r['duration']:<10.1f}\n")

        # Best models
        f.write("\n" + "=" * 80 + "\n")
        best = sorted_results[0]
        f.write(f"🏆 Best Overall: {best['model_type'].upper()} ({best.get('category', 'GNN')}) "
               f"- F1={best['test_metrics']['graph_f1']:.3f}\n")

        if gnn_models:
            best_gnn = max([r for r in results if r.get("category") != "Traditional ML"],
                          key=lambda x: x["test_metrics"]["graph_f1"])
            f.write(f"🥇 Best GNN: {best_gnn['model_type'].upper()} "
                   f"- F1={best_gnn['test_metrics']['graph_f1']:.3f}\n")

        if ml_models:
            best_ml = max([r for r in results if r.get("category") == "Traditional ML"],
                         key=lambda x: x["test_metrics"]["graph_f1"])
            f.write(f"🥇 Best Traditional ML: {best_ml['model_type'].upper()} "
                   f"- F1={best_ml['test_metrics']['graph_f1']:.3f}\n")

    print(f"📝 Summary saved to: {summary_path}")
    print("\n✅ Comparison complete!")


if __name__ == '__main__':
    main()
