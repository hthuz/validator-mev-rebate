# Sandwich Attack Detection Module

GNN-based sandwich attack detection for Solana transactions.

## Overview

This module provides tools to:
1. Load transaction data from parquet files
2. Parse token transfer instructions (transfer & transferChecked)
3. Build graph representations of transactions
4. Visualize transaction graphs

## Project Structure

```
sandwich/
├── __init__.py              # Module initialization
├── data_loader.py           # Load data from parquet files
├── transaction_parser.py    # Parse token transfers
├── graph_builder.py         # Build transaction graphs
├── visualizer.py            # Visualize graphs
├── docx/                    # Documentation
│   └── design_doc.md        # Detailed design document
├── scripts/                 # Executable scripts
│   ├── demo.py              # Simple demo
│   └── test_pipeline.py     # Full pipeline test
└── tests/                   # Test files
    └── output/              # Generated visualizations
```

## Quick Start

### Demo with temp.json

Run the demo script to see the complete pipeline:

```bash
python sandwich/scripts/demo.py
```

This will:
- Load the reference transaction from `ref/temp.json`
- Parse 3 token transfers (transfer & transferChecked)
- Build a graph with 9 nodes and 10 edges
- Save visualization to `sandwich/tests/output/demo_graph.png`

### Test with Parquet Data

Run the full test suite:

```bash
python sandwich/scripts/test_pipeline.py
```

This tests both temp.json and parquet file loading.

## Usage

### 1. Load Transaction Data

```python
from sandwich.data_loader import TransactionDataLoader

# Initialize loader (reads from SANDWICH_BLOCK_PATH in .env)
loader = TransactionDataLoader()

# Load all transactions from a parquet file
transactions = loader.load_transactions('block_346464000.parquet')

# Or load from custom path
loader = TransactionDataLoader('/path/to/data')
```

### 2. Parse Token Transfers

```python
from sandwich.transaction_parser import TransactionParser

parser = TransactionParser()

# Parse a single transaction
parsed_tx = parser.parse_transaction(transaction)

print(f"Signature: {parsed_tx['signature']}")
print(f"Transfers: {parsed_tx['num_transfers']}")

# Access transfer details
for transfer in parsed_tx['transfers']:
    print(f"{transfer.source} → {transfer.destination}")
    print(f"  Amount: {transfer.amount}, Mint: {transfer.mint}")
```

### 3. Build Transaction Graph

```python
from sandwich.graph_builder import TransactionGraphBuilder

builder = TransactionGraphBuilder()

# Build graph from parsed transaction
graph = builder.build_graph(parsed_tx)

# Get statistics
stats = builder.get_node_statistics(graph)
print(f"Nodes: {stats['total_nodes']}")
print(f"Edges: {stats['total_edges']}")
print(f"Node types: {stats['node_types']}")

# Get transfer summary
transfers = builder.get_transfer_summary(graph)
```

### 4. Visualize Graph

```python
from sandwich.visualizer import GraphVisualizer

visualizer = GraphVisualizer()

# Print text summary
visualizer.print_graph_summary(graph)

# Save visualization
visualizer.visualize(
    graph,
    output_path='output/graph.png',
    layout='hierarchical'  # or 'spring', 'circular'
)
```

## Graph Structure

### Node Types

- **wallet**: Signer or authority addresses (red)
- **token_account**: SPL token accounts (teal)
- **mint**: Token mint addresses (yellow)
- **program**: Program addresses (light green)

### Edge Types

- **transfer**: Token transfers between accounts (red)
- **own**: Ownership/authority relationships (green)
- **has_mint**: Token account to mint association (orange)

## Configuration

Add to `.env`:

```bash
# Path to directory containing parquet files
SANDWICH_BLOCK_PATH=/path/to/data
```

## PyTorch Geometric Conversion (Phase 3 - ✅ Completed)

### Overview

Converted NetworkX graphs to PyTorch Geometric HeteroData format for GNN training. Implemented comprehensive node and edge feature extraction.

### Dataset Statistics

```
Converted graphs: 95/99 (96%)
Slots with sandwich: 15 (15.8%)

Total nodes: 99,613
  - transaction: 14,920 (8-dim features)
  - wallet: 31,390 (6-dim features)
  - token_account: 43,887 (4-dim features)
  - program: 3,526 (5-dim features)
  - mint: 5,890 (3-dim features)

Total edges: 204,708 (10 edge types)
  - transfer edges have 4-dim features
  - sol_transfer edges have 3-dim features
  - invoke edges have 2-dim features

Dataset size: 7.1MB
Split: Train(66) / Val(14) / Test(15)
```

### Quick Start

```python
import torch

# Load a PyG graph
data = torch.load('output/pyg_dataset/processed/data_0.pt')

print(f'Nodes: {data.num_nodes}, Edges: {data.num_edges}')
print(f'Node types: {data.node_types}')
print(f'Graph label: {data.y.item()}')  # 0=no sandwich, 1=has sandwich

# Access node features
tx_features = data['transaction'].x  # shape: [num_tx, 8]
tx_labels = data['transaction'].y    # shape: [num_tx], 0=normal, 1=frontrun, 2=victim, 3=backrun

# Access edges
edge_index = data['token_account', 'transfer', 'token_account'].edge_index
edge_attr = data['token_account', 'transfer', 'token_account'].edge_attr
```

### Command Line

```bash
# Convert NetworkX graphs to PyG format
uv run python sandwich/scripts/convert_to_pyg_simple.py \
    --graph-dir output/graphs_100_with_instructions \
    --output output/pyg_dataset
```

### Documentation

- Full guide: `docx/phase3_complete.md`
- Converter code: `graph_converter.py`

## Batch Processing & Label Integration (Phase 2 - ✅ Completed)

### Overview

Integrated sandwich attack labels from ClickHouse and batch processed 100 slots to generate a labeled dataset for GNN training.

### Dataset Statistics

```
Processed slots: 99/100 (99%)
Slots with sandwich: 16 (16.2%)
Total sandwich transactions: 108
  - Frontrun: ~27
  - Victim: ~54
  - Backrun: ~27

Total nodes: 104,275
Total edges: 223,046
Dataset size: 29MB
Average per slot: 1,053 nodes, 2,253 edges
```

### Quick Start

```python
from sandwich.batch_processor import BatchProcessor

# Process multiple slots
processor = BatchProcessor(output_dir='output/graphs')
stats = processor.process_available_slots(max_slots=10, start_from=345600000)

# Load saved graph
graph = processor.load_graph(slot=345600013)

# Check labels
print(f"Has sandwich: {graph.graph['has_sandwich']}")
print(f"Sandwich txs: {graph.graph['num_sandwich_txs']}")
print(f"Role counts: {graph.graph['sandwich_role_counts']}")
```

### Command Line

```bash
# Process 100 slots
python sandwich/scripts/batch_process.py --max-slots 100

# Test labels
python sandwich/scripts/batch_process.py --max-slots 5 --test-labels

# Process with instructions (slower but more complete)
python sandwich/scripts/batch_process.py --max-slots 10 --include-instructions
```

### Documentation

- Full guide: `docx/phase2_summary.md`
- Dataset info: `docx/phase2_complete.md`
- Batch script: `scripts/batch_process.py`

## Slot-Level Graph Merging (Phase 1 - ✅ Completed)

### Overview

Multiple transactions within a slot can now be merged into a unified heterogeneous graph. This enables:
- Cross-transaction pattern detection
- Entity-level feature aggregation
- Temporal analysis within slots

### Quick Start

```python
from sandwich.slot_graph_builder import SlotGraphBuilder

builder = SlotGraphBuilder()

# Merge full slot
graph = builder.merge_slot(slot=345600001, include_instructions=True)

# Or merge a subset (for debugging/visualization)
from sandwich.data_loader import TransactionDataLoader

loader = TransactionDataLoader()
transactions = loader.load_transactions('block_345600001.parquet')
subset_graph = builder.merge_slot_range(transactions, start_idx=0, end_idx=10, slot=345600001)

# Visualize
from sandwich.visualizer import GraphVisualizer

visualizer = GraphVisualizer()
visualizer.visualize(subset_graph, output_path='output/merged.png', node_size=600, font_size=7)
```

### Key Features

1. **Node Reuse Strategy**: Same address = same node (programs, wallets, token accounts, mints shared across transactions)
2. **Transaction Filtering**: Automatically skips vote transactions, failed transactions, and transactions with no transfers
3. **Enhanced Attributes**:
   - Nodes: `num_transactions`, `first_tx`, `last_tx`, `transfers_in`, `transfers_out`
   - Edges: `transaction_id` (source transaction signature)
   - Graph: `num_transactions_valid`, `num_transactions_skipped`
4. **Range Merging**: Merge specific transaction ranges for visualization/debugging

### Documentation

- Full guide: `docx/slot_graph_merging.md`
- Test script: `scripts/build_slot_graph.py`

### Statistics (Example: slot 345600001, first 10 transactions)

```
Transactions: 10 total, 4 valid (merged), 6 skipped (filtered)
Nodes: 29 (16 wallets, 4 transactions, 4 token accounts, 3 programs, 2 mints)
Edges: 29 (12 sol_transfer, 4 has_mint, 4 own, 4 invoke, 3 initiates, 2 transfer)
```

## Current Limitations

1. **Slot-level only**: Currently processes single slots, not cross-slot patterns
2. **No PyG conversion yet**: NetworkX graphs not yet converted to PyTorch Geometric format
3. **No label integration**: ClickHouse sandwich labels not yet integrated
4. **Manual feature extraction**: Node/edge features for GNN need to be designed

## Example Output

For the reference transaction in `ref/temp.json`:

```
Transaction: rJxCJ4jdABjqymccWgiWY8UZdgy2Cv2k...
Slot: 343195980
Success: True

Graph Statistics:
  Nodes: 9
  Edges: 10

Node Types:
  mint: 2
  token_account: 5
  wallet: 2

Token Transfers:
  1. DqThX8B3... → DiPprmj9... (128022176 lamports, WSOL)
  2. DoKYL746... → 5ZCajPsV... (14175129006, Gio Token)
  3. DoKYL746... → BGYgYAnX... (7105328, Gio Token)
```

## Development Roadmap

### ✅ Phase 1: Slot-Level Graph Merging (Completed)
- [x] Merge multiple transactions into unified graph
- [x] Node reuse strategy (shared entities)
- [x] Transaction filtering (vote, failed, no-transfer)
- [x] Enhanced node/edge attributes
- [x] Range merging for visualization
- [x] Statistics and summaries

### ✅ Phase 2: Batch Processing & Label Integration (Completed)
- [x] Batch processing for multiple slots
- [x] ClickHouse label integration (sandwich detection data)
- [x] Node-level labels (frontrun/victim/backrun)
- [x] Graph-level labels (contains sandwich or not)
- [x] Generate 100-slot dataset (99 slots, 108 sandwich txs)

### ✅ Phase 3: PyTorch Geometric Conversion (Completed)
- [x] NetworkX → PyG HeteroData conversion
- [x] Node feature extraction (5 node types, different dimensions)
- [x] Edge feature extraction (transfer/sol_transfer/invoke)
- [x] Edge deduplication logic (own/has_mint deduplicated)
- [x] Label conversion (node-level and graph-level)
- [x] Dataset generation (95 graphs, 7.1MB)
- [x] Train/val/test split (66/14/15)

### 📋 Phase 4: GNN Model Implementation
- [ ] Heterogeneous GNN architecture design
- [ ] Graph-level classification (sandwich detection)
- [ ] Node-level classification (role identification)
- [ ] Training/validation pipeline
- [ ] Evaluation metrics (precision, recall, F1)

### 📋 Phase 5: End-to-End Pipeline
- [ ] Automated data ingestion
- [ ] Real-time inference
- [ ] Model deployment
- [ ] Performance monitoring

## Dependencies

Required packages (already in `pyproject.toml`):
- pandas: Parquet file reading
- networkx: Graph construction
- matplotlib: Visualization

## References

- Design document: `sandwich/docx/design_doc.md`
- Reference transaction: `ref/temp.json`
- Project conventions: `../CLAUDE.md`
