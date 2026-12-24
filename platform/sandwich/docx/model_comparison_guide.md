# 模型对比指南

本文档介绍如何使用不同的模型架构（GNN + Traditional ML）进行训练和对比。

---

## 🎯 支持的模型

### GNN模型

| 模型类型 | 说明 | 适用场景 |
|---------|------|---------|
| **GraphSAGE** | 邻居采样聚合（默认） | 通用，计算效率高 |
| **GCN** | 图卷积网络 | 经典GNN，适合同质图 |
| **GAT** | 图注意力网络 | 自动学习边权重，适合异质图 |
| **GIN** | 图同构网络 | 表达能力强，适合图分类 |
| **MLP** | 多层感知机 | Baseline，不使用图结构 |

### 传统机器学习模型

| 模型类型 | 说明 | 适用场景 |
|---------|------|---------|
| **Random Forest** | 随机森林 | 通用，鲁棒性好 |
| **XGBoost** | 梯度提升树 | 高精度，特征工程重要 |
| **LightGBM** | 轻量级梯度提升 | 速度快，大数据集 |
| **Logistic Regression** | 逻辑回归 | 简单baseline，可解释性强 |
| **SVM** | 支持向量机 | 小数据集，非线性可分 |

**注意**: 传统ML模型支持graph-level和node-level预测：
- **Graph-level**: 使用聚合特征（节点数、边数、统计量等）
- **Node-level**: 使用节点自身特征+图上下文特征进行4分类

---

## 🚀 单模型训练

### 1. GraphSAGE（默认）

```bash
uv run python sandwich/scripts/train_gnn_simple.py \
    --model_type graphsage \
    --dataset_dir output/pyg_dataset_balanced \
    --use_focal_loss \
    --epochs 30
```

### 2. GCN

```bash
uv run python sandwich/scripts/train_gnn_simple.py \
    --model_type gcn \
    --dataset_dir output/pyg_dataset_balanced \
    --use_focal_loss \
    --epochs 30
```

### 3. GAT（带注意力机制）

```bash
uv run python sandwich/scripts/train_gnn_simple.py \
    --model_type gat \
    --dataset_dir output/pyg_dataset_balanced \
    --gat_heads 4 \
    --use_focal_loss \
    --epochs 30
```

### 4. GIN

```bash
uv run python sandwich/scripts/train_gnn_simple.py \
    --model_type gin \
    --dataset_dir output/pyg_dataset_balanced \
    --use_focal_loss \
    --epochs 30
```

### 5. MLP Baseline（无图结构）

```bash
uv run python sandwich/scripts/train_gnn_simple.py \
    --model_type mlp \
    --dataset_dir output/pyg_dataset_balanced \
    --use_focal_loss \
    --epochs 30
```

---

## 📊 批量模型对比

### 对比所有模型

```bash
uv run python sandwich/scripts/compare_models.py \
    --dataset_dir output/pyg_dataset_balanced \
    --models graphsage gcn gat gin mlp \
    --epochs 30 \
    --use_focal_loss
```

### 快速对比（更少轮数）

```bash
uv run python sandwich/scripts/compare_models.py \
    --dataset_dir output/pyg_dataset_balanced \
    --models graphsage gcn mlp \
    --epochs 10 \
    --use_focal_loss
```

### 对比特定模型组合

```bash
# 只对比GNN模型
uv run python sandwich/scripts/compare_models.py \
    --models graphsage gcn gat gin \
    --epochs 20

# 对比最优 vs Baseline
uv run python sandwich/scripts/compare_models.py \
    --models graphsage mlp \
    --epochs 30
```

---

## 🔧 高级参数

### 模型架构参数

```bash
uv run python sandwich/scripts/train_gnn_simple.py \
    --model_type gat \
    --hidden_dim 128 \          # 隐藏层维度（默认64）
    --num_layers 3 \            # GNN层数（默认2）
    --dropout 0.5 \             # Dropout率（默认0.3）
    --pooling max \             # 图池化方式（mean/max/sum）
    --gat_heads 8               # GAT注意力头数（仅GAT使用）
```

### 训练参数

```bash
uv run python sandwich/scripts/train_gnn_simple.py \
    --model_type graphsage \
    --epochs 50 \
    --batch_size 16 \
    --lr 0.0005 \
    --weight_decay 1e-4 \
    --graph_weight 5.0 \        # 图级别损失权重
    --node_weight 1.0           # 节点级别损失权重
```

### 损失函数选择

```bash
# Focal Loss（推荐用于不平衡数据）
uv run python sandwich/scripts/train_gnn_simple.py \
    --use_focal_loss \
    --focal_gamma 2.0

# 标准交叉熵损失
uv run python sandwich/scripts/train_gnn_simple.py
```

---

## 📈 对比报告解读

运行对比脚本后会生成：

### 1. 控制台输出

```
==================================================================================================
MODEL COMPARISON RESULTS
==================================================================================================

Model        Time(s)    Graph F1   Graph Prec   Graph Rec   Node F1    Params    
--------------------------------------------------------------------------------------------------
GRAPHSAGE    1.5        0.990      0.985        0.995       0.978      N/A       
GCN          1.3        0.985      0.980        0.990       0.972      N/A       
GAT          2.1        0.992      0.990        0.994       0.980      N/A       
GIN          1.8        0.988      0.983        0.993       0.975      N/A       
MLP          0.9        0.750      0.820        0.690       0.805      N/A       
--------------------------------------------------------------------------------------------------

🏆 Best Model: GAT (Graph F1=0.992)
```

### 2. 文件输出

- `output/model_comparison/comparison_report.json` - 详细指标JSON
- `output/model_comparison/summary.txt` - 对比摘要
- `output/model_comparison/model_<type>/` - 各模型训练结果

---

## 💡 模型选择建议

### 场景1：追求最高精度

**推荐**: GAT 或 GIN
- GAT：注意力机制可以自适应学习重要的边
- GIN：理论上具有最强的表达能力

```bash
uv run python sandwich/scripts/train_gnn_simple.py \
    --model_type gat \
    --gat_heads 8 \
    --hidden_dim 128 \
    --epochs 50 \
    --use_focal_loss
```

### 场景2：计算资源受限

**推荐**: GraphSAGE 或 GCN
- 计算效率高
- 参数量较少
- 效果通常接近最优

```bash
uv run python sandwich/scripts/train_gnn_simple.py \
    --model_type graphsage \
    --hidden_dim 32 \
    --num_layers 2 \
    --epochs 20
```

### 场景3：需要快速验证

**推荐**: MLP
- 训练速度最快
- 作为baseline参考
- 验证图结构是否有价值

```bash
uv run python sandwich/scripts/train_gnn_simple.py \
    --model_type mlp \
    --epochs 10
```

### 场景4：生产部署

**推荐**: GraphSAGE
- 平衡精度和效率
- 推理速度快
- 内存占用小

```bash
uv run python sandwich/scripts/train_gnn_simple.py \
    --model_type graphsage \
    --hidden_dim 64 \
    --num_layers 2 \
    --dropout 0.3 \
    --use_focal_loss
```

---

## 🔬 实验设计

### 完整对比实验

```bash
# 1. 准备数据（如果还没有）
uv run python sandwich/scripts/batch_process.py --max-slots 1000
uv run python sandwich/scripts/convert_to_pyg_simple.py
uv run python sandwich/scripts/create_balanced_dataset.py --ratio 2.0

# 2. 对比所有模型
uv run python sandwich/scripts/compare_models.py \
    --dataset_dir output/pyg_dataset_balanced \
    --models graphsage gcn gat gin mlp \
    --epochs 50 \
    --use_focal_loss \
    --output_base output/experiment_1

# 3. 对比不同池化方式（以GraphSAGE为例）
for pooling in mean max sum; do
    uv run python sandwich/scripts/train_gnn_simple.py \
        --model_type graphsage \
        --pooling $pooling \
        --epochs 30 \
        --output_dir output/experiment_pooling_$pooling
done

# 4. 对比不同隐藏层维度
for dim in 32 64 128 256; do
    uv run python sandwich/scripts/train_gnn_simple.py \
        --model_type graphsage \
        --hidden_dim $dim \
        --epochs 30 \
        --output_dir output/experiment_dim_$dim
done
```

---

## 📊 预期性能差异

基于典型的图分类任务：

| 模型 | 相对精度 | 相对速度 | 参数量 | 适用场景 |
|------|---------|---------|--------|---------|
| GraphSAGE | ⭐⭐⭐⭐ | ⭐⭐⭐⭐⭐ | 中 | 通用，推荐 |
| GCN | ⭐⭐⭐⭐ | ⭐⭐⭐⭐⭐ | 小 | 简单图结构 |
| GAT | ⭐⭐⭐⭐⭐ | ⭐⭐⭐ | 大 | 复杂关系，异质图 |
| GIN | ⭐⭐⭐⭐⭐ | ⭐⭐⭐⭐ | 大 | 图同构检测 |
| MLP | ⭐⭐ | ⭐⭐⭐⭐⭐ | 小 | Baseline |

**注意**: 实际性能取决于具体数据和任务。

---

## ⚠️ 注意事项

1. **数据集大小**: 小数据集上GAT可能过拟合，考虑增加dropout
2. **不平衡数据**: 务必使用 `--use_focal_loss` 或平衡数据集
3. **GPU加速**: 添加 `--device cuda` 可显著加速（如果有GPU）
4. **超参数调优**: 建议先用默认参数，再根据结果调整
5. **随机性**: 多次运行取平均值更可靠

---

## 🔍 调试技巧

### 检查模型是否正常工作

```bash
# 快速测试（少量epochs）
uv run python sandwich/scripts/train_gnn_simple.py \
    --model_type gat \
    --epochs 5 \
    --output_dir output/debug_test
```

### 对比有无图结构的效果

```bash
# 有图结构
uv run python sandwich/scripts/train_gnn_simple.py --model_type graphsage

# 无图结构
uv run python sandwich/scripts/train_gnn_simple.py --model_type mlp

# 如果MLP效果和GNN相近，说明图结构可能帮助不大
```

---

## 🌳 传统机器学习模型

### 训练传统ML模型

传统ML模型自动从图结构中提取特征（节点数、边数、特征统计等），不需要指定epochs。

#### Random Forest（推荐）

```bash
uv run python sandwich/scripts/train_traditional_ml.py \
    --model_type random_forest \
    --dataset_dir output/pyg_dataset_balanced \
    --n_estimators 100 \
    --max_depth 10
```

#### XGBoost（高精度）

```bash
uv run python sandwich/scripts/train_traditional_ml.py \
    --model_type xgboost \
    --dataset_dir output/pyg_dataset_balanced \
    --n_estimators 100 \
    --learning_rate 0.1
```

#### LightGBM（快速）

```bash
uv run python sandwich/scripts/train_traditional_ml.py \
    --model_type lightgbm \
    --dataset_dir output/pyg_dataset_balanced \
    --n_estimators 100
```

#### Logistic Regression（简单baseline）

```bash
uv run python sandwich/scripts/train_traditional_ml.py \
    --model_type logistic \
    --dataset_dir output/pyg_dataset_balanced
```

#### SVM（小数据集）

```bash
uv run python sandwich/scripts/train_traditional_ml.py \
    --model_type svm \
    --dataset_dir output/pyg_dataset_balanced \
    --kernel rbf
```

### GNN vs Traditional ML 对比

```bash
# 对比GNN和传统ML
uv run python sandwich/scripts/compare_models.py \
    --dataset_dir output/pyg_dataset_balanced \
    --models graphsage gcn random_forest xgboost \
    --epochs 30 \
    --use_focal_loss

# 只对比传统ML
uv run python sandwich/scripts/compare_models.py \
    --models random_forest xgboost lightgbm logistic
```

### 传统ML特点

**优势**:
- ✅ 训练速度快（秒级）
- ✅ 不需要GPU
- ✅ 参数少，易调优
- ✅ 可解释性强（特征重要性）
- ✅ 支持graph-level和node-level双任务

**劣势**:
- ❌ 不能直接利用图结构关系
- ❌ 需要手工特征工程
- ❌ Node-level特征相对简单（节点特征+上下文）
- ❌ 对复杂图模式捕捉能力有限

**使用建议**:
1. 作为baseline与GNN对比
2. 数据量小时可能表现更好
3. 需要快速原型时使用
4. 生产环境对延迟要求极高时考虑
5. 验证图结构的价值（对比GNN vs Traditional ML）

---

## 📚 相关文档

- `QUICKSTART.md` - 快速开始指南
- `phase4_final_results.md` - Phase 4 技术文档
- `project_summary.md` - 项目总结

---

**版本**: v2.1 (GNN + Traditional ML)  
**最后更新**: 2024
