"""
Instruction parser for all program calls

This module parses all instructions and creates a comprehensive call graph,
regardless of whether we have DEX-specific adapters for them.
"""
from typing import List, Dict, Any, Optional
from dataclasses import dataclass, field

from sandwich.parsing.idl import IdlInstructionParser, DecodedInstruction
from sandwich.parsing.programs import (
    InstructionFilter,
    get_program_name,
    get_instruction_name,
    is_builtin_program,
    is_dex_program
)
from log import setup_logger

logger = setup_logger(__name__)


@dataclass
class InstructionCall:
    """Represents a program instruction call"""
    instruction_id: str  # Unique ID: "tx_sig:outer_idx:inner_idx"
    program_id: str
    program_name: str
    instruction_type: Optional[str]  # None if unparsed
    instruction_name: str  # Formatted name

    # Position in transaction
    outer_index: int
    inner_index: Optional[int]  # None for outer instructions
    is_inner: bool
    stack_height: Optional[int]

    # Accounts involved
    accounts: List[str]

    # Raw data
    data: Optional[str]  # Base58 encoded instruction data

    # Metadata
    is_builtin: bool
    is_dex: bool
    is_parsed: bool

    # IDL decoded arguments (empty when the instruction is not IDL decoded)
    args: Dict[str, Any] = field(default_factory=dict)

    def __repr__(self):
        inner_str = f":{self.inner_index}" if self.inner_index is not None else ""
        return f"InstructionCall({self.instruction_name} @ {self.outer_index}{inner_str})"


class InstructionParser:
    """
    Parse all program instructions into a unified structure

    This provides a complete view of transaction execution flow,
    regardless of whether we have specific adapters for each program.
    """

    def __init__(self):
        self.idl_parser = IdlInstructionParser()
        logger.info("Initialized InstructionParser")

    def parse_transaction(
        self,
        signature: str,
        outer_instructions: List[Dict[str, Any]],
        inner_instructions: List[Dict[str, Any]],
        account_keys: List[str],
        token_accounts: List[Any] = ()
    ) -> List[InstructionCall]:
        """
        Parse all instructions from a transaction

        Args:
            signature: Transaction signature
            outer_instructions: Top-level instructions
            inner_instructions: CPI instructions grouped by outer index
            account_keys: List of all account public keys
            token_accounts: wallet -> token account -> mint relations parsed from the
                same transaction (used to drop WSOL wrap/unwrap bookkeeping)

        Returns:
            List of InstructionCall objects
        """
        calls = []
        filtered_instruction_ids = set()  # Track filtered instructions for cascading

        # Parse outer instructions
        for idx, instruction in enumerate(outer_instructions):
            call = self._parse_instruction(
                signature=signature,
                instruction=instruction,
                outer_index=idx,
                inner_index=None,
                account_keys=account_keys
            )

            # print("call type, call args", call.instruction_type, call.args)


            if not call:
                continue

            # Check if should be filtered
            if InstructionFilter.should_skip(call.program_id, call.instruction_type):
                filtered_instruction_ids.add(call.instruction_id)
                continue

            # WSOL 包装/赎回（syncNative / closeAccount）不是 attack 语义
            if InstructionFilter.should_skip_wsol_conversion(call, token_accounts):
                filtered_instruction_ids.add(call.instruction_id)
                continue

            calls.append(call)

        # Parse inner instructions with cascading filter
        for inner_group in inner_instructions:
            outer_idx = inner_group.get('index', -1)
            instructions = inner_group.get('instructions', [])

            for inner_idx, instruction in enumerate(instructions):
                stack_height = instruction.get('stackHeight')
                call = self._parse_instruction(
                    signature=signature,
                    instruction=instruction,
                    outer_index=outer_idx,
                    inner_index=inner_idx,
                    account_keys=account_keys,
                    stack_height=stack_height
                )

                if not call:
                    continue

                # Cascading filter: skip if parent is filtered
                if InstructionFilter.should_skip_with_children(call.instruction_id, filtered_instruction_ids):
                    continue

                # Check if should be filtered
                if InstructionFilter.should_skip(call.program_id, call.instruction_type):
                    filtered_instruction_ids.add(call.instruction_id)
                    continue

                # WSOL 包装/赎回（syncNative / closeAccount）不是 attack 语义
                if InstructionFilter.should_skip_wsol_conversion(call, token_accounts):
                    filtered_instruction_ids.add(call.instruction_id)
                    continue

                calls.append(call)

        logger.info(f"Parsed {len(calls)} instruction calls ({len(filtered_instruction_ids)} filtered)")
        return calls

    def _parse_instruction(
        self,
        signature: str,
        instruction: Dict[str, Any],
        outer_index: int,
        inner_index: Optional[int],
        account_keys: List[str],
        stack_height: Optional[int] = None
    ) -> Optional[InstructionCall]:
        """Parse a single instruction"""

        program_id = instruction.get('programId', '')
        if not program_id:
            return None

        # Try to get parsed info (some programs return a plain string here)
        parsed = instruction.get('parsed', {})
        if not isinstance(parsed, dict):
            parsed = {}
        data = instruction.get('data')
        instruction_type = None
        is_parsed = False
        args: Dict[str, Any] = {}
        decoded: Optional[DecodedInstruction] = None

        if parsed:
            instruction_type = parsed.get('type')
            is_parsed = True
        else:
            # Raw instruction: decode it with the IDL of its program (if any)
            decoded = self.idl_parser.parse(instruction, account_keys)
            if decoded is not None:
                instruction_type = decoded.instruction_name
                args = decoded.args
                is_parsed = True

        # Get accounts
        accounts = self._extract_accounts(instruction, account_keys)

        # Build instruction ID
        inner_str = f":{inner_index}" if inner_index is not None else ""
        instruction_id = f"{signature}:{outer_index}{inner_str}"

        # Metadata
        is_builtin = is_builtin_program(program_id)
        is_dex = is_dex_program(program_id)

        if decoded is not None and not is_dex:
            # Program outside the registry: use the IDL metadata name
            program_name = decoded.program_name
            instruction_name = f"{program_name}::{instruction_type}"
        else:
            program_name = get_program_name(program_id)
            instruction_name = get_instruction_name(program_id, instruction_type)


        return InstructionCall(
            instruction_id=instruction_id,
            program_id=program_id,
            program_name=program_name,
            instruction_type=instruction_type,
            instruction_name=instruction_name,
            outer_index=outer_index,
            inner_index=inner_index,
            is_inner=inner_index is not None,
            stack_height=stack_height,
            accounts=accounts,
            data=data,
            is_builtin=is_builtin,
            is_dex=is_dex,
            is_parsed=is_parsed,
            args=args
        )

    def _extract_accounts(
        self,
        instruction: Dict[str, Any],
        account_keys: List[str]
    ) -> List[str]:
        """
        Extract account addresses from instruction

        Handles both parsed format (with indices) and raw format (with addresses)
        """
        # Try parsed format first
        parsed = instruction.get('parsed', {})
        if isinstance(parsed, dict) and parsed:
            # Accounts are embedded in info dict for parsed instructions
            # We'll try to extract them, but this is format-dependent
            info = parsed.get('info', {})
            if not isinstance(info, dict):
                info = {}
            # Collect all values that look like pubkeys (44 chars, base58)
            accounts = []
            for value in info.values():
                if isinstance(value, str) and len(value) == 44:
                    accounts.append(value)
            return accounts

        # Try raw format (accounts as array of indices or addresses)
        accounts_raw = instruction.get('accounts', [])
        accounts = []

        for acc in accounts_raw:
            if isinstance(acc, int):
                # Account index - resolve from account_keys
                if 0 <= acc < len(account_keys):
                    accounts.append(account_keys[acc])
            elif isinstance(acc, str):
                # Direct address
                accounts.append(acc)

        return accounts

    def get_instruction_tree(self, calls: List[InstructionCall]) -> Dict[str, Any]:
        """
        Build a tree structure showing instruction hierarchy

        Returns:
            Tree structure for visualization
        """
        tree = {
            'outer': [],
            'by_program': {}
        }

        for call in calls:
            # Group by outer index
            if not call.is_inner:
                tree['outer'].append(call)

            # Group by program
            if call.program_id not in tree['by_program']:
                tree['by_program'][call.program_id] = []
            tree['by_program'][call.program_id].append(call)

        return tree

    def get_statistics(self, calls: List[InstructionCall]) -> Dict[str, Any]:
        """Get statistics about parsed instructions"""
        stats = {
            'total': len(calls),
            'outer': sum(1 for c in calls if not c.is_inner),
            'inner': sum(1 for c in calls if c.is_inner),
            'parsed': sum(1 for c in calls if c.is_parsed),
            'unparsed': sum(1 for c in calls if not c.is_parsed),
            'builtin': sum(1 for c in calls if c.is_builtin),
            'dex': sum(1 for c in calls if c.is_dex),
            'by_program': {}
        }

        for call in calls:
            prog_name = call.program_name
            if prog_name not in stats['by_program']:
                stats['by_program'][prog_name] = 0
            stats['by_program'][prog_name] += 1

        return stats
