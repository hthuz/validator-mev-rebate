# 负样本采样与Focal Loss改进

## 问题分析

### 当前数据分布

```
总图数: 95
- 有sandwich: 15 (15.8%)
- 无sandwich: 80 (84.2%)
比例: 1:5.3 (严重不平衡)

节点级别 (训练集):
- Normal: 10,045
- Frontrun: 17
- Victim: 48
- Backrun: 15
比例: ~670:1:3:1 (极度不平衡)
```

### 存在的问题

1. **负样本过多**: 1:5.3的比例导致模型偏向预测负类
2. **简单负样本**: 随机采集的负样本可能包含大量"显然不是sandwich"的样本
3. **训练效率低**: 大量简单负样本浪费计算资源
4. **泛化能力差**: 模型没有学习到区分"难负样本"和正样本的能力

## 改进方案

### 1. 负样本下采样 (Negative Undersampling)

**原理**: 减少负样本数量，使正负比例更平衡

**实现**: `scripts/create_balanced_dataset.py`

**使用方法**:
```bash
# 创建1:2平衡数据集（15 positive : 30 negative）
uv run python sandwich/scripts/create_balanced_dataset.py \
    --dataset_dir output/pyg_dataset \
    --output_dir output/pyg_dataset_balanced \
    --ratio 2.0 \
    --seed 42

# 创建1:3平衡数据集（15 positive : 45 negative）
uv run python sandwich/scripts/create_balanced_dataset.py \
    --ratio 3.0
```

**效果预测**:
```
原始数据集:
  Train: 66 (12 pos + 54 neg)
  Val: 14 (2 pos + 12 neg)
  Test: 15 (1 pos + 14 neg)

平衡数据集 (ratio=2.0):
  Train: 36 (12 pos + 24 neg) ← 减少30个负样本
  Val: 8 (2 pos + 4 neg)
  Test: 5 (1 pos + 2 neg)
```

**优点**:
- ✅ 减少类别不平衡
- ✅ 训练更快（样本数减少）
- ✅ 模型更容易学习正类特征

**缺点**:
- ⚠️ 丢失一部分负样本信息
- ⚠️ 可能移除重要的"难负样本"

### 2. Focal Loss

**原理**: 自动降低简单样本的权重，聚焦于难分样本

**公式**:
```
FL(p_t) = -α_t * (1 - p_t)^γ * log(p_t)

其中:
- p_t: 真实类别的预测概率
- γ: 聚焦参数（典型值2.0）
- α_t: 类别权重
- (1 - p_t)^γ: 调制因子，简单样本权重低
```

**示例**:
```
Easy example (p_t=0.9):  weight = (1-0.9)^2 = 0.01  ← 权重很低
Hard example (p_t=0.5):  weight = (1-0.5)^2 = 0.25  ← 权重高
```

**实现**: `sandwich/focal_loss.py`

**使用方法**:
```bash
uv run python sandwich/scripts/train_gnn_improved.py \
    --dataset_dir output/pyg_dataset_balanced \
    --use_focal_loss \
    --focal_gamma 2.0 \
    --epochs 30
```

**优点**:
- ✅ 自动识别难例
- ✅ 不需要手动挑选样本
- ✅ 适合极度不平衡数据
- ✅ 在目标检测中已验证有效（YOLO, RetinaNet）

**缺点**:
- ⚠️ 增加一个超参数γ
- ⚠️ 训练可能更慢（梯度计算更复杂）

### 3. 组合策略

**推荐**: 负样本下采样 + Focal Loss

```bash
# Step 1: 创建平衡数据集
uv run python sandwich/scripts/create_balanced_dataset.py --ratio 2.0

# Step 2: 使用Focal Loss训练
uv run python sandwich/scripts/train_gnn_improved.py \
    --dataset_dir output/pyg_dataset_balanced \
    --use_focal_loss \
    --focal_gamma 2.0 \
    --graph_weight 3.0 \
    --epochs 30 \
    --batch_size 8
```

**预期效果**:
- Precision: 20% → 40-60%
- Recall: 100% → 80-100%
- F1: 33% → 50-70%

## 其他技术（待实现）

### 4. PU Learning (Positive-Unlabeled Learning)

**原理**: 将未标注样本视为potential positive，而非确定的negative

**适用场景**: 
- 当你只有确定的positive samples
- Negative samples可能有误标（实际是positive）

**实现思路**:
```python
# 两步法:
# 1. 训练一个reliable negative detector
# 2. 将unlabeled中的reliable negatives作为负样本训练

# 或使用class prior π (positive样本在总体中的比例)
# E[f(x)|y=1] = (E[f(x)|s=1] - (1-π)E[f(x)|s=0]) / π
```

**复杂度**: 较高，需要额外实现

### 5. Hard Negative Mining

**原理**: 挑选最难的负样本（最接近正样本的）

**实现思路**:
```python
# 1. 用当前模型对所有负样本评分
# 2. 选择得分最高的K个负样本（false positive risk高）
# 3. 重新训练

# 迭代进行，逐步提高模型区分能力
```

**适用场景**: 有大量负样本时

### 6. 数据增强

**图增强技术**:
```python
# 1. Edge Dropout: 随机删除边
# 2. Node Dropout: 随机删除节点
# 3. Feature Noise: 特征加噪声
# 4. Subgraph Sampling: 采样子图
```

**优点**: 增加数据多样性，防止过拟合

## 实验计划

### Baseline (已完成)

```
Dataset: 原始数据集 (15:80)
Loss: CrossEntropy with class weights
Result: F1=33%, Recall=100%, Precision=20%
```

### Experiment 1: 负样本下采样

```bash
uv run python sandwich/scripts/create_balanced_dataset.py --ratio 2.0
uv run python sandwich/scripts/train_gnn.py \
    --dataset_dir output/pyg_dataset_balanced \
    --epochs 30
```

**预期**: F1提升到40-50%

### Experiment 2: Focal Loss (原始数据)

```bash
uv run python sandwich/scripts/train_gnn_improved.py \
    --dataset_dir output/pyg_dataset \
    --use_focal_loss \
    --focal_gamma 2.0 \
    --epochs 30
```

**预期**: F1提升到35-45%

### Experiment 3: 组合 (下采样 + Focal Loss)

```bash
uv run python sandwich/scripts/train_gnn_improved.py \
    --dataset_dir output/pyg_dataset_balanced \
    --use_focal_loss \
    --focal_gamma 2.0 \
    --epochs 30
```

**预期**: F1提升到50-70%

## 参数调优建议

### 负样本比例 (ratio)

```
ratio=1.0: 1:1平衡，可能丢失太多信息
ratio=2.0: 1:2，推荐起点 ✓
ratio=3.0: 1:3，保留更多负样本
ratio=5.0: 接近原始比例
```

### Focal Loss γ

```
γ=0.0: 等价于CrossEntropy
γ=1.0: 轻微聚焦
γ=2.0: 标准设置 ✓
γ=5.0: 强聚焦（可能过度）
```

### Loss权重

```
graph_weight: 图级别任务权重
  原始: 5.0 (强制关注正类)
  改进: 3.0 (Focal Loss已经处理)

node_weight: 节点级别任务权重
  保持: 1.0
```

## 预期改进效果

### 保守估计

```
Metric        | Baseline | Improved | Change
--------------|----------|----------|--------
Precision     | 20%      | 40%      | +100%
Recall        | 100%     | 90%      | -10%
F1 Score      | 33%      | 56%      | +70%
Training Time | 2s       | 1.5s     | -25%
```

### 乐观估计

```
Metric        | Baseline | Improved | Change
--------------|----------|----------|--------
Precision     | 20%      | 60%      | +200%
Recall        | 100%     | 85%      | -15%
F1 Score      | 33%      | 71%      | +115%
Training Time | 2s       | 1.5s     | -25%
```

## 总结

**立即可用的改进**:
1. ✅ 负样本下采样 (已实现)
2. ✅ Focal Loss (已实现)
3. ✅ 组合训练脚本 (已实现)

**效果**:
- 预期F1从33%提升到50-70%
- 训练速度提升（样本数减少）
- 模型更关注难例

**建议**:
1. 先运行Experiment 3 (组合方案)
2. 如果效果好，考虑调整ratio和γ
3. 如果需要更高recall，降低ratio
4. 如果需要更高precision，提高γ或降低ratio

**下一步** (如果需要进一步提升):
- Hard negative mining
- 数据增强
- 收集更多标注数据
