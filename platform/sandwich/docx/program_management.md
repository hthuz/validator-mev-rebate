# Program Management & Instruction Parsing - Implementation Summary

**Date**: 2024-12-15  
**Status**: ✅ Complete

## 概述

实现了统一的program和instruction管理体系，解决了以下问题：
1. 避免硬编码program IDs和instruction类型
2. 提供可配置的instruction过滤规则
3. 完整捕获所有program调用（即使没有特定适配器）
4. 为未来扩展提供清晰的架构

## 新增模块

### 1. `programs.py` (270行)

**核心功能**：
- 集中管理所有program IDs和instruction类型
- 分类为Built-in Programs和DEX Programs
- 提供instruction过滤规则

**Program类结构**：
```python
class SystemProgram:
    ID = "11111111111111111111111111111111"
    
    class Instructions:
        TRANSFER = "transfer"
        CREATE_ACCOUNT = "createAccount"
        # ... 其他指令

class TokenProgram:
    ID = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"
    
    class Instructions:
        TRANSFER = "transfer"
        TRANSFER_CHECKED = "transferChecked"
        # ... 其他指令
```

**支持的Programs**：

**Built-in**:
- SystemProgram
- TokenProgram
- Token2022Program
- AssociatedTokenProgram
- ComputeBudgetProgram
- MemoProgram
- AddressLookupTableProgram

**DEX**:
- PumpSwapProgram
- RaydiumProgram
- OrcaProgram

**过滤规则**：
```python
class InstructionFilter:
    SKIP_INSTRUCTIONS = {
        (ComputeBudgetProgram.ID, ComputeBudgetProgram.Instructions.SET_COMPUTE_UNIT_LIMIT),
        (ComputeBudgetProgram.ID, ComputeBudgetProgram.Instructions.SET_COMPUTE_UNIT_PRICE),
        (MemoProgram.ID, None),  # 跳过所有memo指令
    }
```

### 2. `parser_instructions.py` (210行)

**核心功能**：
- 解析所有program调用（包括未适配的DEX）
- 保留完整的execution trace
- 提供instruction统计和层级结构

**数据结构**：
```python
@dataclass
class InstructionCall:
    instruction_id: str          # 唯一ID
    program_id: str              # Program ID
    program_name: str            # 人类可读名称
    instruction_type: str        # 指令类型（可能为None）
    instruction_name: str        # 格式化名称
    
    # 位置信息
    outer_index: int
    inner_index: Optional[int]
    is_inner: bool
    stack_height: Optional[int]
    
    # 账户和数据
    accounts: List[str]
    data: Optional[str]          # 未解析的指令数据
    
    # 元数据
    is_builtin: bool
    is_dex: bool
    is_parsed: bool
```

**主要方法**：
- `parse_transaction()`: 解析所有指令
- `get_instruction_tree()`: 构建层级树
- `get_statistics()`: 获取统计信息

## 更新的模块

### 1. `parser_agnostic.py`
- 使用 `programs.py` 中的常量替代硬编码
- 使用 `TokenProgram.Instructions.TRANSFER` 而不是 `"transfer"`

### 2. `parser_dex.py`
- 使用 `PumpSwapProgram.ID` 替代硬编码

### 3. `transaction_parser.py`
- 新增 `InstructionParser` 集成
- 返回结果中新增 `instructions` 字段
- 新增 `num_instructions` 统计

## 测试结果

### temp.json 解析结果

```
Parsing Summary:
├── Token transfers: 3
├── SOL transfers: 1
├── DEX swaps: 1
└── Total instructions: 13

Instruction Statistics:
├── Total: 13
├── Outer: 5
├── Inner (CPI): 8
├── Parsed: 11
├── Unparsed: 2
├── Built-in programs: 11
└── DEX programs: 2

By Program:
├── AssociatedToken: 1
├── PumpSwap: 2
├── System: 2
└── Token: 8
```

### Instruction Hierarchy

```
[0] AssociatedToken::createIdempotent
    └─ Inner (4):
       ├─ Token::getAccountDataSize
       ├─ System::createAccount
       ├─ Token::initializeImmutableOwner
       └─ Token::initializeAccount3

[1] System::transfer

[2] Token::syncNative

[3] PumpSwap::unknown  (未解析)
    └─ Inner (4):
       ├─ Token::transferChecked
       ├─ Token::transferChecked
       ├─ Token::transferChecked
       └─ PumpSwap::unknown

[4] Token::closeAccount
```

## 架构优势

### 1. 避免字符串硬编码
**Before**:
```python
if instruction_type == "transferChecked":
    # ...
```

**After**:
```python
if instruction_type == TokenProgram.Instructions.TRANSFER_CHECKED:
    # ...
```

### 2. 集中管理
- 所有program IDs在一个地方定义
- 修改program ID只需改一处
- IDE可以提供自动补全

### 3. 可插拔过滤
```python
# 在programs.py中添加过滤规则
SKIP_INSTRUCTIONS.add(
    (SomeProgram.ID, SomeProgram.Instructions.SOME_INSTRUCTION)
)
```

### 4. 完整执行追踪
即使DEX没有适配器，也能看到：
- 调用了哪个program
- 有多少个inner instructions
- Stack height（CPI深度）
- 原始instruction data

## 使用示例

### 1. 添加新Program

```python
# 在programs.py中
class NewDexProgram:
    ID = "..."
    
    class Instructions:
        SWAP = "swap"
        ADD_LIQUIDITY = "addLiquidity"

# 注册到DEX_PROGRAMS
DEX_PROGRAMS = {
    # ...
    NewDexProgram.ID: NewDexProgram,
}
```

### 2. 使用Program常量

```python
from sandwich.programs import TokenProgram

# 检查program ID
if program_id == TokenProgram.ID:
    # ...

# 检查instruction类型
if instr_type == TokenProgram.Instructions.TRANSFER_CHECKED:
    # ...
```

### 3. 分析Instruction调用

```python
from sandwich.transaction_parser import TransactionParser

parser = TransactionParser()
parsed = parser.parse_transaction(tx)

# 查看所有指令
for instr in parsed['instructions']:
    print(f"{instr.instruction_name}")
    if not instr.is_parsed:
        print(f"  Unparsed data: {instr.data}")

# 获取统计
from sandwich.parser_instructions import InstructionParser
instr_parser = InstructionParser()
stats = instr_parser.get_statistics(parsed['instructions'])
print(f"Total instructions: {stats['total']}")
print(f"By program: {stats['by_program']}")
```

## 过滤的指令

默认过滤（不加入graph）：
- ComputeBudget::setComputeUnitLimit
- ComputeBudget::setComputeUnitPrice
- ComputeBudget::requestHeapFrame
- ComputeBudget::setLoadedAccountsDataSizeLimit
- 所有Memo指令

这些指令对MEV/sandwich检测没有实质影响。

## 未来扩展

### 1. 添加更多Built-in Programs
```python
class StakeProgram:
    ID = "..."
    class Instructions:
        # ...
```

### 2. 完善DEX Adapters
当前PumpSwap的instruction是unparsed的，可以通过：
- 解析instruction data
- 实现完整的IDL解码
- 识别buy/sell类型

### 3. Graph Integration
可以将 `InstructionCall` 添加到图中：
- 创建Instruction节点
- 连接CPI关系
- 显示完整的执行流程

## 文件清单

### 新增
- `sandwich/programs.py` (270行)
- `sandwich/parser_instructions.py` (210行)
- `sandwich/scripts/test_instructions.py` (110行)

### 修改
- `sandwich/parser_agnostic.py` (使用programs常量)
- `sandwich/parser_dex.py` (使用programs常量)
- `sandwich/transaction_parser.py` (集成instruction parser)

### 总代码量
- 新增: ~590行
- 修改: ~50行
- 总计: ~640行

## 测试

✅ 所有单元测试通过  
✅ Instruction解析正常工作  
✅ 过滤规则生效  
✅ 统计和层级结构正确  

## 总结

✅ **集中管理**: 所有program IDs和指令类型统一管理  
✅ **避免硬编码**: 使用常量替代字符串  
✅ **完整追踪**: 捕获所有instruction调用  
✅ **可配置过滤**: 灵活的过滤规则  
✅ **易于扩展**: 添加新program只需几行代码  

这为后续的复杂分析和DEX适配打下了坚实基础。
