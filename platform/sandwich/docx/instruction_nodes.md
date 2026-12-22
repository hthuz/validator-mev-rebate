# Instruction Nodes in Graph - Implementation Summary

**Date**: 2024-12-15  
**Status**: ✅ Complete

## 概述

成功将instruction节点添加到交易图中，提供两种视图模式：
- **简洁视图**（默认）：只显示资产流动
- **详细视图**（`--instructions`）：显示完整的执行流程

## 实现内容

### 1. 新增节点类型

**INSTRUCTION** 节点：
- 表示一个program调用（outer或inner instruction）
- 包含完整的instruction元数据
- 通过CPI边连接形成调用层次

**PROGRAM** 节点：
- 表示被调用的program
- 区分built-in和DEX programs
- 一个program可以被多个instructions调用

### 2. 新增边类型

- **CALLS**: Instruction → Program（instruction调用program）
- **CPI**: Instruction → Instruction（CPI关系，parent → child）
- **EXECUTES**: Transaction → Instruction（将来可用于连接交易和指令）

### 3. 节点属性

**Instruction节点**:
```python
{
    'node_type': 'instruction',
    'instruction_id': 'tx_sig:0:1',
    'program_id': '...',
    'program_name': 'Token',
    'instruction_type': 'transferChecked',
    'instruction_name': 'Token::transferChecked',
    'is_inner': True,
    'is_parsed': True,
    'is_builtin': True,
    'is_dex': False,
    'outer_index': 3,
    'inner_index': 1,
    'stack_height': 2,
    'label': 'I3:1'
}
```

**Program节点**:
```python
{
    'node_type': 'program',
    'address': 'TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA',
    'program_name': 'Token',
    'is_builtin': True,
    'is_dex': False,
    'label': 'Token'
}
```

### 4. 层级布局

新的hierarchical layout (从上到下):
```
y=5: Wallets
y=4: Instructions (浅绿色)
y=3: Programs (绿色)
y=2.5: Pools (紫色)
y=2: Token Accounts (青色)
y=1: Mints (黄色)
```

### 5. 颜色方案

**节点**:
- Instruction: 浅绿色 `#E8F5E9`
- Program: 绿色 `#95E1D3`

**边**:
- CALLS: 青色 `#16A085`
- CPI: 橙色 `#F39C12`

## 使用方式

### CLI命令

```bash
# 简洁视图（默认，不显示instruction）
python sandwich/cli.py visualize --json ref/temp.json -o simple.png

# 详细视图（显示instruction和program）
python sandwich/cli.py visualize --json ref/temp.json -o detailed.png --instructions
```

### Python API

```python
from sandwich.transaction_parser import TransactionParser
from sandwich.graph_builder import TransactionGraphBuilder

parser = TransactionParser()
parsed = parser.parse_transaction(tx)

builder = TransactionGraphBuilder()

# 简洁视图
graph_simple = builder.build_graph(parsed, include_instructions=False)

# 详细视图
graph_detailed = builder.build_graph(parsed, include_instructions=True)
```

## 对比

### 简洁视图（默认）

**节点数**: 11
- 3 wallets
- 5 token accounts
- 2 mints
- 1 pool

**边数**: 12
- 3 token transfers
- 1 SOL transfer
- 1 swap
- 2 ownership
- 5 mint associations

**适用场景**:
- 快速理解资产流动
- 关注token和SOL的转账
- 识别参与的accounts和pools

### 详细视图（`--instructions`）

**节点数**: 28 (+17)
- 11个基础节点（同简洁视图）
- 13 instructions
- 4 programs

**边数**: 33 (+21)
- 12条基础边（同简洁视图）
- 13 calls (instruction → program)
- 8 CPI (instruction → instruction)

**适用场景**:
- 深入分析执行流程
- 理解CPI调用层次
- Debug复杂交易
- 分析program调用模式

## 示例：temp.json的instruction层次

```
Outer Instructions:
├─ I0: AssociatedToken::createIdempotent
│  ├─ I0:0: Token::getAccountDataSize
│  ├─ I0:1: System::createAccount
│  ├─ I0:2: Token::initializeImmutableOwner
│  └─ I0:3: Token::initializeAccount3
├─ I1: System::transfer
├─ I2: Token::syncNative
├─ I3: PumpSwap::unknown
│  ├─ I3:0: Token::transferChecked
│  ├─ I3:1: Token::transferChecked
│  ├─ I3:2: Token::transferChecked
│  └─ I3:3: PumpSwap::unknown
└─ I4: Token::closeAccount

Programs Called:
├─ AssociatedToken (1 call)
├─ System (2 calls)
├─ Token (8 calls)
└─ PumpSwap (2 calls)
```

## 技术细节

### CPI关系推断

CPI边的连接逻辑：
```python
if instruction.is_inner:
    # Inner instruction的parent是同outer_index的outer instruction
    parent_id = f"instruction:{tx_sig}:{outer_index}"
    if parent_exists:
        G.add_edge(parent_id, child_id, edge_type='cpi')
```

### 标签格式

- Outer instruction: `I0`, `I1`, `I2`, ...
- Inner instruction: `I3:0`, `I3:1`, `I3:2`, ...
- 格式：`I{outer_index}` 或 `I{outer_index}:{inner_index}`

## 性能影响

### 图构建时间

- 简洁视图: ~0.001s
- 详细视图: ~0.002s
- 增加约 2倍（仍然很快）

### 可视化时间

- 简洁视图: ~0.5s
- 详细视图: ~0.8s
- 增加约 60%（主要是布局计算）

### 文件大小

- 简洁视图 PNG: ~176KB
- 详细视图 PNG: ~248KB
- 增加约 40%

## 未来增强

### 1. 过滤特定instructions
```python
# 只显示DEX instructions
graph = builder.build_graph(parsed, 
    include_instructions=True,
    instruction_filter=lambda i: i.is_dex
)
```

### 2. 添加Transaction节点
```python
# 添加 EXECUTES 边: Transaction → Instruction
tx_node = "transaction:{sig}"
G.add_edge(tx_node, instruction_node, edge_type='executes')
```

### 3. 交互式视图
- 点击instruction显示详细信息
- 折叠/展开CPI层次
- 高亮某个program的所有调用

## 测试

✅ 单元测试通过  
✅ 简洁视图生成正确  
✅ 详细视图生成正确  
✅ CPI关系正确连接  
✅ 节点和边计数正确  

## 总结

✅ **两种视图**: 简洁（默认）和详细（`--instructions`）  
✅ **完整执行流**: Instruction和Program节点  
✅ **CPI层次**: 通过橙色箭头显示  
✅ **易于切换**: 一个命令行参数  
✅ **性能良好**: 对小交易影响很小  

Instruction节点的添加使得图能够完整展示交易的执行流程，对于理解复杂的DeFi交易和CPI调用非常有帮助。
