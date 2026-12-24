# Slot Graph Merging - Phase 1 Implementation

## 概述

实现了多交易图合并功能，将一个slot内的多笔交易合并成统一的异构图，用于后续的GNN三明治检测。

## 核心特性

### 1. 节点复用策略

**原则**：相同地址的实体共享同一个节点

- **Program节点**：按program_id合并（如 `TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA`）
- **Wallet节点**：按地址合并
- **TokenAccount节点**：按account地址合并
- **Mint节点**：按mint地址合并
- **Transaction节点**：保持独立（每笔交易一个TX节点）

**效果**：
- 自然表达跨交易的资金流动
- 体现实体在slot内的全局行为
- 适合GNN学习实体级特征

### 2. 交易过滤规则

为了减少噪音，自动过滤以下交易：

1. **失败交易**：`success = False`
2. **无transfer交易**：`num_transfers = 0`（既没有token transfer也没有SOL transfer）
3. **Vote交易**：包含 `Vote111111111111111111111111111111111111111` 程序

**统计示例**（slot 345600001，前10笔交易）：
- 总交易：10笔
- 有效交易：4笔
- 过滤交易：6笔

### 3. 增强的节点属性

#### Transaction节点
```python
{
    'node_type': 'transaction',
    'signature': 'rJxCJ4...',
    'slot': 345600001,
    'position_in_slot': 15,      # 新增：在slot内的位置索引
    'block_time': 1734960000,    # 新增：区块时间戳
    'num_transfers': 5,
    'fee': 5000,
    'success': True
}
```

#### 其他节点（Wallet/TokenAccount/Program等）
```python
{
    'node_type': 'wallet',
    'address': '...',
    'num_transactions': 3,          # 新增：参与的交易数
    'first_tx': 'sig1',             # 新增：首次出现的交易
    'last_tx': 'sig3',              # 新增：最后出现的交易
    'transfers_in': 5,              # 新增：收到的transfer数
    'transfers_out': 2              # 新增：发出的transfer数
}
```

### 4. 增强的边属性

所有边增加交易来源标识：

```python
{
    'edge_type': 'transfer',
    'transaction_id': 'rJxCJ4...',  # 新增：来源交易签名
    'amount': 1000000,
    'decimals': 9,
    'instruction_index': 2
}
```

**用途**：
- 追溯每条边的来源交易
- 支持时序分析（通过transaction_id查询position_in_slot）
- 便于调试和验证

### 5. 图元数据

```python
G.graph = {
    'slot': 345600001,
    'graph_type': 'slot_merged',
    'num_transactions_total': 234,      # slot内交易总数
    'num_transactions_valid': 180,      # 过滤后的有效交易数
    'num_transactions_skipped': 54      # 被过滤的交易数
}
```

## 使用方法

### 基础用法

```python
from sandwich.slot_graph_builder import SlotGraphBuilder

builder = SlotGraphBuilder()

# 方法1: 直接从slot号加载并合并
graph = builder.merge_slot(slot=345600001, include_instructions=True)

# 方法2: 合并已加载的交易列表
from sandwich.data_loader import TransactionDataLoader

loader = TransactionDataLoader()
transactions = loader.load_transactions('block_345600001.parquet')
graph = builder.merge_transactions(transactions, slot=345600001)
```

### 范围合并（用于调试/可视化）

```python
# 只合并前10笔交易
subset_graph = builder.merge_slot_range(
    transactions,
    start_idx=0,
    end_idx=10,
    slot=345600001
)

# 可视化小范围图
from sandwich.visualizer import GraphVisualizer

visualizer = GraphVisualizer()
visualizer.visualize(
    subset_graph,
    output_path='output/subset.png',
    figsize=(20, 16),
    node_size=600,
    font_size=7
)
```

### 获取统计信息

```python
# 打印详细统计
builder.print_slot_summary(graph)

# 获取统计字典
stats = builder.get_slot_statistics(graph)
print(f"节点数: {stats['num_nodes']}")
print(f"边数: {stats['num_edges']}")
print(f"节点类型分布: {stats['node_types']}")
print(f"最活跃钱包: {stats['most_active_wallets']}")
```

## 实现细节

### 合并算法

```python
def merge_transactions(transactions, slot):
    G = nx.MultiDiGraph()
    node_stats = {}  # 累积统计
    
    for tx_idx, tx in enumerate(transactions):
        # 1. 解析交易
        parsed_tx = parser.parse_transaction(tx)
        
        # 2. 过滤
        if should_skip_transaction(parsed_tx):
            continue
        
        # 3. 构建单交易图
        tx_graph = builder.build_graph(parsed_tx)
        
        # 4. 合并节点（复用已存在的节点）
        for node, attrs in tx_graph.nodes(data=True):
            if not G.has_node(node):
                G.add_node(node, **attrs)
                # 初始化统计
                if attrs['node_type'] != 'transaction':
                    node_stats[node] = {...}
            else:
                # 更新统计
                node_stats[node]['last_tx'] = tx_signature
                node_stats[node]['num_transactions'] += 1
        
        # 5. 累积边（允许重复边）
        for u, v, key, attrs in tx_graph.edges(keys=True, data=True):
            edge_attrs = {**attrs, 'transaction_id': tx_signature}
            G.add_edge(u, v, **edge_attrs)
            
            # 更新transfer统计
            if attrs['edge_type'] in ['transfer', 'sol_transfer']:
                node_stats[u]['transfers_out'] += 1
                node_stats[v]['transfers_in'] += 1
    
    # 6. 应用累积统计到节点
    for node_id, stats in node_stats.items():
        G.nodes[node_id].update(stats)
    
    return G
```

### 时间复杂度

- 解析单笔交易：O(n) where n = instructions数
- 构建单交易图：O(m) where m = nodes + edges
- 合并k笔交易：O(k * (n + m))

对于典型的slot（~1000笔交易）：
- 有效交易（过滤后）：~200-400笔
- 单slot合并时间：~5-10秒

## 测试结果

### 测试用例：slot 345600001，前10笔交易

```
Slot: 345600001
Graph Type: slot_merged

Transactions:
  Total: 10
  Valid (merged): 4
  Skipped (filtered): 6

Graph Statistics:
  Nodes: 29
  Edges: 29
  Weakly Connected: False

Node Type Distribution:
  wallet: 16
  transaction: 4
  token_account: 4
  program: 3
  mint: 2

Edge Type Distribution:
  sol_transfer: 12
  has_mint: 4
  own: 4
  invoke: 4
  initiates: 3
  transfer: 2

Most Active Programs:
  1. Unknown:AxiomfHa - 1 transactions
  2. PumpFun - 1 transactions
```

### 可视化效果

生成的图片位于：`sandwich/tests/output/slot_345600001_subset_0-10.png`

**特点**：
- 节点按类型着色（红色=transaction, 浅红=wallet, 青色=token_account等）
- 边按类型着色（红色=transfer, 蓝色=sol_transfer, 绿色=own等）
- 显示transfer金额和指令类型
- 图例显示实际出现的节点/边类型

## 与GNN的兼容性

### 当前图结构支持

1. **异构图**：多种节点类型和边类型
2. **时序信息**：transaction节点的`position_in_slot`和`block_time`
3. **实体统计**：节点的聚合特征（`num_transactions`, `transfers_in/out`）
4. **可追溯性**：边的`transaction_id`属性

### 后续PyG转换（Phase 3）

```python
def to_pyg_hetero(G: nx.MultiDiGraph) -> HeteroData:
    data = HeteroData()
    
    # 节点特征提取
    for node_type in ['transaction', 'wallet', 'token_account', 'program', 'mint']:
        nodes = [n for n, d in G.nodes(data=True) if d['node_type'] == node_type]
        data[node_type].x = extract_node_features(G, nodes, node_type)
    
    # 边特征提取
    for (src_type, edge_type, dst_type) in edge_types:
        edges = extract_typed_edges(G, src_type, edge_type, dst_type)
        data[src_type, edge_type, dst_type].edge_index = edges
    
    return data
```

## 文件结构

```
sandwich/
├── slot_graph_builder.py        # 核心：slot图合并
├── graph_builder.py             # 单交易图构建（已存在）
├── visualizer.py                # 可视化（已增强）
├── docx/
│   └── slot_graph_merging.md    # 本文档
└── scripts/
    └── build_slot_graph.py      # 测试脚本
```

## 下一步（Phase 2 & 3）

1. **批量处理**：
   - 实现 `merge_slot_range(start_slot, end_slot)` 批量加载
   - 生成100个slot的数据集
   - 保存为JSONL或pickle格式

2. **标签集成**：
   - 从ClickHouse加载sandwich标签
   - 添加节点级标签（frontrun/victim/backrun）
   - 添加图级标签（是否包含sandwich）

3. **PyG转换**：
   - 实现 `to_pyg_hetero()` 转换函数
   - 设计节点/边特征提取
   - 保存为`.pt`文件供GNN训练使用

## 注意事项

1. **内存使用**：
   - 单slot图（1000笔交易）：约5-10MB内存
   - 100个slot：约500MB-1GB
   - 建议逐slot处理并保存

2. **图连通性**：
   - 合并后的图通常**不是**弱连通的
   - 包含多个连通分量（独立的交易子图）
   - 这是正常的，GNN可以处理

3. **调试建议**：
   - 使用 `merge_slot_range()` 可视化小范围交易
   - 检查 `most_active_wallets` 和 `most_active_programs`
   - 验证边的 `transaction_id` 是否正确

4. **性能优化**：
   - 设置 `include_instructions=False` 可加速（不需要program节点时）
   - 考虑并行处理多个slot（multiprocessing）

## 参考

- 单交易图构建：`sandwich/graph_builder.py`
- 设计文档：`sandwich/docx/design_doc.md`
- 项目规范：`platform/CLAUDE.md`
