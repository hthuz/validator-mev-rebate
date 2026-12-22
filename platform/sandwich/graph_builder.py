"""
Graph builder for constructing transaction graphs from parsed data
"""
from typing import List, Dict, Any, Set, Tuple
import networkx as nx

from sandwich.transaction_parser import TokenTransfer
from log import setup_logger

logger = setup_logger(__name__)


class TransactionGraphBuilder:
    """Build graph representation of a transaction"""

    # Node type prefixes
    WALLET = "wallet"
    TOKEN_ACCOUNT = "token_account"
    PROGRAM = "program"
    MINT = "mint"

    # Edge types
    TRANSFER = "transfer"
    INVOKE = "invoke"
    OWN = "own"
    HAS_MINT = "has_mint"

    def __init__(self):
        logger.info("Initialized TransactionGraphBuilder")

    def build_graph(self, parsed_tx: Dict[str, Any]) -> nx.MultiDiGraph:
        """
        Build a directed multigraph from parsed transaction

        Args:
            parsed_tx: Parsed transaction from TransactionParser

        Returns:
            NetworkX MultiDiGraph representing the transaction
        """


        # logger.info("parsed_tx, ", parsed_tx)
        print("parsed_tx, ", parsed_tx)

        signature = parsed_tx['signature']
        logger.info(f"Building graph for transaction: {signature}")

        G = nx.MultiDiGraph()

        # Add transaction metadata
        G.graph['signature'] = signature
        G.graph['slot'] = parsed_tx['slot']
        G.graph['fee'] = parsed_tx['fee']
        G.graph['success'] = parsed_tx['success']
        G.graph['num_transfers'] = parsed_tx['num_transfers']

        transfers = parsed_tx['transfers']

        # Build graph from transfers
        for transfer in transfers:
            self._add_transfer_to_graph(G, transfer)

        logger.info(f"Graph built: {G.number_of_nodes()} nodes, {G.number_of_edges()} edges")

        return G

    def _add_transfer_to_graph(self, G: nx.MultiDiGraph, transfer: TokenTransfer):
        """Add transfer information to graph"""

        # Add token account nodes
        source_id = f"{self.TOKEN_ACCOUNT}:{transfer.source}"
        dest_id = f"{self.TOKEN_ACCOUNT}:{transfer.destination}"

        if not G.has_node(source_id):
            G.add_node(source_id,
                      node_type=self.TOKEN_ACCOUNT,
                      address=transfer.source,
                      label=f"TA:{transfer.source[:8]}")

        if not G.has_node(dest_id):
            G.add_node(dest_id,
                      node_type=self.TOKEN_ACCOUNT,
                      address=transfer.destination,
                      label=f"TA:{transfer.destination[:8]}")

        # Add mint node if available
        if transfer.mint:
            mint_id = f"{self.MINT}:{transfer.mint}"
            if not G.has_node(mint_id):
                G.add_node(mint_id,
                          node_type=self.MINT,
                          address=transfer.mint,
                          label=f"Mint:{transfer.mint[:8]}")

            # Connect token accounts to mint
            if not G.has_edge(source_id, mint_id):
                G.add_edge(source_id, mint_id, edge_type=self.HAS_MINT)
            if not G.has_edge(dest_id, mint_id):
                G.add_edge(dest_id, mint_id, edge_type=self.HAS_MINT)

        # Add authority node if available
        if transfer.authority:
            authority_id = f"{self.WALLET}:{transfer.authority}"
            if not G.has_node(authority_id):
                G.add_node(authority_id,
                          node_type=self.WALLET,
                          address=transfer.authority,
                          label=f"Wallet:{transfer.authority[:8]}")

            # Connect authority to source (owns/controls)
            if not G.has_edge(authority_id, source_id):
                G.add_edge(authority_id, source_id, edge_type=self.OWN)

        # Add transfer edge
        G.add_edge(source_id, dest_id,
                  edge_type=self.TRANSFER,
                  amount=transfer.amount,
                  decimals=transfer.decimals,
                  transfer_type=transfer.transfer_type,
                  instruction_index=transfer.instruction_index,
                  is_inner=transfer.is_inner,
                  stack_height=transfer.stack_height)

    def get_node_statistics(self, G: nx.MultiDiGraph) -> Dict[str, Any]:
        """Get statistics about nodes in the graph"""
        node_types = {}
        for node, data in G.nodes(data=True):
            node_type = data.get('node_type', 'unknown')
            node_types[node_type] = node_types.get(node_type, 0) + 1

        return {
            'total_nodes': G.number_of_nodes(),
            'total_edges': G.number_of_edges(),
            'node_types': node_types,
            'is_connected': nx.is_weakly_connected(G) if G.number_of_nodes() > 0 else False
        }

    def get_transfer_summary(self, G: nx.MultiDiGraph) -> List[Dict[str, Any]]:
        """Get summary of all transfers in the graph"""
        transfers = []

        for u, v, key, data in G.edges(keys=True, data=True):
            if data.get('edge_type') == self.TRANSFER:
                transfers.append({
                    'from': G.nodes[u]['address'],
                    'to': G.nodes[v]['address'],
                    'amount': data.get('amount'),
                    'decimals': data.get('decimals'),
                    'type': data.get('transfer_type')
                })

        return transfers
