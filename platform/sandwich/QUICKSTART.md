# Sandwich 检测快速开始

本文所有命令均在 `platform/` 目录执行。统一入口为：

```bash
uv run python -m sandwich.cli <命令组> <子命令> [参数]
```

## 1. 安装与配置

```bash
cd platform
uv sync
```

在 `platform/.env` 中配置本地区块和 ClickHouse：

```bash
SANDWICH_BLOCK_PATH=/absolute/path/to/blocks
CLICKHOUSE_HOST=localhost
CLICKHOUSE_PORT=9000
CLICKHOUSE_UESR=sol
CLICKHOUSE_PASSWORD=sol
CLICKHOUSE_DBNAME=solwich
```

`CLICKHOUSE_UESR` 是当前配置代码使用的变量名。需要下载新区块时，还可设置 `SOLANA_RPC_URL`；未设置时 `collect blocks` 使用 Solana 公共 RPC。

## 2. 完整模型链路

### Step 1：从本地 Parquet 构建 Slot 图

```bash
uv run python -m sandwich.cli collect graphs \
    --max-slots 100 \
    --output output/graphs
```

该步骤读取 `SANDWICH_BLOCK_PATH` 下可用的 `block_<slot>.parquet`，解析交易、合并 Slot 图、加载 ClickHouse 标签并保存图。默认包含指令节点；可用 `--no-instructions` 加快处理。没有标签服务时，仅调试图构建可添加 `--no-labels`，但生成的数据不能直接用于有监督训练。

如需先通过 RPC 下载区块：

```bash
uv run python -m sandwich.cli collect blocks \
    --start 345600001 \
    --end 345600100 \
    --output data
```

下载命令的 `--end` 包含在范围内；图处理命令的 `--end` 不包含在范围内。

### Step 2：转换为 PyG 数据集

```bash
uv run python -m sandwich.cli transform pyg \
    --graph-dir output/graphs \
    --output output/pyg_dataset \
    --train-ratio 0.8 \
    --test-ratio 0.2
```

### Step 3：负样本下采样

```bash
uv run python -m sandwich.cli transform balance \
    --dataset-dir output/pyg_dataset \
    --output-dir output/pyg_dataset_balanced \
    --ratio 2.0
```

`--ratio 2.0` 表示每个正样本最多保留两个负样本。训练集和测试集分别处理，原始划分不变。

### Step 4：训练并测试 GNN

```bash
uv run python -m sandwich.cli train gnn \
    --model-type graphsage \
    --dataset-dir output/pyg_dataset_balanced \
    --use-focal-loss \
    --focal-gamma 2.0 \
    --epochs 30 \
    --output-dir output/gnn_models_simple
```

训练过程会从原训练集再划出验证集，用于选择图级和节点级阈值。数据量应足以让训练、验证和测试划分均非空，且验证后的训练集应同时包含正负图样本。

输出包括：

- `output/graphs/slot_<slot>.pkl`：NetworkX Slot 图
- `output/pyg_dataset/processed/`：PyG 图和 `split.json`
- `output/pyg_dataset_balanced/processed/`：平衡后的 PyG 数据与划分
- `output/gnn_models_simple/best_model.pt`：最佳 checkpoint
- `output/gnn_models_simple/history.json`：训练历史
- `output/gnn_models_simple/test_results.json`：测试指标

## 3. 可视化与评估

```bash
# 训练 Loss、指标和耗时曲线
uv run python -m sandwich.cli visualize history \
    --history output/gnn_models_simple/history.json \
    --output-dir output/training_plots

# 类别分布、特征区分度和图复杂度
uv run python -m sandwich.cli visualize dataset \
    --dataset-dir output/pyg_dataset_balanced \
    --output-dir output/dataset_analysis

# 单笔交易图；--parquet 也接受 SANDWICH_BLOCK_PATH 下的文件名
uv run python -m sandwich.cli visualize transaction \
    --parquet block_346464000.parquet \
    --signature <transaction_signature> \
    --output output/transaction.png

# Slot 中前 10 笔交易的子图
uv run python -m sandwich.cli visualize slot \
    --slot 345600001 \
    --start-index 0 \
    --end-index 10 \
    --output output/slot.png

# 启发式基线
uv run python -m sandwich.cli evaluate heuristic \
    --graph-dir output/graphs \
    --output output/heuristic_predictions.json

# 检查 GNN 检出、但 ClickHouse 标签和启发式均未覆盖的交易
uv run python -m sandwich.cli evaluate inspect \
    --model-dir output/gnn_models_simple \
    --dataset-dir output/pyg_dataset_balanced \
    --graph-dir output/graphs \
    --heuristic-json output/heuristic_predictions.json
```

## 4. 其他训练与转换命令

```bash
# MLP baseline；也可选 gcn、gat、gin
uv run python -m sandwich.cli train gnn \
    --model-type mlp \
    --dataset-dir output/pyg_dataset_balanced \
    --epochs 30 \
    --output-dir output/mlp_model

# 传统机器学习：random_forest、xgboost、lightgbm、logistic、svm
uv run python -m sandwich.cli train ml \
    --model-type random_forest \
    --dataset-dir output/pyg_dataset_balanced \
    --output-dir output/traditional_ml/random_forest

# 多模型对比
uv run python -m sandwich.cli evaluate models \
    --models graphsage mlp random_forest \
    --dataset-dir output/pyg_dataset_balanced \
    --epochs 30 \
    --use-focal-loss

# 生成难样本数据集
uv run python -m sandwich.cli transform hard \
    --dataset-dir output/pyg_dataset \
    --output-dir output/pyg_dataset_hard \
    --strategy feature_masking

# 检查标签和图节点映射
uv run python -m sandwich.cli collect labels \
    --start 345600001 \
    --max-slots 5
```

## 5. 命令速查

| 命令组 | 子命令 | 职责 |
|---|---|---|
| `collect` | `blocks` | RPC 下载区块 Parquet |
| `collect` | `graphs` | 本地交易解析、Slot 图生成与标签集成 |
| `collect` | `labels` | 检查标签及图节点映射 |
| `transform` | `pyg` | NetworkX 转 PyG 并划分数据集 |
| `transform` | `balance` | 负样本下采样 |
| `transform` | `hard` | 生成难样本数据集 |
| `train` | `gnn` | 训练、验证阈值并测试 GNN/MLP |
| `train` | `ml` | 训练并测试传统机器学习模型 |
| `visualize` | `transaction` / `slot` | 交易图和 Slot 图 |
| `visualize` | `history` / `dataset` | 训练曲线和数据集分析图 |
| `evaluate` | `heuristic` | 启发式基线评估 |
| `evaluate` | `models` / `inspect` | 模型对比与候选交易检查 |

查看完整参数：

```bash
uv run python -m sandwich.cli --help
uv run python -m sandwich.cli train gnn --help
```

## 6. 代码结构与测试

```text
sandwich/
├── cli.py                 # 统一入口
├── commands/              # 五组命令的参数与分发
├── data/                  # 区块、标签、批处理、PyG 转换与采样
├── parsing/               # 交易、转账、指令、IDL 解析
│   └── idls/              # 官方 IDL JSON
├── graphs/                # 交易图、Slot 图与图转换器
├── models/                # GNN、传统模型、启发式、损失与训练
├── evaluation/            # 基线评估、模型对比和候选检查
├── visualization/         # 图、训练历史与数据集可视化
└── tests/                 # 单元测试
```

```bash
uv run pytest sandwich/tests -q
```

常用 Python API：

```python
from sandwich.data.loader import TransactionDataLoader
from sandwich.parsing.transaction import TransactionParser
from sandwich.graphs.transaction import TransactionGraphBuilder
from sandwich.graphs.converter import GraphConverter
from sandwich.models.gnn import create_model
from sandwich.visualization.graph import GraphVisualizer
```
