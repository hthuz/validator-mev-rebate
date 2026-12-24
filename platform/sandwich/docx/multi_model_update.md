# 多模型支持更新说明

本次更新为 sandwich 检测系统添加了多种模型架构支持，可以通过命令行参数轻松切换和对比不同模型。

## ✨ 新增功能

### 1. 多模型架构支持

新增 `sandwich/models.py` 模块，支持以下模型：

| 模型 | 说明 | 适用场景 |
|------|------|---------|
| **GraphSAGE** | 邻居采样聚合（原默认模型） | 通用，计算效率高 |
| **GCN** | 图卷积网络 | 经典GNN，适合同质图 |
| **GAT** | 图注意力网络 | 自动学习边权重，适合异质图 |
| **GIN** | 图同构网络 | 表达能力强，适合图分类 |
| **MLP** | 多层感知机 | Baseline，不使用图结构 |

### 2. 增强的训练脚本

更新 `sandwich/scripts/train_gnn_simple.py`，新增参数：

```bash
--model_type {graphsage,gcn,gat,gin,mlp}  # 模型选择
--pooling {mean,max,sum}                  # 图池化方式
--gat_heads N                             # GAT注意力头数
```

### 3. 模型对比工具

新增 `sandwich/scripts/compare_models.py`：

```bash
# 一键对比所有模型
uv run python sandwich/scripts/compare_models.py \
    --models graphsage gcn gat gin mlp \
    --epochs 30 \
    --use_focal_loss
```

自动生成对比报告和排行榜。

### 4. 快速演示脚本

新增 `sandwich/scripts/demo_models.sh`：

```bash
# 快速测试所有模型（5个epochs）
bash sandwich/scripts/demo_models.sh output/pyg_dataset_balanced 5
```

## 🚀 快速使用

### 单模型训练

```bash
# GraphSAGE（默认，推荐）
uv run python sandwich/scripts/train_gnn_simple.py \
    --model_type graphsage \
    --dataset_dir output/pyg_dataset_balanced \
    --use_focal_loss \
    --epochs 30

# GAT（带注意力机制）
uv run python sandwich/scripts/train_gnn_simple.py \
    --model_type gat \
    --gat_heads 8 \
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

### 批量对比

```bash
# 对比所有模型
uv run python sandwich/scripts/compare_models.py \
    --dataset_dir output/pyg_dataset_balanced \
    --models graphsage gcn gat gin mlp \
    --epochs 30 \
    --use_focal_loss

# 快速对比（少量epochs）
uv run python sandwich/scripts/compare_models.py \
    --models graphsage gcn mlp \
    --epochs 10
```

## 📊 输出示例

运行对比后会生成：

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

## 📁 新增文件

```
sandwich/
├── models.py                           # 多模型架构模块（新增）
├── scripts/
│   ├── train_gnn_simple.py            # 更新：支持模型选择
│   ├── compare_models.py              # 模型对比工具（新增）
│   └── demo_models.sh                 # 快速演示脚本（新增）
└── docx/
    └── model_comparison_guide.md      # 详细使用指南（新增）
```

## 📖 文档

- **快速开始**: `QUICKSTART.md` - 已更新，包含多模型使用示例
- **详细指南**: `docx/model_comparison_guide.md` - 完整的模型对比指南
- **技术文档**: `docx/phase4_final_results.md` - Phase 4 技术细节

## 🔄 向后兼容

原有的训练脚本调用方式完全兼容：

```bash
# 旧方式（仍然有效，默认使用 graphsage）
uv run python sandwich/scripts/train_gnn_simple.py \
    --dataset_dir output/pyg_dataset_balanced \
    --use_focal_loss \
    --epochs 30
```

## 💡 使用建议

1. **首次使用**：先用 `demo_models.sh` 快速测试所有模型
2. **找最优模型**：用 `compare_models.py` 对比完整训练结果
3. **生产部署**：选择精度和效率平衡的模型（通常是 GraphSAGE）
4. **实验研究**：尝试 GAT 或 GIN 追求最高精度

## 🎯 典型工作流

```bash
# 1. 准备数据（如果还没有）
uv run python sandwich/scripts/batch_process.py --max-slots 1000
uv run python sandwich/scripts/convert_to_pyg_simple.py
uv run python sandwich/scripts/create_balanced_dataset.py --ratio 2.0

# 2. 快速测试所有模型
bash sandwich/scripts/demo_models.sh output/pyg_dataset_balanced 5

# 3. 完整训练最优模型
uv run python sandwich/scripts/train_gnn_simple.py \
    --model_type gat \
    --dataset_dir output/pyg_dataset_balanced \
    --hidden_dim 128 \
    --epochs 50 \
    --use_focal_loss

# 4. 查看结果
cat output/gnn_models_simple/test_results.json
```

## ⚠️ 注意事项

1. **GPU加速**：添加 `--device cuda` 可显著加速训练（如有GPU）
2. **内存占用**：GAT 和 GIN 比 GraphSAGE 占用更多内存
3. **训练时间**：GAT 训练时间约为 GraphSAGE 的 1.5-2 倍
4. **超参数**：不同模型可能需要不同的超参数配置

## 🔧 技术细节

- **模型架构**：所有模型基于 `BaseHeteroGNN` 基类
- **多任务学习**：保持原有的 graph-level + node-level 双任务
- **兼容性**：与现有的 Focal Loss、数据加载器完全兼容
- **可扩展性**：通过 `create_model()` 工厂函数易于添加新模型

---

**更新时间**: 2024  
**兼容版本**: Phase 4 Final  
**测试状态**: ✅ 通过
