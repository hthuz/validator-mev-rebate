"""
Batch processor for processing multiple slots and generating dataset

This module handles:
1. Batch processing of multiple slots
2. Label integration from ClickHouse
3. Graph saving and loading
4. Dataset generation for GNN training
"""
import pickle
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple
import json
from datetime import datetime
import networkx as nx

from sandwich.slot_graph_builder import SlotGraphBuilder
from sandwich.label_manager import LabelManager
from log import setup_logger

logger = setup_logger(__name__)


class BatchProcessor:
    """Batch process multiple slots with label integration"""

    def __init__(self, output_dir: str = "output/graphs"):
        """
        Initialize batch processor

        Args:
            output_dir: Directory to save processed graphs
        """
        self.builder = SlotGraphBuilder()
        self.label_manager = LabelManager()
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

        logger.info(f"Initialized BatchProcessor with output_dir: {self.output_dir}")

    def process_slot(
        self,
        slot: int,
        include_instructions: bool = True,
        load_labels: bool = True
    ) -> Optional[Tuple[nx.MultiDiGraph, List[Dict[str, Any]]]]:
        """
        Process a single slot: merge transactions and apply labels

        Args:
            slot: Slot number
            include_instructions: Whether to include instruction/program nodes
            load_labels: Whether to load and apply labels from ClickHouse

        Returns:
            Tuple of (graph, labels) or None if failed
        """
        try:
            # Load labels first (if requested)
            labels = []
            keep_signatures = None
            if load_labels:
                labels = self.label_manager.get_sandwich_labels(slot)
                # Keep labeled transactions even if they would be filtered
                if labels:
                    keep_signatures = {label['signature'] for label in labels}

            # Merge transactions
            logger.info(f"Processing slot {slot}...")

            # Load transactions manually to pass keep_signatures
            from sandwich.data_loader import TransactionDataLoader
            loader = TransactionDataLoader()
            filename = f"block_{slot}.parquet"
            transactions = loader.load_transactions(filename)

            graph = self.builder.merge_transactions(
                transactions,
                slot=slot,
                include_instructions=include_instructions,
                keep_signatures=keep_signatures
            )

            if graph.number_of_nodes() == 0:
                logger.warning(f"Slot {slot}: empty graph (all transactions filtered)")
                return None

            # Apply labels
            if load_labels and labels:
                self.label_manager.apply_labels_to_graph(graph, labels)

            return graph, labels

        except FileNotFoundError:
            logger.warning(f"Slot {slot}: data file not found, skipping")
            return None
        except Exception as e:
            logger.error(f"Slot {slot}: error during processing - {e}")
            return None

    def process_slot_range(
        self,
        start_slot: int,
        end_slot: int,
        include_instructions: bool = True,
        load_labels: bool = True,
        save_graphs: bool = True,
        save_format: str = 'pickle'
    ) -> Dict[str, Any]:
        """
        Process a range of slots

        Args:
            start_slot: Starting slot (inclusive)
            end_slot: Ending slot (exclusive)
            include_instructions: Whether to include instruction nodes
            load_labels: Whether to load labels
            save_graphs: Whether to save processed graphs
            save_format: 'pickle' or 'json' (pickle recommended for large graphs)

        Returns:
            Summary statistics
        """
        logger.info("="*70)
        logger.info(f"BATCH PROCESSING: slots {start_slot} to {end_slot-1}")
        logger.info("="*70)

        stats = {
            'start_slot': start_slot,
            'end_slot': end_slot,
            'total_slots': end_slot - start_slot,
            'processed': 0,
            'skipped': 0,
            'with_sandwich': 0,
            'total_nodes': 0,
            'total_edges': 0,
            'total_sandwich_txs': 0,
            'start_time': datetime.now().isoformat(),
            'slot_details': []
        }

        for slot in range(start_slot, end_slot):
            result = self.process_slot(slot, include_instructions, load_labels)

            if result is None:
                stats['skipped'] += 1
                continue

            graph, labels = result
            stats['processed'] += 1

            # Update statistics
            has_sandwich = graph.graph.get('has_sandwich', False)
            if has_sandwich:
                stats['with_sandwich'] += 1

            num_sandwich_txs = graph.graph.get('num_sandwich_txs', 0)
            stats['total_nodes'] += graph.number_of_nodes()
            stats['total_edges'] += graph.number_of_edges()
            stats['total_sandwich_txs'] += num_sandwich_txs

            # Slot detail
            slot_detail = {
                'slot': slot,
                'num_nodes': graph.number_of_nodes(),
                'num_edges': graph.number_of_edges(),
                'num_transactions': graph.graph.get('num_transactions_valid', 0),
                'has_sandwich': has_sandwich,
                'num_sandwich_txs': num_sandwich_txs
            }
            stats['slot_details'].append(slot_detail)

            # Save graph
            if save_graphs:
                self._save_graph(graph, slot, save_format)

            # Progress log
            if stats['processed'] % 10 == 0:
                logger.info(
                    f"Progress: {stats['processed']}/{stats['total_slots']} slots, "
                    f"{stats['with_sandwich']} with sandwich"
                )

            # Free memory
            del graph
            del labels

        stats['end_time'] = datetime.now().isoformat()

        logger.info("\n" + "="*70)
        logger.info("BATCH PROCESSING COMPLETE")
        logger.info("="*70)
        logger.info(f"Processed: {stats['processed']}/{stats['total_slots']}")
        logger.info(f"Skipped: {stats['skipped']}")
        logger.info(f"With sandwich: {stats['with_sandwich']}")
        logger.info(f"Total nodes: {stats['total_nodes']}")
        logger.info(f"Total edges: {stats['total_edges']}")
        logger.info(f"Total sandwich txs: {stats['total_sandwich_txs']}")
        logger.info("="*70 + "\n")

        # Save summary
        self._save_summary(stats)

        return stats

    def process_available_slots(
        self,
        max_slots: int = 100,
        start_from: int = 345600000,
        **kwargs
    ) -> Dict[str, Any]:
        """
        Process available slots up to max_slots

        Args:
            max_slots: Maximum number of slots to process
            start_from: Starting slot number
            **kwargs: Additional arguments passed to process_slot_range

        Returns:
            Summary statistics
        """
        from sandwich.data_loader import TransactionDataLoader

        loader = TransactionDataLoader()
        data_path = loader.data_path

        # Find available slot files
        available_slots = []
        for parquet_file in sorted(data_path.glob("block_*.parquet")):
            try:
                slot_num = int(parquet_file.stem.split('_')[1])
                if slot_num >= start_from:
                    available_slots.append(slot_num)
            except (ValueError, IndexError):
                continue

        available_slots.sort()
        available_slots = available_slots[:max_slots]

        if not available_slots:
            logger.error(f"No available slots found starting from {start_from}")
            return {}

        logger.info(f"Found {len(available_slots)} available slots")
        logger.info(f"Range: {available_slots[0]} to {available_slots[-1]}")

        # Process as ranges (more efficient for logging)
        # But process individually to handle missing slots
        stats = {
            'start_slot': available_slots[0],
            'end_slot': available_slots[-1] + 1,
            'total_slots': len(available_slots),
            'processed': 0,
            'skipped': 0,
            'with_sandwich': 0,
            'total_nodes': 0,
            'total_edges': 0,
            'total_sandwich_txs': 0,
            'start_time': datetime.now().isoformat(),
            'slot_details': []
        }

        for i, slot in enumerate(available_slots):
            result = self.process_slot(
                slot,
                include_instructions=kwargs.get('include_instructions', True),
                load_labels=kwargs.get('load_labels', True)
            )

            if result is None:
                stats['skipped'] += 1
                continue

            graph, labels = result
            stats['processed'] += 1

            # Update statistics
            has_sandwich = graph.graph.get('has_sandwich', False)
            if has_sandwich:
                stats['with_sandwich'] += 1

            num_sandwich_txs = graph.graph.get('num_sandwich_txs', 0)
            stats['total_nodes'] += graph.number_of_nodes()
            stats['total_edges'] += graph.number_of_edges()
            stats['total_sandwich_txs'] += num_sandwich_txs

            # Slot detail
            slot_detail = {
                'slot': slot,
                'num_nodes': graph.number_of_nodes(),
                'num_edges': graph.number_of_edges(),
                'num_transactions': graph.graph.get('num_transactions_valid', 0),
                'has_sandwich': has_sandwich,
                'num_sandwich_txs': num_sandwich_txs
            }
            stats['slot_details'].append(slot_detail)

            # Save graph
            if kwargs.get('save_graphs', True):
                self._save_graph(graph, slot, kwargs.get('save_format', 'pickle'))

            # Progress log
            if (i + 1) % 10 == 0:
                logger.info(
                    f"Progress: {i+1}/{len(available_slots)} slots, "
                    f"{stats['with_sandwich']} with sandwich"
                )

            # Free memory
            del graph
            del labels

        stats['end_time'] = datetime.now().isoformat()

        self._print_summary(stats)
        self._save_summary(stats)

        return stats

    def _save_graph(self, graph: nx.MultiDiGraph, slot: int, format: str = 'pickle') -> None:
        """Save graph to disk"""
        if format == 'pickle':
            filepath = self.output_dir / f"slot_{slot}.pkl"
            with open(filepath, 'wb') as f:
                pickle.dump(graph, f, protocol=pickle.HIGHEST_PROTOCOL)
        elif format == 'json':
            filepath = self.output_dir / f"slot_{slot}.json"
            # Convert graph to JSON-serializable format
            graph_data = nx.node_link_data(graph)
            with open(filepath, 'w') as f:
                json.dump(graph_data, f)
        else:
            logger.error(f"Unknown save format: {format}")
            return

        logger.debug(f"Saved graph to: {filepath}")

    def load_graph(self, slot: int, format: str = 'pickle') -> Optional[nx.MultiDiGraph]:
        """Load graph from disk"""
        if format == 'pickle':
            filepath = self.output_dir / f"slot_{slot}.pkl"
            if not filepath.exists():
                logger.error(f"Graph file not found: {filepath}")
                return None

            with open(filepath, 'rb') as f:
                graph = pickle.load(f)
                return graph
        elif format == 'json':
            filepath = self.output_dir / f"slot_{slot}.json"
            if not filepath.exists():
                logger.error(f"Graph file not found: {filepath}")
                return None

            with open(filepath, 'r') as f:
                graph_data = json.load(f)
                graph = nx.node_link_graph(graph_data)
                return graph
        else:
            logger.error(f"Unknown load format: {format}")
            return None

    def _save_summary(self, stats: Dict[str, Any]) -> None:
        """Save processing summary"""
        summary_file = self.output_dir / "processing_summary.json"
        with open(summary_file, 'w') as f:
            json.dump(stats, f, indent=2)
        logger.info(f"Saved summary to: {summary_file}")

    def _print_summary(self, stats: Dict[str, Any]) -> None:
        """Print processing summary"""
        logger.info("\n" + "="*70)
        logger.info("BATCH PROCESSING COMPLETE")
        logger.info("="*70)
        logger.info(f"Processed: {stats['processed']}/{stats['total_slots']}")
        logger.info(f"Skipped: {stats['skipped']}")
        logger.info(f"With sandwich: {stats['with_sandwich']}")
        logger.info(f"Total nodes: {stats['total_nodes']}")
        logger.info(f"Total edges: {stats['total_edges']}")
        logger.info(f"Total sandwich txs: {stats['total_sandwich_txs']}")

        if stats['processed'] > 0:
            logger.info(f"\nAverages:")
            logger.info(f"  Nodes per slot: {stats['total_nodes'] / stats['processed']:.1f}")
            logger.info(f"  Edges per slot: {stats['total_edges'] / stats['processed']:.1f}")
            logger.info(f"  Sandwich rate: {stats['with_sandwich'] / stats['processed'] * 100:.1f}%")

        logger.info("="*70 + "\n")

    def get_dataset_summary(self) -> Dict[str, Any]:
        """Get summary of saved dataset"""
        graph_files = list(self.output_dir.glob("slot_*.pkl"))

        if not graph_files:
            logger.warning("No saved graphs found")
            return {'total_graphs': 0}

        summary = {
            'total_graphs': len(graph_files),
            'slots': [],
            'with_sandwich': 0,
            'total_nodes': 0,
            'total_edges': 0
        }

        for filepath in graph_files:
            try:
                slot = int(filepath.stem.split('_')[1])
                summary['slots'].append(slot)

                # Quick check without loading full graph
                with open(filepath, 'rb') as f:
                    graph = pickle.load(f)
                    if graph.graph.get('has_sandwich', False):
                        summary['with_sandwich'] += 1
                    summary['total_nodes'] += graph.number_of_nodes()
                    summary['total_edges'] += graph.number_of_edges()
                    del graph
            except Exception as e:
                logger.warning(f"Error reading {filepath}: {e}")

        summary['slots'].sort()
        return summary
