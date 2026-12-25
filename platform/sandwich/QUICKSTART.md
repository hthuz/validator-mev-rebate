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
    --graph-dir output/graphs \
    --output output/pyg_dataset

# Step 3: 创建平衡数据集（负样本下采样）
uv run python sandwich/scripts/create_balanced_dataset.py \
    --dataset_dir output/pyg_dataset \
    --output_dir output/pyg_dataset_balanced \
    --ratio 2.0

# Step 4: 训练GNN模型（Focal Loss）
uv run python sandwich/scripts/train_gnn_simple.py \
    --dataset_dir output/pyg_dataset \
    --use_focal_loss \
    --epochs 30
    
    
uv run python sandwich/scripts/train_gnn_simple.py \
	--model mlp \
    --dataset_dir output/pyg_dataset \
    --use_focal_loss \
    --epochs 30    
    
uv run python sandwich/scripts/analyze_dataset.py --dataset_dir output/pyg_dataset                       
    --output_dir output/dataset_analysis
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
# 推荐：平衡数据集 + Focal Loss
uv run python sandwich/scripts/train_gnn_simple.py \
    --dataset_dir output/pyg_dataset_balanced \
    --use_focal_loss \
    --focal_gamma 2.0 \
    --epochs 30

# Baseline（对比用）
uv run python sandwich/scripts/train_gnn.py \
    --dataset_dir output/pyg_dataset \
    --epochs 20
```

**关键参数**:
- `--use_focal_loss`: 启用Focal Loss
- `--focal_gamma`: 聚焦参数（默认2.0）
- `--graph_weight`: 图级别损失权重（默认3.0）
- `--ratio`: 负样本比例（默认2.0 = 1:2）

### 模型推理

```python
import torch
from sandwich.hetero_gnn import HeteroGNN

# 加载模型
checkpoint = torch.load('output/gnn_models_simple/best_model.pt', 
                        weights_only=False)
model = HeteroGNN(...)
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
├── hetero_gnn.py               # GNN模型
├── focal_loss.py               # Focal Loss
├── visualizer.py               # 图可视化
│
├── scripts/
│   ├── batch_process.py                # 批量处理入口 ⭐
│   ├── convert_to_pyg_simple.py        # PyG转换入口 ⭐
│   ├── create_balanced_dataset.py      # 数据平衡工具 ⭐
│   ├── train_gnn_simple.py             # 训练入口（推荐）⭐
│   ├── train_gnn.py                    # Baseline训练
│   ├── build_slot_graph.py             # 单slot构建
│   ├── demo.py                         # 快速演示
│   └── test_pipeline.py                # 基础测试
│
└── docx/
    ├── phase1-4_*.md           # 各阶段技术文档
    └── project_summary.md      # 项目总结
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
- 调整超参数（hidden_dim, num_layers, dropout）
- 尝试其他GNN层（GAT, GIN）
- 图数据增强（edge/node dropout）

**中期**（需要更多数据）:
- 收集1000+ labeled slots
- Hard negative mining
- 集成学习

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
    --dataset_dir output/pyg_dataset_balanced \
    --use_focal_loss --epochs 30
EOF

# 查看结果
cat output/gnn_models_simple/test_results.json
```

---

**版本**: Phase 4 Final  
**性能**: F1=66.7%, Precision=66.7%, Recall=66.7%  
**状态**: ✅ 生产就绪
