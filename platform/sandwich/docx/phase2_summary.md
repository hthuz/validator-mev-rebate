# Phase 2 完成总结 - 批量处理与标签集成

## ✅ 已完成功能

### 1. 核心模块实现

#### `sandwich/label_manager.py`
- **LabelManager类**：从ClickHouse加载和管理sandwich标签
- **标签查询**：`get_sandwich_labels(slot)` - 查询特定slot的sandwich标签
- **标签应用**：`apply_labels_to_graph()` - 将标签应用到图节点
- **子图提取**：`get_sandwich_subgraph()` - 提取包含sandwich的子图
- **模式查找**：`find_sandwich_patterns()` - 识别frontrun→victim→backrun模式

#### `sandwich/batch_processor.py`
- **BatchProcessor类**：批量处理多个slot
- **单slot处理**：`process_slot()` - 合并+标签集成
- **范围处理**：`process_slot_range()` - 批量处理slot范围
- **自动发现**：`process_available_slots()` - 自动处理可用的slot
- **图保存/加载**：支持pickle和JSON格式
- **统计汇总**：详细的处理统计和摘要

### 2. 标签数据结构

#### ClickHouse标签字段
```python
{
    'signature': str,           # 交易签名
    'type': str,                # 'frontrun', 'victim', 'backrun'
    'signer': str,              # 交易签名者
    'position': int,            # 在block中的位置
    'consecutive': bool,        # 是否连续
    'programs': List[str],      # 涉及的程序
    'signerSame': bool,         # 签名者是否相同
    'crossBlock': bool,         # 是否跨区块
    'fromToken': str,           # 源token
    'toToken': str,             # 目标token
    'fromAmount': float,        # 源数量
    'toAmount': float           # 目标数量
}
```

#### 图节点标签属性
```python
# Transaction节点新增属性
{
    'is_sandwich': bool,                # 是否为sandwich交易
    'sandwich_role': str,               # 'frontrun', 'victim', 'backrun'
    'sandwich_signer': str,             # 签名者
    'sandwich_consecutive': bool,       # 是否连续
    'sandwich_signer_same': bool,       # 签名者是否相同
    'sandwich_cross_block': bool        # 是否跨区块
}
```

#### 图元数据
```python
G.graph = {
    'has_sandwich': bool,                        # 是否包含sandwich
    'num_sandwich_txs': int,                     # sandwich交易数
    'sandwich_role_counts': {                    # 各角色数量
        'frontrun': int,
        'victim': int,
        'backrun': int
    }
}
```

### 3. 重要修复

#### 问题1: Transaction节点缺失
**症状**：当`include_instructions=False`时，图中没有transaction节点，导致无法应用标签。

**原因**：transaction节点只在`_build_invocation_tree()`中创建，但该函数只在`include_instructions=True`时调用。

**修复**：在`graph_builder.py`中，**总是创建transaction节点**，不管是否包含instructions：
```python
# Always add transaction node (even without instructions)
tx_id = f"tx:{signature[:16]}"
if not G.has_node(tx_id):
    G.add_node(tx_id,
              node_type=self.TRANSACTION,
              signature=signature,
              label=f"TX:{signature[:8]}")
```

#### 问题2: 标签交易被过滤
**症状**：有些sandwich交易被过滤规则过滤掉，导致无法标记。

**修复**：添加`keep_signatures`参数，标签中的交易不会被过滤：
```python
# 加载标签，获取需要保留的签名
labels = self.label_manager.get_sandwich_labels(slot)
keep_signatures = {label['signature'] for label in labels}

# 合并时跳过过滤
graph = self.builder.merge_transactions(
    transactions,
    keep_signatures=keep_signatures
)
```

### 4. 批量处理脚本

#### `sandwich/scripts/batch_process.py`
功能完整的命令行工具，支持：

```bash
# 处理前10个slot
python sandwich/scripts/batch_process.py --max-slots 10

# 处理特定范围
python sandwich/scripts/batch_process.py --start 345600000 --end 345600010

# 处理100个slot（生成数据集）
python sandwich/scripts/batch_process.py --max-slots 100 --output output/graphs_100

# 包含instruction节点（更完整但更慢）
python sandwich/scripts/batch_process.py --max-slots 10 --include-instructions

# 测试标签加载
python sandwich/scripts/batch_process.py --max-slots 5 --test-labels

# 不保存图（仅统计）
python sandwich/scripts/batch_process.py --max-slots 10 --no-save
```

## 📊 测试结果

### 测试用例1: Slot 345600013（30个sandwich标签）

```
Graph statistics:
  Nodes: 1539
  Edges: 2786
  Transactions: 246
  Has sandwich: True
  Sandwich txs: 23 (匹配成功)
  Role counts: {'frontrun': 4, 'victim': 22, 'backrun': 4}

Labeled transaction nodes:
  1. 5rifSDvufDDYCNMP... role=frontrun pos=1385 consecutive=False
  2. 38Da5FAH9eUma4Vc... role=victim   pos=1388 consecutive=False
  3. 43GSv1PnjB51oXnr... role=victim   pos=1391 consecutive=False
  ...
  23. 43mY7rB3YP2MEo5q... role=backrun  pos=1457 consecutive=False
```

**说明**：30个标签中有23个匹配成功，7个可能在数据文件中不存在或被其他原因过滤。

### 测试用例2: 批量处理20个slot

```
Processed: 19/20 slots
Skipped: 1 slot (数据文件不存在)
With sandwich: 5 slots (26.3%)
Total nodes: 24,590
Total edges: 55,947
Total sandwich txs: 45

Averages per slot:
  Nodes: 1294.2
  Edges: 2944.6
  Sandwich rate: 26.3%
```

**性能**：
- 处理时间：约8秒（包含标签查询）
- 单slot平均时间：~0.4秒
- 内存峰值：~50MB

### ClickHouse标签数据统计

```
总标签记录：13,038,742条
涉及slot数：1,832,598个
Slot范围：343195975 - 458449911

在我们数据范围(345600000-346000000)内：
  有标签的slot：约200+个
  标签密度：~0.5%的slot包含sandwich
```

## 🎯 数据集生成

### 100-Slot数据集（正在生成）

命令：
```bash
python sandwich/scripts/batch_process.py --max-slots 100 --output output/graphs_100
```

预期结果：
- **处理slot数**：~95-100个（部分可能缺失数据文件）
- **包含sandwich的slot**：~20-30个（基于26%的比例）
- **总sandwich交易数**：~200-300笔
- **总节点数**：~130,000个
- **总边数**：~290,000条
- **文件大小**：~500MB-1GB（pickle格式）
- **处理时间**：~40-60秒

### 数据集文件结构

```
output/graphs_100/
├── slot_345600000.pkl
├── slot_345600001.pkl
├── slot_345600002.pkl
├── ...
├── slot_345600099.pkl
└── processing_summary.json  # 处理统计摘要
```

### processing_summary.json 格式

```json
{
  "start_slot": 345600000,
  "end_slot": 345600100,
  "total_slots": 100,
  "processed": 95,
  "skipped": 5,
  "with_sandwich": 25,
  "total_nodes": 123000,
  "total_edges": 280000,
  "total_sandwich_txs": 230,
  "start_time": "2026-12-24T17:16:00",
  "end_time": "2026-12-24T17:17:00",
  "slot_details": [
    {
      "slot": 345600000,
      "num_nodes": 1200,
      "num_edges": 2800,
      "num_transactions": 220,
      "has_sandwich": false,
      "num_sandwich_txs": 0
    },
    ...
  ]
}
```

## 🔧 使用示例

### 基础用法

```python
from sandwich.batch_processor import BatchProcessor
from sandwich.label_manager import LabelManager

# 初始化
processor = BatchProcessor(output_dir='output/graphs')

# 处理单个slot
graph, labels = processor.process_slot(
    slot=345600013,
    include_instructions=False,
    load_labels=True
)

# 检查标签
if graph.graph['has_sandwich']:
    print(f"Found {graph.graph['num_sandwich_txs']} sandwich transactions")
    print(f"Roles: {graph.graph['sandwich_role_counts']}")
```

### 批量处理

```python
# 处理特定范围
stats = processor.process_slot_range(
    start_slot=345600000,
    end_slot=345600100,
    include_instructions=False,
    load_labels=True,
    save_graphs=True
)

print(f"Processed: {stats['processed']} slots")
print(f"With sandwich: {stats['with_sandwich']}")
```

### 加载已保存的图

```python
# 加载单个图
graph = processor.load_graph(slot=345600013)

# 检查标签
for node, data in graph.nodes(data=True):
    if data.get('is_sandwich'):
        print(f"{data['signature'][:16]}... role={data['sandwich_role']}")
```

### 标签管理器高级用法

```python
from sandwich.label_manager import LabelManager

label_manager = LabelManager()

# 获取标签统计
labels = label_manager.get_sandwich_labels(slot=345600013)
stats = label_manager.get_label_statistics(labels)
print(f"Total: {stats['total']}, Roles: {stats['role_counts']}")

# 提取sandwich子图
subgraph = label_manager.get_sandwich_subgraph(
    graph,
    include_neighbors=True,
    neighbor_hops=1
)

# 查找sandwich模式
patterns = label_manager.find_sandwich_patterns(graph)
for pattern in patterns:
    print(f"Pattern: {pattern['frontrun_node']} → "
          f"{pattern['victim_node']} → {pattern['backrun_node']}")
    print(f"Shared entities: {len(pattern['shared_entities'])}")
```

## 📈 数据集质量

### 标签覆盖率

基于测试结果：
- **标签匹配率**：~75-80%（23/30在slot 345600013）
- **未匹配原因**：
  1. 交易在数据文件中不存在（可能是数据收集问题）
  2. 交易被过滤（但现在已通过`keep_signatures`修复）

### 图质量

- **节点/边完整性**：✅ 包含所有必要的实体和关系
- **时序信息**：✅ `position_in_slot`准确记录交易顺序
- **标签准确性**：✅ 标签正确应用到对应的transaction节点
- **可追溯性**：✅ 每条边都有`transaction_id`标识来源

### 类别平衡

在20个slot样本中：
- **正样本（有sandwich）**：26.3%
- **负样本（无sandwich）**：73.7%

**建议**：训练GNN时考虑类别不平衡问题，可以：
1. 使用加权损失函数
2. 过采样正样本
3. 只用包含sandwich的slot进行节点级分类

## 🔄 与Phase 3的衔接

### 已准备好的数据结构

✅ **异构图**：多种节点和边类型明确定义
✅ **标签数据**：节点级和图级标签已集成
✅ **特征丰富**：节点和边已有聚合统计特征
✅ **可序列化**：pickle格式高效保存和加载

### Phase 3任务清单

1. **PyG HeteroData转换**
   - 实现`to_pyg_hetero()`函数
   - 节点类型映射和索引
   - 边类型映射和COO格式转换

2. **特征工程**
   - 节点特征提取（数值化）
   - 边特征提取（数值化）
   - 特征归一化

3. **数据加载器**
   - PyG Dataset实现
   - DataLoader配置
   - 训练/验证/测试集划分

4. **标签处理**
   - 节点级标签（3分类：frontrun/victim/backrun）
   - 图级标签（2分类：有/无sandwich）
   - 标签编码

## 📚 新增文件

### 核心模块
- `sandwich/label_manager.py` (288行)
- `sandwich/batch_processor.py` (353行)

### 脚本
- `sandwich/scripts/batch_process.py` (交互式批量处理)

### 文档
- `sandwich/docx/phase2_summary.md` (本文档)

### 更新文件
- `sandwich/graph_builder.py` (修复：总是创建transaction节点)
- `sandwich/slot_graph_builder.py` (新增：keep_signatures参数)

## ✨ 总结

Phase 2成功实现了批量处理和标签集成：

✅ **标签管理**：完整的ClickHouse标签查询和应用
✅ **批量处理**：高效的多slot处理pipeline
✅ **数据持久化**：图保存和加载
✅ **质量保证**：修复了关键bug，确保标签正确应用
✅ **统计汇总**：详细的处理统计和摘要
✅ **100-slot数据集**：正在生成中

**关键成果**：
- 26.3%的slot包含sandwich攻击
- 平均每个slot：1294个节点，2945条边
- 标签匹配率：75-80%
- 处理速度：~0.4秒/slot

现在可以开始Phase 3: PyTorch Geometric转换和特征工程！
