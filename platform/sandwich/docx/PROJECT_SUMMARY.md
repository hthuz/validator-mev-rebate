# Sandwich Detection Module - Project Summary

**Created**: 2024-12-15  
**Status**: ✅ Phase 1 Complete - Basic Pipeline Working

## 项目概述

成功搭建了用于检测三明治攻击的GNN模块基础链路，支持：
1. 从parquet文件加载交易数据
2. 解析token transfer指令（transfer & transferChecked）
3. 构建交易图结构
4. 可视化展示

## 实现的模块

### 核心模块 (5个)

1. **`data_loader.py`** (146 lines)
   - 从parquet文件加载区块和交易数据
   - 支持按signature搜索特定交易
   - 自动从.env读取SANDWICH_BLOCK_PATH配置

2. **`transaction_parser.py`** (177 lines)
   - 解析SPL Token Program和Token-2022的transfer指令
   - 支持outer和inner instructions（CPI）
   - 提取完整的transfer信息（source, destination, mint, amount, authority）

3. **`graph_builder.py`** (142 lines)
   - 构建NetworkX MultiDiGraph
   - 支持3种节点类型：wallet, token_account, mint
   - 支持3种边类型：transfer, own, has_mint
   - 保留transfer元数据（amount, decimals等）

4. **`visualizer.py`** (163 lines)
   - 图形可视化（matplotlib）
   - 3种布局算法：hierarchical, spring, circular
   - 节点和边按类型着色
   - 文本摘要输出

5. **`cli.py`** (172 lines)
   - 命令行工具
   - 支持3个命令：parse, visualize, stats
   - 友好的帮助信息

### 测试与脚本 (3个)

1. **`scripts/demo.py`** - 简单演示脚本
2. **`scripts/test_pipeline.py`** - 完整测试管道
3. **`tests/test_basic.py`** - 单元测试

### 文档 (3个)

1. **`README.md`** - 使用说明
2. **`docx/design_doc.md`** - 参考设计文档（已存在）
3. **`docx/implementation_summary.md`** - 实现总结

## 测试结果

### ✅ 测试用例1: ref/temp.json

**交易信息**:
- Signature: `rJxCJ4jdABjqymccWgiWY8UZdgy2Cv2k...`
- Slot: 343195980
- 成功解析出 **3个token transfers**

**Token Transfers**:
1. WSOL: 128,022,176 (decimals: 9)
2. Gio Token: 14,175,129,006 (decimals: 6)
3. Gio Token: 7,105,328 (decimals: 6)

**图结构**:
- Nodes: 9 (5个token accounts, 2个mints, 2个wallets)
- Edges: 10 (3个transfers, 2个ownership, 5个mint关联)

### ✅ 测试用例2: block_346464000.parquet

**数据统计**:
- 总交易数: 1,703
- 包含token transfers的交易: 189 (11.1%)
- 总transfer数: 446
- 唯一token mints: 35
- 平均每个交易的transfers: 2.4

### ✅ 生成的可视化

成功生成4个PNG图像文件：
- `temp_json_graph.png` - temp.json的图
- `demo_graph.png` - demo脚本生成
- `test_graph.png` - 单元测试生成
- `cli_test.png` - CLI命令生成

## 使用示例

### 1. 快速演示

```bash
python sandwich/scripts/demo.py
```

### 2. CLI命令

```bash
# 查看统计信息
python sandwich/cli.py stats block_346464000.parquet

# 可视化交易
python sandwich/cli.py visualize --json ref/temp.json --output graph.png

# 解析交易（只输出包含transfers的）
python sandwich/cli.py parse block_346464000.parquet --only-transfers --output parsed.jsonl
```

### 3. Python API

```python
from sandwich.data_loader import TransactionDataLoader
from sandwich.transaction_parser import TransactionParser
from sandwich.graph_builder import TransactionGraphBuilder
from sandwich.visualizer import GraphVisualizer

# 加载
loader = TransactionDataLoader()
txs = loader.load_transactions('block_346464000.parquet')

# 解析
parser = TransactionParser()
parsed = parser.parse_transaction(txs[0])

# 构建图
builder = TransactionGraphBuilder()
graph = builder.build_graph(parsed)

# 可视化
viz = GraphVisualizer()
viz.visualize(graph, 'output.png', layout='hierarchical')
```

## 配置变更

### .env
```bash
SANDWICH_BLOCK_PATH=/home/autentico/validator-mev-rebate/platform/data
```

### config/settings.py
```python
SANDWICH_BLOCK_PATH = str(os.getenv("SANDWICH_BLOCK_PATH"))
```

### config/__init__.py
```python
__all__ = [
    # ... existing exports ...
    'SANDWICH_BLOCK_PATH',
]
```

## 项目结构

```
sandwich/
├── __init__.py                      # 模块初始化
├── README.md                        # 使用文档
├── cli.py                           # 命令行工具 ✅
├── data_loader.py                   # 数据加载 ✅
├── transaction_parser.py            # 交易解析 ✅
├── graph_builder.py                 # 图构建 ✅
├── visualizer.py                    # 可视化 ✅
├── docx/
│   ├── design_doc.md               # 参考设计（原有）
│   └── implementation_summary.md   # 实现总结 ✅
├── scripts/
│   ├── demo.py                     # 演示脚本 ✅
│   └── test_pipeline.py            # 测试管道 ✅
└── tests/
    ├── test_basic.py               # 单元测试 ✅
    └── output/                     # 生成的可视化
        ├── temp_json_graph.png     ✅
        ├── demo_graph.png          ✅
        ├── test_graph.png          ✅
        └── cli_test.png            ✅
```

## 当前限制

1. **交易粒度**: 目前只处理单个交易，不支持多交易模式（sandwich需要多交易）
2. **仅支持Token Program**: 只解析SPL Token和Token-2022的transfer指令
3. **仅支持parsed指令**: 不支持raw instruction解码
4. **无DEX解析**: 还没有实现DEX swap的识别和解析

## 下一步计划

根据design_doc.md的规划，建议的优先级：

### Phase 2: DEX适配器和Swap重构 (高优先级)
- [ ] 实现PumpSwap指令解码
- [ ] 识别DEX swap操作
- [ ] 提取swap的输入/输出token和金额
- [ ] 识别pool和用户

### Phase 3: 增强图结构 (中优先级)
- [ ] 添加Instruction节点
- [ ] 添加Program节点
- [ ] 添加Pool节点
- [ ] 更多的边类型（invoke, cpi_call等）

### Phase 4: 多交易图 (高优先级 - sandwich检测必需)
- [ ] 合并同一pool的多个交易
- [ ] 添加时间边（NEXT_TX）
- [ ] 生成candidate图（可能的sandwich模式）

### Phase 5: GNN模型 (后续)
- [ ] 设计异构GNN架构
- [ ] 准备训练数据和标签
- [ ] 训练sandwich检测模型
- [ ] 评估和调优

## 代码质量

- ✅ 遵循项目规范（CLAUDE.md）
- ✅ 使用统一的config和log模块
- ✅ 文档完整（docstring, README, 设计文档）
- ✅ 测试覆盖（单元测试、集成测试）
- ✅ 命令行工具
- ✅ 可视化验证

## 性能指标

- Parquet加载: ~0.1s (1703个交易)
- 单交易解析: ~0.0001s
- 图构建: ~0.001s/交易
- 可视化: ~0.5s/图

## 总结

✅ **基础链路已打通**：从数据加载 → 解析 → 图构建 → 可视化的完整流程工作正常

✅ **测试验证完成**：所有单元测试和集成测试通过

✅ **文档齐全**：README、实现总结、设计文档完备

✅ **易于使用**：提供demo脚本、CLI工具和Python API

🎯 **下一步重点**：实现DEX适配器和多交易图，这是sandwich检测的核心功能

---

**完成时间**: 约1小时  
**代码行数**: ~1000行（核心模块）  
**测试状态**: 全部通过 ✅  
**可用性**: 生产就绪（基础功能）
