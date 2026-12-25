"""
Diagnostic tools for analyzing dataset difficulty and model behavior.

Usage:
    uv run python sandwich/scripts/analyze_dataset.py \
        --dataset_dir output/pyg_dataset \
        --output_dir output/dataset_analysis
"""

import argparse
import sys
from pathlib import Path
import json
import numpy as np
import torch
from collections import Counter
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import seaborn as sns

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from sandwich.traditional_ml import (
    GraphFeatureExtractor,
    prepare_dataset,
    TX_LEAKY_DIMS,
)


def is_leaky_feature(name):
    """Feature derived from the node label -> leaks the target."""
    return any(dim in name for dim in TX_LEAKY_DIMS)


def analyze_class_distribution(data_list):
    """Analyze class distribution."""
    graph_labels = []
    node_labels = []

    for data in data_list:
        if hasattr(data, 'has_sandwich'):
            graph_labels.append(int(data.has_sandwich))

        if 'transaction' in data.node_types and hasattr(data['transaction'], 'y'):
            labels = data['transaction'].y
            node_labels.extend(labels[labels != -1].tolist())

    print("\n" + "="*80)
    print("CLASS DISTRIBUTION ANALYSIS")
    print("="*80)

    # Graph-level
    if graph_labels:
        graph_counter = Counter(graph_labels)
        total = len(graph_labels)
        print(f"\nGraph-level (Binary Classification):")
        print(f"  Total graphs: {total}")
        print(f"  No sandwich (0): {graph_counter[0]} ({graph_counter[0]/total*100:.1f}%)")
        print(f"  Has sandwich (1): {graph_counter[1]} ({graph_counter[1]/total*100:.1f}%)")
        print(f"  Imbalance ratio: 1:{graph_counter[0]/graph_counter[1]:.2f}")

    # Node-level
    if node_labels:
        node_counter = Counter(node_labels)
        total = len(node_labels)
        print(f"\nNode-level (4-class Classification):")
        print(f"  Total labeled nodes: {total}")
        for cls in [0, 1, 2, 3]:
            count = node_counter[cls]
            print(f"  Class {cls}: {count} ({count/total*100:.1f}%)")

    return graph_labels, node_labels


def analyze_feature_separability(data_list, output_dir):
    """Analyze feature separability using traditional ML features."""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    print("\n" + "="*80)
    print("FEATURE SEPARABILITY ANALYSIS")
    print("="*80)

    # Extract features
    X, y = prepare_dataset(data_list, task='graph')

    # Feature names aligned with the feature matrix columns
    feature_names = GraphFeatureExtractor.get_graph_feature_names(data_list[0])
    if len(feature_names) != X.shape[1]:
        feature_names = [
            feature_names[i] if i < len(feature_names) else f'feature_{i}'
            for i in range(X.shape[1])
        ]

    print(f"\nFeature matrix shape: {X.shape}")
    print(f"Number of features: {X.shape[1]}")

    # Analyze per-feature separability
    feature_scores = []
    for i in range(X.shape[1]):
        feat = X[:, i]

        # Mean difference between classes
        pos_mean = feat[y == 1].mean() if (y == 1).sum() > 0 else 0
        neg_mean = feat[y == 0].mean() if (y == 0).sum() > 0 else 0
        pos_std = feat[y == 1].std() if (y == 1).sum() > 0 else 1
        neg_std = feat[y == 0].std() if (y == 0).sum() > 0 else 1

        # Simple separability score
        mean_diff = abs(pos_mean - neg_mean)
        pooled_std = (pos_std + neg_std) / 2 + 1e-8
        score = mean_diff / pooled_std

        feature_scores.append({
            'feature_idx': i,
            'feature_name': feature_names[i],
            'score': score,
            'pos_mean': pos_mean,
            'neg_mean': neg_mean,
            'pos_std': pos_std,
            'neg_std': neg_std
        })

    # Sort by separability
    feature_scores = sorted(feature_scores, key=lambda x: x['score'], reverse=True)

    print(f"\nTop 10 most separable features:")
    for i, feat in enumerate(feature_scores[:10]):
        leak = "  <-- LABEL LEAK" if is_leaky_feature(feat['feature_name']) else ""
        print(f"  {i+1}. Feature {feat['feature_idx']} ({feat['feature_name']}): "
              f"score={feat['score']:.3f}, "
              f"pos_mean={feat['pos_mean']:.3f}, "
              f"neg_mean={feat['neg_mean']:.3f}{leak}")

    # Report features that directly encode the node label
    leaky = [f for f in feature_scores if is_leaky_feature(f['feature_name'])]
    if leaky:
        print(f"\n⚠️  {len(leaky)} feature(s) are derived from the node label "
              f"and leak the target:")
        for f in leaky:
            print(f"  - {f['feature_name']} (score={f['score']:.3f})")
        print("  => These can produce near-perfect (0.95-1.00) scores for any model.")
        print("     Rebuild the dataset without is_sandwich / role_* tx features.")

    # Save scores
    # with open(output_dir / 'feature_separability.json', 'w') as f:
    #     json.dump(feature_scores, f, indent=2)

    # Plot top features
    fig, axes = plt.subplots(2, 5, figsize=(20, 8))
    axes = axes.flatten()

    for i, feat in enumerate(feature_scores[:10]):
        idx = feat['feature_idx']
        ax = axes[i]

        pos_data = X[y == 1, idx]
        neg_data = X[y == 0, idx]

        ax.hist([neg_data, pos_data], bins=20, label=['No sandwich', 'Has sandwich'], alpha=0.7)
        title = f'{feat["feature_name"]} (score={feat["score"]:.2f})'
        if is_leaky_feature(feat['feature_name']):
            title = f'[LEAK] {title}'
        ax.set_title(title, fontsize=9)
        ax.legend()

    plt.tight_layout()
    plt.savefig(output_dir / 'feature_distribution.png', dpi=150)
    print(f"\nFeature distribution plot saved to {output_dir}/feature_distribution.png")

    return feature_scores


def analyze_graph_complexity(data_list):
    """Analyze graph complexity metrics."""
    print("\n" + "="*80)
    print("GRAPH COMPLEXITY ANALYSIS")
    print("="*80)

    num_nodes_list = []
    num_edges_list = []
    density_list = []

    for data in data_list:
        num_tx = data['transaction'].x.shape[0] if 'transaction' in data.node_types else 0
        num_acc = sum(
            data[nt].x.shape[0]
            for nt in ['swap', 'wallet', 'token_account', 'mint']
            if nt in data.node_types
        )
        num_prog = data['program'].x.shape[0] if 'program' in data.node_types else 0
        total_nodes = num_tx + num_acc + num_prog

        total_edges = sum(data[et].edge_index.shape[1] for et in data.edge_types)

        # Graph density (edges / possible edges)
        max_edges = total_nodes * (total_nodes - 1) if total_nodes > 1 else 1
        density = total_edges / max_edges if max_edges > 0 else 0

        num_nodes_list.append(total_nodes)
        num_edges_list.append(total_edges)
        density_list.append(density)

    print(f"\nGraph size statistics:")
    print(f"  Nodes: mean={np.mean(num_nodes_list):.1f}, "
          f"std={np.std(num_nodes_list):.1f}, "
          f"min={np.min(num_nodes_list)}, "
          f"max={np.max(num_nodes_list)}")
    print(f"  Edges: mean={np.mean(num_edges_list):.1f}, "
          f"std={np.std(num_edges_list):.1f}, "
          f"min={np.min(num_edges_list)}, "
          f"max={np.max(num_edges_list)}")
    print(f"  Density: mean={np.mean(density_list):.4f}, "
          f"std={np.std(density_list):.4f}")

    return {
        'num_nodes': num_nodes_list,
        'num_edges': num_edges_list,
        'density': density_list
    }


def suggest_improvements(feature_scores, graph_labels, graph_complexity):
    """Suggest improvements based on analysis."""
    print("\n" + "="*80)
    print("SUGGESTIONS FOR IMPROVEMENT")
    print("="*80)

    suggestions = []

    # Check label leakage (features derived from node labels)
    leaky = [f for f in feature_scores if is_leaky_feature(f['feature_name'])]
    if leaky:
        suggestions.append({
            'issue': 'Label leakage in features',
            'description': 'Features derived from the node label (is_sandwich / role_*) '
                          'are present, e.g. ' +
                          ', '.join(f"{f['feature_name']}(score={f['score']:.2f})"
                                    for f in leaky[:3]) +
                          '. This makes nearly every model score 0.95-1.00.',
            'solutions': [
                '1. Rebuild the dataset without is_sandwich / role_* tx features',
                '2. Or drop these columns before training/evaluation',
                '3. Re-run this analysis to confirm separability drops'
            ]
        })

    # Check feature separability
    top_scores = [f['score'] for f in feature_scores[:5]]
    if np.mean(top_scores) > 2.0:
        suggestions.append({
            'issue': 'High feature separability',
            'description': 'Top features have very high separability scores (>2.0), '
                          'making the task too easy.',
            'solutions': [
                '1. Remove or mask the most discriminative features',
                '2. Add noise to features',
                '3. Collect more diverse/harder samples',
                '4. Create adversarial examples (hard negatives)'
            ]
        })

    # Check class imbalance
    graph_counter = Counter(graph_labels)
    if graph_counter[0] / graph_counter[1] > 10 or graph_counter[1] / graph_counter[0] > 10:
        suggestions.append({
            'issue': 'Severe class imbalance',
            'description': f'Imbalance ratio: 1:{graph_counter[0]/graph_counter[1]:.1f}',
            'solutions': [
                '1. Use stratified sampling',
                '2. Apply SMOTE or other oversampling',
                '3. Adjust class weights',
                '4. Use focal loss (already doing this)'
            ]
        })

    # Check dataset size
    if len(graph_labels) < 500:
        suggestions.append({
            'issue': 'Small dataset',
            'description': f'Only {len(graph_labels)} samples, may not be representative',
            'solutions': [
                '1. Collect more data',
                '2. Use cross-validation for robust evaluation',
                '3. Report confidence intervals',
                '4. Use data augmentation'
            ]
        })

    # Check graph complexity
    if np.std(graph_complexity['num_nodes']) < 2:
        suggestions.append({
            'issue': 'Low graph diversity',
            'description': 'Graphs have similar sizes, may lack diversity',
            'solutions': [
                '1. Collect graphs from different time periods',
                '2. Include graphs with varying transaction counts',
                '3. Sample from different validator behaviors'
            ]
        })

    # Print suggestions
    for i, sugg in enumerate(suggestions, 1):
        print(f"\n{i}. {sugg['issue']}")
        print(f"   {sugg['description']}")
        print("   Possible solutions:")
        for sol in sugg['solutions']:
            print(f"     {sol}")

    if not suggestions:
        print("\n✅ No obvious issues detected!")
        print("   The dataset appears well-balanced and diverse.")
        print("   Consider:")
        print("   1. Creating harder evaluation scenarios")
        print("   2. Testing on out-of-distribution data")
        print("   3. Analyzing failure cases")

    return suggestions


def main():
    parser = argparse.ArgumentParser(description='Analyze dataset difficulty')
    parser.add_argument('--dataset_dir', type=str, required=True)
    parser.add_argument('--output_dir', type=str, default='output/dataset_analysis')

    args = parser.parse_args()

    # Load dataset
    processed_dir = Path(args.dataset_dir) / 'processed'

    with open(processed_dir / 'split.json') as f:
        split = json.load(f)

    all_indices = split['train'] + split['test']
    all_data = [torch.load(processed_dir / f'data_{i}.pt', weights_only=False) for i in all_indices]

    print(f"\nLoaded {len(all_data)} graphs from {args.dataset_dir}")

    # Run analyses
    graph_labels, node_labels = analyze_class_distribution(all_data)
    feature_scores = analyze_feature_separability(all_data, args.output_dir)
    graph_complexity = analyze_graph_complexity(all_data)
    suggestions = suggest_improvements(feature_scores, graph_labels, graph_complexity)

    # Save summary
    summary = {
        'dataset_dir': args.dataset_dir,
        'num_graphs': len(all_data),
        'num_positive': sum(graph_labels),
        'num_negative': len(graph_labels) - sum(graph_labels),
        'imbalance_ratio': (len(graph_labels) - sum(graph_labels)) / sum(graph_labels),
        'top_feature_scores': [f['score'] for f in feature_scores[:10]],
        'top_features': [
            {'idx': f['feature_idx'], 'name': f['feature_name'], 'score': f['score']}
            for f in feature_scores[:10]
        ],
        'leaky_features': [f['feature_name'] for f in feature_scores
                           if is_leaky_feature(f['feature_name'])],
        'suggestions': [s['issue'] for s in suggestions]
    }


    print("summary", summary)
    # with open(Path(args.output_dir) / 'summary.json', 'w') as f:
    #     json.dump(summary, f, indent=2)

    print(f"\n{'='*80}")
    print(f"Analysis complete! Results saved to {args.output_dir}/")
    print(f"{'='*80}")


if __name__ == '__main__':
    main()
