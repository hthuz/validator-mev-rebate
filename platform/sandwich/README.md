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

## Current Limitations

1. **Transaction-level only**: Currently processes individual transactions, not multi-transaction patterns
2. **Token Program only**: Only parses SPL Token Program and Token-2022 transfers
3. **Parsed instructions only**: Raw instruction decoding not yet implemented
4. **No DEX-specific parsing**: Does not yet decode DEX swap instructions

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

## Next Steps

According to the design document, the next phases are:

1. **Phase 2**: DEX adapter for swap reconstruction (starting with PumpSwap)
2. **Phase 3**: Enhanced heterogeneous graph with more node/edge types
3. **Phase 4**: Multi-transaction temporal graph generation
4. **Phase 5**: GNN model for sandwich detection
5. **Phase 6**: End-to-end pipeline integration

## Dependencies

Required packages (already in `pyproject.toml`):
- pandas: Parquet file reading
- networkx: Graph construction
- matplotlib: Visualization

## References

- Design document: `sandwich/docx/design_doc.md`
- Reference transaction: `ref/temp.json`
- Project conventions: `../CLAUDE.md`
