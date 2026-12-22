"""
DEX-specific parser for identifying and parsing DEX swap operations
"""
from typing import Dict, Any, Optional, List
from dataclasses import dataclass, field
from abc import ABC, abstractmethod

from sandwich.idl_parser import IdlInstructionParser, DecodedInstruction
from sandwich.programs import (
    PumpFunProgram,
    PumpSwapProgram,
    get_program_name,
    is_dex_program
)
from log import setup_logger

logger = setup_logger(__name__)


@dataclass
class SwapInfo:
    """Parsed swap information from a DEX"""
    dex_name: str
    dex_program: str
    pool: Optional[str]
    user: Optional[str]
    input_mint: Optional[str]
    input_amount: Optional[str]
    output_mint: Optional[str]
    output_amount: Optional[str]
    instruction_index: int
    swap_type: Optional[str]  # 'buy', 'sell', 'swap', etc.
    # IDL decoding details (filled when the program has an IDL)
    accounts: Dict[str, str] = field(default_factory=dict)  # account name -> address
    args: Dict[str, Any] = field(default_factory=dict)      # argument name -> value
    decode_error: Optional[str] = None

    def __repr__(self):
        return (f"SwapInfo(dex={self.dex_name}, type={self.swap_type}, "
                f"pool={self.pool[:8] if self.pool else 'N/A'}...)")


class DexAdapter(ABC):
    """Base class for DEX-specific parsers"""

    @abstractmethod
    def supports(self, program_id: str) -> bool:
        """Check if this adapter supports the given program"""
        pass

    @abstractmethod
    def parse_instruction(
        self,
        instruction: Dict[str, Any],
        instruction_index: int,
        account_keys: List[str]
    ) -> Optional[SwapInfo]:
        """Parse a DEX instruction"""
        pass


class PumpDexAdapter(DexAdapter):
    """Shared adapter logic for Pump.fun Bonding Curve and PumpSwap AMM"""

    PROGRAM_ID: str
    DEX_NAME: str

    def __init__(self):
        logger.info(f"Initialized {self.__class__.__name__}")

    def supports(self, program_id: str) -> bool:
        return program_id == self.PROGRAM_ID

    def parse_instruction(
        self,
        instruction: Dict[str, Any],
        instruction_index: int,
        account_keys: List[str]
    ) -> Optional[SwapInfo]:
        """
        Fallback parsing used when the IDL does not match the instruction

        Only extracts basic info from the account structure.
        """
        program_id = instruction.get('programId', '')
        if program_id != self.PROGRAM_ID:
            return None

        accounts = instruction.get('accounts', [])
        data = instruction.get('data', '')

        # Basic info from account structure (from design doc reference)
        # Based on temp.json analysis:
        # accounts[0] = pool authority (EzZ5197Upg6siYQKT9GzuATtqZXeyXV7rPKiAACEUXjt)
        # accounts[1] = user (ApX2h3fi5KSuveQP2nkaNxefv9L4dPf2asE9DUwvZDx1)
        pool = accounts[0] if len(accounts) > 0 else None
        user = accounts[1] if len(accounts) > 1 else None

        return SwapInfo(
            dex_name=self.DEX_NAME,
            dex_program=self.PROGRAM_ID,
            pool=pool,
            user=user,
            input_mint=None,  # Need instruction decoding
            input_amount=None,
            output_mint=None,
            output_amount=None,
            instruction_index=instruction_index,
            swap_type=None  # Need instruction decoding
        )


class PumpFunAdapter(PumpDexAdapter):
    """Adapter for Pump.fun Bonding Curve"""

    PROGRAM_ID = PumpFunProgram.ID
    DEX_NAME = "PumpFun"


class PumpSwapAdapter(PumpDexAdapter):
    """Adapter for PumpSwap AMM"""

    PROGRAM_ID = PumpSwapProgram.ID
    DEX_NAME = "PumpSwap"


class DexParser:
    """Main DEX parser: IDL based parsing first, adapter registry as fallback"""

    def __init__(self):
        self.adapters: List[DexAdapter] = []
        self.idl_parser = IdlInstructionParser()
        self._register_default_adapters()
        logger.info("Initialized DexParser")

    def _register_default_adapters(self):
        """Register built-in DEX adapters"""
        self.register_adapter(PumpFunAdapter())
        self.register_adapter(PumpSwapAdapter())

    def register_adapter(self, adapter: DexAdapter):
        """Register a DEX adapter"""
        self.adapters.append(adapter)
        logger.info(f"Registered adapter: {adapter.__class__.__name__}")

    def parse_instruction(
        self,
        instruction: Dict[str, Any],
        instruction_index: int,
        account_keys: List[str]
    ) -> Optional[SwapInfo]:
        """
        Parse a DEX instruction

        The IDL is located by program id: if the program has an IDL and the
        discriminator matches, the instruction name, named accounts and
        arguments are decoded from it. Otherwise the instruction is left to
        the registered adapters, keeping the original handling.
        """
        decoded = self.idl_parser.parse(instruction, account_keys)
        if decoded is not None:
            return self._build_swap_info(decoded, instruction_index)

        program_id = instruction.get('programId', '')
        for adapter in self.adapters:
            if adapter.supports(program_id):
                return adapter.parse_instruction(
                    instruction, instruction_index, account_keys
                )

        return None

    def _build_swap_info(
        self,
        decoded: DecodedInstruction,
        instruction_index: int
    ) -> SwapInfo:
        """Build SwapInfo from the IDL parsing result"""
        dex_name = get_program_name(decoded.program_id)
        if not is_dex_program(decoded.program_id):
            dex_name = decoded.program_name

        return SwapInfo(
            dex_name=dex_name,
            dex_program=decoded.program_id,
            pool=decoded.accounts.get('pool') or decoded.accounts.get('bonding_curve'),
            user=decoded.accounts.get('user'),
            input_mint=None,
            input_amount=None,
            output_mint=None,
            output_amount=None,
            instruction_index=instruction_index,
            swap_type=decoded.instruction_name,
            accounts=decoded.accounts,
            args=decoded.args,
            decode_error=decoded.decode_error
        )

    def parse_instructions(
        self,
        outer_instructions: List[Dict[str, Any]],
        account_keys: List[str]
    ) -> List[SwapInfo]:
        """
        Parse all instructions for DEX swaps

        Note: Only parses outer instructions as DEX calls are typically top-level
        """
        swaps = []

        for idx, instruction in enumerate(outer_instructions):
            swap = self.parse_instruction(instruction, idx, account_keys)
            if swap:
                swaps.append(swap)

        logger.info(f"Parsed {len(swaps)} DEX swaps")
        return swaps
