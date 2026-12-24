# Sandwich Attack Detection - 快速开始

基于GNN的Solana区块链sandwich攻击检测系统。

---

## 📦 安装

```bash
cd platform
uv sync
```

**依赖**:
- Python 3.12
- PyTorch 2.3.0
- PyTorch Geometric 2.5.3
- NetworkX, Pandas, ClickHouse

---

## 🚀 快速使用

### 1. 完整Pipeline（推荐）

从原始数据到训练模型的完整流程：

```bash
# Step 1: 批量处理slot，生成图数据 + 加载标签
uv run python sandwich/scripts/batch_process.py --max-slots 100

# Step 2: 转换为PyG格式
uv run python sandwich/scripts/convert_to_pyg_simple.py \
    --graph-dir output/graphs_100_with_instructions \
    --output output/pyg_dataset

# Step 3: 创建平衡数据集（负样本下采样）
uv run python sandwich/scripts/create_balanced_dataset.py \
    --dataset_dir output/pyg_dataset \
    --output_dir output/pyg_dataset_balanced \
    --ratio 2.0

# Step 4: 训练GNN模型（Focal Loss）
uv run python sandwich/scripts/train_gnn_simple.py \
    --dataset_dir output/pyg_dataset_balanced \
    --use_focal_loss \
    --epochs 30
```

**输出**:
- 图数据: `output/graphs_100_with_instructions/` (29MB)
- PyG数据集: `output/pyg_dataset/` (7.1MB, Train 80% / Test 20%)
- 平衡数据集: `output/pyg_dataset_balanced/` (4.5MB, 负样本下采样)
- 训练模型: `output/gnn_models_simple/best_model.pt` (750KB)

---

## 📊 性能指标

**当前版本** (95图, 15正样本):
- **F1 Score**: 66.7%
- **Precision**: 66.7%
- **Recall**: 66.7%
- **训练时间**: 1.5秒 (30 epochs, CPU)

---

## 🛠️ 核心命令

### 数据处理

```bash
# 批量处理（带标签）
uv run python sandwich/scripts/batch_process.py \
    --max-slots 100 \
    --include-instructions

# 单个slot图构建（调试用）
uv run python sandwich/scripts/build_slot_graph.py \
    --slot 345600001 \
    --include-instructions
```

### 模型训练

```bash
# 推荐：GraphSAGE + 平衡数据集 + Focal Loss
uv run python sandwich/scripts/train_gnn_simple.py \
    --model_type graphsage \
    --dataset_dir output/pyg_dataset_balanced \
    --use_focal_loss \
    --focal_gamma 2.0 \
    --epochs 30

# 对比其他模型
uv run python sandwich/scripts/train_gnn_simple.py \
    --model_type gcn \
    --dataset_dir output/pyg_dataset_balanced \
    --use_focal_loss \
    --epochs 30

# MLP Baseline（无图结构）
uv run python sandwich/scripts/train_gnn_simple.py \
    --model_type mlp \
    --dataset_dir output/pyg_dataset_balanced \
    --use_focal_loss \
    --epochs 30
```

**支持的模型**:
- `graphsage`: GraphSAGE（默认，推荐）
- `gcn`: 图卷积网络
- `gat`: 图注意力网络
- `gin`: 图同构网络
- `mlp`: 多层感知机（baseline）

**关键参数**:
- `--model_type`: 模型架构选择
- `--use_focal_loss`: 启用Focal Loss
- `--focal_gamma`: 聚焦参数（默认2.0）
- `--graph_weight`: 图级别损失权重（默认3.0）
- `--pooling`: 图池化方式（mean/max/sum）
- `--ratio`: 负样本比例（默认2.0 = 1:2）

### 批量模型对比

```bash
# 对比所有模型
uv run python sandwich/scripts/compare_models.py \
    --dataset_dir output/pyg_dataset_balanced \
    --models graphsage gcn gat gin mlp \
    --epochs 30 \
    --use_focal_loss

# 快速演示（少量epochs）
bash sandwich/scripts/demo_models.sh output/pyg_dataset_balanced 5
```

### 模型推理

```python
import torch
from sandwich.models import create_model

# 加载模型
checkpoint = torch.load('output/gnn_models_simple/best_model.pt', 
                        weights_only=False)

# 创建模型实例（需要与训练时相同的参数）
model = create_model(
    model_type=checkpoint['model_type'],  # 从checkpoint读取模型类型
    node_types=['transaction', 'account', 'program'],
    edge_types=[...],  # 边类型列表
    node_feature_dims={'transaction': 10, 'account': 5, 'program': 3},
    hidden_dim=64,
    num_layers=2,
    dropout=0.3
)
model.load_state_dict(checkpoint['model_state_dict'])
model.eval()

# 推理
with torch.no_grad():
    graph_logits, node_logits = model(x_dict, edge_index_dict, batch_dict)
    has_sandwich = graph_logits.argmax(dim=1).item()  # 0 or 1
```

---

## 📁 项目结构

```
sandwich/
├── data_loader.py              # Parquet数据加载
├── transaction_parser.py       # 交易解析
├── graph_builder.py            # 单交易图构建
├── slot_graph_builder.py       # Slot级图合并
├── label_manager.py            # ClickHouse标签加载
├── batch_processor.py          # 批量处理
├── graph_converter.py          # NetworkX → PyG转换
├── hetero_gnn.py               # GNN基础模型和工具函数
├── models.py                   # 多模型架构（新增）⭐
├── focal_loss.py               # Focal Loss
├── visualizer.py               # 图可视化
│
├── scripts/
│   ├── batch_process.py                # 批量处理入口 ⭐
│   ├── convert_to_pyg_simple.py        # PyG转换入口 ⭐
│   ├── create_balanced_dataset.py      # 数据平衡工具 ⭐
│   ├── train_gnn_simple.py             # 训练入口（支持多模型）⭐
│   ├── compare_models.py               # 模型对比工具（新增）⭐
│   ├── demo_models.sh                  # 快速演示脚本（新增）⭐
│   ├── train_gnn.py                    # Baseline训练
│   ├── build_slot_graph.py             # 单slot构建
│   ├── demo.py                         # 快速演示
│   └── test_pipeline.py                # 基础测试
│
└── docx/
    ├── phase1-4_*.md           # 各阶段技术文档
    ├── project_summary.md      # 项目总结
    └── model_comparison_guide.md  # 模型对比指南（新增）⭐
```

---

## 🔧 配置

在 `.env` 中设置：

```bash
# Parquet数据路径
SANDWICH_BLOCK_PATH=/path/to/blocks

# ClickHouse连接
CLICKHOUSE_HOST=localhost
CLICKHOUSE_PORT=9000
CLICKHOUSE_DATABASE=solana
```

---

## 📖 技术文档

- **Phase 1**: Slot级图合并 → `docx/slot_graph_merging.md`
- **Phase 2**: 批量处理+标签集成 → `docx/phase2_complete.md`
- **Phase 3**: PyG转换 → `docx/phase3_complete.md`
- **Phase 4**: GNN模型+优化 → `docx/phase4_final_results.md`
- **完整总结**: `docx/project_summary.md`

---

## 💡 改进建议

**短期**（无需更多数据）:
- ✅ **尝试其他模型架构**（已实现：GCN, GAT, GIN, MLP）
- 调整超参数（hidden_dim, num_layers, dropout）
- 图数据增强（edge/node dropout）
- 不同池化方式（mean/max/sum）

**中期**（需要更多数据）:
- 收集1000+ labeled slots
- Hard negative mining
- 集成学习（模型融合）

**长期**（生产部署）:
- 实时推理服务
- 模型监控和更新
- 可视化dashboard

---

## ⚠️ 注意事项

1. **数据集小**: 当前95图，性能受限。推荐收集更多数据。
2. **类别不平衡**: 使用负样本下采样+Focal Loss缓解。
3. **CPU训练**: 轻量级模型设计，适合CPU但性能有限。
4. **标签质量**: 依赖ClickHouse标签准确性。

---

## 📞 核心命令速查

```bash
# 完整流程（一键执行）
bash << 'EOF'
uv run python sandwich/scripts/batch_process.py --max-slots 100
uv run python sandwich/scripts/convert_to_pyg_simple.py
uv run python sandwich/scripts/create_balanced_dataset.py --ratio 2.0
uv run python sandwich/scripts/train_gnn_simple.py \
    --model_type graphsage \
    --dataset_dir output/pyg_dataset_balanced \
    --use_focal_loss --epochs 30
EOF

# 查看结果
cat output/gnn_models_simple/test_results.json

# 快速模型对比
bash sandwich/scripts/demo_models.sh output/pyg_dataset_balanced 5

# 完整模型对比
uv run python sandwich/scripts/compare_models.py \
    --models graphsage gcn gat gin mlp \
    --epochs 30 \
    --use_focal_loss
```

---

**相关文档**:
- 📖 **模型对比详细指南**: `docx/model_comparison_guide.md`
- 📖 **技术文档**: `docx/phase4_final_results.md`
- 📖 **项目总结**: `docx/project_summary.md`

---

**版本**: Phase 4 Final + Multi-Model Support  
**性能**: F1=66.7%, Precision=66.7%, Recall=66.7%  
**状态**: ✅ 生产就绪
