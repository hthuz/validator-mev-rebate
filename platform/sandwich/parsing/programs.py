"""
Solana program constants and instruction types

Centralized management of program IDs and instruction types
to avoid hardcoding strings throughout the codebase.
"""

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


class VoteProgram:
    """Vote Program - validator vote transactions"""
    ID = "Vote111111111111111111111111111111111111111"


class NativeMint:
    """Native SOL mint (wrapped SOL)"""
    WSOL = "So11111111111111111111111111111111111111112"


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
        # (TokenProgram.ID, TokenProgram.Instructions.SYNC_NATIVE),
        # TODO: 这里是为了跳过WSOL ATA 可能的close无关语义，但是也要注意, 其他token 的ATA 创建/关闭操作，是否有可能影响sandwich attack检测？
        # (TokenProgram.ID, TokenProgram.Instructions.CLOSE_ACCOUNT),
        (Token2022Program.ID, Token2022Program.Instructions.TRANSFER),
        (Token2022Program.ID, Token2022Program.Instructions.TRANSFER_CHECKED),
        # (Token2022Program.ID, TokenProgram.Instructions.SYNC_NATIVE),
        # (Token2022Program.ID, TokenProgram.Instructions.CLOSE_ACCOUNT),
        (SystemProgram.ID, SystemProgram.Instructions.TRANSFER),
        # Skip Associated Token Program (redundant with token balances)
        (MemoProgram.ID, None),  # Skip all memo instructions
    }

    # 只有作用在「本交易内新建的 WSOL ATA」上时才跳过的指令：
    # 它们只是 SOL 与 WSOL 之间的包装/赎回，不携带 sandwich 语义。
    WSOL_CONVERSION_INSTRUCTIONS = {
        (SystemProgram.ID, SystemProgram.Instructions.CREATE_ACCOUNT_WITH_SEED),
        (AssociatedTokenProgram.ID, AssociatedTokenProgram.Instructions.CREATE),
        (AssociatedTokenProgram.ID, AssociatedTokenProgram.Instructions.CREATE_IDEMPOTENT),
        (TokenProgram.ID, TokenProgram.Instructions.SYNC_NATIVE),
        (TokenProgram.ID, TokenProgram.Instructions.INITIALIZE_ACCOUNT),
        (TokenProgram.ID, TokenProgram.Instructions.CLOSE_ACCOUNT),
        (Token2022Program.ID, TokenProgram.Instructions.SYNC_NATIVE),
        (Token2022Program.ID, TokenProgram.Instructions.INITIALIZE_ACCOUNT),
        (Token2022Program.ID, TokenProgram.Instructions.CLOSE_ACCOUNT),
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
    def should_skip_wsol_conversion(call, token_accounts) -> bool:
        """
        跳过作用在本交易新建 WSOL token account 上的 syncNative / closeAccount

        token account 的 mint 为 WSOL、且由本交易的 create / initializeAccount 建立时，
        这两个指令只是把 SOL 包装成 WSOL（或关掉包装账户），与 sandwich 的检测目标
        无关。token transfer 不在此列：WSOL 转账本身是真实的资金流，不能丢。

        Args:
            call: InstructionCall（读取 program_id / instruction_type / accounts）
            token_accounts: 本交易的 wallet -> token account -> mint 关系

        Returns:
            True if the instruction only wraps/unwraps WSOL
        """
        if (call.program_id, call.instruction_type) not in \
                InstructionFilter.WSOL_CONVERSION_INSTRUCTIONS:
            return False

        wsol_accounts = {
            relation.account for relation in token_accounts
            if relation.mint == NativeMint.WSOL and relation.created_in_tx
        }
        return any(account in wsol_accounts for account in call.accounts)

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
