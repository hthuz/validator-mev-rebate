# 验证集清理总结

## ✅ 清理完成

所有脚本已更新为只使用 **Train + Test** 两个数据集，完全移除验证集逻辑。

---

## 🔧 修改的文件

### 1. `scripts/convert_to_pyg_simple.py`

**修改前**:
```python
train_ratio=0.7, val_ratio=0.15, test_ratio=0.15
split: train/val/test
输出: train_indices.txt, val_indices.txt, test_indices.txt
```

**修改后**:
```python
train_ratio=0.8, test_ratio=0.2
split: train/test
输出: train_indices.txt, test_indices.txt
```

**split.json 格式**:
```json
{
  "train": [0, 1, 2, ...],
  "test": [10, 11, 12, ...]
}
```

### 2. `scripts/create_balanced_dataset.py`

**修改前**:
```python
for split_name in ['train', 'val', 'test']:
    # 对每个split做负样本下采样
```

**修改后**:
```python
for split_name in ['train', 'test']:
    # 只对train和test做负样本下采样
```

**输出说明**:
```
Original split:
  Train: 76
  Test: 19

New split summary:
  Train: 36 samples (下采样后)
  Test: 9 samples (下采样后)
  Total: 45 samples
```

### 3. `scripts/train_gnn_simple.py`

**修改**:
- 只加载 `train_data` 和 `test_data`
- 移除所有 `val_loader`, `val_metrics` 相关代码
- 基于训练集F1保存最佳模型

**训练流程**:
```python
def load_dataset(dataset_dir):
    # 只加载 train 和 test
    train_indices = split['train']
    test_indices = split['test']
    
    train_data = [...]
    test_data = [...]
    
    return train_data, test_data
```

### 4. `scripts/train_gnn.py`

**状态**: 保留不修改

**原因**: 作为baseline对比版本，保留原有的train/val/test逻辑

**用途**: 仅供性能对比，不推荐日常使用

---

## 📊 数据集划分

### 标准划分

| Split | 比例 | 用途 |
|-------|------|------|
| Train | 80% | 训练模型 + 选择最佳checkpoint |
| Test | 20% | 最终性能评估 |

### 示例 (95个图)

```
原始数据集: 95 图
├── Train: 76 图 (80%)
└── Test: 19 图 (20%)

平衡后（ratio=2.0）:
├── Train: 36 图 (12 pos + 24 neg)
└── Test: 9 图 (3 pos + 6 neg)
```

---

## 🎯 训练策略

### 无验证集的最佳实践

由于没有验证集，使用以下策略选择最佳模型：

1. **基于训练F1**: 保存训练集F1最高的模型
   ```python
   if train_metrics['graph_f1'] > best_train_f1:
       best_train_f1 = train_metrics['graph_f1']
       save_model()
   ```

2. **Early stopping**: 可选，基于训练损失
   ```python
   # 如果训练损失停止下降，提前停止
   if train_loss < best_train_loss - patience_threshold:
       best_train_loss = train_loss
       patience_counter = 0
   ```

3. **测试集仅最后使用**: 训练完成后评估一次
   ```python
   # 加载最佳模型
   model.load_state_dict(checkpoint['model_state_dict'])
   
   # 在测试集上评估
   test_metrics = evaluate(model, test_loader)
   ```

---

## ⚠️ 注意事项

### 1. 过拟合风险

**问题**: 没有验证集，可能在训练集上过拟合

**缓解措施**:
- ✅ 使用Dropout (0.3)
- ✅ Weight decay (5e-4)
- ✅ 较少的epoch (30)
- ✅ 数据增强（负样本下采样）

### 2. 超参数调优

**问题**: 没有验证集来调优超参数

**建议**:
- 使用经过验证的默认值
- 如需调优，可临时用交叉验证
- 或将训练集再分为train/val做网格搜索

### 3. 模型选择

**当前策略**: 基于训练F1保存

**替代方案** (如果担心过拟合):
- 保存最后几个epoch的模型
- 在测试集上选最好的（但这会"泄露"测试集）
- 使用K-fold交叉验证

---

## 🚀 完整使用流程

```bash
# Step 1: 批量处理（生成NetworkX图）
uv run python sandwich/scripts/batch_process.py --max-slots 100

# Step 2: 转换为PyG格式（Train 80% / Test 20%）
uv run python sandwich/scripts/convert_to_pyg_simple.py \
    --graph-dir output/graphs_100_with_instructions \
    --train-ratio 0.8 --test-ratio 0.2

# Step 3: 创建平衡数据集（负样本下采样）
uv run python sandwich/scripts/create_balanced_dataset.py \
    --dataset_dir output/pyg_dataset \
    --output_dir output/pyg_dataset_balanced \
    --ratio 2.0

# Step 4: 训练模型（只用Train+Test）
uv run python sandwich/scripts/train_gnn_simple.py \
    --dataset_dir output/pyg_dataset_balanced \
    --use_focal_loss \
    --epochs 30

# Step 5: 查看测试结果
cat output/gnn_models_simple/test_results.json
```

---

## 📈 预期输出

### 训练过程

```
Epoch 01/30 (0.1s)
  Loss: 0.7500 (G: 0.2500, N: 0.0500)
  Acc=0.667, P=0.500, R=0.667, F1=0.571

Epoch 26/30 (0.1s)
  Loss: 0.6760 (G: 0.2151, N: 0.0306)
  Acc=0.750, P=0.600, R=0.750, F1=0.667
  → Best model saved (F1=0.667)
  
Training complete! Best epoch: 26 (Train F1=0.667)
```

### 测试结果

```json
{
  "graph_acc": 0.778,
  "graph_precision": 0.667,
  "graph_recall": 0.667,
  "graph_f1": 0.667,
  "node_acc": 0.003
}
```

---

## 📝 总结

✅ **完成的修改**:
- 3个脚本更新为Train+Test模式
- 1个脚本保留作为baseline
- 所有验证集引用已移除
- 文档已同步更新

✅ **优势**:
- 流程更简单
- 更多数据用于训练（80% vs 70%）
- 避免验证集数据不足问题

⚠️ **注意**:
- 需要注意过拟合
- 超参数调优受限
- 测试集不能用于模型选择

🎯 **推荐**:
- 适合小数据集（<100样本）
- 配合正则化技术使用
- 如有更多数据，考虑恢复验证集

---

**修改日期**: 2024-12-24  
**状态**: ✅ 所有验证集逻辑已清理完毕
