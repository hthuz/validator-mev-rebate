"""
Transaction parser - orchestrates agnostic and instruction parsing
"""
from typing import Dict, Any, List

from sandwich.parsing.transfers import AgnosticParser, TokenTransfer, SolTransfer
from sandwich.parsing.instructions import InstructionParser, InstructionCall
from sandwich.parsing.token_accounts import TokenAccountParser
from log import setup_logger

logger = setup_logger(__name__)


class TransactionParser:
    """
    Main transaction parser that coordinates:
    1. DEX-agnostic parsing (Token Program, System Program, etc.)
    2. All instruction calls (complete execution trace, IDL decoded)
    """

    def __init__(self):
        self.agnostic_parser = AgnosticParser()
        self.instruction_parser = InstructionParser()
        self.token_account_parser = TokenAccountParser()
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
                'instructions': [InstructionCall, ...],
                'token_accounts': [TokenAccountRelation, ...],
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

        # wallet -> token account -> mint 关系：指令与 pre/post balances 统一汇总去重
        meta = tx.get('meta', {})
        pre_token_balances = meta.get('preTokenBalances', [])
        post_token_balances = meta.get('postTokenBalances', [])
        token_accounts = self.token_account_parser.parse(
            outer_instructions, inner_instructions, account_keys,
            pre_token_balances, post_token_balances
        )

        # Parse all instructions (complete execution trace)
        instructions = self.instruction_parser.parse_transaction(
            signature, outer_instructions, inner_instructions, account_keys,
            token_accounts=token_accounts
        )

        # Total transfers count
        total_transfers = len(token_transfers) + len(sol_transfers)

        logger.info(
            f"Transaction {signature}: "
            f"{len(token_transfers)} token transfers, "
            f"{len(sol_transfers)} SOL transfers, "
            f"{len(token_accounts)} token account relations, "
            f"{len(instructions)} instructions"
        )

        return {
            'signature': signature,
            'slot': slot,
            'account_keys': account_keys,
            'token_transfers': token_transfers,
            'sol_transfers': sol_transfers,
            'token_accounts': token_accounts,
            'instructions': instructions,
            'pre_token_balances': pre_token_balances,
            'post_token_balances': post_token_balances,
            'num_transfers': total_transfers,
            'num_token_transfers': len(token_transfers),
            'num_sol_transfers': len(sol_transfers),
            'num_token_accounts': len(token_accounts),
            'num_instructions': len(instructions),
            'fee': meta.get('fee', 0),
            'success': meta.get('err') is None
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
