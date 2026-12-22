"""
Transaction parser - orchestrates agnostic, DEX-specific, and instruction parsing
"""
from typing import Dict, Any, List

from sandwich.parser_agnostic import AgnosticParser, TokenTransfer, SolTransfer
from sandwich.parser_dex import DexParser, SwapInfo
from sandwich.parser_instructions import InstructionParser, InstructionCall
from log import setup_logger

logger = setup_logger(__name__)


class TransactionParser:
    """
    Main transaction parser that coordinates:
    1. DEX-agnostic parsing (Token Program, System Program, etc.)
    2. DEX-specific parsing (PumpFun, PumpSwap, Raydium, etc.)
    3. All instruction calls (complete execution trace)
    """

    def __init__(self):
        self.agnostic_parser = AgnosticParser()
        self.dex_parser = DexParser()
        self.instruction_parser = InstructionParser()
        logger.info("Initialized TransactionParser")

    def parse_transaction(self, tx: Dict[str, Any]) -> Dict[str, Any]:
        """
        Parse a transaction and extract all relevant information

        Args:
            tx: Transaction dictionary from RPC

        Returns:
            {
                'signature': str,
                'slot': int,
                'account_keys': [str, ...],
                'token_transfers': [TokenTransfer, ...],
                'sol_transfers': [SolTransfer, ...],
                'swaps': [SwapInfo, ...],
                'instructions': [InstructionCall, ...],
                'fee': int,
                'success': bool
            }
        """
        signature = tx.get('transaction', {}).get('signatures', ['unknown'])[0]
        slot = tx.get('slot', tx.get('_slot', 0))

        logger.debug(f"Parsing transaction: {signature}")

        # Extract account keys and instructions
        message = tx.get('transaction', {}).get('message', {})
        account_keys = self._extract_account_keys(message)
        outer_instructions = message.get('instructions', [])
        inner_instructions = tx.get('meta', {}).get('innerInstructions', [])

        # Parse with agnostic parser (Token, System programs)
        agnostic_results = self.agnostic_parser.parse_instructions(
            outer_instructions, inner_instructions
        )
        token_transfers = agnostic_results['token_transfers']
        sol_transfers = agnostic_results['sol_transfers']
        ata_creations = agnostic_results['ata_creations']

        # Parse with DEX-specific parser
        swaps = self.dex_parser.parse_instructions(outer_instructions, account_keys)

        # Parse all instructions (complete execution trace)
        instructions = self.instruction_parser.parse_transaction(
            signature, outer_instructions, inner_instructions, account_keys
        )

        # Extract token balances
        meta = tx.get('meta', {})
        pre_token_balances = meta.get('preTokenBalances', [])
        post_token_balances = meta.get('postTokenBalances', [])

        # Total transfers count
        total_transfers = len(token_transfers) + len(sol_transfers)

        logger.info(
            f"Transaction {signature}: "
            f"{len(token_transfers)} token transfers, "
            f"{len(sol_transfers)} SOL transfers, "
            f"{len(ata_creations)} ATA creations, "
            f"{len(swaps)} DEX swaps, "
            f"{len(instructions)} instructions"
        )

        return {
            'signature': signature,
            'slot': slot,
            'account_keys': account_keys,
            'token_transfers': token_transfers,
            'sol_transfers': sol_transfers,
            'ata_creations': ata_creations,
            'swaps': swaps,
            'instructions': instructions,
            'pre_token_balances': pre_token_balances,
            'post_token_balances': post_token_balances,
            'num_transfers': total_transfers,
            'num_token_transfers': len(token_transfers),
            'num_sol_transfers': len(sol_transfers),
            'num_ata_creations': len(ata_creations),
            'num_swaps': len(swaps),
            'num_instructions': len(instructions),
            'fee': tx.get('meta', {}).get('fee', 0),
            'success': tx.get('meta', {}).get('err') is None
        }

    def _extract_account_keys(self, message: Dict[str, Any]) -> List[str]:
        """Extract account keys from message"""
        account_keys = message.get('accountKeys', [])

        # Handle both parsed and raw formats
        if account_keys and isinstance(account_keys[0], dict):
            # Parsed format
            return [acc['pubkey'] for acc in account_keys]
        else:
            # Raw format
            return account_keys

    # Legacy compatibility methods
    def filter_transfers_by_mint(
        self,
        transfers: List[TokenTransfer],
        mint: str
    ) -> List[TokenTransfer]:
        """Filter token transfers by mint"""
        return [t for t in transfers if t.mint == mint]

    def get_unique_mints(self, transfers: List[TokenTransfer]) -> List[str]:
        """Get list of unique token mints from transfers"""
        mints = {t.mint for t in transfers if t.mint}
        return list(mints)
