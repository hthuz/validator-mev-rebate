# Phase 4: GNN模型实现

## 概述

实现Heterogeneous Graph Neural Network (HeteroGNN)用于Solana区块链上的sandwich攻击检测。

## 模型架构

### 1. HeteroGNN (`sandwich/hetero_gnn.py`)

**核心组件**：
- **Input Projection**: 将不同节点类型的特征投影到统一的隐藏维度
  - transaction: 8维 → 64维
  - wallet: 6维 → 64维
  - token_account: 4维 → 64维
  - program: 5维 → 64维
  - mint: 3维 → 64维

- **Message Passing**: 2层HeteroConv
  - 每层包含10种边类型的SAGEConv
  - 使用mean聚合
  - ReLU激活 + Dropout(0.3)

- **Graph-level Head**: 二分类（是否有sandwich攻击）
  - Global mean pooling on transaction nodes
  - MLP: 64 → 32 → 2

- **Node-level Head**: 4分类（normal/frontrun/victim/backrun）
  - MLP: 64 → 32 → 4
  - 仅对transaction节点预测

**参数量**: ~100K参数（轻量级，适合CPU训练）

### 2. Multi-Task Loss

组合图级别和节点级别的损失：

```
total_loss = graph_weight * graph_loss + node_weight * node_loss
```

**类别不平衡处理**：
- Graph-level: 加权CrossEntropyLoss
  - no_sandwich vs has_sandwich (约85:15)
- Node-level: 加权CrossEntropyLoss
  - normal vs frontrun/victim/backrun (严重不平衡)

## 训练配置

### 超参数

| 参数 | 值 | 说明 |
|------|-----|------|
| epochs | 15 | CPU训练，不宜太多 |
| batch_size | 8 | 较小批次，适合CPU |
| hidden_dim | 64 | 隐藏层维度 |
| num_layers | 2 | HeteroConv层数 |
| dropout | 0.3 | Dropout率 |
| lr | 0.001 | 学习率 |
| weight_decay | 5e-4 | L2正则化 |
| graph_weight | 1.0 | 图级别损失权重 |
| node_weight | 1.0 | 节点级别损失权重 |

### 数据集

- **训练集**: 66个图
- **验证集**: 14个图
- **测试集**: 15个图

**图级别分布**：
- 15个有sandwich (15.8%)
- 80个无sandwich (84.2%)

**节点级别分布**（训练集）：
- normal: 大多数
- frontrun: 21个
- victim: 57个
- backrun: 19个

## 训练脚本

### 使用方法

```bash
# 默认配置（CPU，15 epochs）
uv run python sandwich/scripts/train_gnn.py

# 自定义配置
uv run python sandwich/scripts/train_gnn.py \
    --epochs 20 \
    --batch_size 16 \
    --hidden_dim 128 \
    --device cuda
```

### 参数说明

```
--dataset_dir     PyG数据集路径 (default: output/pyg_dataset)
--epochs          训练轮数 (default: 15)
--batch_size      批次大小 (default: 8)
--hidden_dim      隐藏层维度 (default: 64)
--num_layers      HeteroConv层数 (default: 2)
--dropout         Dropout率 (default: 0.3)
--lr              学习率 (default: 0.001)
--weight_decay    权重衰减 (default: 5e-4)
--graph_weight    图级别损失权重 (default: 1.0)
--node_weight     节点级别损失权重 (default: 1.0)
--output_dir      模型输出目录 (default: output/gnn_models)
--device          设备 (default: cpu)
```

## 输出文件

训练完成后会生成：

```
output/gnn_models/
├── best_model.pt          # 最佳模型checkpoint
├── history.json           # 训练历史（每个epoch的指标）
└── test_results.json      # 测试集结果
```

**best_model.pt** 包含：
- `model_state_dict`: 模型参数
- `optimizer_state_dict`: 优化器状态
- `epoch`: 最佳epoch编号
- `val_metrics`: 验证集指标
- `args`: 训练参数

## 评估指标

### Graph-level 指标

- **Accuracy**: 分类准确率
- **Precision**: 正类（有sandwich）的精确率
- **Recall**: 正类的召回率
- **F1 Score**: F1分数（主要优化目标）

### Node-level 指标

- **Accuracy**: 节点分类准确率（仅在有标签的节点上计算）

## 实现细节

### 1. 数据加载

```python
# 加载HeteroData时需要设置weights_only=False
data = torch.load(path, weights_only=False)
```

### 2. 批处理

使用PyG的`Batch.from_data_list()`合并多个HeteroData对象：
- 自动处理节点重编号
- 维护`batch`字典用于pooling
- 保留图级别属性（如`has_sandwich`）

### 3. 图级别标签提取

标签存储在`data.has_sandwich`属性中（布尔值）：

```python
# 单图
graph_label = int(data.has_sandwich)

# 批次
graph_labels = torch.tensor([int(x) for x in batch.has_sandwich])
```

### 4. 边类型过滤

在HeteroConv forward时，过滤掉源/目标节点不存在的边类型：

```python
filtered_edge_index_dict = {}
for edge_type in edge_index_dict:
    src_type, _, dst_type = edge_type
    if src_type in h_dict and dst_type in h_dict:
        filtered_edge_index_dict[edge_type] = edge_index_dict[edge_type]
```

这避免了某些图缺少特定边类型时的错误。

## 训练流程

```
For each epoch:
  1. Train phase:
     - Forward pass on train batches
     - Compute multi-task loss
     - Backward + optimize
     - Accumulate metrics
  
  2. Validation phase:
     - Forward pass on val batches
     - Compute metrics (no gradient)
  
  3. Save best model:
     - If val F1 score improves
  
  4. Print progress:
     - Train/val loss and metrics
     - Time per epoch

After training:
  - Load best model
  - Evaluate on test set
  - Save results
```

## 预期性能

由于数据集较小（95个图），性能可能会受限于：
1. 训练数据量不足
2. 类别严重不平衡
3. 图结构的多样性

**改进方向**：
- 数据增强（图增强技术）
- 更多标注数据
- 调整loss权重
- 尝试其他GNN架构（GAT, GIN等）
- 集成学习

## 使用训练好的模型

```python
import torch
from sandwich.hetero_gnn import HeteroGNN

# 加载checkpoint
checkpoint = torch.load('output/gnn_models/best_model.pt', weights_only=False)

# 创建模型
model = HeteroGNN(
    node_types=checkpoint['args']['node_types'],
    edge_types=checkpoint['args']['edge_types'],
    node_feature_dims=checkpoint['args']['node_feature_dims'],
    hidden_dim=checkpoint['args']['hidden_dim'],
    num_layers=checkpoint['args']['num_layers'],
    dropout=checkpoint['args']['dropout']
)

# 加载权重
model.load_state_dict(checkpoint['model_state_dict'])
model.eval()

# 推理
with torch.no_grad():
    graph_logits, node_logits = model(x_dict, edge_index_dict, batch_dict)
    
    # 图级别预测
    graph_pred = graph_logits.argmax(dim=1)  # 0: no sandwich, 1: has sandwich
    
    # 节点级别预测
    node_pred = node_logits.argmax(dim=1)  # 0: normal, 1: frontrun, 2: victim, 3: backrun
```

## 下一步

Phase 5: 端到端pipeline
- 实时数据接入
- 在线推理
- 结果可视化
- 性能监控
