# Sandwich Detection GNN项目 - 总览

## 项目目标

使用图神经网络（GNN）检测Solana区块链上的三明治攻击（Sandwich Attack）。

## 当前进度

```
Phase 1: Slot级图合并          ✅ 完成
Phase 2: 批量处理与标签集成     ✅ 完成
Phase 3: PyTorch Geometric转换  ⬜ 下一步
Phase 4: GNN模型实现           ⬜ 待开始
Phase 5: 端到端Pipeline        ⬜ 待开始
```

---

## Phase 1: Slot级图合并 ✅

### 完成时间
2024年12月24日

### 核心功能
- **多交易图合并**：将slot内多笔交易合并为统一的异构图
- **节点复用策略**：相同地址实体共享节点
- **交易过滤**：自动过滤vote交易、失败交易、无transfer交易
- **范围合并**：支持指定交易范围合并（用于调试）
- **增强属性**：节点和边的聚合统计信息

### 关键设计

**节点类型**：
- Transaction (交易)
- Wallet (钱包)
- TokenAccount (代币账户)
- Mint (代币铸造)
- Program (程序)

**边类型**：
- transfer (代币转账)
- sol_transfer (SOL转账)
- invoke (程序调用)
- initiates (交易发起)
- own (所有权)
- has_mint (铸造关联)

**节点属性增强**：
```python
# Transaction节点
{
    'position_in_slot': int,     # 在slot内的位置
    'block_time': int,            # 时间戳
    # ...
}

# 其他节点
{
    'num_transactions': int,      # 参与的交易数
    'first_tx': str,              # 首次出现
    'last_tx': str,               # 最后出现
    'transfers_in': int,          # 收到的transfer数
    'transfers_out': int,         # 发出的transfer数
}
```

**边属性增强**：
```python
{
    'transaction_id': str,        # 来源交易签名
    'amount': int,
    'decimals': int,
    # ...
}
```

### 测试结果

**Slot 345600001（前10笔交易）**：
- 总交易：10笔
- 有效交易：4笔
- 过滤交易：6笔
- 节点：29个
- 边：29条

**性能**：
- 单slot处理：~5-10秒（1000+交易）
- 内存占用：~20MB/slot

### 文件产出
- `sandwich/slot_graph_builder.py` - 核心模块
- `sandwich/scripts/build_slot_graph.py` - 演示脚本
- `sandwich/scripts/test_slot_merge.py` - 测试脚本
- `sandwich/docx/slot_graph_merging.md` - 详细文档
- `sandwich/docx/phase1_summary.md` - 总结文档
- `sandwich/docx/quickref.md` - 快速参考

---

## Phase 2: 批量处理与标签集成 ✅

### 完成时间
2024年12月24日

### 核心功能
- **标签管理**：从ClickHouse加载sandwich攻击标签
- **标签应用**：将标签应用到图节点
- **批量处理**：自动处理多个slot
- **图保存/加载**：pickle格式持久化
- **统计汇总**：详细的处理统计

### 数据集统计

**100-Slot数据集**：
```
处理slot数：99/100 (99%)
包含sandwich的slot：16 (16.2%)
总节点数：104,275
总边数：223,046
总sandwich交易数：108
  - Frontrun：~27笔
  - Victim：~54笔
  - Backrun：~27笔

平均每个slot：
  节点：1,053
  边：2,253

数据集大小：29MB
生成时间：~40秒
```

### 标签结构

**ClickHouse标签**：
```python
{
    'signature': str,           # 交易签名
    'type': str,                # 'frontrun', 'victim', 'backrun'
    'signer': str,              # 签名者
    'position': int,            # 位置
    'consecutive': bool,        # 是否连续
    'fromToken': str,           # 源token
    'toToken': str,             # 目标token
}
```

**图节点标签**：
```python
# Transaction节点新增
{
    'is_sandwich': bool,
    'sandwich_role': str,       # 'frontrun', 'victim', 'backrun'
    'sandwich_signer': str,
    'sandwich_consecutive': bool,
}

# 图元数据
G.graph = {
    'has_sandwich': bool,
    'num_sandwich_txs': int,
    'sandwich_role_counts': dict
}
```

### 类别分布

**图级**：
- 正样本（有sandwich）：16个 (16.2%)
- 负样本（无sandwich）：83个 (83.8%)

**节点级**：
- Sandwich交易：108笔
- 普通交易：~20,000笔
- 比例：1:185

### 关键修复

**问题1：Transaction节点缺失**
- 原因：只在include_instructions=True时创建
- 修复：总是创建transaction节点

**问题2：标签交易被过滤**
- 原因：有些sandwich交易没有transfer被过滤
- 修复：添加keep_signatures参数保护标签交易

### 文件产出
- `sandwich/label_manager.py` - 标签管理模块
- `sandwich/batch_processor.py` - 批量处理模块
- `sandwich/scripts/batch_process.py` - 批量处理脚本
- `sandwich/docx/phase2_summary.md` - 详细总结
- `sandwich/docx/phase2_complete.md` - 完成报告
- `output/graphs_100/` - 99个图文件 + 统计摘要

---

## Phase 3: PyTorch Geometric转换 ⬜

### 目标
将NetworkX图转换为PyTorch Geometric HeteroData格式，为GNN训练做准备。

### 任务清单

#### 3.1 图转换模块
- [ ] `GraphConverter.to_pyg_hetero()` - 核心转换函数
- [ ] 节点类型映射和索引
- [ ] 边类型映射（异构图）
- [ ] COO格式边索引转换

#### 3.2 特征工程
- [ ] 节点特征提取器
- [ ] 边特征提取器
- [ ] 特征归一化
- [ ] 特征维度设计

**节点特征设计**：

| 节点类型 | 维度 | 特征 |
|---------|------|------|
| transaction | 8 | fee, num_transfers, num_instructions, position_in_slot, success, is_sandwich, role(one-hot 3) |
| wallet | 6 | num_tx, transfers_in, transfers_out, in_degree, out_degree, is_frequent |
| token_account | 4 | num_tx, transfers_in, transfers_out, balance_change |
| program | 5 | is_dex, is_builtin, invoke_count, one-hot(2) |
| mint | 3 | num_tx, total_volume, num_holders |

**边特征设计**：

| 边类型 | 维度 | 特征 |
|--------|------|------|
| transfer | 4 | log(amount), decimals, is_inner, stack_height |
| sol_transfer | 3 | log(lamports), is_inner, stack_height |
| invoke | 2 | depth, stack_height |

#### 3.3 PyG数据集
- [ ] `SandwichDataset` 类实现
- [ ] 数据集划分（70/15/15）
- [ ] DataLoader配置
- [ ] 缓存机制

#### 3.4 标签处理
- [ ] 图级标签（binary：有/无sandwich）
- [ ] 节点级标签（multi-class：普通/frontrun/victim/backrun）
- [ ] 标签编码和验证

### 预期输出

```
output/pyg_dataset/
├── processed/
│   ├── data_0.pt
│   ├── ...
│   └── data_98.pt
├── train_indices.txt    # 69个图
├── val_indices.txt      # 15个图
├── test_indices.txt     # 15个图
└── dataset_stats.json
```

### 参考代码框架

```python
class GraphConverter:
    def to_pyg_hetero(self, G: nx.MultiDiGraph) -> HeteroData:
        data = HeteroData()
        
        # 节点特征
        for node_type in ['transaction', 'wallet', ...]:
            features = extract_features(G, node_type)
            data[node_type].x = torch.tensor(features)
        
        # 边
        for (src, edge_type, dst) in edge_types:
            edge_index, edge_attr = convert_edges(G, ...)
            data[src, edge_type, dst].edge_index = edge_index
            data[src, edge_type, dst].edge_attr = edge_attr
        
        # 标签
        data.y = torch.tensor([has_sandwich])
        data['transaction'].y = torch.tensor([tx_labels])
        
        return data
```

---

## Phase 4: GNN模型实现 ⬜

### 目标
设计和实现异构GNN模型进行sandwich检测。

### 任务

#### 4.1 模型架构
- [ ] HeteroGNN基础架构
- [ ] 消息传递机制
- [ ] 注意力机制
- [ ] 读出层（Readout）

#### 4.2 训练Pipeline
- [ ] 训练循环
- [ ] 验证循环
- [ ] 早停机制
- [ ] 检查点保存

#### 4.3 损失函数
- [ ] 图级二分类损失
- [ ] 节点级多分类损失
- [ ] 类别不平衡处理（加权损失）
- [ ] 多任务损失组合

#### 4.4 评估指标
- [ ] Precision, Recall, F1
- [ ] ROC-AUC
- [ ] 混淆矩阵
- [ ] 节点级和图级分开评估

### 模型架构设计

```
Input: HeteroData
  ↓
HeteroConv Layer 1 (message passing across node types)
  ↓
Activation + Dropout
  ↓
HeteroConv Layer 2
  ↓
Activation + Dropout
  ↓
Graph-level: Global pooling → MLP → Binary classification
Node-level: MLP → Multi-class classification
```

---

## Phase 5: 端到端Pipeline ⬜

### 目标
整合所有组件，实现完整的检测系统。

### 任务
- [ ] 自动化数据处理流程
- [ ] 模型训练脚本
- [ ] 推理接口
- [ ] 性能监控
- [ ] 可视化工具

---

## 项目结构

```
sandwich/
├── __init__.py
├── data_loader.py              # Phase 1
├── transaction_parser.py       # Phase 1
├── graph_builder.py            # Phase 1
├── slot_graph_builder.py       # Phase 1 ✅
├── label_manager.py            # Phase 2 ✅
├── batch_processor.py          # Phase 2 ✅
├── visualizer.py               # Phase 1 ✅
├── graph_converter.py          # Phase 3 (待实现)
├── feature_extractor.py        # Phase 3 (待实现)
├── dataset.py                  # Phase 3 (待实现)
├── model.py                    # Phase 4 (待实现)
├── trainer.py                  # Phase 4 (待实现)
├── docx/
│   ├── slot_graph_merging.md   # Phase 1文档
│   ├── phase1_summary.md       # Phase 1总结
│   ├── quickref.md             # 快速参考
│   ├── phase2_summary.md       # Phase 2详细
│   └── phase2_complete.md      # Phase 2完成
├── scripts/
│   ├── build_slot_graph.py     # Phase 1测试
│   ├── test_slot_merge.py      # Phase 1交互测试
│   ├── batch_process.py        # Phase 2批量处理 ✅
│   ├── convert_to_pyg.py       # Phase 3 (待实现)
│   ├── train_model.py          # Phase 4 (待实现)
│   └── evaluate.py             # Phase 4 (待实现)
└── tests/
    └── output/                 # 可视化输出
```

## 数据流

```
Raw Transactions (Parquet)
        ↓
TransactionParser
        ↓
SlotGraphBuilder (Phase 1 ✅)
        ↓
NetworkX MultiDiGraph
        ↓
LabelManager (Phase 2 ✅)
        ↓
Labeled NetworkX Graph (99 slots, 29MB)
        ↓
GraphConverter (Phase 3)
        ↓
PyG HeteroData
        ↓
SandwichDataset (Phase 3)
        ↓
DataLoader
        ↓
HeteroGNN Model (Phase 4)
        ↓
Predictions
```

## 技术栈

- **图处理**：NetworkX
- **深度学习**：PyTorch, PyTorch Geometric
- **数据库**：ClickHouse
- **数据格式**：Parquet, Pickle
- **可视化**：Matplotlib
- **日志**：Python logging

## 关键指标（当前）

- **数据规模**：99个slot，104K节点，223K边
- **标签数据**：108笔sandwich交易（16%的slot）
- **处理速度**：0.4秒/slot
- **数据集大小**：29MB（pickle格式）
- **标签匹配率**：75-80%

## 下一步行动

1. **立即开始**：Phase 3 - PyTorch Geometric转换
2. **本周目标**：完成图转换和基础特征提取
3. **下周目标**：完成数据集生成和DataLoader
4. **后续**：Phase 4 GNN模型实现

## 参考资料

- **设计文档**：`sandwich/docx/`
- **测试脚本**：`sandwich/scripts/`
- **数据集**：`output/graphs_100/`
- **项目规范**：`platform/CLAUDE.md`
