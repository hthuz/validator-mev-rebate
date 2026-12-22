"""
Transaction parser for extracting token transfers from Solana transactions
"""
from typing import List, Dict, Any, Optional
from dataclasses import dataclass

from log import setup_logger

logger = setup_logger(__name__)

# Token Program IDs
SPL_TOKEN_PROGRAM = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"
TOKEN_2022_PROGRAM = "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb"


@dataclass
class TokenTransfer:
    """Represents a token transfer operation"""
    source: str
    destination: str
    mint: str
    amount: str  # Raw amount as string to avoid precision loss
    decimals: Optional[int]
    authority: Optional[str]
    transfer_type: str  # 'transfer' or 'transferChecked'
    instruction_index: int  # Index in the instruction list
    is_inner: bool  # Whether this is an inner instruction
    stack_height: Optional[int]

    def __repr__(self):
        return (f"TokenTransfer(from={self.source[:8]}..., to={self.destination[:8]}..., "
                f"mint={self.mint[:8]}..., amount={self.amount}, type={self.transfer_type})")


class TransactionParser:
    """Parse Solana transactions to extract token transfers"""

    def __init__(self):
        self.supported_programs = {SPL_TOKEN_PROGRAM, TOKEN_2022_PROGRAM}
        logger.info("Initialized TransactionParser")

    def parse_transaction(self, tx: Dict[str, Any]) -> Dict[str, Any]:
        """
        Parse a transaction and extract relevant information

        Args:
            tx: Transaction dictionary from RPC

        Returns:
            Parsed transaction with extracted transfers
        """
        signature = tx.get('transaction', {}).get('signatures', ['unknown'])[0]
        slot = tx.get('slot', tx.get('_slot', 0))

        logger.debug(f"Parsing transaction: {signature}")

        # Extract account keys
        account_keys = self._extract_account_keys(tx)

        # Parse outer instructions
        outer_transfers = self._parse_outer_instructions(tx, account_keys)

        # Parse inner instructions
        inner_transfers = self._parse_inner_instructions(tx, account_keys)

        all_transfers = outer_transfers + inner_transfers

        logger.info(f"Transaction {signature}: found {len(all_transfers)} token transfers "
                   f"({len(outer_transfers)} outer, {len(inner_transfers)} inner)")

        return {
            'signature': signature,
            'slot': slot,
            'account_keys': account_keys,
            'transfers': all_transfers,
            'num_transfers': len(all_transfers),
            'fee': tx.get('meta', {}).get('fee', 0),
            'success': tx.get('meta', {}).get('err') is None
        }

    def _extract_account_keys(self, tx: Dict[str, Any]) -> List[str]:
        """Extract account keys from transaction"""
        message = tx.get('transaction', {}).get('message', {})
        account_keys = message.get('accountKeys', [])

        # Handle both parsed and raw formats
        if account_keys and isinstance(account_keys[0], dict):
            # Parsed format
            return [acc['pubkey'] for acc in account_keys]
        else:
            # Raw format
            return account_keys

    def _parse_outer_instructions(self, tx: Dict[str, Any],
                                  account_keys: List[str]) -> List[TokenTransfer]:
        """Parse outer instructions for token transfers"""
        instructions = tx.get('transaction', {}).get('message', {}).get('instructions', [])
        transfers = []

        for idx, instruction in enumerate(instructions):
            transfer = self._parse_instruction(instruction, account_keys, idx, is_inner=False)
            if transfer:
                transfers.append(transfer)

        return transfers

    def _parse_inner_instructions(self, tx: Dict[str, Any],
                                  account_keys: List[str]) -> List[TokenTransfer]:
        """Parse inner instructions for token transfers"""
        inner_instructions = tx.get('meta', {}).get('innerInstructions', [])
        transfers = []

        for inner_group in inner_instructions:
            outer_index = inner_group.get('index', -1)
            instructions = inner_group.get('instructions', [])

            for idx, instruction in enumerate(instructions):
                stack_height = instruction.get('stackHeight')
                transfer = self._parse_instruction(
                    instruction, account_keys, outer_index,
                    is_inner=True, stack_height=stack_height
                )
                if transfer:
                    transfers.append(transfer)

        return transfers

    def _parse_instruction(self, instruction: Dict[str, Any],
                          account_keys: List[str],
                          instruction_index: int,
                          is_inner: bool = False,
                          stack_height: Optional[int] = None) -> Optional[TokenTransfer]:
        """
        Parse a single instruction for token transfer

        Args:
            instruction: Instruction dictionary
            account_keys: List of account public keys
            instruction_index: Index of instruction
            is_inner: Whether this is an inner instruction
            stack_height: Stack height for CPI tracking

        Returns:
            TokenTransfer if this is a transfer instruction, None otherwise
        """
        program_id = instruction.get('programId', '')

        # Only parse token program instructions
        if program_id not in self.supported_programs:
            return None

        # Check if this is a parsed instruction
        parsed = instruction.get('parsed', {})
        if not parsed:
            # TODO: Handle raw instruction decoding
            return None

        transfer_type = parsed.get('type', '')

        # Only handle transfer and transferChecked
        if transfer_type not in ['transfer', 'transferChecked']:
            return None

        info = parsed.get('info', {})

        # Extract transfer information
        source = info.get('source', '')
        destination = info.get('destination', '')
        authority = info.get('authority')

        # Handle both transfer types
        if transfer_type == 'transferChecked':
            mint = info.get('mint', '')
            token_amount = info.get('tokenAmount', {})
            amount = token_amount.get('amount', '0')
            decimals = token_amount.get('decimals')
        else:  # transfer
            # For regular transfer, we need to infer mint from token balances
            mint = ''  # Will need to be inferred
            amount = info.get('amount', '0')
            decimals = None

        return TokenTransfer(
            source=source,
            destination=destination,
            mint=mint,
            amount=amount,
            decimals=decimals,
            authority=authority,
            transfer_type=transfer_type,
            instruction_index=instruction_index,
            is_inner=is_inner,
            stack_height=stack_height
        )

    def filter_transfers_by_mint(self, transfers: List[TokenTransfer],
                                 mint: str) -> List[TokenTransfer]:
        """Filter transfers by token mint"""
        return [t for t in transfers if t.mint == mint]

    def get_unique_mints(self, transfers: List[TokenTransfer]) -> List[str]:
        """Get list of unique token mints from transfers"""
        mints = {t.mint for t in transfers if t.mint}
        return list(mints)
