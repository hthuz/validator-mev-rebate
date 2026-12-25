"""
Batch processor for processing multiple slots and generating dataset

This module handles:
1. Batch processing of multiple slots
2. Label integration from ClickHouse
3. Graph saving and loading
4. Dataset generation for GNN training
"""
import os
import pickle
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple
import json
from datetime import datetime
import networkx as nx

from sandwich.slot_graph_builder import SlotGraphBuilder
from sandwich.label_manager import LabelManager
from log import setup_logger

logger = setup_logger(__name__)

# Default cap on worker processes: one per core, but bounded to keep memory sane
DEFAULT_MAX_WORKERS = 8


def _slot_detail(slot: int, graph: nx.MultiDiGraph) -> Dict[str, Any]:
    """Build the per-slot statistics entry recorded for the batch summary"""
    return {
        'slot': slot,
        'num_nodes': graph.number_of_nodes(),
        'num_edges': graph.number_of_edges(),
        'num_transactions': graph.graph.get('num_transactions_valid', 0),
        'has_sandwich': graph.graph.get('has_sandwich', False),
        'num_sandwich_txs': graph.graph.get('num_sandwich_txs', 0)
    }


# ---------------------------------------------------------------------------
# Worker-process state (set once per process by _init_worker)
# ---------------------------------------------------------------------------
_worker_processor: Optional['BatchProcessor'] = None
_worker_options: Dict[str, Any] = {}


def _init_worker(
    output_dir: str,
    include_instructions: bool,
    load_labels: bool,
    save_graphs: bool,
    save_format: str
) -> None:
    """Create a BatchProcessor inside each worker process"""
    global _worker_processor, _worker_options
    _worker_processor = BatchProcessor(output_dir=output_dir)
    _worker_options = {
        'include_instructions': include_instructions,
        'load_labels': load_labels,
        'save_graphs': save_graphs,
        'save_format': save_format
    }


def _process_slot_worker(slot: int) -> Dict[str, Any]:
    """Process one slot in a worker process and return its statistics entry"""
    processor = _worker_processor
    options = _worker_options

    result = processor.process_slot(
        slot,
        include_instructions=options['include_instructions'],
        load_labels=options['load_labels']
    )

    if result is None:
        return {'slot': slot, 'skipped': True}

    graph, _ = result
    detail = _slot_detail(slot, graph)

    if options['save_graphs']:
        processor._save_graph(graph, slot, options['save_format'])

    return detail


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
        self.default_workers = max(1, min(os.cpu_count() or 1, DEFAULT_MAX_WORKERS))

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
        save_format: str = 'pickle',
        workers: Optional[int] = None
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
            workers: Number of parallel worker processes (default: auto, 1 = sequential)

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

        self._run_slots(
            stats,
            slots=range(start_slot, end_slot),
            include_instructions=include_instructions,
            load_labels=load_labels,
            save_graphs=save_graphs,
            save_format=save_format,
            workers=workers
        )

        stats['end_time'] = datetime.now().isoformat()

        self._print_summary(stats)
        self._save_summary(stats)

        return stats

    def _run_slots(
        self,
        stats: Dict[str, Any],
        slots: Any,
        include_instructions: bool,
        load_labels: bool,
        save_graphs: bool,
        save_format: str,
        workers: Optional[int] = None
    ) -> None:
        """Process the given slots sequentially or with a process pool.

        Slots are independent, so each one is handled entirely by a worker
        (load, build graph, apply labels, save) and only a small statistics
        dict is returned to the parent process.
        """
        slots = list(slots)
        total = len(slots)
        if total == 0:
            return

        workers = workers if workers is not None else self.default_workers
        workers = max(1, min(workers, total))

        def accumulate(detail: Dict[str, Any]) -> None:
            done = stats['processed'] + stats['skipped'] + 1

            if detail.get('skipped'):
                stats['skipped'] += 1
            else:
                stats['processed'] += 1
                if detail['has_sandwich']:
                    stats['with_sandwich'] += 1
                stats['total_nodes'] += detail['num_nodes']
                stats['total_edges'] += detail['num_edges']
                stats['total_sandwich_txs'] += detail['num_sandwich_txs']
                stats['slot_details'].append(detail)

            if done % 10 == 0 or done == total:
                logger.info(
                    f"Progress: {done}/{total} slots, "
                    f"{stats['with_sandwich']} with sandwich"
                )

        if workers == 1:
            for slot in slots:
                result = self.process_slot(slot, include_instructions, load_labels)
                if result is None:
                    accumulate({'slot': slot, 'skipped': True})
                    continue

                graph, _ = result
                detail = _slot_detail(slot, graph)
                if save_graphs:
                    self._save_graph(graph, slot, save_format)
                accumulate(detail)
                del graph
            return

        logger.info(f"Using {workers} worker processes")
        executor = ProcessPoolExecutor(
            max_workers=workers,
            initializer=_init_worker,
            initargs=(str(self.output_dir), include_instructions, load_labels,
                      save_graphs, save_format)
        )
        try:
            futures = {executor.submit(_process_slot_worker, slot): slot for slot in slots}
            for future in as_completed(futures):
                slot = futures[future]
                try:
                    detail = future.result()
                except Exception as e:
                    logger.error(f"Slot {slot}: worker failed - {e}")
                    detail = {'slot': slot, 'skipped': True}
                accumulate(detail)
        except KeyboardInterrupt:
            logger.warning("Interrupted, cancelling pending slots...")
            executor.shutdown(wait=False, cancel_futures=True)
            raise
        else:
            executor.shutdown(wait=True)

        # Deterministic ordering regardless of completion order
        stats['slot_details'].sort(key=lambda d: d['slot'])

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

        self._run_slots(
            stats,
            slots=available_slots,
            include_instructions=kwargs.get('include_instructions', True),
            load_labels=kwargs.get('load_labels', True),
            save_graphs=kwargs.get('save_graphs', True),
            save_format=kwargs.get('save_format', 'pickle'),
            workers=kwargs.get('workers')
        )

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
