# Two-Layer Parser Architecture - Implementation Summary

**Date**: 2024-12-15  
**Status**: ✅ Complete

## 架构概述

成功重构为两层parser架构：

### 第一层：DEX-Agnostic Parser (`parser_agnostic.py`)
解析通用的Solana程序调用，不依赖特定DEX逻辑

**支持的Programs**:
- SPL Token Program (`TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA`)
- Token-2022 Program (`TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb`)
- System Program (`11111111111111111111111111111111`)

**解析的操作**:
- `TokenTransfer`: Token transfer和transferChecked
- `SolTransfer`: 原生SOL转账（System Program的transfer）

### 第二层：DEX-Specific Parser (`parser_dex.py`)
识别和解析特定DEX的swap操作

**当前支持的DEX**:
- PumpSwap (`pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA`)

**解析的信息**:
- `SwapInfo`: DEX名称、pool地址、用户地址、swap类型等

## 实现的模块

### 1. `parser_agnostic.py` (160行)

```python
class AgnosticParser:
    def parse_instructions(outer, inner) -> Dict:
        return {
            'token_transfers': [TokenTransfer, ...],
            'sol_transfers': [SolTransfer, ...]
        }
```

**数据结构**:
- `TokenTransfer`: source, destination, mint, amount, decimals, authority, ...
- `SolTransfer`: source, destination, lamports, ...

### 2. `parser_dex.py` (140行)

```python
class DexAdapter(ABC):
    def supports(program_id) -> bool
    def parse_instruction(...) -> Optional[SwapInfo]

class PumpSwapAdapter(DexAdapter):
    # 实现PumpSwap特定逻辑

class DexParser:
    def parse_instructions(...) -> List[SwapInfo]
```

**数据结构**:
- `SwapInfo`: dex_name, pool, user, input/output tokens, ...

### 3. 更新的 `transaction_parser.py`

```python
class TransactionParser:
    def __init__(self):
        self.agnostic_parser = AgnosticParser()
        self.dex_parser = DexParser()
    
    def parse_transaction(tx) -> Dict:
        # 协调两层parser
        return {
            'token_transfers': [...],
            'sol_transfers': [...],
            'swaps': [...],
            ...
        }
```

### 4. 更新的 `graph_builder.py`

新增节点类型：
- `POOL`: DEX流动性池

新增边类型：
- `SOL_TRANSFER`: 原生SOL转账
- `SWAP`: DEX swap操作

新增方法：
- `_add_sol_transfer_to_graph()`: 添加SOL转账到图
- `_add_swap_to_graph()`: 添加swap信息到图

### 5. 更新的 `visualizer.py`

**新增颜色**:
- Pool节点：紫色 (`#9B59B6`)
- SOL transfer边：蓝色 (`#3498DB`)
- Swap边：紫色 (`#9B59B6`)

**改进**:
- SOL transfer边自动显示 "XXX SOL" 标签
- Pool节点加入hierarchical layout（位于y=2.5层）

## 测试结果

### temp.json 解析结果

**输入**: 1个PumpSwap Sell交易

**输出**:
```
Token Transfers: 3
  1. WSOL: 0.1280 (DqThX8B3... → DiPprmj9...)
  2. Gio Token: 14.17K (DoKYL746... → 5ZCajPsV...)
  3. Gio Token: 7.1053 (DoKYL746... → BGYgYAnX...)

SOL Transfers: 1
  1. 0.1280 SOL (ApX2h3fi... → DqThX8B3...)

Swaps: 1
  1. PumpSwap swap (User: ApX2h3fi..., Pool: EzZ5197U...)
```

**图结构**:
- Nodes: 11 (3 wallets + 5 token accounts + 2 mints + 1 pool)
- Edges: 12 (3 token transfers + 1 SOL transfer + 1 swap + 2 own + 5 has_mint)

### 单元测试

✅ All tests passed:
- DataLoader
- TransactionParser (更新断言以适应新结构)
- GraphBuilder (更新节点/边数量断言)
- Visualizer

## 架构优势

### 1. 关注点分离
- **Agnostic层**: 处理所有Solana通用操作
- **DEX层**: 只关注DEX特定逻辑

### 2. 易于扩展
添加新DEX只需：
```python
class RaydiumAdapter(DexAdapter):
    PROGRAM_ID = "..."
    
    def supports(self, program_id):
        return program_id == self.PROGRAM_ID
    
    def parse_instruction(self, ...):
        # Raydium特定逻辑
        pass

# 注册
dex_parser.register_adapter(RaydiumAdapter())
```

### 3. 保持兼容性
- 旧的API仍然工作（通过`transaction_parser.py`协调）
- 返回结构向后兼容

### 4. 更完整的信息
现在能够捕获：
- Token transfers（之前有）
- SOL transfers（新增）
- DEX swaps（新增）

## 可视化改进

### Before (单层)
- 只显示token transfers
- 缺少SOL原生转账
- 没有DEX语义

### After (两层)
- ✅ Token transfers（红色箭头 + 金额标签）
- ✅ SOL transfers（蓝色箭头 + "XXX SOL"标签）
- ✅ DEX swaps（紫色箭头 + pool节点）
- ✅ 完整的legend（节点和边类型都有说明）

## 文件变更

### 新增文件
- `sandwich/parser_agnostic.py` (160行)
- `sandwich/parser_dex.py` (140行)

### 修改文件
- `sandwich/transaction_parser.py` (重构为协调器)
- `sandwich/graph_builder.py` (新增SOL transfer和swap支持)
- `sandwich/visualizer.py` (新增颜色和布局)
- `sandwich/tests/test_basic.py` (更新断言)

### 总代码量
- 新增: ~300行
- 修改: ~150行
- 总计: ~450行改动

## 下一步

### 短期
1. ✅ 完成两层架构
2. ⏭️ 增强PumpSwap adapter（解析instruction data获取swap类型）
3. ⏭️ 添加更多DEX adapter（Raydium, Orca等）

### 中期
4. ⏭️ 多交易图合并（sandwich检测的关键）
5. ⏭️ 时间序列分析

### 长期
6. ⏭️ GNN模型训练
7. ⏭️ Sandwich attack检测

## 使用示例

```bash
# 可视化（自动使用两层parser）
python sandwich/cli.py visualize --json ref/temp.json -o graph.png

# 统计（会显示SOL transfers）
python sandwich/cli.py stats block_346464000.parquet

# Python API
from sandwich.transaction_parser import TransactionParser

parser = TransactionParser()
parsed = parser.parse_transaction(tx)

print(f"Token transfers: {parsed['num_token_transfers']}")
print(f"SOL transfers: {parsed['num_sol_transfers']}")  
print(f"DEX swaps: {parsed['num_swaps']}")
```

## 总结

✅ **架构清晰**: DEX-agnostic和DEX-specific分离  
✅ **易于扩展**: 插件式DEX adapter  
✅ **功能完整**: Token + SOL + Swap  
✅ **测试通过**: 所有单元测试绿灯  
✅ **可视化增强**: 新增颜色和标签  

两层架构为后续的多DEX支持和复杂swap分析打下了坚实基础。
