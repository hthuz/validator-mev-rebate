"""
Graph builder for constructing transaction graphs from parsed data
"""
from typing import List, Dict, Any, Set, Tuple
import networkx as nx

from sandwich.parser_agnostic import TokenTransfer, SolTransfer
from sandwich.parser_dex import SwapInfo
from sandwich.parser_instructions import InstructionCall
from log import setup_logger

logger = setup_logger(__name__)


class TransactionGraphBuilder:
    """Build graph representation of a transaction"""

    # Node type prefixes
    WALLET = "wallet"
    TOKEN_ACCOUNT = "token_account"
    PROGRAM = "program"
    MINT = "mint"
    POOL = "pool"
    INSTRUCTION = "instruction"

    # Edge types
    TRANSFER = "transfer"
    SOL_TRANSFER = "sol_transfer"
    INVOKE = "invoke"
    OWN = "own"
    HAS_MINT = "has_mint"
    SWAP = "swap"
    EXECUTES = "executes"  # Transaction -> Instruction
    CALLS = "calls"        # Instruction -> Program
    CPI = "cpi"            # Instruction -> Instruction (parent -> child)

    def __init__(self):
        logger.info("Initialized TransactionGraphBuilder")

    def build_graph(self, parsed_tx: Dict[str, Any], include_instructions: bool = True) -> nx.MultiDiGraph:
        """
        Build a directed multigraph from parsed transaction

        Args:
            parsed_tx: Parsed transaction from TransactionParser
            include_instructions: Whether to include instruction nodes and execution flow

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
        G.graph['num_swaps'] = parsed_tx.get('num_swaps', 0)

        # Add token transfers
        for transfer in parsed_tx.get('token_transfers', []):
            self._add_token_transfer_to_graph(G, transfer)

        # Add SOL transfers
        for transfer in parsed_tx.get('sol_transfers', []):
            self._add_sol_transfer_to_graph(G, transfer)

        # Add swap information
        for swap in parsed_tx.get('swaps', []):
            self._add_swap_to_graph(G, swap)

        # Add instruction nodes and execution flow (optional)
        if include_instructions:
            for instruction in parsed_tx.get('instructions', []):
                self._add_instruction_to_graph(G, instruction, signature)

        logger.info(f"Graph built: {G.number_of_nodes()} nodes, {G.number_of_edges()} edges")

        return G

    def _add_token_transfer_to_graph(self, G: nx.MultiDiGraph, transfer: TokenTransfer):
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

    def _add_sol_transfer_to_graph(self, G: nx.MultiDiGraph, transfer: SolTransfer):
        """Add SOL transfer to graph"""

        # Add wallet nodes for source and destination
        source_id = f"{self.WALLET}:{transfer.source}"
        dest_id = f"{self.WALLET}:{transfer.destination}"

        if not G.has_node(source_id):
            G.add_node(source_id,
                      node_type=self.WALLET,
                      address=transfer.source,
                      label=f"Wallet:{transfer.source[:8]}")

        if not G.has_node(dest_id):
            G.add_node(dest_id,
                      node_type=self.WALLET,
                      address=transfer.destination,
                      label=f"Wallet:{transfer.destination[:8]}")

        # Add SOL transfer edge
        G.add_edge(source_id, dest_id,
                  edge_type=self.SOL_TRANSFER,
                  amount=transfer.lamports,
                  decimals=9,  # SOL has 9 decimals
                  instruction_index=transfer.instruction_index,
                  is_inner=transfer.is_inner,
                  stack_height=transfer.stack_height)

    def _add_swap_to_graph(self, G: nx.MultiDiGraph, swap: SwapInfo):
        """Add DEX swap information to graph"""

        # Add pool node if available
        if swap.pool:
            pool_id = f"{self.POOL}:{swap.pool}"
            if not G.has_node(pool_id):
                G.add_node(pool_id,
                          node_type=self.POOL,
                          address=swap.pool,
                          dex=swap.dex_name,
                          label=f"Pool:{swap.pool[:8]}")

        # Add user wallet node if available
        if swap.user:
            user_id = f"{self.WALLET}:{swap.user}"
            if not G.has_node(user_id):
                G.add_node(user_id,
                          node_type=self.WALLET,
                          address=swap.user,
                          label=f"User:{swap.user[:8]}")

            # Connect user to pool with swap edge
            if swap.pool:
                pool_id = f"{self.POOL}:{swap.pool}"
                G.add_edge(user_id, pool_id,
                          edge_type=self.SWAP,
                          dex=swap.dex_name,
                          swap_type=swap.swap_type,
                          instruction_index=swap.instruction_index)

    def _add_instruction_to_graph(self, G: nx.MultiDiGraph, instruction: InstructionCall, tx_signature: str):
        """Add instruction node and its relationships to graph"""

        # Create instruction node
        instr_id = f"{self.INSTRUCTION}:{instruction.instruction_id}"

        if not G.has_node(instr_id):
            # Determine label
            if instruction.is_inner:
                label = f"I{instruction.outer_index}:{instruction.inner_index}"
            else:
                label = f"I{instruction.outer_index}"

            G.add_node(instr_id,
                      node_type=self.INSTRUCTION,
                      instruction_id=instruction.instruction_id,
                      program_id=instruction.program_id,
                      program_name=instruction.program_name,
                      instruction_type=instruction.instruction_type,
                      instruction_name=instruction.instruction_name,
                      is_inner=instruction.is_inner,
                      is_parsed=instruction.is_parsed,
                      is_builtin=instruction.is_builtin,
                      is_dex=instruction.is_dex,
                      outer_index=instruction.outer_index,
                      inner_index=instruction.inner_index,
                      stack_height=instruction.stack_height,
                      label=label)

        # Add program node if not exists
        program_id = f"{self.PROGRAM}:{instruction.program_id}"
        if not G.has_node(program_id):
            G.add_node(program_id,
                      node_type=self.PROGRAM,
                      address=instruction.program_id,
                      program_name=instruction.program_name,
                      is_builtin=instruction.is_builtin,
                      is_dex=instruction.is_dex,
                      label=f"{instruction.program_name}")

        # Connect instruction to program
        if not G.has_edge(instr_id, program_id):
            G.add_edge(instr_id, program_id, edge_type=self.CALLS)

        # Connect to parent instruction (CPI relationship)
        if instruction.is_inner:
            # Find parent instruction (outer instruction at same outer_index)
            parent_id = f"{self.INSTRUCTION}:{tx_signature}:{instruction.outer_index}"
            if G.has_node(parent_id):
                G.add_edge(parent_id, instr_id, edge_type=self.CPI,
                          stack_height=instruction.stack_height)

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
