"""
Negative sampling for balanced dataset creation.

Current issue:
- 15 positive samples : 80 negative samples (1:5.3 ratio)
- Too many negative samples, model biased towards majority class
- Many negative samples might be "easy negatives"

Solutions:
1. Undersample negatives (e.g., keep 1:2 or 1:3 ratio)
2. Hard negative mining (keep negatives similar to positives)
3. Create multiple balanced subsets for ensemble training
"""

import json
import random
import shutil
from pathlib import Path
import argparse


def load_split_indices(dataset_dir):
    """Load train/test split indices."""
    dataset_dir = Path(dataset_dir)
    split = {}

    for split_name in ['train', 'test']:
        with open(dataset_dir / f'{split_name}_indices.txt') as f:
            split[split_name] = [int(line.strip()) for line in f if line.strip()]

    return split


def load_graph_labels(dataset_dir, indices):
    """
    Load has_sandwich labels for given indices.

    Returns:
        dict: {index: has_sandwich (bool)}
    """
    import torch

    labels = {}
    processed_dir = Path(dataset_dir) / 'processed'

    for idx in indices:
        try:
            data = torch.load(processed_dir / f'data_{idx}.pt', weights_only=False)
            labels[idx] = data.has_sandwich
        except Exception as e:
            print(f"Warning: Failed to load data_{idx}.pt: {e}")

    return labels


def undersample_negatives(positive_indices, negative_indices, ratio=2.0, seed=42):
    """
    Undersample negative samples to achieve target ratio.

    Args:
        positive_indices: List of positive sample indices
        negative_indices: List of negative sample indices
        ratio: Negative:Positive ratio (default: 2.0 for 1:2)
        seed: Random seed

    Returns:
        sampled_negative_indices: List of sampled negative indices
    """
    random.seed(seed)

    num_positives = len(positive_indices)

    # Handle edge case: no positives
    if num_positives == 0:
        # Keep all negatives if no positives (avoid empty split)
        print(f"Warning: No positive samples, keeping all {len(negative_indices)} negatives")
        return negative_indices

    num_negatives_target = int(num_positives * ratio)

    if num_negatives_target >= len(negative_indices):
        print(f"Warning: Requested {num_negatives_target} negatives, but only {len(negative_indices)} available")
        return negative_indices

    # Random sampling
    sampled = random.sample(negative_indices, num_negatives_target)

    print(f"Undersampled negatives: {len(negative_indices)} → {len(sampled)}")
    print(f"Final ratio: {len(positive_indices)}:{len(sampled)} (1:{ratio:.1f})")

    return sampled


def create_balanced_dataset(dataset_dir, output_dir, ratio=2.0, seed=42):
    """
    Create a balanced dataset with negative undersampling.

    Args:
        dataset_dir: Original dataset directory
        output_dir: Output directory for balanced dataset
        ratio: Negative:Positive ratio
        seed: Random seed
    """
    dataset_dir = Path(dataset_dir)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    # Load original split
    split = load_split_indices(dataset_dir)

    print("Original split:")
    print(f"  Train: {len(split['train'])}")
    print(f"  Test: {len(split['test'])}")
    print()

    # Load labels for each split
    new_split = {}

    for split_name in ['train', 'test']:
        indices = split[split_name]
        labels = load_graph_labels(dataset_dir, indices)

        # Separate positive and negative
        positives = [idx for idx, label in labels.items() if label]
        negatives = [idx for idx, label in labels.items() if not label]

        print(f"{split_name.capitalize()} set:")
        print(f"  Positives: {len(positives)}")
        print(f"  Negatives (original): {len(negatives)}")

        # Undersample negatives
        sampled_negatives = undersample_negatives(positives, negatives, ratio=ratio, seed=seed)

        # Combine
        new_indices = positives + sampled_negatives
        random.shuffle(new_indices)

        new_split[split_name] = new_indices

        print(f"  Negatives (sampled): {len(sampled_negatives)}")
        print(f"  Total: {len(new_indices)}")
        print()

    # Copy processed files to new location
    print("Copying dataset files...")
    output_processed = output_dir / 'processed'
    output_processed.mkdir(parents=True, exist_ok=True)

    # Copy all data files referenced in new split
    all_indices = set(new_split['train'] + new_split['test'])
    for idx in all_indices:
        src = dataset_dir / 'processed' / f'data_{idx}.pt'
        dst = output_processed / f'data_{idx}.pt'
        if src.exists():
            shutil.copy2(src, dst)

    # Save new split
    with open(output_processed / 'split.json', 'w') as f:
        json.dump(new_split, f, indent=2)

    print(f"Balanced dataset created at: {output_dir}")
    print()
    print("New split summary:")
    print(f"  Train: {len(new_split['train'])} samples")
    print(f"  Test: {len(new_split['test'])} samples")
    print(f"  Total: {len(all_indices)} samples")


def main():
    parser = argparse.ArgumentParser(description='Create balanced dataset with negative undersampling')
    parser.add_argument('--dataset_dir', type=str, default='output/pyg_dataset',
                       help='Original dataset directory')
    parser.add_argument('--output_dir', type=str, default='output/pyg_dataset_balanced',
                       help='Output directory for balanced dataset')
    parser.add_argument('--ratio', type=float, default=2.0,
                       help='Negative:Positive ratio (default: 2.0 for 1:2)')
    parser.add_argument('--seed', type=int, default=42,
                       help='Random seed')

    args = parser.parse_args()

    create_balanced_dataset(
        args.dataset_dir,
        args.output_dir,
        ratio=args.ratio,
        seed=args.seed
    )


if __name__ == '__main__':
    main()
