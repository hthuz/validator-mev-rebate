"""
Solana program constants and instruction types

Centralized management of program IDs and instruction types
to avoid hardcoding strings throughout the codebase.
"""
from typing import Optional

# ============================================================================
# Built-in Programs (Solana native programs)
# ============================================================================

class SystemProgram:
    """System Program - native Solana program for account management"""
    ID = "11111111111111111111111111111111"

    class Instructions:
        CREATE_ACCOUNT = "createAccount"
        ASSIGN = "assign"
        TRANSFER = "transfer"
        CREATE_ACCOUNT_WITH_SEED = "createAccountWithSeed"
        ADVANCE_NONCE_ACCOUNT = "advanceNonceAccount"
        WITHDRAW_NONCE_ACCOUNT = "withdrawNonceAccount"
        INITIALIZE_NONCE_ACCOUNT = "initializeNonceAccount"
        AUTHORIZE_NONCE_ACCOUNT = "authorizeNonceAccount"
        ALLOCATE = "allocate"
        ALLOCATE_WITH_SEED = "allocateWithSeed"
        ASSIGN_WITH_SEED = "assignWithSeed"
        TRANSFER_WITH_SEED = "transferWithSeed"


class TokenProgram:
    """SPL Token Program"""
    ID = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"

    class Instructions:
        INITIALIZE_MINT = "initializeMint"
        INITIALIZE_ACCOUNT = "initializeAccount"
        INITIALIZE_MULTISIG = "initializeMultisig"
        TRANSFER = "transfer"
        APPROVE = "approve"
        REVOKE = "revoke"
        SET_AUTHORITY = "setAuthority"
        MINT_TO = "mintTo"
        BURN = "burn"
        CLOSE_ACCOUNT = "closeAccount"
        FREEZE_ACCOUNT = "freezeAccount"
        THAW_ACCOUNT = "thawAccount"
        TRANSFER_CHECKED = "transferChecked"
        APPROVE_CHECKED = "approveChecked"
        MINT_TO_CHECKED = "mintToChecked"
        BURN_CHECKED = "burnChecked"
        INITIALIZE_ACCOUNT2 = "initializeAccount2"
        SYNC_NATIVE = "syncNative"
        INITIALIZE_ACCOUNT3 = "initializeAccount3"
        INITIALIZE_MULTISIG2 = "initializeMultisig2"
        INITIALIZE_MINT2 = "initializeMint2"
        GET_ACCOUNT_DATA_SIZE = "getAccountDataSize"
        INITIALIZE_IMMUTABLE_OWNER = "initializeImmutableOwner"
        AMOUNT_TO_UI_AMOUNT = "amountToUiAmount"
        UI_AMOUNT_TO_AMOUNT = "uiAmountToAmount"


class Token2022Program:
    """Token-2022 Program (Token Extensions)"""
    ID = "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb"

    # Same instructions as TokenProgram
    Instructions = TokenProgram.Instructions


class AssociatedTokenProgram:
    """Associated Token Account Program"""
    ID = "ATokenGPvbdGVxr1b2hvZbsiqW5xWH25efTNsLJA8knL"

    class Instructions:
        CREATE = "create"
        CREATE_IDEMPOTENT = "createIdempotent"
        RECOVER_NESTED = "recoverNested"


class ComputeBudgetProgram:
    """Compute Budget Program - for setting compute limits"""
    ID = "ComputeBudget111111111111111111111111111111"

    class Instructions:
        REQUEST_UNITS = "requestUnits"  # Deprecated
        REQUEST_HEAP_FRAME = "requestHeapFrame"
        SET_COMPUTE_UNIT_LIMIT = "setComputeUnitLimit"
        SET_COMPUTE_UNIT_PRICE = "setComputeUnitPrice"
        SET_LOADED_ACCOUNTS_DATA_SIZE_LIMIT = "setLoadedAccountsDataSizeLimit"


class MemoProgram:
    """Memo Program - for adding memos to transactions"""
    ID = "MemoSq4gqABAXKb96qnH8TysNcWxMyWCqXgDLGmfcHr"
    # Memo program has no structured instructions


class AddressLookupTableProgram:
    """Address Lookup Table Program"""
    ID = "AddressLookupTab1e1111111111111111111111111"

    class Instructions:
        CREATE_LOOKUP_TABLE = "createLookupTable"
        FREEZE_LOOKUP_TABLE = "freezeLookupTable"
        EXTEND_LOOKUP_TABLE = "extendLookupTable"
        DEACTIVATE_LOOKUP_TABLE = "deactivateLookupTable"
        CLOSE_LOOKUP_TABLE = "closeLookupTable"


# ============================================================================
# DEX Programs (Third-party)
# ============================================================================

class PumpFunProgram:
    """Pump.fun Bonding Curve program"""
    ID = "6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P"

    class Instructions:
        BUY = "buy"
        SELL = "sell"


class PumpSwapProgram:
    """PumpSwap AMM program"""
    ID = "pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA"

    class Instructions:
        BUY = "buy"
        SELL = "sell"


class RaydiumProgram:
    """Raydium AMM"""
    ID = "675kPX9MHTjS2zt1qfr1NYHuzeLXfQM9H24wFSUt1Mp8"

    class Instructions:
        SWAP = "swap"
        DEPOSIT = "deposit"
        WITHDRAW = "withdraw"


class OrcaProgram:
    """Orca Whirlpool"""
    ID = "whirLbMiicVdio4qvUfM5KAg6Ct8VwpYzGff3uctyCc"

    class Instructions:
        SWAP = "swap"


# ============================================================================
# Instruction Discriminators
# ============================================================================

# Anchor discriminators: sha256("global:<instruction_name>")[:8]
# Only buy/sell related methods are decoded (arguments are not parsed).
PUMP_FUN_BUY_SELL_DISCRIMINATORS = {
    "buy": bytes([102, 6, 61, 18, 1, 218, 235, 234]),
    "buy_v2": bytes([184, 23, 238, 97, 103, 197, 211, 61]),
    "buy_v3": bytes([7, 5, 29, 196, 245, 23, 101, 80]),
    "buy_exact_sol_in": bytes([56, 252, 116, 8, 158, 223, 205, 95]),
    "buy_exact_quote_in_v2": bytes([194, 171, 28, 70, 104, 77, 91, 47]),
    "buy_exact_quote_in_v3": bytes([225, 247, 80, 30, 213, 179, 132, 136]),
    "sell": bytes([51, 230, 133, 164, 1, 127, 131, 173]),
    "sell_v2": bytes([93, 246, 130, 60, 231, 233, 64, 178]),
    "sell_v3": bytes([28, 146, 222, 119, 38, 196, 105, 213]),
}

PUMP_SWAP_DISCRIMINATORS = {
    "buy": PUMP_FUN_BUY_SELL_DISCRIMINATORS["buy"],
    "sell": PUMP_FUN_BUY_SELL_DISCRIMINATORS["sell"],
}

INSTRUCTION_DISCRIMINATORS = {
    PumpFunProgram.ID: {disc: name for name, disc in PUMP_FUN_BUY_SELL_DISCRIMINATORS.items()},
    PumpSwapProgram.ID: {disc: name for name, disc in PUMP_SWAP_DISCRIMINATORS.items()},
}

BASE58_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
_BASE58_INDEX = {char: idx for idx, char in enumerate(BASE58_ALPHABET)}


def decode_base58(data: str) -> bytes:
    """Decode a base58 string (raw instruction data) into bytes"""
    num = 0
    for char in data:
        index = _BASE58_INDEX.get(char)
        if index is None:
            raise ValueError(f"Invalid base58 character: {char}")
        num = num * 58 + index

    raw = num.to_bytes((num.bit_length() + 7) // 8, "big")
    leading_zeros = len(data) - len(data.lstrip("1"))
    return b"\x00" * leading_zeros + raw


def get_instruction_type_from_data(program_id: str, data: Optional[str]) -> Optional[str]:
    """
    Resolve the invoked method name from raw (base58) instruction data

    Only the first 8 bytes (Anchor discriminator) are decoded;
    instruction arguments are ignored.
    """
    discriminators = INSTRUCTION_DISCRIMINATORS.get(program_id)
    if discriminators is None or not isinstance(data, str):
        return None

    try:
        raw = decode_base58(data)
    except ValueError:
        return None

    return discriminators.get(raw[:8])


# ============================================================================
# Program Registry
# ============================================================================

BUILTIN_PROGRAMS = {
    SystemProgram.ID: SystemProgram,
    TokenProgram.ID: TokenProgram,
    Token2022Program.ID: Token2022Program,
    AssociatedTokenProgram.ID: AssociatedTokenProgram,
    ComputeBudgetProgram.ID: ComputeBudgetProgram,
    MemoProgram.ID: MemoProgram,
    AddressLookupTableProgram.ID: AddressLookupTableProgram,
}

DEX_PROGRAMS = {
    PumpFunProgram.ID: PumpFunProgram,
    PumpSwapProgram.ID: PumpSwapProgram,
    RaydiumProgram.ID: RaydiumProgram,
    OrcaProgram.ID: OrcaProgram,
}

ALL_PROGRAMS = {**BUILTIN_PROGRAMS, **DEX_PROGRAMS}


# ============================================================================
# Instruction Filtering Rules
# ============================================================================

class InstructionFilter:
    """
    Rules for filtering out low-relevance instructions

    These instructions are typically not relevant for MEV/sandwich detection:
    - Compute budget settings (affects fees but not logic)
    - Memo operations (no state changes)
    - Some account management operations
    """

    # Instructions to skip entirely (never add to graph)
    SKIP_INSTRUCTIONS = {
        (ComputeBudgetProgram.ID, ComputeBudgetProgram.Instructions.SET_COMPUTE_UNIT_LIMIT),
        (ComputeBudgetProgram.ID, ComputeBudgetProgram.Instructions.SET_COMPUTE_UNIT_PRICE),
        (ComputeBudgetProgram.ID, ComputeBudgetProgram.Instructions.REQUEST_HEAP_FRAME),
        (ComputeBudgetProgram.ID, ComputeBudgetProgram.Instructions.SET_LOADED_ACCOUNTS_DATA_SIZE_LIMIT),
        (ComputeBudgetProgram.ID, None),
        # Skip token program transfer because they are handled by agnostic parser
        (TokenProgram.ID, TokenProgram.Instructions.TRANSFER),
        (TokenProgram.ID, TokenProgram.Instructions.TRANSFER_CHECKED),
        (Token2022Program.ID, Token2022Program.Instructions.TRANSFER),
        (Token2022Program.ID, Token2022Program.Instructions.TRANSFER_CHECKED),
        (SystemProgram.ID, SystemProgram.Instructions.TRANSFER),
        # Skip Associated Token Program (redundant with token balances)
        (AssociatedTokenProgram.ID, AssociatedTokenProgram.Instructions.CREATE),
        (AssociatedTokenProgram.ID, AssociatedTokenProgram.Instructions.CREATE_IDEMPOTENT),
        (MemoProgram.ID, None),  # Skip all memo instructions
    }

    @staticmethod
    def should_skip(program_id: str, instruction_type: str = None) -> bool:
        """
        Check if an instruction should be skipped

        Args:
            program_id: Program ID
            instruction_type: Instruction type (None for unparsed)

        Returns:
            True if instruction should be skipped
        """
        # Check exact match
        if (program_id, instruction_type) in InstructionFilter.SKIP_INSTRUCTIONS:
            return True

        # Check program-level skip (all instructions from this program)
        if (program_id, None) in InstructionFilter.SKIP_INSTRUCTIONS:
            return True

        return False

    @staticmethod
    def should_skip_with_children(instruction_id: str, filtered_parents: set) -> bool:
        """
        Check if instruction should be skipped due to parent being filtered

        Implements cascading filter: if parent instruction is filtered,
        all its child instructions (CPI calls) are also filtered.

        Args:
            instruction_id: Instruction ID (format: "tx_sig:outer_idx" or "tx_sig:outer_idx:inner_idx")
            filtered_parents: Set of filtered instruction IDs

        Returns:
            True if any parent instruction is filtered
        """
        # Parse instruction ID
        parts = instruction_id.split(':')
        if len(parts) < 3:
            # Outer instruction (format: tx_sig:outer_idx), no parent
            return False

        # Inner instruction (format: tx_sig:outer_idx:inner_idx)
        # Check if outer instruction (parent) is filtered
        outer_instruction_id = ':'.join(parts[:2])  # tx_sig:outer_idx
        return outer_instruction_id in filtered_parents


# ============================================================================
# Helper Functions
# ============================================================================

def get_program_name(program_id: str) -> str:
    """Get human-readable program name"""
    if program_id in ALL_PROGRAMS:
        return ALL_PROGRAMS[program_id].__name__.replace("Program", "")
    return f"Unknown:{program_id[:8]}"


def is_builtin_program(program_id: str) -> bool:
    """Check if program is a Solana built-in"""
    return program_id in BUILTIN_PROGRAMS


def is_dex_program(program_id: str) -> bool:
    """Check if program is a known DEX"""
    return program_id in DEX_PROGRAMS


def get_instruction_name(program_id: str, instruction_type: str) -> str:
    """Get formatted instruction name"""
    program_name = get_program_name(program_id)
    if instruction_type:
        return f"{program_name}::{instruction_type}"
    return f"{program_name}::unknown"
