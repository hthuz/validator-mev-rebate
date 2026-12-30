"""
Slot-level graph builder for merging multiple transactions into a single graph

This module merges multiple transactions within a slot into a unified graph,
where nodes representing the same entity (wallet, token account, program, etc.)
are shared across transactions.
"""
from typing import List, Dict, Any, Optional, Tuple
import networkx as nx

from sandwich.parsing.transaction import TransactionParser
from sandwich.graphs.transaction import TransactionGraphBuilder
from sandwich.graphs.schema import EdgeType, NodeType
from sandwich.data.loader import TransactionDataLoader
from log import setup_logger

logger = setup_logger(__name__)


class SlotGraphBuilder:
    """Build merged graphs from multiple transactions within a slot"""

    def __init__(self):
        self.parser = TransactionParser()
        self.builder = TransactionGraphBuilder()
        self.loader = TransactionDataLoader()
        logger.info("Initialized SlotGraphBuilder")

    def should_skip_transaction(self, parsed_tx: Dict[str, Any]) -> bool:
        """
        Determine if a transaction should be skipped

        Skip criteria:
        1. Failed transactions (success=False)
        2. No transfers (num_transfers=0)
        3. Vote transactions (Vote111... program)

        Args:
            parsed_tx: Parsed transaction from TransactionParser

        Returns:
            True if transaction should be skipped, False otherwise
        """
        # Failed transactions
        if not parsed_tx.get('success', True):
            logger.debug(f"Skipping failed transaction: {parsed_tx['signature'][:16]}")
            return True

        # No transfers
        if parsed_tx.get('num_transfers', 0) == 0:
            logger.debug(f"Skipping transaction with no transfers: {parsed_tx['signature'][:16]}")
            return True

        # Vote transactions
        vote_program = "Vote111111111111111111111111111111111111111"
        for instr in parsed_tx.get('instructions', []):
            if instr.program_id == vote_program:
                logger.debug(f"Skipping vote transaction: {parsed_tx['signature'][:16]}")
                return True

        return False

    def merge_transactions(
        self,
        transactions: List[Dict[str, Any]],
        slot: Optional[int] = None,
        include_instructions: bool = True,
        keep_signatures: Optional[set] = None
    ) -> nx.MultiDiGraph:
        """
        Merge multiple transactions into a single graph

        Strategy:
        - Nodes with same address are merged (shared entity)
        - Edges are accumulated with transaction_id attribute
        - Transaction nodes remain separate (each tx gets its own node)

        Args:
            transactions: List of raw transactions from RPC
            slot: Slot number (optional, extracted from first tx if not provided)
            include_instructions: Whether to include instruction/program nodes
            keep_signatures: Set of signatures to keep even if filtered (e.g., labeled txs)

        Returns:
            Merged MultiDiGraph with all transactions
        """
        if not transactions:
            logger.warning("No transactions to merge")
            return nx.MultiDiGraph()

        # Initialize merged graph
        G = nx.MultiDiGraph()

        # Extract slot from first transaction if not provided
        if slot is None:
            slot = transactions[0].get('_slot') or transactions[0].get('slot', 0)

        G.graph['slot'] = slot
        G.graph['graph_type'] = 'slot_merged'
        G.graph['num_transactions_total'] = len(transactions)

        valid_count = 0
        skipped_count = 0

        # Track entity statistics for aggregation
        node_stats = {}  # node_id -> {'num_tx': ..., 'first_tx': ..., 'last_tx': ...}

        for tx_idx, tx in enumerate(transactions):
            try:
                # Parse transaction
                parsed_tx = self.parser.parse_transaction(tx)

                # Apply filtering (unless in keep_signatures)
                tx_signature = parsed_tx['signature']
                if keep_signatures and tx_signature in keep_signatures:
                    # Keep this transaction even if it would be filtered
                    pass
                elif self.should_skip_transaction(parsed_tx):
                    skipped_count += 1
                    continue

                # Build single transaction graph
                tx_graph = self.builder.build_graph(parsed_tx, include_instructions=include_instructions)

                # Add position metadata to transaction node
                tx_signature = parsed_tx['signature']
                tx_id = tx_signature

                # Merge nodes
                for node, attrs in tx_graph.nodes(data=True):
                    if not G.has_node(node):
                        # New node - add with all attributes
                        G.add_node(node, **attrs)

                        # Initialize statistics for non-transaction nodes
                        if attrs.get('node_type') != NodeType.TRANSACTION:
                            node_stats[node] = {
                                'num_transactions': 1,
                                'first_tx': tx_signature,
                                'last_tx': tx_signature,
                                'transfers_in': 0,
                                'transfers_out': 0
                            }
                    else:
                        # Node exists - update statistics
                        if node in node_stats:
                            node_stats[node]['last_tx'] = tx_signature
                            node_stats[node]['num_transactions'] += 1

                # Add position to transaction node
                if G.has_node(tx_id):
                    G.nodes[tx_id]['position_in_slot'] = tx_idx
                    G.nodes[tx_id]['block_time'] = tx.get('blockTime')
                    # Propagate per-transaction attributes used by node features
                    instructions = parsed_tx.get('instructions', [])
                    G.nodes[tx_id]['fee'] = parsed_tx.get('fee', 0)
                    G.nodes[tx_id]['success'] = parsed_tx.get('success', True)
                    G.nodes[tx_id]['num_transfers'] = parsed_tx.get('num_transfers', 0)
                    G.nodes[tx_id]['num_instructions'] = len(instructions)
                    G.nodes[tx_id]['num_token_transfers'] = parsed_tx.get('num_token_transfers', 0)
                    G.nodes[tx_id]['num_sol_transfers'] = parsed_tx.get('num_sol_transfers', 0)
                    G.nodes[tx_id]['num_swaps'] = sum(
                        1 for i in instructions if self.builder.is_swap_instruction(i)
                    )

                # Merge edges (accumulate with transaction_id)
                for u, v, key, attrs in tx_graph.edges(keys=True, data=True):
                    edge_type = attrs.get('edge_type')

                    # Add transaction_id to edge attributes
                    edge_attrs = {**attrs, 'transaction_id': tx_signature}

                    # Decide whether to deduplicate based on edge type
                    if edge_type in ['own', 'has_mint']:
                        # Static relationships: deduplicate (only keep one edge per pair)
                        # Check if edge already exists
                        if not G.has_edge(u, v):
                            G.add_edge(u, v, **edge_attrs)
                        # else: skip, edge already exists
                    else:
                        # Dynamic relationships (transfer, sol_transfer, invoke, initiates):
                        # Keep all edges with transaction_id
                        G.add_edge(u, v, **edge_attrs)

                    # Update transfer statistics
                    if edge_type in ['transfer', 'sol_transfer']:
                        if u in node_stats:
                            node_stats[u]['transfers_out'] += 1
                        if v in node_stats:
                            node_stats[v]['transfers_in'] += 1

                valid_count += 1

                if valid_count % 10 == 0:
                    logger.debug(f"Merged {valid_count} transactions...")

            except Exception as e:
                logger.error(f"Error processing transaction {tx_idx}: {e}")
                skipped_count += 1
                continue

        # Add transaction ordering edges (tx -> next tx within the slot)
        self._add_transaction_order_edges(G)

        # Update node attributes with aggregated statistics
        for node_id, stats in node_stats.items():
            if G.has_node(node_id):
                G.nodes[node_id].update(stats)

        # Update graph metadata
        G.graph['num_transactions_valid'] = valid_count
        G.graph['num_transactions_skipped'] = skipped_count

        logger.info(
            f"Merged slot {slot}: {valid_count} valid transactions, "
            f"{skipped_count} skipped, "
            f"{G.number_of_nodes()} nodes, {G.number_of_edges()} edges"
        )

        return G

    def _add_transaction_order_edges(self, G: nx.MultiDiGraph) -> None:
        """Link consecutive transactions in slot order with a 'precedes' edge.

        The edge carries the position gap so the model can distinguish adjacent
        (potential sandwich frontrun/victim/backrun) transactions from far apart
        ones.
        """
        tx_nodes = [
            (node, G.nodes[node].get('position_in_slot', 0))
            for node in G.nodes
            if G.nodes[node].get('node_type') == NodeType.TRANSACTION
        ]
        if len(tx_nodes) < 2:
            return

        tx_nodes.sort(key=lambda x: x[1])
        for (u, pos_u), (v, pos_v) in zip(tx_nodes, tx_nodes[1:]):
            G.add_edge(u, v, edge_type=EdgeType.PRECEDES, gap=abs(pos_v - pos_u))

    def merge_slot(
        self,
        slot: int,
        include_instructions: bool = True
    ) -> nx.MultiDiGraph:
        """
        Load and merge all transactions from a single slot

        Args:
            slot: Slot number
            include_instructions: Whether to include instruction/program nodes

        Returns:
            Merged graph for the slot
        """
        # Load transactions from parquet file
        filename = f"block_{slot}.parquet"
        logger.info(f"Loading slot {slot} from {filename}")

        try:
            transactions = self.loader.load_transactions(filename)
            logger.info(f"Loaded {len(transactions)} transactions from slot {slot}")

            # Merge transactions
            return self.merge_transactions(transactions, slot=slot, include_instructions=include_instructions)

        except FileNotFoundError:
            logger.error(f"Parquet file not found for slot {slot}")
            return nx.MultiDiGraph()
        except Exception as e:
            logger.error(f"Error merging slot {slot}: {e}")
            return nx.MultiDiGraph()

    def merge_slot_range(
        self,
        transactions: List[Dict[str, Any]],
        start_idx: int,
        end_idx: int,
        slot: Optional[int] = None,
        include_instructions: bool = True
    ) -> nx.MultiDiGraph:
        """
        Merge a range of transactions by index (for debugging/visualization)

        This is useful for visualizing small subsets of a slot without
        overwhelming the graph visualization.

        Args:
            transactions: Full list of transactions
            start_idx: Starting index (inclusive)
            end_idx: Ending index (exclusive)
            slot: Slot number (optional)
            include_instructions: Whether to include instruction/program nodes

        Returns:
            Merged graph for the transaction range
        """
        if start_idx < 0 or end_idx > len(transactions) or start_idx >= end_idx:
            logger.error(f"Invalid range: [{start_idx}, {end_idx}) for {len(transactions)} transactions")
            return nx.MultiDiGraph()

        subset = transactions[start_idx:end_idx]
        logger.info(f"Merging transaction range [{start_idx}, {end_idx}): {len(subset)} transactions")

        return self.merge_transactions(subset, slot=slot, include_instructions=include_instructions)

    def get_slot_statistics(self, G: nx.MultiDiGraph) -> Dict[str, Any]:
        """
        Get statistics about the merged slot graph

        Args:
            G: Merged graph

        Returns:
            Dictionary with statistics
        """
        if G.number_of_nodes() == 0:
            return {'empty': True}

        # Node type distribution
        node_types = {}
        for _, data in G.nodes(data=True):
            node_type = data.get('node_type', 'unknown')
            node_types[node_type] = node_types.get(node_type, 0) + 1

        # Edge type distribution
        edge_types = {}
        for _, _, _, data in G.edges(keys=True, data=True):
            edge_type = data.get('edge_type', 'unknown')
            edge_types[edge_type] = edge_types.get(edge_type, 0) + 1

        # Find most active entities (nodes with most transactions)
        most_active_wallets = []
        most_active_programs = []

        for node, data in G.nodes(data=True):
            node_type = data.get('node_type')
            num_tx = data.get('num_transactions', 0)

            if node_type == NodeType.WALLET and num_tx > 0:
                most_active_wallets.append((node, num_tx))
            elif node_type == NodeType.PROGRAM and num_tx > 0:
                most_active_programs.append((node, num_tx))

        most_active_wallets.sort(key=lambda x: x[1], reverse=True)
        most_active_programs.sort(key=lambda x: x[1], reverse=True)

        return {
            'slot': G.graph.get('slot'),
            'num_transactions_total': G.graph.get('num_transactions_total', 0),
            'num_transactions_valid': G.graph.get('num_transactions_valid', 0),
            'num_transactions_skipped': G.graph.get('num_transactions_skipped', 0),
            'num_nodes': G.number_of_nodes(),
            'num_edges': G.number_of_edges(),
            'node_types': node_types,
            'edge_types': edge_types,
            'most_active_wallets': most_active_wallets[:5],
            'most_active_programs': most_active_programs[:5],
            'is_connected': nx.is_weakly_connected(G) if G.number_of_nodes() > 0 else False
        }

    def print_slot_summary(self, G: nx.MultiDiGraph) -> None:
        """Print human-readable summary of slot graph"""
        stats = self.get_slot_statistics(G)

        if stats.get('empty'):
            print("Graph is empty")
            return

        print("\n" + "="*70)
        print("SLOT GRAPH SUMMARY")
        print("="*70)

        print(f"\nSlot: {stats['slot']}")
        print(f"Graph Type: {G.graph.get('graph_type', 'unknown')}")

        print(f"\nTransactions:")
        print(f"  Total: {stats['num_transactions_total']}")
        print(f"  Valid (merged): {stats['num_transactions_valid']}")
        print(f"  Skipped (filtered): {stats['num_transactions_skipped']}")

        print(f"\nGraph Statistics:")
        print(f"  Nodes: {stats['num_nodes']}")
        print(f"  Edges: {stats['num_edges']}")
        print(f"  Weakly Connected: {stats['is_connected']}")

        print(f"\nNode Type Distribution:")
        for node_type, count in sorted(stats['node_types'].items(), key=lambda x: x[1], reverse=True):
            print(f"  {node_type}: {count}")

        print(f"\nEdge Type Distribution:")
        for edge_type, count in sorted(stats['edge_types'].items(), key=lambda x: x[1], reverse=True):
            print(f"  {edge_type}: {count}")

        if stats['most_active_wallets']:
            print(f"\nMost Active Wallets (by # transactions):")
            for i, (wallet, num_tx) in enumerate(stats['most_active_wallets'][:5], 1):
                addr = G.nodes[wallet].get('address', wallet)
                print(f"  {i}. {addr[:16]}... - {num_tx} transactions")

        if stats['most_active_programs']:
            print(f"\nMost Active Programs (by # invocations):")
            for i, (program, num_tx) in enumerate(stats['most_active_programs'][:5], 1):
                program_name = G.nodes[program].get('program_name', 'Unknown')
                print(f"  {i}. {program_name} - {num_tx} transactions")

        print("="*70 + "\n")
