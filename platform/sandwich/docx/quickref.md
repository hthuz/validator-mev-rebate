# Slot Graph Merging - 快速参考

## 一行命令

```bash
# 测试前10笔交易
python sandwich/scripts/test_slot_merge.py --slot 345600001 --start 0 --end 10

# 只看统计，不可视化
python sandwich/scripts/test_slot_merge.py --slot 345600001 --start 0 --end 20 --no-viz

# 完整slot（如果小于200节点会自动可视化）
python sandwich/scripts/test_slot_merge.py --slot 345600001 --full
```

## Python API

### 基础使用

```python
from sandwich.slot_graph_builder import SlotGraphBuilder

builder = SlotGraphBuilder()

# 方法1: 从slot号直接加载和合并
graph = builder.merge_slot(slot=345600001)

# 方法2: 合并已加载的交易
from sandwich.data_loader import TransactionDataLoader
loader = TransactionDataLoader()
transactions = loader.load_transactions('block_345600001.parquet')
graph = builder.merge_transactions(transactions, slot=345600001)

# 方法3: 合并指定范围（用于调试）
subset = builder.merge_slot_range(transactions, start_idx=0, end_idx=10, slot=345600001)
```

### 查看统计

```python
# 打印详细摘要
builder.print_slot_summary(graph)

# 获取统计字典
stats = builder.get_slot_statistics(graph)
print(f"节点数: {stats['num_nodes']}")
print(f"有效交易: {stats['num_transactions_valid']}")
print(f"节点类型: {stats['node_types']}")
```

### 可视化

```python
from sandwich.visualizer import GraphVisualizer

visualizer = GraphVisualizer()

# 小图（<50节点）- 详细显示
visualizer.visualize(
    graph,
    output_path='output/small.png',
    layout='hierarchical',
    node_size=800,
    font_size=9
)

# 中图（50-200节点）- 适中显示
visualizer.visualize(
    graph,
    output_path='output/medium.png',
    layout='spring',
    node_size=600,
    font_size=7
)

# 大图（>200节点）- 简化显示
visualizer.visualize(
    graph,
    output_path='output/large.png',
    layout='spring',
    show_labels=False,  # 不显示标签
    node_size=300,
    font_size=5
)
```

## 图结构查询

### 节点查询

```python
# 获取所有transaction节点
tx_nodes = [n for n, d in graph.nodes(data=True) if d['node_type'] == 'transaction']

# 获取活跃钱包（参与>5笔交易）
active_wallets = [
    (n, d['num_transactions']) 
    for n, d in graph.nodes(data=True) 
    if d.get('node_type') == 'wallet' and d.get('num_transactions', 0) > 5
]

# 查看节点详情
node_id = 'TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA'
print(graph.nodes[node_id])
```

### 边查询

```python
# 获取所有transfer边
transfers = [
    (u, v, d) 
    for u, v, k, d in graph.edges(keys=True, data=True) 
    if d['edge_type'] == 'transfer'
]

# 查找特定交易的所有边
tx_sig = 'rJxCJ4...'
tx_edges = [
    (u, v, d) 
    for u, v, k, d in graph.edges(keys=True, data=True) 
    if d.get('transaction_id', '').startswith(tx_sig[:16])
]

# 大额transfer（>1M token）
large_transfers = [
    (u, v, d['amount']) 
    for u, v, k, d in graph.edges(keys=True, data=True) 
    if d['edge_type'] == 'transfer' and d.get('amount', 0) > 1_000_000
]
```

### 路径查询

```python
import networkx as nx

# 两个节点间的所有简单路径
source = 'wallet_address_1'
target = 'wallet_address_2'
paths = list(nx.all_simple_paths(graph, source, target, cutoff=5))

# 查找连通分量
components = list(nx.weakly_connected_components(graph))
print(f"连通分量数: {len(components)}")
print(f"最大分量大小: {max(len(c) for c in components)}")
```

## 图元数据

```python
# Slot信息
slot = graph.graph['slot']
graph_type = graph.graph['graph_type']  # 'slot_merged'

# 交易统计
total_tx = graph.graph['num_transactions_total']
valid_tx = graph.graph['num_transactions_valid']
skipped_tx = graph.graph['num_transactions_skipped']

print(f"Slot {slot}: {valid_tx}/{total_tx} 有效交易")
```

## 节点属性参考

### Transaction节点
```python
{
    'node_type': 'transaction',
    'signature': str,
    'slot': int,
    'position_in_slot': int,  # 0-based index
    'block_time': int,         # Unix timestamp
    'num_transfers': int,
    'fee': int,                # lamports
    'success': bool
}
```

### Wallet节点
```python
{
    'node_type': 'wallet',
    'address': str,
    'num_transactions': int,      # 参与的交易数
    'first_tx': str,              # 首次出现的交易签名
    'last_tx': str,               # 最后出现的交易签名
    'transfers_in': int,          # 作为接收方的transfer数
    'transfers_out': int          # 作为发送方的transfer数
}
```

### TokenAccount节点
```python
{
    'node_type': 'token_account',
    'address': str,
    'num_transactions': int,
    'transfers_in': int,
    'transfers_out': int
}
```

### Program节点
```python
{
    'node_type': 'program',
    'address': str,
    'program_name': str,          # 'PumpFun', 'Jupiter V6', etc.
    'is_builtin': bool,
    'is_dex': bool,
    'num_transactions': int
}
```

### Mint节点
```python
{
    'node_type': 'mint',
    'address': str,
    'num_transactions': int
}
```

## 边属性参考

### Transfer边
```python
{
    'edge_type': 'transfer',
    'transaction_id': str,         # 来源交易签名
    'amount': int,                 # raw amount
    'decimals': int,
    'transfer_type': str,          # 'transfer' or 'transferChecked'
    'instruction_index': int,
    'is_inner': bool,
    'stack_height': int
}
```

### SOL Transfer边
```python
{
    'edge_type': 'sol_transfer',
    'transaction_id': str,
    'amount': int,                 # lamports
    'decimals': 9,
    'instruction_index': int,
    'is_inner': bool,
    'stack_height': int
}
```

### Invoke边（Program调用）
```python
{
    'edge_type': 'invoke',         # 或 'initiates'
    'transaction_id': str,
    'instruction_id': str,
    'instruction_type': str,       # 如 'swap', 'transfer'
    'instruction_name': str,
    'depth': int,                  # 调用深度
    'outer_index': int,
    'inner_index': int,
    'stack_height': int,
    'accounts': List[str],         # 涉及的账户
    'data': str,                   # 原始指令数据
    'args': dict                   # 解析后的参数
}
```

### Own边（所有权）
```python
{
    'edge_type': 'own'
    # wallet -> token_account
}
```

### HasMint边（Mint关联）
```python
{
    'edge_type': 'has_mint'
    # token_account -> mint
}
```

## 常见模式

### 识别swap模式

```python
# 查找同一笔交易中的双向transfer（可能是swap）
def find_potential_swaps(graph):
    swaps = []
    
    # 按交易分组边
    tx_edges = {}
    for u, v, k, d in graph.edges(keys=True, data=True):
        tx_id = d.get('transaction_id')
        if tx_id and d['edge_type'] == 'transfer':
            if tx_id not in tx_edges:
                tx_edges[tx_id] = []
            tx_edges[tx_id].append((u, v, d))
    
    # 查找双向transfer
    for tx_id, edges in tx_edges.items():
        if len(edges) >= 2:
            # 检查是否有反向的资金流动
            # (简化版，实际需要更复杂的逻辑)
            swaps.append((tx_id, edges))
    
    return swaps
```

### 查找活跃时间窗口

```python
# 查找position_in_slot相近的交易（可能的三明治攻击）
def find_close_transactions(graph, max_gap=5):
    tx_nodes = [
        (n, d['position_in_slot']) 
        for n, d in graph.nodes(data=True) 
        if d['node_type'] == 'transaction'
    ]
    tx_nodes.sort(key=lambda x: x[1])  # 按position排序
    
    clusters = []
    for i in range(len(tx_nodes) - 1):
        if tx_nodes[i+1][1] - tx_nodes[i][1] <= max_gap:
            clusters.append((tx_nodes[i], tx_nodes[i+1]))
    
    return clusters
```

## 性能提示

### 加速合并

```python
# 不包含instruction节点（快2-3倍）
graph = builder.merge_slot(slot, include_instructions=False)

# 只合并有效交易（自动过滤）
# 过滤规则已内置，无需额外操作
```

### 内存优化

```python
# 逐slot处理，不要一次性加载所有slot
for slot in range(start_slot, end_slot):
    graph = builder.merge_slot(slot)
    # 处理graph
    save_graph(graph, f"slot_{slot}.pkl")
    del graph  # 释放内存
```

### 批量处理模板

```python
import pickle
from pathlib import Path

def process_slots(start_slot, end_slot, output_dir):
    builder = SlotGraphBuilder()
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    
    for slot in range(start_slot, end_slot):
        try:
            # 合并
            graph = builder.merge_slot(slot, include_instructions=False)
            
            # 统计
            stats = builder.get_slot_statistics(graph)
            print(f"Slot {slot}: {stats['num_nodes']} nodes, {stats['num_edges']} edges")
            
            # 保存
            with open(output_dir / f"slot_{slot}.pkl", 'wb') as f:
                pickle.dump(graph, f)
                
        except FileNotFoundError:
            print(f"Slot {slot}: data not found, skipping")
        except Exception as e:
            print(f"Slot {slot}: error - {e}")

# 使用
process_slots(345600000, 345600100, "output/graphs")
```

## 故障排除

### 问题：图是空的
```python
# 检查是否所有交易都被过滤了
stats = builder.get_slot_statistics(graph)
print(f"过滤: {stats['num_transactions_skipped']}/{stats['num_transactions_total']}")

# 解决：检查数据质量，或放宽过滤条件
```

### 问题：可视化太慢
```python
# 减小节点和字体
visualizer.visualize(graph, node_size=200, font_size=4, show_labels=False)

# 或只可视化一部分
subset = builder.merge_slot_range(transactions, 0, 10, slot)
visualizer.visualize(subset, ...)
```

### 问题：内存不足
```python
# 分批处理，立即保存和释放
# 不要在内存中累积多个大图
```

## 文件位置

- 核心模块：`sandwich/slot_graph_builder.py`
- 测试脚本：`sandwich/scripts/test_slot_merge.py`
- 演示脚本：`sandwich/scripts/build_slot_graph.py`
- 详细文档：`sandwich/docx/slot_graph_merging.md`
- Phase 1总结：`sandwich/docx/phase1_summary.md`
- 本快速参考：`sandwich/docx/quickref.md`
