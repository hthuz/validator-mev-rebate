"""
Graph builder for constructing transaction graphs from parsed data
"""
from typing import List, Dict, Any, Set, Tuple
import networkx as nx

from sandwich.parser_agnostic import TokenTransfer, SolTransfer, AssociatedTokenAccountCreation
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
    TRANSACTION = "transaction"

    # Edge types
    TRANSFER = "transfer"
    SOL_TRANSFER = "sol_transfer"
    INVOKE = "invoke"           # Program invokes another program (CPI)
    OWN = "own"
    HAS_MINT = "has_mint"
    SWAP = "swap"
    INITIATES = "initiates"     # Transaction initiates program call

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

        # Build decimals lookup from token balances
        self.decimals_lookup = self._build_decimals_lookup(parsed_tx)

        # Build account-mint relationships from preTokenBalances/postTokenBalances
        self._build_account_mint_relationships(G, parsed_tx)

        # Add ATA creations (creates own and has_mint edges)
        for ata in parsed_tx.get('ata_creations', []):
            self._add_ata_creation_to_graph(G, ata)

        # Add token transfers
        for transfer in parsed_tx.get('token_transfers', []):
            self._add_token_transfer_to_graph(G, transfer)

        # Add SOL transfers
        for transfer in parsed_tx.get('sol_transfers', []):
            self._add_sol_transfer_to_graph(G, transfer)

        # Add swap information
        # for swap in parsed_tx.get('swaps', []):
        #     self._add_swap_to_graph(G, swap)

        # Add invocation tree (program call hierarchy)
        if include_instructions:
            self._build_invocation_tree(G, parsed_tx.get('instructions', []), signature)

        logger.info(f"Graph built: {G.number_of_nodes()} nodes, {G.number_of_edges()} edges")

        return G

    def _build_decimals_lookup(self, parsed_tx: Dict[str, Any]) -> Dict[str, int]:
        """
        Build a lookup table: account_address -> decimals
        from preTokenBalances and postTokenBalances
        """
        account_keys = parsed_tx.get('account_keys', [])
        pre_balances = parsed_tx.get('pre_token_balances', [])
        post_balances = parsed_tx.get('post_token_balances', [])

        decimals_lookup = {}
        for balance in pre_balances + post_balances:
            account_index = balance.get('accountIndex')
            if account_index is None or account_index >= len(account_keys):
                continue

            account_address = account_keys[account_index]
            ui_token_amount = balance.get('uiTokenAmount', {})
            decimals = ui_token_amount.get('decimals')

            if account_address and decimals is not None:
                decimals_lookup[account_address] = decimals

        return decimals_lookup

    def _build_account_mint_relationships(self, G: nx.MultiDiGraph, parsed_tx: Dict[str, Any]):
        """
        Build token account and mint relationships from preTokenBalances/postTokenBalances

        Uses account balance data to infer:
        - Token account nodes
        - Mint nodes
        - has_mint edges (token_account -> mint)
        - own edges (wallet -> token_account) if owner is available
        """
        account_keys = parsed_tx.get('account_keys', [])
        pre_balances = parsed_tx.get('pre_token_balances', [])
        post_balances = parsed_tx.get('post_token_balances', [])

        # Combine pre and post balances to get all accounts
        all_balances = {}
        for balance in pre_balances + post_balances:
            account_index = balance.get('accountIndex')
            if account_index is None or account_index >= len(account_keys):
                continue

            account_address = account_keys[account_index]
            mint = balance.get('mint')
            owner = balance.get('owner')

            if account_address and mint:
                all_balances[account_address] = {
                    'mint': mint,
                    'owner': owner
                }

        # Create nodes and edges
        for account_address, info in all_balances.items():
            mint = info['mint']
            owner = info.get('owner')

            # Add token account node (use address as ID)
            if not G.has_node(account_address):
                G.add_node(account_address,
                          node_type=self.TOKEN_ACCOUNT,
                          address=account_address,
                          label=f"TA:{account_address[:8]}")

            # Add mint node (use address as ID)
            if not G.has_node(mint):
                G.add_node(mint,
                          node_type=self.MINT,
                          address=mint,
                          label=f"Mint:{mint[:8]}")

            # Add has_mint edge
            if not G.has_edge(account_address, mint):
                G.add_edge(account_address, mint, edge_type=self.HAS_MINT)

            # Add owner relationship if available
            if owner:
                if not G.has_node(owner):
                    G.add_node(owner,
                              node_type=self.WALLET,
                              address=owner,
                              label=f"Wallet:{owner[:8]}")

                # Add own edge
                if not G.has_edge(owner, account_address):
                    G.add_edge(owner, account_address, edge_type=self.OWN)

    def _add_ata_creation_to_graph(self, G: nx.MultiDiGraph, ata: AssociatedTokenAccountCreation):
        """
        Add Associated Token Account creation to graph

        Creates:
        - Token account node
        - Wallet (owner) node
        - Mint node
        - OWN edge: wallet -> token account
        - HAS_MINT edge: token account -> mint
        """
        # Add token account node
        if not G.has_node(ata.account):
            G.add_node(ata.account,
                      node_type=self.TOKEN_ACCOUNT,
                      address=ata.account,
                      label=f"TA:{ata.account[:8]}")

        # Add wallet node
        if not G.has_node(ata.wallet):
            G.add_node(ata.wallet,
                      node_type=self.WALLET,
                      address=ata.wallet,
                      label=f"Wallet:{ata.wallet[:8]}")

        # Add mint node
        if not G.has_node(ata.mint):
            G.add_node(ata.mint,
                      node_type=self.MINT,
                      address=ata.mint,
                      label=f"Mint:{ata.mint[:8]}")

        # Add OWN edge: wallet -> token account
        if not G.has_edge(ata.wallet, ata.account):
            G.add_edge(ata.wallet, ata.account, edge_type=self.OWN)

        # Add HAS_MINT edge: token account -> mint
        if not G.has_edge(ata.account, ata.mint):
            G.add_edge(ata.account, ata.mint, edge_type=self.HAS_MINT)

    def _add_token_transfer_to_graph(self, G: nx.MultiDiGraph, transfer: TokenTransfer):
        """Add token transfer edge to graph (nodes/relationships created from token balances)"""

        # Use addresses directly as node IDs
        source_address = transfer.source
        dest_address = transfer.destination

        # Ensure nodes exist (fallback if not in token balances)
        # token account nodes should already exist from _build_account_mint_relationships
        if not G.has_node(source_address):
            G.add_node(source_address,
                    #   node_type=self.TOKEN_ACCOUNT,
                      node_type=self.WALLET,
                      address=source_address,
                      label=f"WALLET:{source_address[:8]}")

        if not G.has_node(dest_address):
            G.add_node(dest_address,
                    #   node_type=self.TOKEN_ACCOUNT,
                      node_type=self.WALLET,
                      address=dest_address,
                      label=f"WALLET:{dest_address[:8]}")

        # Get decimals: use transfer.decimals if available, otherwise lookup from token balances
        decimals = transfer.decimals
        if decimals is None:
            # Try to get from source or destination account
            decimals = self.decimals_lookup.get(source_address) or self.decimals_lookup.get(dest_address)

        # Add transfer edge
        G.add_edge(source_address, dest_address,
                  edge_type=self.TRANSFER,
                  amount=transfer.amount,
                  decimals=decimals,
                  transfer_type=transfer.transfer_type,
                  instruction_index=transfer.instruction_index,
                  is_inner=transfer.is_inner,
                  stack_height=transfer.stack_height)

    def _add_sol_transfer_to_graph(self, G: nx.MultiDiGraph, transfer: SolTransfer):
        """Add SOL transfer to graph"""

        # Use addresses directly as node IDs
        source_address = transfer.source
        dest_address = transfer.destination

        if not G.has_node(source_address):
            G.add_node(source_address,
                      node_type=self.WALLET,
                      address=source_address,
                      label=f"Wallet:{source_address[:8]}")

        if not G.has_node(dest_address):
            G.add_node(dest_address,
                      node_type=self.WALLET,
                      address=dest_address,
                      label=f"Wallet:{dest_address[:8]}")

        # Add SOL transfer edge
        G.add_edge(source_address, dest_address,
                  edge_type=self.SOL_TRANSFER,
                  amount=transfer.lamports,
                  decimals=9,  # SOL has 9 decimals
                  instruction_index=transfer.instruction_index,
                  is_inner=transfer.is_inner,
                  stack_height=transfer.stack_height)

    def _add_swap_to_graph(self, G: nx.MultiDiGraph, swap: SwapInfo):
        """Add DEX swap information to graph"""

        # Add pool node if available (use address as ID)
        if swap.pool:
            if not G.has_node(swap.pool):
                G.add_node(swap.pool,
                          node_type=self.POOL,
                          address=swap.pool,
                          dex=swap.dex_name,
                          label=f"Pool:{swap.pool[:8]}")

        # Add user wallet node if available (use address as ID)
        if swap.user:
            if not G.has_node(swap.user):
                G.add_node(swap.user,
                          node_type=self.WALLET,
                          address=swap.user,
                          label=f"User:{swap.user[:8]}")

            # Connect user to pool with swap edge
            if swap.pool:
                G.add_edge(swap.user, swap.pool,
                          edge_type=self.SWAP,
                          dex=swap.dex_name,
                          swap_type=swap.swap_type,
                          instruction_index=swap.instruction_index)

    def _build_invocation_tree(self, G: nx.MultiDiGraph, instructions: List[InstructionCall], tx_signature: str):
        """
        Build program invocation tree from instructions

        Creates program nodes and invoke edges (with instruction metadata on edges)
        """
        # Add transaction node as the root
        tx_id = f"tx:{tx_signature[:16]}"
        if not G.has_node(tx_id):
            G.add_node(tx_id,
                      node_type=self.TRANSACTION,
                      signature=tx_signature,
                      label=f"TX:{tx_signature[:8]}")

        # Group instructions by outer_index to build tree
        outer_instructions = [i for i in instructions if not i.is_inner]
        inner_by_outer = {}
        for instr in instructions:
            if instr.is_inner:
                if instr.outer_index not in inner_by_outer:
                    inner_by_outer[instr.outer_index] = []
                inner_by_outer[instr.outer_index].append(instr)

        # Process each outer instruction and its inner instructions
        for outer in outer_instructions:
            self._add_invocation_edge(G, tx_id, outer, depth=1)

            # Process inner instructions (CPI calls)
            inner_instrs = inner_by_outer.get(outer.outer_index, [])
            for inner in inner_instrs:
                # Parent is the outer instruction's program
                parent_program_id = outer.program_id
                self._add_invocation_edge(G, parent_program_id, inner, depth=2,
                                         parent_instruction=outer)

    def _add_invocation_edge(self, G: nx.MultiDiGraph, from_node_id: str,
                            instruction: InstructionCall, depth: int,
                            parent_instruction: InstructionCall = None):
        """
        Add an invocation edge from parent to program

        Args:
            from_node_id: Parent node (transaction or program address)
            instruction: The instruction being invoked
            depth: Call depth (1 for outer, 2+ for inner)
            parent_instruction: Parent instruction for inner calls
        """
        # Use program address directly as node ID
        program_id = instruction.program_id
        if not G.has_node(program_id):
            G.add_node(program_id,
                      node_type=self.PROGRAM,
                      address=program_id,
                      program_name=instruction.program_name,
                      is_builtin=instruction.is_builtin,
                      is_dex=instruction.is_dex,
                      label=instruction.program_name)

        # Determine edge type
        if from_node_id.startswith('tx:'):
            edge_type = self.INITIATES
        else:
            edge_type = self.INVOKE

        # Add edge with instruction metadata
        G.add_edge(from_node_id, program_id,
                  edge_type=edge_type,
                  instruction_id=instruction.instruction_id,
                  instruction_type=instruction.instruction_type,
                  instruction_name=instruction.instruction_name,
                  is_parsed=instruction.is_parsed,
                  depth=depth,
                  outer_index=instruction.outer_index,
                  inner_index=instruction.inner_index,
                  stack_height=instruction.stack_height,
                  accounts=instruction.accounts,
                  data=instruction.data,
                  args=instruction.args)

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
