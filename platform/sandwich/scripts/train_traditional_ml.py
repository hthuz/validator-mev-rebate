"""
Train traditional ML models on graph data.

Usage:
    # Random Forest
    uv run python sandwich/scripts/train_traditional_ml.py \
        --model_type random_forest \
        --dataset_dir output/pyg_dataset_balanced

    # XGBoost
    uv run python sandwich/scripts/train_traditional_ml.py \
        --model_type xgboost \
        --dataset_dir output/pyg_dataset_balanced

    # LightGBM
    uv run python sandwich/scripts/train_traditional_ml.py \
        --model_type lightgbm \
        --dataset_dir output/pyg_dataset_balanced

    # Logistic Regression
    uv run python sandwich/scripts/train_traditional_ml.py \
        --model_type logistic \
        --dataset_dir output/pyg_dataset_balanced

    # SVM
    uv run python sandwich/scripts/train_traditional_ml.py \
        --model_type svm \
        --dataset_dir output/pyg_dataset_balanced
"""

import argparse
import sys
from pathlib import Path
import json
import time
import torch

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from sandwich.traditional_ml import train_traditional_ml


def load_dataset(dataset_dir):
    """Load train/test splits."""
    processed_dir = Path(dataset_dir) / 'processed'

    with open(processed_dir / 'split.json') as f:
        split = json.load(f)

    train_indices = split['train']
    test_indices = split['test']

    train_data = [torch.load(processed_dir / f'data_{i}.pt', weights_only=False) for i in train_indices]
    test_data = [torch.load(processed_dir / f'data_{i}.pt', weights_only=False) for i in test_indices]

    print(f"Loaded {len(train_data)} train, {len(test_data)} test graphs")

    return train_data, test_data


def main():
    parser = argparse.ArgumentParser(description='Train traditional ML models')
    parser.add_argument('--model_type', type=str, required=True,
                       choices=['random_forest', 'xgboost', 'lightgbm', 'logistic', 'svm'],
                       help='Model type')
    parser.add_argument('--dataset_dir', type=str, default='output/pyg_dataset')
    parser.add_argument('--output_dir', type=str, default='output/traditional_ml')

    # Model-specific hyperparameters
    parser.add_argument('--n_estimators', type=int, default=100,
                       help='Number of trees (RF, XGBoost, LightGBM)')
    parser.add_argument('--max_depth', type=int, default=10,
                       help='Max tree depth (RF, XGBoost, LightGBM)')
    parser.add_argument('--learning_rate', type=float, default=0.1,
                       help='Learning rate (XGBoost, LightGBM)')
    parser.add_argument('--C', type=float, default=1.0,
                       help='Regularization parameter (SVM)')
    parser.add_argument('--kernel', type=str, default='rbf',
                       choices=['linear', 'poly', 'rbf', 'sigmoid'],
                       help='Kernel type (SVM)')
    parser.add_argument('--max_iter', type=int, default=1000,
                       help='Max iterations (Logistic Regression)')
    parser.add_argument('--random_state', type=int, default=42)

    args = parser.parse_args()

    # Set output directory
    output_dir = Path(args.output_dir) / args.model_type
    output_dir.mkdir(parents=True, exist_ok=True)

    print(f"Model Type: {args.model_type.upper()}")
    print(f"Dataset: {args.dataset_dir}")
    print(f"Output: {output_dir}\n")

    # Load dataset
    train_data, test_data = load_dataset(args.dataset_dir)

    # Prepare model kwargs
    model_kwargs = {
        'random_state': args.random_state
    }

    if args.model_type in ['random_forest', 'xgboost', 'lightgbm']:
        model_kwargs['n_estimators'] = args.n_estimators
        model_kwargs['max_depth'] = args.max_depth

    if args.model_type in ['xgboost', 'lightgbm']:
        model_kwargs['learning_rate'] = args.learning_rate

    if args.model_type == 'svm':
        model_kwargs['C'] = args.C
        model_kwargs['kernel'] = args.kernel

    if args.model_type == 'logistic':
        model_kwargs['max_iter'] = args.max_iter

    # Train
    start_time = time.time()
    test_metrics = train_traditional_ml(
        args.model_type,
        train_data,
        test_data,
        output_dir,
        **model_kwargs
    )
    duration = time.time() - start_time

    print(f"\n{'='*80}")
    print(f"Training completed in {duration:.2f}s")
    print(f"Results saved to {output_dir}/")
    print(f"{'='*80}\n")


if __name__ == '__main__':
    main()
