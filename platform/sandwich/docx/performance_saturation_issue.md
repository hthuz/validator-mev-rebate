# 模型性能过高问题分析与解决方案

## 🔴 问题描述

在1000个slot的数据集上测试，**所有模型**（GNN、MLP、传统ML）都达到了0.95-1.00的性能，无法体现不同方法的优劣。

```
模型表现（1000 slots，未balanced）:
  GraphSAGE: 0.98
  GCN:       0.99
  GAT:       1.00
  GIN:       0.98
  MLP:       0.97
  Random Forest: 0.99
  XGBoost:   1.00
  Logistic:  0.96
  SVM:       0.75 (唯一表现差的)
```

## 🔍 问题分析

### 可能的原因

#### 1. **任务太简单**
Sandwich攻击的模式可能非常明显，所有模型都能轻易学到：
- 时间模式：frontrun → victim → backrun
- 价格模式：价格突然变化
- 账户模式：相同的攻击者账户

#### 2. **特征泄漏**
某些特征可能直接暴露了答案：
- 交易类型直接显示攻击意图
- 时间戳顺序直接体现sandwich结构
- 账户关系直接暴露攻击者身份

#### 3. **数据分布问题**
- 正负样本特征差异过大（线性可分）
- 样本多样性不足（模式单一）
- 缺少困难样本（hard negatives）

#### 4. **评估方式问题**
- 测试集和训练集分布相同
- 缺少对抗性测试
- 没有考虑时间顺序（数据泄漏）

## 💡 解决方案

### 方案1：数据集诊断分析

使用诊断工具分析数据集：

```bash
uv run python sandwich/scripts/analyze_dataset.py \
    --dataset_dir output/pyg_dataset \
    --output_dir output/dataset_analysis
```

**输出内容**：
- 类别分布
- 特征可分性分析（哪些特征区分度最高）
- 图复杂度分析
- 改进建议

### 方案2：创建更有挑战性的数据集

#### 2.1 添加特征噪声

```bash
uv run python sandwich/scripts/create_hard_dataset.py \
    --dataset_dir output/pyg_dataset \
    --output_dir output/pyg_dataset_noisy \
    --strategy feature_noise \
    --noise_level 0.2
```

#### 2.2 特征遮蔽

```bash
uv run python sandwich/scripts/create_hard_dataset.py \
    --dataset_dir output/pyg_dataset \
    --output_dir output/pyg_dataset_masked \
    --strategy feature_masking \
    --mask_ratio 0.3
```

#### 2.3 添加Hard Negatives

```bash
uv run python sandwich/scripts/create_hard_dataset.py \
    --dataset_dir output/pyg_dataset \
    --output_dir output/pyg_dataset_hard_neg \
    --strategy hard_negatives \
    --hard_negative_ratio 0.5
```

#### 2.4 综合策略（推荐）

```bash
uv run python sandwich/scripts/create_hard_dataset.py \
    --dataset_dir output/pyg_dataset \
    --output_dir output/pyg_dataset_hard \
    --strategy combined
```

### 方案3：修改评估方式

#### 3.1 时间序列分割

避免数据泄漏，按时间顺序划分：
- Train: slot 1-800
- Test: slot 801-1000

#### 3.2 交叉验证

使用K-fold交叉验证获取更可靠的性能估计：

```python
# 在compare_models.py中添加CV支持
from sklearn.model_selection import KFold

kf = KFold(n_splits=5, shuffle=True, random_state=42)
for train_idx, test_idx in kf.split(data_list):
    # 训练和评估
```

#### 3.3 分层评估

按难度评估：
- Easy samples (简单明显的sandwich)
- Hard samples (边界case)
- Adversarial samples (对抗样本)

### 方案4：移除过于强大的特征

如果诊断发现某些特征区分度过高：

```python
# 在特征提取时移除top-k discriminative features
def extract_features_limited(data, exclude_indices=[]):
    features = extract_all_features(data)
    # 移除指定的特征
    features = np.delete(features, exclude_indices)
    return features
```

### 方案5：收集更多样化的数据

#### 5.1 不同时间段
- 不同市场条件
- 不同交易量时期
- 不同网络状况

#### 5.2 不同类型的攻击
- 简单sandwich
- 复杂sandwich (多层嵌套)
- 伪装的sandwich (刻意混淆)

#### 5.3 不同的正常交易
- 高频交易
- 大额交易
- 套利交易（非sandwich）

### 方案6：创建对抗性测试集

手工构造困难样本：

1. **Near-miss samples**: 看起来像sandwich但不是
2. **边界cases**: 时间接近但不构成sandwich
3. **混淆样本**: 包含sandwich特征但不是攻击

## 🎯 推荐的工作流程

### Step 1: 诊断当前数据集

```bash
# 1. 分析数据集
uv run python sandwich/scripts/analyze_dataset.py \
    --dataset_dir output/pyg_dataset \
    --output_dir output/dataset_analysis

# 2. 查看分析报告
cat output/dataset_analysis/summary.json
```

**重点关注**：
- Top-5特征的separability score（>2.0说明太容易）
- 类别分布是否极度不平衡
- 图复杂度是否差异很大

### Step 2: 创建Hard Dataset

```bash
# 使用综合策略
uv run python sandwich/scripts/create_hard_dataset.py \
    --dataset_dir output/pyg_dataset \
    --output_dir output/pyg_dataset_hard \
    --strategy combined \
    --noise_level 0.1 \
    --mask_ratio 0.2 \
    --hard_negative_ratio 0.5
```

### Step 3: 在Hard Dataset上对比

```bash
# 对比所有模型
uv run python sandwich/scripts/compare_models.py \
    --dataset_dir output/pyg_dataset_hard \
    --models graphsage gcn gat gin mlp random_forest xgboost \
    --epochs 50 \
    --use_focal_loss
```

**预期结果**：
- 模型性能应该降低到0.75-0.90范围
- 不同模型之间应该有更明显的差异
- GNN应该比MLP和传统ML有优势

### Step 4: 分析结果

如果仍然所有模型都很高（>0.95）：
1. 检查是否有数据泄漏
2. 进一步增加难度（更多noise，更多hard negatives）
3. 考虑任务本身是否过于简单

如果性能差异明显（0.70-0.90）：
1. 分析哪个模型最好
2. 分析失败案例
3. 理解为什么某些模型更好

## 📊 预期的合理性能范围

### 简单数据集（当前情况）
- 所有模型: 0.95-1.00 ❌ **过于简单**

### 适度困难数据集（目标）
- 最好的GNN (GAT/GIN): 0.85-0.92 ✅
- 中等GNN (GraphSAGE/GCN): 0.80-0.88 ✅
- MLP: 0.75-0.85 ✅
- 最好的ML (XGBoost): 0.78-0.86 ✅
- 简单ML (Logistic): 0.70-0.80 ✅

### 非常困难数据集
- 最好的模型: 0.70-0.80
- 中等模型: 0.65-0.75
- 简单模型: 0.60-0.70

## 🔬 深入分析建议

### 1. 特征重要性分析

```python
# 使用Random Forest分析特征重要性
from sklearn.ensemble import RandomForestClassifier

rf = RandomForestClassifier(n_estimators=100)
rf.fit(X_train, y_train)

feature_importance = rf.feature_importances_
# 检查是否某个特征过于重要（>0.5）
```

### 2. 错误分析

收集所有模型都预测错误的样本：
- 这些是真正困难的样本
- 分析为什么困难
- 收集更多类似样本

### 3. 模型差异分析

如果GNN和MLP性能相近：
- 说明图结构信息没有帮助
- 可能特征本身就足够强
- 考虑增加图结构复杂度

### 4. 人工验证

随机抽取10-20个样本人工检查：
- 标签是否正确
- 特征是否合理
- 是否存在标注错误

## 🚨 常见陷阱

### 1. 数据泄漏

**错误做法**：
```python
# 在整个数据集上计算统计量
mean = X_all.mean()
X_normalized = (X_all - mean) / std
# 然后split
```

**正确做法**：
```python
# 先split
X_train, X_test = split(X)
# 只在训练集上计算
mean = X_train.mean()
X_train_norm = (X_train - mean) / std
X_test_norm = (X_test - mean) / std  # 使用训练集的统计量
```

### 2. 过于激进的数据增强

添加太多noise可能：
- 破坏真实特征
- 引入无意义的困难
- 导致模型学不到真实模式

### 3. 忽略业务含义

某些"简单"的特征可能是：
- 领域知识的体现
- 检测的关键线索
- 不应该被移除

## 📝 总结

**核心问题**：数据集太简单，所有模型都能接近完美。

**根本原因**：
1. Sandwich攻击模式过于明显
2. 特征区分度过高
3. 缺少困难样本

**解决思路**：
1. **先诊断**：使用analyze_dataset.py找到问题
2. **再处理**：使用create_hard_dataset.py增加难度
3. **后评估**：在更难的数据上对比模型

**预期目标**：
- 最好的模型: 0.85-0.92
- 模型之间有5-10%的性能差异
- 能看出GNN > MLP > 传统ML的趋势

---

**下一步操作**：

```bash
# 1. 诊断
uv run python sandwich/scripts/analyze_dataset.py \
    --dataset_dir output/pyg_dataset

# 2. 创建hard dataset
uv run python sandwich/scripts/create_hard_dataset.py \
    --dataset_dir output/pyg_dataset \
    --output_dir output/pyg_dataset_hard \
    --strategy combined

# 3. 重新对比
uv run python sandwich/scripts/compare_models.py \
    --dataset_dir output/pyg_dataset_hard \
    --models graphsage gat mlp xgboost \
    --epochs 50 --use_focal_loss
```
