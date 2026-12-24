"""
PyTorch Geometric Dataset for Sandwich Detection

This module provides a Dataset class for loading and converting
NetworkX graphs to PyG HeteroData for GNN training.
"""
import os
import pickle
from pathlib import Path
from typing import Optional, List, Callable
import json

import torch

# 延迟导入torch_geometric，避免初始化时的兼容性问题
try:
    from torch_geometric.data import Dataset, HeteroData
except AttributeError:
    # torch.jit兼容性问题的临时解决方案
    import torch.jit
    if not hasattr(torch.jit, 'script'):
        torch.jit.script = lambda x: x
    from torch_geometric.data import Dataset, HeteroData

from sandwich.graph_converter import GraphConverter
from log import setup_logger

logger = setup_logger(__name__)


class SandwichDataset(Dataset):
    """
    PyTorch Geometric Dataset for Sandwich Detection

    Loads NetworkX graphs from pickle files and converts them to HeteroData.
    """

    def __init__(
        self,
        root: str,
        graph_dir: str,
        transform: Optional[Callable] = None,
        pre_transform: Optional[Callable] = None,
        pre_filter: Optional[Callable] = None,
        force_reload: bool = False
    ):
        """
        Args:
            root: Root directory where processed data will be saved
            graph_dir: Directory containing NetworkX graph pickle files
            transform: Optional transform to apply on-the-fly
            pre_transform: Optional transform to apply before saving
            pre_filter: Optional filter to apply before saving
            force_reload: Whether to force reload and reprocess
        """
        self.graph_dir = Path(graph_dir)
        self.converter = GraphConverter()

        # Find all graph files
        self._graph_files = sorted(list(self.graph_dir.glob('slot_*.pkl')))
        logger.info(f"Found {len(self._graph_files)} graph files in {graph_dir}")

        super().__init__(root, transform, pre_transform, pre_filter)

        if force_reload:
            logger.info("Force reload enabled, reprocessing all graphs")
            self.process()

    @property
    def raw_file_names(self) -> List[str]:
        """Names of raw files (not used since we process from graph_dir)"""
        return []

    @property
    def processed_file_names(self) -> List[str]:
        """Names of processed files"""
        return [f'data_{i}.pt' for i in range(len(self._graph_files))]

    def download(self):
        """Download raw data (not needed, graphs already exist)"""
        pass

    def process(self):
        """Process raw NetworkX graphs to PyG HeteroData"""
        logger.info(f"Processing {len(self._graph_files)} graphs...")

        stats = {
            'total': len(self._graph_files),
            'processed': 0,
            'failed': 0,
            'with_sandwich': 0,
            'total_nodes': 0,
            'total_edges': 0
        }

        for idx, graph_file in enumerate(self._graph_files):
            try:
                # Load NetworkX graph
                with open(graph_file, 'rb') as f:
                    G = pickle.load(f)

                # Convert to PyG HeteroData
                data = self.converter.to_pyg_hetero(G)

                # Apply pre-filter
                if self.pre_filter is not None and not self.pre_filter(data):
                    logger.debug(f"Skipping {graph_file.name} (filtered)")
                    continue

                # Apply pre-transform
                if self.pre_transform is not None:
                    data = self.pre_transform(data)

                # Save processed data
                output_path = self.processed_paths[idx]
                torch.save(data, output_path)

                # Update stats
                stats['processed'] += 1
                if data.has_sandwich:
                    stats['with_sandwich'] += 1
                stats['total_nodes'] += data.num_nodes
                stats['total_edges'] += data.num_edges

                if (idx + 1) % 10 == 0:
                    logger.info(f"Processed {idx + 1}/{len(self._graph_files)} graphs")

            except Exception as e:
                logger.error(f"Failed to process {graph_file.name}: {e}")
                stats['failed'] += 1
                continue

        # Save processing stats
        stats_file = Path(self.processed_dir) / 'processing_stats.json'
        with open(stats_file, 'w') as f:
            json.dump(stats, f, indent=2)

        logger.info(f"\nProcessing complete:")
        logger.info(f"  Processed: {stats['processed']}/{stats['total']}")
        logger.info(f"  Failed: {stats['failed']}")
        logger.info(f"  With sandwich: {stats['with_sandwich']}")
        logger.info(f"  Avg nodes: {stats['total_nodes']/stats['processed']:.1f}")
        logger.info(f"  Avg edges: {stats['total_edges']/stats['processed']:.1f}")

    def len(self) -> int:
        """Number of graphs in dataset"""
        return len(self.processed_file_names)

    def get(self, idx: int) -> HeteroData:
        """Load a single graph by index"""
        data = torch.load(self.processed_paths[idx])
        return data

    def get_slot(self, slot: int) -> Optional[HeteroData]:
        """Load graph by slot number"""
        for idx, graph_file in enumerate(self._graph_files):
            if f'slot_{slot}' in graph_file.name:
                return self.get(idx)
        return None

    def get_statistics(self) -> dict:
        """Get dataset statistics"""
        stats = {
            'total_graphs': len(self),
            'with_sandwich': 0,
            'without_sandwich': 0,
            'node_counts': {},
            'edge_counts': {},
            'label_distribution': {0: 0, 1: 0, 2: 0, 3: 0}  # normal, frontrun, victim, backrun
        }

        for idx in range(len(self)):
            data = self.get(idx)

            # Graph-level labels
            if data.y.item() == 1:
                stats['with_sandwich'] += 1
            else:
                stats['without_sandwich'] += 1

            # Node counts by type
            for node_type in data.node_types:
                num_nodes = data[node_type].num_nodes
                stats['node_counts'][node_type] = stats['node_counts'].get(node_type, 0) + num_nodes

            # Edge counts by type
            for edge_type in data.edge_types:
                num_edges = data[edge_type].edge_index.shape[1]
                edge_name = f"{edge_type[0]}_{edge_type[1]}_{edge_type[2]}"
                stats['edge_counts'][edge_name] = stats['edge_counts'].get(edge_name, 0) + num_edges

            # Transaction node labels
            if 'transaction' in data.node_types:
                for label in data['transaction'].y:
                    stats['label_distribution'][label.item()] += 1

        return stats

    def print_statistics(self):
        """Print dataset statistics"""
        stats = self.get_statistics()

        print("\n" + "="*70)
        print("DATASET STATISTICS")
        print("="*70)

        print(f"\nGraphs:")
        print(f"  Total: {stats['total_graphs']}")
        print(f"  With sandwich: {stats['with_sandwich']} ({stats['with_sandwich']/stats['total_graphs']*100:.1f}%)")
        print(f"  Without sandwich: {stats['without_sandwich']} ({stats['without_sandwich']/stats['total_graphs']*100:.1f}%)")

        print(f"\nNode counts (total across all graphs):")
        for node_type, count in sorted(stats['node_counts'].items(), key=lambda x: x[1], reverse=True):
            avg = count / stats['total_graphs']
            print(f"  {node_type}: {count} (avg {avg:.1f} per graph)")

        print(f"\nEdge counts (total across all graphs):")
        for edge_type, count in sorted(stats['edge_counts'].items(), key=lambda x: x[1], reverse=True)[:10]:
            avg = count / stats['total_graphs']
            print(f"  {edge_type}: {count} (avg {avg:.1f} per graph)")

        print(f"\nTransaction labels:")
        label_names = ['normal', 'frontrun', 'victim', 'backrun']
        total_txs = sum(stats['label_distribution'].values())
        for label, count in stats['label_distribution'].items():
            pct = count / total_txs * 100 if total_txs > 0 else 0
            print(f"  {label_names[label]}: {count} ({pct:.2f}%)")

        print("="*70 + "\n")


def split_dataset(
    dataset: SandwichDataset,
    train_ratio: float = 0.7,
    val_ratio: float = 0.15,
    test_ratio: float = 0.15,
    random_seed: int = 42
) -> tuple:
    """
    Split dataset into train/val/test sets

    Args:
        dataset: SandwichDataset to split
        train_ratio: Ratio for training set
        val_ratio: Ratio for validation set
        test_ratio: Ratio for test set
        random_seed: Random seed for reproducibility

    Returns:
        (train_indices, val_indices, test_indices)
    """
    assert abs(train_ratio + val_ratio + test_ratio - 1.0) < 1e-6, \
        "Ratios must sum to 1.0"

    # Get all indices
    num_graphs = len(dataset)
    indices = list(range(num_graphs))

    # Shuffle with seed
    import random
    random.seed(random_seed)
    random.shuffle(indices)

    # Split
    train_size = int(num_graphs * train_ratio)
    val_size = int(num_graphs * val_ratio)

    train_indices = indices[:train_size]
    val_indices = indices[train_size:train_size + val_size]
    test_indices = indices[train_size + val_size:]

    logger.info(f"Dataset split:")
    logger.info(f"  Train: {len(train_indices)} graphs ({len(train_indices)/num_graphs*100:.1f}%)")
    logger.info(f"  Val: {len(val_indices)} graphs ({len(val_indices)/num_graphs*100:.1f}%)")
    logger.info(f"  Test: {len(test_indices)} graphs ({len(test_indices)/num_graphs*100:.1f}%)")

    return train_indices, val_indices, test_indices
