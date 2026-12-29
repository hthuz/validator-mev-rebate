"""
DEX-agnostic instruction parser for common Solana programs
"""
from typing import List, Dict, Any, Optional
from dataclasses import dataclass

from sandwich.parsing.programs import (
    SystemProgram,
    TokenProgram,
    Token2022Program,
    AssociatedTokenProgram
)
from log import setup_logger

logger = setup_logger(__name__)


@dataclass
class TokenTransfer:
    """Token transfer (SPL Token or Token-2022)"""
    source: str
    destination: str
    mint: str
    amount: str  # Raw amount
    decimals: Optional[int]
    authority: Optional[str]
    transfer_type: str  # 'transfer' or 'transferChecked'
    instruction_index: int
    is_inner: bool
    stack_height: Optional[int]

    def __repr__(self):
        return (f"TokenTransfer(from={self.source[:8]}..., to={self.destination[:8]}..., "
                f"mint={self.mint[:8]}..., amount={self.amount})")


@dataclass
class SolTransfer:
    """Native SOL transfer (System Program)"""
    source: str
    destination: str
    lamports: str  # Raw lamports amount
    instruction_index: int
    is_inner: bool
    stack_height: Optional[int]

    def __repr__(self):
        return (f"SolTransfer(from={self.source[:8]}..., to={self.destination[:8]}..., "
                f"lamports={self.lamports})")


@dataclass
class AssociatedTokenAccountCreation:
    """Associated Token Account creation"""
    account: str  # The created token account
    wallet: str   # Owner wallet
    mint: str     # Token mint
    instruction_type: str  # 'create' or 'createIdempotent'
    instruction_index: int
    is_inner: bool
    stack_height: Optional[int]

    def __repr__(self):
        return (f"AssociatedTokenAccountCreation({self.wallet[:8]}... owns "
                f"{self.account[:8]}... for mint {self.mint[:8]}...)")


@dataclass
class TokenAccountClose:
    """Token account close (SPL Token or Token-2022 closeAccount)"""
    account: str      # The closed token account
    owner: str        # Owner wallet
    destination: str  # Lamports receiver
    instruction_type: str  # 'closeAccount'
    instruction_index: int
    is_inner: bool
    stack_height: Optional[int]

    def __repr__(self):
        return (f"TokenAccountClose({self.owner[:8]}... owns "
                f"{self.account[:8]}...)")


class AgnosticParser:
    """Parse common Solana program instructions (Token, System, etc.)"""

    def __init__(self):
        self.supported_programs = {
            TokenProgram.ID,
            Token2022Program.ID,
            SystemProgram.ID,
            AssociatedTokenProgram.ID
        }
        logger.info("Initialized AgnosticParser")

    def parse_instruction(
        self,
        instruction: Dict[str, Any],
        instruction_index: int,
        is_inner: bool = False,
        stack_height: Optional[int] = None
    ) -> Optional[Any]:
        """
        Parse a single instruction

        Returns:
            TokenTransfer, SolTransfer, AssociatedTokenAccountCreation,
            TokenAccountClose, or None
        """
        program_id = instruction.get('programId', '')

        if program_id not in self.supported_programs:
            return None

        # Token programs
        if program_id in {TokenProgram.ID, Token2022Program.ID}:
            return self._parse_token_instruction(
                instruction, instruction_index, is_inner, stack_height
            )

        # System program
        if program_id == SystemProgram.ID:
            return self._parse_system_instruction(
                instruction, instruction_index, is_inner, stack_height
            )

        # Associated Token Program
        if program_id == AssociatedTokenProgram.ID:
            return self._parse_associated_token_instruction(
                instruction, instruction_index, is_inner, stack_height
            )

        return None

    def _parse_token_instruction(
        self,
        instruction: Dict[str, Any],
        instruction_index: int,
        is_inner: bool,
        stack_height: Optional[int]
    ) -> Optional[Any]:
        """Parse SPL Token or Token-2022 instruction (transfer / closeAccount)"""
        parsed = instruction.get('parsed', {})
        if not parsed:
            return None

        transfer_type = parsed.get('type', '')
        if transfer_type == TokenProgram.Instructions.CLOSE_ACCOUNT:
            return self._parse_close_account(
                instruction, instruction_index, is_inner, stack_height
            )
        if transfer_type not in [TokenProgram.Instructions.TRANSFER,
                                 TokenProgram.Instructions.TRANSFER_CHECKED]:
            return None

        info = parsed.get('info', {})
        source = info.get('source', '')
        destination = info.get('destination', '')
        authority = info.get('authority')

        # Handle both transfer types
        if transfer_type == TokenProgram.Instructions.TRANSFER_CHECKED:
            mint = info.get('mint', '')
            token_amount = info.get('tokenAmount', {})
            amount = token_amount.get('amount', '0')
            decimals = token_amount.get('decimals')
        else:  # transfer
            mint = ''  # Need to infer from context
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

    def _parse_close_account(
        self,
        instruction: Dict[str, Any],
        instruction_index: int,
        is_inner: bool,
        stack_height: Optional[int]
    ) -> Optional[TokenAccountClose]:
        """closeAccount 的 owner 字段就是账户归属，用来补 own 边"""
        info = instruction.get('parsed', {}).get('info', {})
        account = info.get('account', '')
        owner = info.get('owner', '')

        if not (account and owner):
            return None

        return TokenAccountClose(
            account=account,
            owner=owner,
            destination=info.get('destination', ''),
            instruction_type=TokenProgram.Instructions.CLOSE_ACCOUNT,
            instruction_index=instruction_index,
            is_inner=is_inner,
            stack_height=stack_height
        )

    def _parse_system_instruction(
        self,
        instruction: Dict[str, Any],
        instruction_index: int,
        is_inner: bool,
        stack_height: Optional[int]
    ) -> Optional[SolTransfer]:
        """Parse System Program instruction"""
        parsed = instruction.get('parsed', {})
        if not parsed:
            return None

        instruction_type = parsed.get('type', '')
        if instruction_type != SystemProgram.Instructions.TRANSFER:
            return None

        info = parsed.get('info', {})
        source = info.get('source', '')
        destination = info.get('destination', '')
        lamports = str(info.get('lamports', '0'))

        return SolTransfer(
            source=source,
            destination=destination,
            lamports=lamports,
            instruction_index=instruction_index,
            is_inner=is_inner,
            stack_height=stack_height
        )

    def _parse_associated_token_instruction(
        self,
        instruction: Dict[str, Any],
        instruction_index: int,
        is_inner: bool,
        stack_height: Optional[int]
    ) -> Optional[AssociatedTokenAccountCreation]:
        """Parse Associated Token Program instruction"""
        parsed = instruction.get('parsed', {})
        if not parsed:
            return None

        instruction_type = parsed.get('type', '')
        if instruction_type not in [AssociatedTokenProgram.Instructions.CREATE,
                                    AssociatedTokenProgram.Instructions.CREATE_IDEMPOTENT]:
            return None

        info = parsed.get('info', {})
        account = info.get('account', '')
        wallet = info.get('wallet', '')
        mint = info.get('mint', '')

        if not (account and wallet and mint):
            return None

        return AssociatedTokenAccountCreation(
            account=account,
            wallet=wallet,
            mint=mint,
            instruction_type=instruction_type,
            instruction_index=instruction_index,
            is_inner=is_inner,
            stack_height=stack_height
        )

    def parse_instructions(
        self,
        outer_instructions: List[Dict[str, Any]],
        inner_instructions: List[Dict[str, Any]]
    ) -> Dict[str, List]:
        """
        Parse all instructions

        Returns:
            {
                'token_transfers': [TokenTransfer, ...],
                'sol_transfers': [SolTransfer, ...],
                'ata_creations': [AssociatedTokenAccountCreation, ...],
                'account_closes': [TokenAccountClose, ...]
            }
        """
        token_transfers = []
        sol_transfers = []
        ata_creations = []
        account_closes = []

        # Parse outer instructions
        for idx, instruction in enumerate(outer_instructions):
            result = self.parse_instruction(instruction, idx, is_inner=False)
            if isinstance(result, TokenTransfer):
                token_transfers.append(result)
            elif isinstance(result, SolTransfer):
                sol_transfers.append(result)
            elif isinstance(result, AssociatedTokenAccountCreation):
                ata_creations.append(result)
            elif isinstance(result, TokenAccountClose):
                account_closes.append(result)

        # Parse inner instructions
        for inner_group in inner_instructions:
            outer_index = inner_group.get('index', -1)
            instructions = inner_group.get('instructions', [])

            for instruction in instructions:
                stack_height = instruction.get('stackHeight')
                result = self.parse_instruction(
                    instruction, outer_index, is_inner=True, stack_height=stack_height
                )
                if isinstance(result, TokenTransfer):
                    token_transfers.append(result)
                elif isinstance(result, SolTransfer):
                    sol_transfers.append(result)
                elif isinstance(result, AssociatedTokenAccountCreation):
                    ata_creations.append(result)
                elif isinstance(result, TokenAccountClose):
                    account_closes.append(result)

        logger.info(f"Parsed {len(token_transfers)} token transfers, "
                   f"{len(sol_transfers)} SOL transfers, "
                   f"{len(ata_creations)} ATA creations, "
                   f"{len(account_closes)} account closes")

        return {
            'token_transfers': token_transfers,
            'sol_transfers': sol_transfers,
            'ata_creations': ata_creations,
            'account_closes': account_closes
        }
