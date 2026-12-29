"""
Token account 关系解析：wallet -> token account -> mint

同一份关系可能被不同类型的指令暴露出来，也可能只出现在余额数据里：
- AssociatedTokenProgram create / createIdempotent：account / wallet / mint
- SPL Token / Token-2022 initializeAccount、initializeAccount2/3：account / owner / mint
- closeAccount：account / owner（只有归属，没有 mint）
- preTokenBalances / postTokenBalances：account / owner / mint

这里把所有来源统一汇总、按账户合并去重，图构建只消费这份结果，
避免每个调用方各自推导锚定关系。
"""
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Tuple

from sandwich.parsing.programs import (
    AssociatedTokenProgram, TokenProgram, Token2022Program
)
from log import setup_logger

logger = setup_logger(__name__)

TOKEN_PROGRAM_IDS = {TokenProgram.ID, Token2022Program.ID}

# ATA 创建指令：account / wallet / mint 都在 parsed.info 里
ATA_CREATE_TYPES = {
    AssociatedTokenProgram.Instructions.CREATE,
    AssociatedTokenProgram.Instructions.CREATE_IDEMPOTENT,
}

# token account 初始化指令：账户由本交易建立
TOKEN_ACCOUNT_INIT_TYPES = {
    TokenProgram.Instructions.INITIALIZE_ACCOUNT,
    # TokenProgram.Instructions.INITIALIZE_ACCOUNT2,
    # TokenProgram.Instructions.INITIALIZE_ACCOUNT3,
}


@dataclass
class TokenAccountRelation:
    """wallet owns a token account, which holds a mint"""
    account: str
    wallet: str = ''
    mint: str = ''
    created_in_tx: bool = False  # 账户是否由本交易的 create / initializeAccount 建立

    def merge(self, wallet: str = '', mint: str = '', created_in_tx: bool = False) -> None:
        """补齐其他来源提供的字段（同一账户的归属与 mint 是一致的）"""
        self.wallet = self.wallet or wallet
        self.mint = self.mint or mint
        self.created_in_tx = self.created_in_tx or created_in_tx

    def __repr__(self):
        return (f"TokenAccountRelation({self.wallet[:8]}... owns "
                f"{self.account[:8]}... for mint {self.mint[:8]}...)")


class TokenAccountParser:
    """汇总指令与余额两处来源的 token account 关系"""

    def parse(
        self,
        outer_instructions: List[Dict[str, Any]],
        inner_instructions: List[Dict[str, Any]],
        account_keys: List[str],
        pre_balances: List[Dict[str, Any]],
        post_balances: List[Dict[str, Any]]
    ) -> List[TokenAccountRelation]:
        """
        汇总所有可得的 wallet -> token account -> mint 关系

        Args:
            outer_instructions: Top-level instructions
            inner_instructions: CPI instructions grouped by outer index
            account_keys: List of all account public keys（余额里的 accountIndex 用它定位）
            pre_balances: preTokenBalances
            post_balances: postTokenBalances

        Returns:
            按账户去重后的关系列表，保持首次出现的顺序
        """
        relations: Dict[str, TokenAccountRelation] = {}

        def merge(account: str, wallet: str = '', mint: str = '', created: bool = False) -> None:
            if not account:
                return
            relation = relations.get(account)
            if relation is None:
                relations[account] = TokenAccountRelation(account, wallet, mint, created)
                return
            relation.merge(wallet, mint, created)

        for instruction in self._iter_instructions(outer_instructions, inner_instructions):
            account, wallet, mint, created = self._from_instruction(instruction)
            merge(account, wallet, mint, created)

        for balance in list(pre_balances) + list(post_balances):
            account_index = balance.get('accountIndex')
            if account_index is None or account_index >= len(account_keys):
                continue
            merge(account_keys[account_index], balance.get('owner', ''), balance.get('mint', ''))

        logger.info(f"Parsed {len(relations)} token account relations")
        return list(relations.values())

    @staticmethod
    def _iter_instructions(
        outer_instructions: List[Dict[str, Any]],
        inner_instructions: List[Dict[str, Any]]
    ) -> Iterable[Dict[str, Any]]:
        yield from outer_instructions
        for group in inner_instructions:
            yield from group.get('instructions', [])

    @staticmethod
    def _from_instruction(instruction: Dict[str, Any]) -> Tuple[str, str, str, bool]:
        """从 parsed.info 读出 (account, wallet, mint, created_in_tx)"""
        program_id = instruction.get('programId', '')
        parsed = instruction.get('parsed') or {}
        info = parsed.get('info') or {}
        instruction_type = parsed.get('type', '')
        if not info:
            return '', '', '', False

        if program_id == AssociatedTokenProgram.ID:
            if instruction_type in ATA_CREATE_TYPES:
                return (info.get('account', ''), info.get('wallet', ''),
                        info.get('mint', ''), True)
            return '', '', '', False

        # 其余 token program 指令只要带 account，就记下它与 owner / mint 的关系
        # （initializeAccount、closeAccount、mintTo、burn 等都落在这一条规则里）
        if program_id in TOKEN_PROGRAM_IDS and info.get('account'):
            wallet = info.get('owner', '')
            mint = info.get('mint', '')
            if not (wallet or mint):
                return '', '', '', False
            return (info['account'], wallet, mint,
                    instruction_type in TOKEN_ACCOUNT_INIT_TYPES)

        return '', '', '', False
