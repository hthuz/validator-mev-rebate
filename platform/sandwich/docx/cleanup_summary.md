# 工作区整理总结

## 🧹 清理操作

### 已删除文件

**重复/过时脚本**:
- ❌ `scripts/convert_to_pyg.py` - 被 `convert_to_pyg_simple.py` 替代
- ❌ `scripts/train_gnn_improved.py` - 有验证集问题，被 `train_gnn_simple.py` 替代
- ❌ `scripts/test_slot_merge.py` - 临时测试文件
- ❌ `scripts/test_instructions.py` - 临时测试文件

**未使用模块**:
- ❌ `simple_hetero_data.py` - torch_geometric已可用，不需要自己实现
- ❌ `parser_dex.py` - 未被引用
- ❌ `cli.py` - 未被引用
- ❌ `dataset.py` - 未被引用

**临时文件**:
- ❌ `__pycache__/` 目录
- ❌ `*.pyc` 文件

---

## 📁 最终项目结构

### 核心模块 (17个)

```
sandwich/
├── data_loader.py              # Parquet数据加载
├── transaction_parser.py       # 交易解析
├── parser_agnostic.py          # 通用解析器
├── parser_instructions.py      # 指令解析器
├── graph_builder.py            # 单交易图构建
├── slot_graph_builder.py       # Slot级图合并
├── graph_converter.py          # NetworkX → PyG转换
├── label_manager.py            # ClickHouse标签管理
├── batch_processor.py          # 批量处理
├── hetero_gnn.py               # GNN模型 ⭐
├── focal_loss.py               # Focal Loss ⭐
├── visualizer.py               # 图可视化
├── programs.py                 # 程序定义
├── idl_parser.py               # IDL解析
├── fetch_blocks.py             # 区块获取
└── __init__.py                 # 模块初始化
```

### 可执行脚本 (8个)

```
scripts/
├── batch_process.py                # 批量处理入口 ⭐
├── convert_to_pyg_simple.py        # PyG转换入口 ⭐
├── create_balanced_dataset.py      # 数据平衡工具 ⭐
├── train_gnn_simple.py             # 训练入口（推荐）⭐
├── train_gnn.py                    # Baseline训练（对比用）
├── build_slot_graph.py             # 单slot构建
├── demo.py                         # 快速演示
└── test_pipeline.py                # 基础测试
```

### 文档 (11个)

```
docx/
├── design_doc.md                      # 初始设计文档
├── slot_graph_merging.md              # Phase 1技术文档
├── phase2_summary.md                  # Phase 2实现总结
├── phase2_complete.md                 # Phase 2完成文档
├── phase3_complete.md                 # Phase 3完成文档
├── phase4_gnn_model.md                # Phase 4技术文档
├── phase4_complete.md                 # Phase 4初版完成
├── phase4_improvements.md             # Phase 4改进技术
├── phase4_final_results.md            # Phase 4最终结果 ⭐
├── negative_sampling_improvements.md  # 负样本采样技术
└── project_summary.md                 # 项目完整总结 ⭐
```

### 顶层文档 (2个)

```
├── README.md                   # 项目概览
└── QUICKSTART.md               # 快速开始指南 ⭐
```

---

## 📊 统计信息

### 代码量

| 类型 | 文件数 | 行数估计 |
|------|--------|----------|
| 核心模块 | 17 | ~3,500 |
| 脚本 | 8 | ~1,500 |
| 文档 | 13 | ~4,000 |
| **总计** | **38** | **~9,000** |

### 文件大小

```
核心代码:    ~200KB
脚本:        ~100KB
文档:        ~600KB
总计:        ~900KB
```

---

## ✅ 核心工作流程

### 1. 数据处理流程

```
原始Parquet数据
    ↓ [data_loader.py + transaction_parser.py]
解析后的交易
    ↓ [graph_builder.py]
单交易图
    ↓ [slot_graph_builder.py]
Slot级图
    ↓ [label_manager.py]
带标签的图
    ↓ [batch_processor.py]
批量图数据 (NetworkX)
```

### 2. 训练流程

```
NetworkX图
    ↓ [graph_converter.py]
PyG HeteroData
    ↓ [create_balanced_dataset.py]
平衡数据集
    ↓ [train_gnn_simple.py + hetero_gnn.py + focal_loss.py]
训练好的模型
```

### 3. 一键执行

```bash
# Step 1: 批量处理
uv run python sandwich/scripts/batch_process.py --max-slots 100

# Step 2: 转换为PyG
uv run python sandwich/scripts/convert_to_pyg_simple.py

# Step 3: 创建平衡数据集
uv run python sandwich/scripts/create_balanced_dataset.py --ratio 2.0

# Step 4: 训练模型
uv run python sandwich/scripts/train_gnn_simple.py \
    --dataset_dir output/pyg_dataset_balanced \
    --use_focal_loss --epochs 30
```

---

## 📝 文档导读

### 新用户入口

1. **[README.md](README.md)** - 项目概览
2. **[QUICKSTART.md](QUICKSTART.md)** - 快速开始（⭐ 推荐先看）

### 技术细节

- **Phase 1-3**: 数据处理pipeline → `docx/phase1-3_*.md`
- **Phase 4**: GNN模型 → `docx/phase4_final_results.md`
- **完整总结**: `docx/project_summary.md`

### 按需查阅

- 图合并逻辑 → `docx/slot_graph_merging.md`
- PyG转换 → `docx/phase3_complete.md`
- 负样本采样 → `docx/negative_sampling_improvements.md`
- 最终性能 → `docx/phase4_final_results.md`

---

## 🎯 推荐工作流

### 开发者

1. 阅读 `QUICKSTART.md`
2. 运行完整pipeline
3. 查看 `docx/project_summary.md` 了解架构
4. 根据需要查阅具体phase文档

### 研究者

1. 阅读 `README.md` + `docx/project_summary.md`
2. 重点查看 `docx/phase4_final_results.md`（实验结果）
3. 查看 `docx/negative_sampling_improvements.md`（方法创新）

### 用户

1. 阅读 `QUICKSTART.md`
2. 运行训练脚本
3. 使用训练好的模型

---

## 🔄 维护建议

### 定期清理

```bash
# 清理Python缓存
find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null
find . -name "*.pyc" -delete 2>/dev/null

# 清理临时输出（可选）
# rm -rf output/graphs_*
# rm -rf output/pyg_dataset*
```

### 代码规范

- 新功能 → 添加到现有模块，不要创建重复文件
- 实验脚本 → 验证后删除或移到 `scripts/` 下规范命名
- 文档 → 更新现有文档，避免重复内容

---

## ✨ 整理成果

**清理前**:
- 文件: 45个
- 重复代码: 4个脚本
- 未使用模块: 4个
- 临时文件: 多个

**清理后**:
- 文件: 38个 (-15%)
- 重复代码: 0个
- 未使用模块: 0个
- 临时文件: 0个

**改进**:
- ✅ 代码库更清晰
- ✅ 文档更简洁
- ✅ 易于维护
- ✅ 新人友好

---

**整理完成日期**: 2024-12-24  
**状态**: ✅ 生产就绪
