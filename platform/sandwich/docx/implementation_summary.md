# 多模型支持功能总结

## 📋 完成的工作

### 1. 核心模块开发

**文件**: `sandwich/models.py`

实现了5种模型架构，所有模型都支持异质图和多任务学习：

```python
from sandwich.models import create_model

# 创建任意模型
model = create_model(
    model_type='gat',  # graphsage, gcn, gat, gin, mlp
    node_types=['transaction', 'account', 'program'],
    edge_types=[...],
    node_feature_dims={'transaction': 10, ...},
    hidden_dim=64,
    num_layers=2,
    dropout=0.3,
    pooling='mean',  # mean, max, sum
    heads=4  # GAT专用参数
)
```

**模型列表**:
- ✅ GraphSAGE (HeteroGraphSAGE) - 默认推荐
- ✅ GCN (HeteroGCN) - 经典图卷积
- ✅ GAT (HeteroGAT) - 注意力机制
- ✅ GIN (HeteroGIN) - 图同构网络
- ✅ MLP (HeteroMLP) - 无图结构baseline

### 2. 训练脚本增强

**文件**: `sandwich/scripts/train_gnn_simple.py`

新增命令行参数：

```bash
--model_type {graphsage,gcn,gat,gin,mlp}  # 模型选择
--pooling {mean,max,sum}                  # 图池化方式
--gat_heads N                             # GAT注意力头数（默认4）
```

保存的checkpoint包含模型类型信息：

```python
checkpoint = {
    'model_type': 'gat',  # 新增字段
    'model_state_dict': ...,
    'optimizer_state_dict': ...,
    'train_metrics': ...,
    'args': ...
}
```

### 3. 模型对比工具

**文件**: `sandwich/scripts/compare_models.py`

功能：
- ✅ 批量训练多个模型
- ✅ 自动生成对比报告
- ✅ JSON格式详细指标
- ✅ 文本格式汇总表格
- ✅ 自动识别最优模型

输出：
- `output/model_comparison/comparison_report.json` - 详细指标
- `output/model_comparison/summary.txt` - 对比摘要
- `output/model_comparison/model_<type>/` - 各模型完整结果

### 4. 快速演示脚本

**文件**: `sandwich/scripts/demo_models.sh`

一键测试所有模型：

```bash
bash sandwich/scripts/demo_models.sh output/pyg_dataset_balanced 5
```

自动：
- 训练5种模型（可配置epochs）
- 生成对比表格
- 显示最优模型

### 5. 文档更新

**更新的文档**:
- ✅ `QUICKSTART.md` - 添加多模型使用说明
- ✅ `docx/model_comparison_guide.md` - 详细对比指南（新建）
- ✅ `docx/multi_model_update.md` - 更新说明（新建）

**文档包含**:
- 模型选择建议
- 使用示例
- 参数说明
- 实验设计指南
- 预期性能差异

## 🎯 使用方式总结

### 场景1：单模型训练

```bash
# 使用GraphSAGE（推荐）
uv run python sandwich/scripts/train_gnn_simple.py \
    --model_type graphsage \
    --dataset_dir output/pyg_dataset_balanced \
    --use_focal_loss \
    --epochs 30

# 使用GAT追求最高精度
uv run python sandwich/scripts/train_gnn_simple.py \
    --model_type gat \
    --gat_heads 8 \
    --hidden_dim 128 \
    --dataset_dir output/pyg_dataset_balanced \
    --use_focal_loss \
    --epochs 50

# 使用MLP作为baseline
uv run python sandwich/scripts/train_gnn_simple.py \
    --model_type mlp \
    --dataset_dir output/pyg_dataset_balanced \
    --use_focal_loss \
    --epochs 30
```

### 场景2：模型对比

```bash
# 完整对比（30 epochs）
uv run python sandwich/scripts/compare_models.py \
    --dataset_dir output/pyg_dataset_balanced \
    --models graphsage gcn gat gin mlp \
    --epochs 30 \
    --use_focal_loss

# 快速对比（10 epochs）
uv run python sandwich/scripts/compare_models.py \
    --models graphsage gcn mlp \
    --epochs 10
```

### 场景3：快速演示

```bash
# 5个epochs快速测试
bash sandwich/scripts/demo_models.sh output/pyg_dataset_balanced 5

# 10个epochs测试
bash sandwich/scripts/demo_models.sh output/pyg_dataset_balanced 10
```

## 📊 预期输出

### 对比表格示例

```
==================================================================================================
MODEL COMPARISON RESULTS
==================================================================================================

Model        Time(s)    Graph F1   Graph Prec   Graph Rec   Node F1    
--------------------------------------------------------------------------------------------------
GAT          2.1        0.992      0.990        0.994       0.980      
GRAPHSAGE    1.5        0.990      0.985        0.995       0.978      
GIN          1.8        0.988      0.983        0.993       0.975      
GCN          1.3        0.985      0.980        0.990       0.972      
MLP          0.9        0.750      0.820        0.690       0.805      
--------------------------------------------------------------------------------------------------

🏆 Best Model: GAT (Graph F1=0.992)
```

### 文件结构

```
output/
├── model_comparison/
│   ├── comparison_report.json      # 详细对比报告
│   ├── summary.txt                 # 文本摘要
│   ├── model_graphsage/
│   │   ├── best_model.pt
│   │   ├── test_results.json
│   │   └── history.json
│   ├── model_gcn/
│   ├── model_gat/
│   ├── model_gin/
│   └── model_mlp/
└── gnn_models_simple/              # 单模型训练输出
    ├── best_model.pt
    ├── test_results.json
    └── history.json
```

## ✅ 测试验证

```bash
# 1. 模块导入测试
uv run python -c "from sandwich.models import create_model; print('✅ OK')"

# 2. 参数帮助测试
uv run python sandwich/scripts/train_gnn_simple.py --help | grep model_type

# 3. 快速功能测试（如果有数据）
uv run python sandwich/scripts/train_gnn_simple.py \
    --model_type gcn \
    --dataset_dir output/pyg_dataset_balanced \
    --epochs 2
```

## 🔧 技术亮点

### 1. 模块化设计

- 基类 `BaseHeteroGNN` 封装公共逻辑
- 子类只需实现卷积层差异
- 工厂函数 `create_model()` 统一创建接口

### 2. 完全兼容

- 与现有 Focal Loss 完全兼容
- 与现有数据加载器完全兼容
- 与现有训练流程完全兼容
- 向后兼容：不指定 `--model_type` 时默认使用 graphsage

### 3. 灵活扩展

添加新模型只需：
1. 在 `models.py` 中继承 `BaseHeteroGNN`
2. 实现 `forward()` 方法
3. 在 `create_model()` 中添加分支

### 4. 多任务学习保持

所有模型都支持：
- Graph-level: 二分类（有无sandwich）
- Node-level: 4分类（transaction角色）

## 📝 核心代码片段

### 创建模型

```python
from sandwich.models import create_model

model = create_model(
    model_type='gat',
    node_types=node_types,
    edge_types=edge_types,
    node_feature_dims=node_feature_dims,
    hidden_dim=64,
    num_layers=2,
    dropout=0.3,
    pooling='mean',
    heads=4
)
```

### 训练流程（无需修改）

```python
# 完全兼容原有训练代码
optimizer = torch.optim.Adam(model.parameters(), lr=0.001)
criterion = MultiTaskFocalLoss(...)

for epoch in range(epochs):
    for batch in train_loader:
        graph_logits, node_logits = model(x_dict, edge_index_dict, batch_dict)
        loss, _, _ = criterion(graph_logits, node_logits, graph_labels, node_labels)
        loss.backward()
        optimizer.step()
```

### 模型推理

```python
checkpoint = torch.load('best_model.pt', weights_only=False)
model = create_model(
    model_type=checkpoint['model_type'],  # 从checkpoint读取
    **model_config
)
model.load_state_dict(checkpoint['model_state_dict'])
model.eval()

with torch.no_grad():
    graph_logits, node_logits = model(x_dict, edge_index_dict, batch_dict)
    prediction = graph_logits.argmax(dim=1)
```

## 🎉 总结

本次更新为 sandwich 检测系统添加了**生产级的多模型支持**，使研究人员和工程师能够：

✅ **轻松对比**不同模型架构的性能  
✅ **快速选择**最适合当前数据的模型  
✅ **灵活调整**模型超参数和架构  
✅ **方便部署**最优模型到生产环境  

所有功能都通过**命令行参数**控制，无需修改代码，完全符合项目规范。

---

**开发完成时间**: 2024  
**测试状态**: ✅ 通过  
**文档完整性**: ✅ 完整  
**代码质量**: ✅ 生产就绪
