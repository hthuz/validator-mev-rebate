"""
Graph builder for constructing transaction graphs from parsed data
"""
from typing import List, Dict, Any, Set, Tuple
import networkx as nx

from sandwich.parsing.transfers import (
    TokenTransfer, SolTransfer, AssociatedTokenAccountCreation, TokenAccountClose
)
from sandwich.parsing.instructions import InstructionCall
from log import setup_logger

logger = setup_logger(__name__)


class TransactionGraphBuilder:
    """Build graph representation of a transaction"""

    # Node type prefixes
    WALLET = "wallet"
    TOKEN_ACCOUNT = "token_account"
    PROGRAM = "program"
    MINT = "mint"
    TRANSACTION = "transaction"
    SWAP = "swap"

    # Edge types
    TRANSFER = "transfer"
    SOL_TRANSFER = "sol_transfer"
    INVOKE = "invoke"           # Program invokes another program (CPI)
    OWN = "own"
    HAS_MINT = "has_mint"
    INITIATES = "initiates"     # Transaction initiates program call
    SIGNER = "signer"           # Transaction signer (fee payer) wallet
    EXECUTES = "executes"       # Transaction executes a DEX swap event
    VIA = "via"                 # Swap event is served by a DEX program
    TOUCHES = "touches"         # Transaction / swap touches a wallet, token account or mint
    PRECEDES = "precedes"       # Transaction ordering within a slot

    # Swap detection keywords (matched against decoded instruction name/type)
    SWAP_KEYWORDS = ("swap", "buy", "sell")

    def __init__(self):
        logger.info("Initialized TransactionGraphBuilder")

    @staticmethod
    def _to_int(value) -> int:
        try:
            return int(value)
        except (TypeError, ValueError):
            return 0

    @staticmethod
    def is_swap_instruction(instruction) -> bool:
        """True when an instruction looks like a DEX swap/buy/sell event"""
        name = f"{instruction.instruction_type or ''} {instruction.instruction_name or ''}".lower()
        return bool(instruction.is_dex) or any(k in name for k in TransactionGraphBuilder.SWAP_KEYWORDS)

    @staticmethod
    def _swap_kind(instruction) -> str:
        """Classify a swap instruction into buy/sell/swap/other"""
        t = f"{instruction.instruction_type or ''} {instruction.instruction_name or ''}".lower()
        if "buy" in t:
            return "buy"
        if "sell" in t:
            return "sell"
        if "swap" in t:
            return "swap"
        return "other"

    def build_graph(self, parsed_tx: Dict[str, Any], include_instructions: bool = True) -> nx.MultiDiGraph:
        """
        Build a directed multigraph from parsed transaction

        Args:
            parsed_tx: Parsed transaction from TransactionParser
            include_instructions: Whether to include instruction nodes and execution flow

        Returns:
            NetworkX MultiDiGraph representing the transaction
        """

        signature = parsed_tx['signature']
        logger.info(f"Building graph for transaction: {signature}")

        G = nx.MultiDiGraph()

        # Add transaction metadata
        G.graph['signature'] = signature
        G.graph['slot'] = parsed_tx['slot']
        G.graph['fee'] = parsed_tx['fee']
        G.graph['success'] = parsed_tx['success']
        G.graph['num_transfers'] = parsed_tx['num_transfers']

        # Build decimals lookup from token balances
        self.decimals_lookup = self._build_decimals_lookup(parsed_tx)

        # Build account-mint relationships from preTokenBalances/postTokenBalances
        self._build_account_mint_relationships(G, parsed_tx)

        # Add ATA creations (creates own and has_mint edges)
        for ata in parsed_tx.get('ata_creations', []):
            self._add_ata_creation_to_graph(G, ata)

        # closeAccount 的 owner 字段同样给出 token account 归属。WSOL 包装账户常在
        # 同一交易内开/关且不落在 pre/post balance 里，只能从这里拿到 own 关系。
        for close in parsed_tx.get('account_closes', []):
            self._add_account_close_to_graph(G, close)

        # Add token transfers
        for transfer in parsed_tx.get('token_transfers', []):
            self._add_token_transfer_to_graph(G, transfer)

        # Add SOL transfers
        for transfer in parsed_tx.get('sol_transfers', []):
            self._add_sol_transfer_to_graph(G, transfer)

        # Always add transaction node (even without instructions)
        tx_id = f"tx:{signature[:16]}"
        if not G.has_node(tx_id):
            G.add_node(tx_id,
                      node_type=self.TRANSACTION,
                      signature=signature,
                      label=f"TX:{signature[:8]}")

        # Per-transaction attributes used by node features
        instructions = parsed_tx.get('instructions', [])
        swaps = [i for i in instructions if self.is_swap_instruction(i)]
        mints = {t.mint for t in parsed_tx.get('token_transfers', []) if t.mint}
        G.nodes[tx_id].update({
            'fee': parsed_tx.get('fee', 0),
            'success': parsed_tx.get('success', True),
            'num_transfers': parsed_tx.get('num_transfers', 0),
            'num_token_transfers': parsed_tx.get('num_token_transfers', 0),
            'num_sol_transfers': parsed_tx.get('num_sol_transfers', 0),
            'num_instructions': len(instructions),
            'num_swaps': len(swaps),
            'num_unique_mints': len(mints),
        })

        # Add invocation tree (program call hierarchy)
        if include_instructions:
            self._build_invocation_tree(G, instructions, signature)

        # Transaction signer (fee payer) wallet -> real identity relation
        account_keys = parsed_tx.get('account_keys') or []
        if account_keys:
            signer = account_keys[0]
            if signer:
                if not G.has_node(signer):
                    G.add_node(signer, node_type=self.WALLET, address=signer,
                               label=f"Wallet:{signer[:8]}")
                G.add_edge(tx_id, signer, edge_type=self.SIGNER)
                G.nodes[tx_id]['signer'] = signer

        # Link the transaction to every entity it touches (wallets / token
        # accounts / mints) so transaction nodes can aggregate neighbourhoods.
        self._add_transaction_entity_edges(G, parsed_tx, tx_id)

        # Add DEX swap event nodes (structured buy/sell events with amounts)
        if include_instructions:
            self._add_swap_nodes(G, parsed_tx, tx_id)

        logger.info(f"Graph built: {G.number_of_nodes()} nodes, {G.number_of_edges()} edges")

        return G

    def _add_transaction_entity_edges(self, G: nx.MultiDiGraph, parsed_tx: Dict[str, Any], tx_id: str) -> None:
        """Add transaction -> wallet/token_account/mint edges for every entity it touches."""
        touched: Set[str] = set()

        def record(addr):
            if not addr or not G.has_node(addr):
                return
            node_type = G.nodes[addr].get('node_type')
            if node_type == self.TRANSACTION or node_type == self.SWAP:
                return
            touched.add(addr)

        for t in parsed_tx.get('token_transfers', []):
            record(t.source)
            record(t.destination)
            record(t.authority)
            record(t.mint)

        for s in parsed_tx.get('sol_transfers', []):
            record(s.source)
            record(s.destination)

        for addr in touched:
            G.add_edge(tx_id, addr, edge_type=self.TOUCHES)

    def _add_swap_nodes(self, G: nx.MultiDiGraph, parsed_tx: Dict[str, Any], tx_id: str) -> None:
        """Create a swap node per DEX swap instruction with grounded event features."""
        signature = parsed_tx.get('signature', '')
        token_transfers = parsed_tx.get('token_transfers', [])
        sol_transfers = parsed_tx.get('sol_transfers', [])

        for instruction in parsed_tx.get('instructions', []):
            if not self.is_swap_instruction(instruction):
                continue

            inner_str = f":{instruction.inner_index}" if instruction.inner_index is not None else ""
            swap_id = f"swap:{signature[:16]}:{instruction.outer_index}{inner_str}"

            # Transfers belonging to this outer instruction (real amounts)
            group = [t for t in token_transfers if t.instruction_index == instruction.outer_index]
            sol_group = [s for s in sol_transfers if s.instruction_index == instruction.outer_index]
            token_volume = sum(self._to_int(t.amount) for t in group)
            sol_volume = sum(self._to_int(s.lamports) for s in sol_group)

            # Numeric IDL-decoded arguments (grounded, generic aggregation)
            amounts = self._collect_numeric_args(instruction.args)

            if not G.has_node(swap_id):
                G.add_node(
                    swap_id,
                    node_type=self.SWAP,
                    program_id=instruction.program_id,
                    program_name=instruction.program_name,
                    swap_kind=self._swap_kind(instruction),
                    instruction_type=instruction.instruction_type,
                    is_inner=instruction.is_inner,
                    stack_height=instruction.stack_height if instruction.stack_height is not None else 1,
                    outer_index=instruction.outer_index,
                    inner_index=instruction.inner_index if instruction.inner_index is not None else -1,
                    token_volume=token_volume,
                    sol_volume=sol_volume,
                    num_transfers=len(group),
                    num_sol_transfers=len(sol_group),
                    num_accounts=len(instruction.accounts),
                    arg_amount_total=sum(abs(a) for a in amounts),
                    arg_amount_max=max((abs(a) for a in amounts), default=0),
                    label=f"SWAP:{signature[:6]}:{instruction.outer_index}{inner_str}",
                )

            # transaction -> swap
            G.add_edge(tx_id, swap_id, edge_type=self.EXECUTES,
                       outer_index=instruction.outer_index)

            # Ensure the DEX program node exists (normally created by the invocation tree)
            program_id = instruction.program_id
            if program_id and not G.has_node(program_id):
                G.add_node(program_id,
                           node_type=self.PROGRAM,
                           address=program_id,
                           program_name=instruction.program_name,
                           is_builtin=instruction.is_builtin,
                           is_dex=instruction.is_dex,
                           label=instruction.program_name)

            # swap -> program
            if program_id and G.has_node(program_id):
                G.add_edge(swap_id, program_id, edge_type=self.VIA)

            # swap -> token accounts / mints touched by this instruction's transfers
            touched = set()
            for t in group:
                for addr in (t.source, t.destination):
                    if addr and G.has_node(addr):
                        touched.add(addr)
                if t.mint and G.has_node(t.mint):
                    touched.add(t.mint)

            for addr in touched:
                G.add_edge(swap_id, addr, edge_type=self.TOUCHES)

    @staticmethod
    def _collect_numeric_args(args: Any) -> List[float]:
        """Recursively collect numeric values from decoded IDL args (real values only)."""
        values: List[float] = []

        def walk(node):
            if isinstance(node, bool):
                return
            if isinstance(node, (int, float)):
                values.append(float(node))
            elif isinstance(node, dict):
                for v in node.values():
                    walk(v)
            elif isinstance(node, (list, tuple)):
                for v in node:
                    walk(v)

        walk(args)
        return values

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
                self._add_own_edge(G, owner, account_address)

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
        self._add_own_edge(G, ata.wallet, ata.account)

        # Add HAS_MINT edge: token account -> mint
        if not G.has_edge(ata.account, ata.mint):
            G.add_edge(ata.account, ata.mint, edge_type=self.HAS_MINT)

    def _add_own_edge(self, G: nx.MultiDiGraph, owner: str, account: str) -> None:
        """Add wallet -> token account ownership, keeping a single own edge.

        The same relation is derivable from token balances, the ATA create
        instruction and the closeAccount instruction, so the sources are unioned
        instead of producing parallel edges.
        """
        existing = G.get_edge_data(owner, account) or {}
        if any(attrs.get('edge_type') == self.OWN for attrs in existing.values()):
            return
        G.add_edge(owner, account, edge_type=self.OWN)

    def _add_account_close_to_graph(self, G: nx.MultiDiGraph, close: TokenAccountClose) -> None:
        """Add the owner -> token account edge from a closeAccount instruction"""
        if not G.has_node(close.account):
            G.add_node(close.account,
                      node_type=self.TOKEN_ACCOUNT,
                      address=close.account,
                      label=f"TA:{close.account[:8]}")

        if not G.has_node(close.owner):
            G.add_node(close.owner,
                      node_type=self.WALLET,
                      address=close.owner,
                      label=f"Wallet:{close.owner[:8]}")

        self._add_own_edge(G, close.owner, close.account)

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
