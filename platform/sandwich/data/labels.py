"""
Label manager for integrating sandwich detection labels from ClickHouse

This module loads sandwich attack labels from ClickHouse and applies them
to graph nodes and edges.
"""
from typing import Dict, Any, List, Optional, Set
import networkx as nx

from utils.ch import query_clickhouse
from log import setup_logger

logger = setup_logger(__name__)


class LabelManager:
    """Manage sandwich detection labels from ClickHouse"""

    def __init__(self):
        logger.info("Initialized LabelManager")

    def get_sandwich_labels(self, slot: int) -> List[Dict[str, Any]]:
        """
        Get sandwich attack labels for a specific slot from ClickHouse

        Args:
            slot: Slot number

        Returns:
            List of sandwich transaction records with fields:
            - signature: Transaction signature
            - type: 'frontrun', 'backrun', or 'victim'
            - signer: Transaction signer
            - position: Transaction position in block
            - consecutive: Whether sandwich is consecutive
            - fromToken, toToken: Token involved
            - fromAmount, toAmount: Amounts
            - etc.
        """
        sql = f"""
        SELECT
            signature,
            type,
            signer,
            position,
            consecutive,
            programs,
            inbundle,
            signerSame,
            crossBlock,
            oppositeVictim,
            fromToken,
            toToken,
            fromAmount,
            toAmount,
            fromDiff,
            toDiff
        FROM sandwiches_nobundle
        WHERE slot = {slot}
        ORDER BY position
        """

        try:
            labels = query_clickhouse(sql)
            logger.info(f"Loaded {len(labels)} sandwich labels for slot {slot}")
            return labels
        except Exception as e:
            logger.error(f"Failed to load labels for slot {slot}: {e}")
            return []

    def apply_labels_to_graph(
        self,
        G: nx.MultiDiGraph,
        labels: List[Dict[str, Any]]
    ) -> None:
        """
        Apply sandwich labels to graph nodes

        Modifies graph in-place:
        - Adds 'is_sandwich' and 'sandwich_role' attributes to transaction nodes
        - Adds 'has_sandwich' to graph metadata

        Args:
            G: Graph to label
            labels: List of sandwich labels from get_sandwich_labels()
        """
        if not labels:
            G.graph['has_sandwich'] = False
            G.graph['num_sandwich_txs'] = 0
            return

        # Build signature -> label mapping
        label_map = {}
        for label in labels:
            sig = label['signature']
            label_map[sig] = label

        # Apply to transaction nodes
        labeled_count = 0
        for node, data in G.nodes(data=True):
            if data.get('node_type') == 'transaction':
                sig = data.get('signature')

                if sig and sig in label_map:
                    label_info = label_map[sig]

                    # Add sandwich attributes
                    data['is_sandwich'] = True
                    data['sandwich_role'] = label_info['type']  # 'frontrun', 'victim', 'backrun'
                    data['sandwich_signer'] = label_info.get('signer')
                    data['sandwich_consecutive'] = label_info.get('consecutive', False)
                    data['sandwich_signer_same'] = label_info.get('signerSame', False)
                    data['sandwich_cross_block'] = label_info.get('crossBlock', False)

                    labeled_count += 1
                else:
                    # Not a sandwich transaction
                    data['is_sandwich'] = False
                    data['sandwich_role'] = None

        # Update graph metadata
        G.graph['has_sandwich'] = labeled_count > 0
        G.graph['num_sandwich_txs'] = labeled_count

        # Count by role
        role_counts = {'frontrun': 0, 'victim': 0, 'backrun': 0}
        for label in labels:
            role = label.get('type')
            if role in role_counts:
                role_counts[role] += 1

        G.graph['sandwich_role_counts'] = role_counts

        logger.info(
            f"Applied labels: {labeled_count} sandwich txs "
            f"(frontrun={role_counts['frontrun']}, "
            f"victim={role_counts['victim']}, "
            f"backrun={role_counts['backrun']})"
        )

    def get_sandwich_subgraph(
        self,
        G: nx.MultiDiGraph,
        include_neighbors: bool = True,
        neighbor_hops: int = 1
    ) -> nx.MultiDiGraph:
        """
        Extract subgraph containing only sandwich-related transactions

        Args:
            G: Full graph
            include_neighbors: Whether to include neighboring nodes
            neighbor_hops: Number of hops to include (1=direct neighbors)

        Returns:
            Subgraph containing sandwich transactions and optionally their neighbors
        """
        if not G.graph.get('has_sandwich', False):
            logger.warning("Graph has no sandwich labels")
            return nx.MultiDiGraph()

        # Find sandwich transaction nodes
        sandwich_nodes = set()
        for node, data in G.nodes(data=True):
            if data.get('is_sandwich', False):
                sandwich_nodes.add(node)

        if not sandwich_nodes:
            return nx.MultiDiGraph()

        # Optionally expand to include neighbors
        if include_neighbors:
            expanded_nodes = set(sandwich_nodes)
            current_frontier = sandwich_nodes

            for _ in range(neighbor_hops):
                new_frontier = set()
                for node in current_frontier:
                    # Add predecessors and successors
                    new_frontier.update(G.predecessors(node))
                    new_frontier.update(G.successors(node))

                expanded_nodes.update(new_frontier)
                current_frontier = new_frontier

            nodes_to_include = expanded_nodes
        else:
            nodes_to_include = sandwich_nodes

        # Create subgraph
        subgraph = G.subgraph(nodes_to_include).copy()
        subgraph.graph = G.graph.copy()
        subgraph.graph['is_subgraph'] = True

        logger.info(
            f"Extracted sandwich subgraph: {len(sandwich_nodes)} sandwich txs, "
            f"{subgraph.number_of_nodes()} total nodes, "
            f"{subgraph.number_of_edges()} edges"
        )

        return subgraph

    def get_label_statistics(self, labels: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Get statistics about sandwich labels

        Args:
            labels: List of labels from get_sandwich_labels()

        Returns:
            Dictionary with statistics
        """
        if not labels:
            return {'total': 0}

        role_counts = {'frontrun': 0, 'victim': 0, 'backrun': 0, 'other': 0}
        signers = set()
        consecutive_count = 0
        signer_same_count = 0
        cross_block_count = 0

        for label in labels:
            role = label.get('type', 'other')
            if role in role_counts:
                role_counts[role] += 1
            else:
                role_counts['other'] += 1

            if label.get('signer'):
                signers.add(label['signer'])

            if label.get('consecutive'):
                consecutive_count += 1

            if label.get('signerSame'):
                signer_same_count += 1

            if label.get('crossBlock'):
                cross_block_count += 1

        return {
            'total': len(labels),
            'role_counts': role_counts,
            'num_unique_signers': len(signers),
            'consecutive': consecutive_count,
            'signer_same': signer_same_count,
            'cross_block': cross_block_count
        }

    def print_label_summary(self, labels: List[Dict[str, Any]]) -> None:
        """Print human-readable summary of labels"""
        stats = self.get_label_statistics(labels)

        if stats['total'] == 0:
            print("No sandwich labels found")
            return

        print("\n" + "="*70)
        print("SANDWICH LABEL SUMMARY")
        print("="*70)

        print(f"\nTotal Transactions: {stats['total']}")

        print(f"\nRole Distribution:")
        for role, count in stats['role_counts'].items():
            print(f"  {role}: {count}")

        print(f"\nCharacteristics:")
        print(f"  Unique signers: {stats['num_unique_signers']}")
        print(f"  Consecutive: {stats['consecutive']}")
        print(f"  Same signer: {stats['signer_same']}")
        print(f"  Cross block: {stats['cross_block']}")

        print("="*70 + "\n")

    def find_sandwich_patterns(
        self,
        G: nx.MultiDiGraph
    ) -> List[Dict[str, Any]]:
        """
        Find sandwich patterns in labeled graph

        A sandwich pattern is: frontrun -> victim -> backrun

        Args:
            G: Labeled graph

        Returns:
            List of sandwich patterns with:
            - frontrun_node: frontrun transaction node
            - victim_node: victim transaction node
            - backrun_node: backrun transaction node
            - shared_entities: entities involved in all three
        """
        if not G.graph.get('has_sandwich', False):
            return []

        # Group transactions by role
        frontrun_txs = []
        victim_txs = []
        backrun_txs = []

        for node, data in G.nodes(data=True):
            if data.get('is_sandwich', False):
                role = data.get('sandwich_role')
                if role == 'frontrun':
                    frontrun_txs.append(node)
                elif role == 'victim':
                    victim_txs.append(node)
                elif role == 'backrun':
                    backrun_txs.append(node)

        # Find patterns by position and connectivity
        patterns = []

        for victim in victim_txs:
            victim_data = G.nodes[victim]
            victim_pos = victim_data.get('position_in_slot', -1)

            # Find frontrun (before victim)
            potential_frontruns = [
                f for f in frontrun_txs
                if G.nodes[f].get('position_in_slot', -1) < victim_pos
            ]

            # Find backrun (after victim)
            potential_backruns = [
                b for b in backrun_txs
                if G.nodes[b].get('position_in_slot', -1) > victim_pos
            ]

            # Check connectivity (shared entities)
            for frontrun in potential_frontruns:
                for backrun in potential_backruns:
                    # Find shared entities (wallets, programs, tokens)
                    frontrun_neighbors = set(G.neighbors(frontrun))
                    victim_neighbors = set(G.neighbors(victim))
                    backrun_neighbors = set(G.neighbors(backrun))

                    shared = frontrun_neighbors & victim_neighbors & backrun_neighbors

                    if shared:
                        patterns.append({
                            'frontrun_node': frontrun,
                            'victim_node': victim,
                            'backrun_node': backrun,
                            'shared_entities': list(shared),
                            'num_shared': len(shared)
                        })

        logger.info(f"Found {len(patterns)} sandwich patterns")
        return patterns
