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
    --max-slots 3000 \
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
- `output/gnn_models_simple/test_cases.json`：测试集图级和交易级 TP / FP / FN 具体 case

`test_cases.json` 使用测试评估时相同的图级、节点级阈值。`graph_cases` 按 slot 记录结果，`node_cases` 中每条交易包含 `slot`、`signature`、`transaction_index`、`score`、`prediction` 和 `label`，并尽量补充 `position_in_slot`、`signer`。TN 数量较大，只在 `summary` 中保留计数，不展开为 case。签名通过 `--graph-dir`（默认 `output/graphs`）中的原始图恢复；缺图时仍保留预测 case，并标记 `export_error`。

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

# 单笔交易图；按 --slot 直接定位 block_<slot>.parquet
# 同时会在 PNG 同目录导出同名 JSON（完整节点/边属性），便于核对构图
uv run python -m sandwich.cli visualize transaction \
    --slot 346464000 \
    --signature <transaction_signature> \
    --output output/transaction.png

# Slot 中前 10 笔交易的子图（同样导出同名 JSON）
uv run python -m sandwich.cli visualize slot \
    --slot 345600001 \
    --start-index 0 \
    --end-index 10 \
    --output output/slot.png

# 查看已构建图文件的详细数据：图属性、节点/边类型分布、交易标签、样例
uv run python -m sandwich.cli visualize graph \
    --path output/graphs/slot_345600014.pkl \
    --nodes 5 \
    --edges 3

# 也可以按 slot 读取，并把结构化结果导出为 JSON
uv run python -m sandwich.cli visualize graph \
    --slot 345600014 \
    --graph-dir output/graphs \
    --json output/graph_detail.json
```

`--nodes` / `--edges` 表示每种类型展示的样例数，设成 0 表示全部。`visualize graph` 只读已保存的图，不会重新解析交易，适合核对构图结果和标签。`visualize transaction` 和 `visualize slot` 都会额外写一份同名 JSON（`--output` 的扩展名换成 `.json`，未指定 `--output` 时与默认 PNG 同目录）。

## 4. 多方法检测结果比较

`evaluate` 只做推理和比较，不训练模型。三个步骤可以任意组合：

1. `predict`：用某个方法导出 cases
2. `compare`：对多个方法的 cases 做集合比较
3. `report`：把比较结果渲染成可人工检查的交易明细

另外保留一个 `heuristic` 子命令，用于单独跑规则并直接看它相对标签的指标，不落盘。

### Step 0：单独评估启发式规则

```bash
uv run python -m sandwich.cli evaluate heuristic \
    --graph-dir output/graphs \
    --slot-start 345600001 --slot-end 345600120
```

输出同时给出节点级和图级的混淆计数与 P/R/F1，标签来自构图阶段写入图内的 CK 结果：

```text
图数量: 114
触发交易数: 46

节点级（交易是否 sandwich，对比图内标签）:
  TP=16 FP=30 FN=119 TN=18337
  Accuracy=0.9919 Precision=0.348 Recall=0.119 F1=0.177

图级（slot 是否含 sandwich，对比图内标签）:
  TP=7 FP=4 FN=11 TN=92
  Accuracy=0.8684 Precision=0.636 Recall=0.389 F1=0.483
```

范围参数与 `predict` 完全一致（`--scope`、`--slots`、`--slot-start/--slot-end`），检出结果与 `predict --method heuristic` 一一对应，只是这里额外打印指标。

### Step 1：各方法导出 cases

`predict` 的输入范围由 `--scope` 决定，两种模式互斥：

| 模式 | 输入 | 说明 |
|---|---|---|
| `graph`（默认） | `--graph-dir` 下全部 `slot_*.pkl` | 可用 `--slots` / `--slot-start` / `--slot-end` 收窄 |
| `pyg-test` | PyG 数据集的 test split | 范围由 `split.json` 决定，不能再叠加 slot 参数 |

推荐用同一种模式导出三种方法，保证比较的是同一批 slot。

```bash
# 模式一：只跑指定 slot（三种方法必须用同一组）
for m in gnn heuristic ck; do
  uv run python -m sandwich.cli evaluate predict --method $m \
      --scope graph \
      --slots 345600014 345600021 \
      --model-dir output/gnn_models_simple \
      --dataset-dir output/pyg_dataset_balanced \
      --graph-dir output/graphs \
      --out output/cases/$m.slots.jsonl
done

# 模式二：只跑 PyG test split
for m in gnn heuristic ck; do
  uv run python -m sandwich.cli evaluate predict --method $m \
      --scope pyg-test \
      --model-dir output/gnn_models_simple \
      --dataset-dir output/pyg_dataset_balanced \
      --graph-dir output/graphs \
      --out output/cases/$m.test.jsonl
done
```

每个方法只导出自己判为 sandwich 的交易，落成 `<method>.<scope>.jsonl` 和同名 `.meta.json`（记录 `scope`、覆盖 slot 数、阈值和跳过原因）。GNN 的阈值默认取 `test_results.json` 中训练时保存的 `node_threshold`，可用 `--threshold` 覆盖。

注意 `--dataset-dir` 应与模型训练时一致：若模型在 `pyg_dataset_balanced` 上训练，`pyg-test` 模式也要指向同一目录，否则 test 集合不同。

`predict` 会先做预检：模型文件是否存在、checkpoint 的 `args` 是否完整、模型的节点/边类型与特征维度是否和数据集一致。任何一项不满足会直接退出并给出可定位的原因，不会跑到一半失败。

### Step 2：比较

```bash
# 总览 + 检出组合分布 + 两两对比
uv run python -m sandwich.cli evaluate compare \
    --cases output/cases/gnn.test.jsonl \
            output/cases/heuristic.all.jsonl \
            output/cases/ck.all.jsonl \
    --out output/compare/all.json

# 模型检出、但 CK 与启发式都没检出
uv run python -m sandwich.cli evaluate compare \
    --cases output/cases/*.jsonl \
    --only gnn --without ck --without heuristic \
    --out output/compare/gnn_only.json

# CK 检出、GNN 未检出
uv run python -m sandwich.cli evaluate compare \
    --cases output/cases/*.jsonl \
    --only ck --without gnn \
    --out output/compare/ck_only.json

# 只看指定 slot，并以 CK 为基准算 precision/recall
uv run python -m sandwich.cli evaluate compare \
    --cases output/cases/*.jsonl \
    --slots 345600014 345600021 \
    --reference ck
```

`--only` 与 `--without` 均可重复指定，支持任意方法组合。以交易签名（signature）为对齐键，因此不同方法、不同阈值的结果可以直接放在一起比。

### Step 3：查看明细

```bash
uv run python -m sandwich.cli evaluate report \
    --compare output/compare/gnn_only.json \
    --graph-dir output/graphs \
    --top 10 \
    --window 15 \
    --out output/compare/gnn_only_details.json
```

明细会列出候选交易自身的 swap，以及同一 mint 在 `--window` 个位置内的相关交易，并标注每笔被哪些方法检出，便于判断是漏检还是误报。

## 5. GNN 检测解释

`explain` 只读训练产物做分析，不训练、不改模型，用于回答"哪些特征影响最大""结果差在哪""这张图为什么被判为三明治"。三个子命令共用与 `evaluate predict` 相同的范围参数（`--scope`、`--slots`、`--slot-start/--slot-end`、`--model-dir`、`--dataset-dir`、`--graph-dir`），保证解释对象和评估对象是同一批数据。

### 全局归因：置换重要性与关系消融

```bash
uv run python -m sandwich.cli explain importance \
    --scope pyg-test \
    --model-dir output/gnn_models_simple \
    --dataset-dir output/pyg_dataset_balanced \
    --output-dir output/explain/importance
```

做法是置换而非置零：单列特征在图内打乱、节点类型整块特征在图内打乱、边关系直接删除（训练时缺失边类型本来就用空边补齐）。这样避免 `position` 这类原始量级特征被置零后跑出训练分布、BatchNorm 反而让指标变好的假象。

输出 `importance.json` 与 `importance.png`，含三组相对 baseline 的指标变化（正值表示该特征/类型/关系对检测有正贡献）：

- `features`：每列特征被打乱后的 ΔnodeAP / ΔgraphAUC，按 ΔnodeAP 排序
- `node_types`：整类节点特征被打乱后的变化
- `edge_types`：单条关系删除后的变化，`ALL` 表示删掉全部边

全量 test split 约需十几分钟；开发时用 `--limit 200 --repeat 1` 把耗时压到分钟级。开跑会打印变体数量与预计耗时，便于判断是否需要缩小批次。

### 检测分布：分数、阈值与校准

```bash
uv run python -m sandwich.cli explain distribution \
    --scope pyg-test \
    --model-dir output/gnn_models_simple \
    --dataset-dir output/pyg_dataset_balanced \
    --output-dir output/explain/distribution
```

输出 `scores.json`、`threshold_sweep.csv`、`hist.png`、`pr_curve.png`、`calibration.png`。其中：

- `scores.json` 记录图级/节点级的 AUC、AP、ECE，以及训练阈值下的混淆计数
- `threshold_sweep.csv` 是 0.05–0.95 的阈值扫描表，可直接比较"训练阈值"与"本批次最佳 F1 阈值"
- 校准图用来判断分数能否当置信度用（ECE 越小越可信）

### 单 Slot 解释：GNNExplainer

```bash
uv run python -m sandwich.cli explain gnnexplainer \
    --slot 345600067 \
    --epochs 200 \
    --top 10 \
    --output-dir output/explain/gnnexplainer
```

对单个 slot 同时优化节点特征 mask 与边 mask，回答"模型判这个 slot 时主要看了哪些特征、依赖哪些关系"。输出 `slot_<slot>.json` 与 `slot_<slot>.png`：`features` 是各节点类型特征的 mask 重要度，`edges` 是各条关系的 mask 均值和最大值。

注意：`--slot` 必须落在当前 `--scope` 内（`pyg-test` 模式下需属于 test split）；解释类别取模型自己的预测，图分与训练保存的图级阈值一起记录在 JSON 里。该子命令依赖 PyG >= 2.7 的异构 GNNExplainer 支持。

局部解释和全局归因经常给出不同结论（例如某 slot 的 `swap` 特征很重要，但全局置换贡献接近 0），两者是互补视角：`importance` 看整体依赖，`gnnexplainer` 看单图证据。

## 6. 其他训练与转换命令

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

## 7. 命令速查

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
| `visualize` | `graph` | 查看已构建图文件的详细数据 |
| `visualize` | `history` / `dataset` | 训练曲线和数据集分析图 |
| `evaluate` | `predict` | 用指定方法（gnn/heuristic/ck）导出 cases，不训练 |
| `evaluate` | `heuristic` | 单独跑启发式规则并打印与标签对比的指标 |
| `evaluate` | `compare` | 多方法 cases 的集合比较与指标 |
| `evaluate` | `report` | 比较结果的交易明细 |
| `explain` | `importance` | 特征置换重要性与节点类型/关系消融 |
| `explain` | `distribution` | 分数分布、PR 曲线、阈值扫描与校准 |
| `explain` | `gnnexplainer` | 单 slot 的 GNNExplainer 图级解释（PyG>=2.7） |

查看完整参数：

```bash
uv run python -m sandwich.cli --help
uv run python -m sandwich.cli train gnn --help
```

## 8. 代码结构与测试

```text
sandwich/
├── cli.py                 # 统一入口
├── commands/              # 六组命令的参数与分发
├── data/                  # 区块、标签、批处理、PyG 转换与采样
├── parsing/               # 交易、转账、指令、IDL 解析
│   └── idls/              # 官方 IDL JSON
├── graphs/                # 交易图、Slot 图与图转换器
├── models/                # GNN、传统模型、启发式、损失与训练
├── evaluation/            # cases 格式、方法 adapter、比较与明细
│   ├── methods/           # gnn / heuristic / ck 三个推理 adapter
│   └── explain/           # 归因、分布与 GNNExplainer 解释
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
