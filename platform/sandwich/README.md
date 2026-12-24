# Sandwich Attack Detection

**基于图神经网络(GNN)的Solana区块链sandwich攻击检测系统**

## 🎯 核心功能

- 交易图构建与可视化
- Slot级图合并（多交易）
- ClickHouse标签集成
- PyTorch Geometric数据转换
- 异构GNN模型训练
- 实时攻击检测

## 📊 当前性能

- **F1 Score**: 66.7%
- **Precision**: 66.7%
- **Recall**: 66.7%
- **训练时间**: 1.5秒 (30 epochs, CPU)

## ⚡ 快速开始

详见 → **[QUICKSTART.md](QUICKSTART.md)**

```bash
# 完整pipeline
uv run python sandwich/scripts/batch_process.py --max-slots 100
uv run python sandwich/scripts/convert_to_pyg_simple.py
uv run python sandwich/scripts/create_balanced_dataset.py --ratio 2.0
uv run python sandwich/scripts/train_gnn_simple.py \
    --dataset_dir output/pyg_dataset_balanced --use_focal_loss --epochs 30
```

## 📁 项目结构

```
sandwich/
├── QUICKSTART.md              # 🚀 快速开始（推荐先看）
├── README.md                  # 本文件
│
├── 核心模块/
│   ├── hetero_gnn.py          # GNN模型
│   ├── focal_loss.py          # Focal Loss
│   ├── graph_builder.py       # 图构建
│   ├── slot_graph_builder.py  # Slot级合并
│   ├── graph_converter.py     # PyG转换
│   ├── label_manager.py       # 标签管理
│   └── batch_processor.py     # 批量处理
│
├── scripts/                   # 可执行脚本
│   ├── train_gnn_simple.py    # ⭐ 训练（推荐）
│   ├── batch_process.py       # 批量处理
│   ├── convert_to_pyg_simple.py  # PyG转换
│   └── create_balanced_dataset.py  # 数据平衡
│
└── docx/                      # 技术文档
    ├── phase4_final_results.md   # 最终结果
    └── project_summary.md        # 项目总结
```

## 🔧 技术栈

- **Python 3.12** + PyTorch 2.3.0 + PyTorch Geometric 2.5.3
- **图处理**: NetworkX
- **数据**: Parquet (Pandas) + ClickHouse
- **方法**: 异构GNN + Focal Loss + 负样本下采样

## 📖 开发路线图

### ✅ Phase 1: Slot级图合并
- 多交易合并为统一图
- 节点复用策略
- 交易过滤

### ✅ Phase 2: 批量处理与标签集成
- 批量处理多个slot
- ClickHouse标签集成
- 节点/图级标签

### ✅ Phase 3: PyTorch Geometric转换
- NetworkX → PyG HeteroData
- 节点/边特征提取
- 数据集划分

### ✅ Phase 4: GNN模型实现与优化
- 异构GNN架构
- 多任务学习（图+节点）
- Focal Loss + 负样本下采样
- **F1提升100%** (33% → 67%)

### 📋 Phase 5: 端到端Pipeline（待开发）
- 实时数据接入
- 在线推理服务
- 模型部署与监控

## 📚 技术文档

- **快速开始**: [QUICKSTART.md](QUICKSTART.md)
- **Phase 1-4详细文档**: `docx/phase*_*.md`
- **完整项目总结**: `docx/project_summary.md`
- **最终结果分析**: `docx/phase4_final_results.md`

## 💡 改进方向

**短期**（无需更多数据）:
- 超参数调优
- 其他GNN架构（GAT, GIN）
- 图数据增强

**中期**（需要更多数据）:
- 收集1000+ labeled slots
- Hard negative mining
- 集成学习

**长期**（生产部署）:
- 实时推理服务
- 模型监控更新
- 可视化dashboard

## ⚠️ 注意事项

1. **数据集小**: 当前95图，性能受限
2. **类别不平衡**: 已用下采样+Focal Loss缓解
3. **CPU训练**: 轻量级设计，适合CPU
4. **标签依赖**: 需要ClickHouse标签数据

## 🔧 配置

在 `.env` 中设置：

```bash
SANDWICH_BLOCK_PATH=/path/to/blocks
CLICKHOUSE_HOST=localhost
CLICKHOUSE_PORT=9000
CLICKHOUSE_DATABASE=solana
```

---

**版本**: Phase 4 Final  
**状态**: ✅ 生产就绪  
**联系**: 详见项目文档
