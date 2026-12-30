"""
图结构 schema：节点类型、边类型、PyG 关系表与节点特征列名

这里是唯一声明"图长什么样"的地方，图构建（builder / slot）、转换（converter）、
可视化、模型与评估都从这里取值，避免同一种类型在不同模块各写一份字面量。

节点/边类型的取值是对外产物（pkl 图、processed 数据集）的一部分，修改必须重建数据。
"""


class NodeType:
    """节点类型（写入 node_type 属性，也是 PyG 的 node type）"""
    TRANSACTION = "transaction"
    SWAP = "swap"
    WALLET = "wallet"
    TOKEN_ACCOUNT = "token_account"
    PROGRAM = "program"
    MINT = "mint"


class EdgeType:
    """边类型（写入 edge_type 属性，也是 PyG 的 edge type）"""
    TRANSFER = "transfer"
    SOL_TRANSFER = "sol_transfer"
    INVOKE = "invoke"          # Program invokes another program (CPI)
    OWN = "own"
    HAS_MINT = "has_mint"
    INITIATES = "initiates"    # Transaction initiates program call
    SIGNER = "signer"          # Transaction signer (fee payer) wallet
    EXECUTES = "executes"      # Transaction executes a DEX swap event
    VIA = "via"                # Swap event is served by a DEX program
    TOUCHES = "touches"        # Transaction / swap touches a wallet, token account or mint
    PRECEDES = "precedes"      # Transaction ordering within a slot


# Node types in order
NODE_TYPES = (
    NodeType.TRANSACTION,
    NodeType.SWAP,
    NodeType.WALLET,
    NodeType.TOKEN_ACCOUNT,
    NodeType.PROGRAM,
    NodeType.MINT,
)

# Edge types as (source_type, edge_type, dest_type)
EDGE_TYPES = (
    # Transaction initiates program
    (NodeType.TRANSACTION, EdgeType.INITIATES, NodeType.PROGRAM),

    # Transaction executes a DEX swap event
    (NodeType.TRANSACTION, EdgeType.EXECUTES, NodeType.SWAP),
    (NodeType.SWAP, EdgeType.VIA, NodeType.PROGRAM),

    # Transaction / swap directly touch the entities they involve
    (NodeType.TRANSACTION, EdgeType.TOUCHES, NodeType.WALLET),
    (NodeType.TRANSACTION, EdgeType.TOUCHES, NodeType.TOKEN_ACCOUNT),
    (NodeType.TRANSACTION, EdgeType.TOUCHES, NodeType.MINT),
    (NodeType.SWAP, EdgeType.TOUCHES, NodeType.TOKEN_ACCOUNT),
    (NodeType.SWAP, EdgeType.TOUCHES, NodeType.MINT),

    # Transaction signer (fee payer). Attacker frontrun/backrun share a signer,
    # which is a real signal the GNN can exploit through message passing.
    (NodeType.TRANSACTION, EdgeType.SIGNER, NodeType.WALLET),

    # Transaction ordering within a slot
    (NodeType.TRANSACTION, EdgeType.PRECEDES, NodeType.TRANSACTION),

    # Program invokes program (CPI)
    (NodeType.PROGRAM, EdgeType.INVOKE, NodeType.PROGRAM),

    # Token transfers (most common: token_account to token_account)
    (NodeType.TOKEN_ACCOUNT, EdgeType.TRANSFER, NodeType.TOKEN_ACCOUNT),
    (NodeType.WALLET, EdgeType.TRANSFER, NodeType.TOKEN_ACCOUNT),
    (NodeType.TOKEN_ACCOUNT, EdgeType.TRANSFER, NodeType.WALLET),

    # SOL transfers
    (NodeType.WALLET, EdgeType.SOL_TRANSFER, NodeType.WALLET),
    (NodeType.WALLET, EdgeType.SOL_TRANSFER, NodeType.TOKEN_ACCOUNT),

    # Ownership
    (NodeType.WALLET, EdgeType.OWN, NodeType.TOKEN_ACCOUNT),
    (NodeType.TOKEN_ACCOUNT, EdgeType.OWN, NodeType.TOKEN_ACCOUNT),

    # Mint relationships
    (NodeType.TOKEN_ACCOUNT, EdgeType.HAS_MINT, NodeType.MINT),
)

# Reverse edges so that transaction/swap nodes actually receive messages.
# Without these, no edge ever points *into* a transaction node and the GNN's
# transaction embeddings stay at their input projection (i.e. it degenerates
# into an MLP).
REVERSE_EDGE_MAP = {
    (NodeType.TRANSACTION, EdgeType.INITIATES, NodeType.PROGRAM):
        (NodeType.PROGRAM, EdgeType.INITIATES, NodeType.TRANSACTION),
    (NodeType.TRANSACTION, EdgeType.EXECUTES, NodeType.SWAP):
        (NodeType.SWAP, EdgeType.EXECUTES, NodeType.TRANSACTION),
    (NodeType.SWAP, EdgeType.VIA, NodeType.PROGRAM):
        (NodeType.PROGRAM, EdgeType.VIA, NodeType.SWAP),
    (NodeType.TRANSACTION, EdgeType.TOUCHES, NodeType.WALLET):
        (NodeType.WALLET, EdgeType.TOUCHES, NodeType.TRANSACTION),
    (NodeType.TRANSACTION, EdgeType.TOUCHES, NodeType.TOKEN_ACCOUNT):
        (NodeType.TOKEN_ACCOUNT, EdgeType.TOUCHES, NodeType.TRANSACTION),
    (NodeType.TRANSACTION, EdgeType.TOUCHES, NodeType.MINT):
        (NodeType.MINT, EdgeType.TOUCHES, NodeType.TRANSACTION),
    (NodeType.TRANSACTION, EdgeType.SIGNER, NodeType.WALLET):
        (NodeType.WALLET, EdgeType.SIGNER, NodeType.TRANSACTION),
}

# Self-relation that should be made bidirectional (order both ways)
BIDIRECTIONAL_EDGE_TYPES = (
    (NodeType.TRANSACTION, EdgeType.PRECEDES, NodeType.TRANSACTION),
)

# 各节点类型的特征列名，顺序必须与 converter 里 _extract_*_features 的返回值一致。
# 解释分析（evaluation/explain）用它把特征下标翻译成可读名字。
NODE_FEATURE_NAMES = {
    NodeType.TRANSACTION: [
        'fee_log', 'position', 'num_transfers', 'num_token_transfers',
        'num_sol_transfers', 'num_instructions', 'num_swaps', 'num_unique_mints',
        'num_initiated_programs', 'success', 'signer_tx_count',
        'signer_prev_gap', 'signer_next_gap', 'mint_tx_count',
    ],
    NodeType.SWAP: [
        'dex_id', 'kind_buy', 'kind_sell', 'kind_swap', 'kind_other', 'is_inner',
        'stack_height', 'outer_index', 'inner_index', 'token_volume', 'sol_volume',
        'num_transfers', 'num_sol_transfers', 'num_accounts', 'arg_amount_total',
        'arg_amount_max',
    ],
    NodeType.WALLET: [
        'num_transactions', 'transfers_in', 'transfers_out', 'in_degree', 'out_degree',
        'sol_in_volume', 'sol_out_volume', 'token_in_volume', 'token_out_volume',
        'num_token_accounts_owned',
    ],
    NodeType.TOKEN_ACCOUNT: [
        'num_transactions', 'transfers_in', 'transfers_out', 'in_degree', 'out_degree',
        'token_in_volume', 'token_out_volume', 'num_owner_wallets',
    ],
    NodeType.PROGRAM: [
        'is_dex', 'is_builtin', 'invoke_count', 'cpi_out_count', 'num_transactions',
    ],
    NodeType.MINT: ['num_transactions', 'num_holders', 'num_holder_wallets'],
}
