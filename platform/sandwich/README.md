# Sandwich Attack Detection

基于 Solana 交易图、异构 GNN 和传统机器学习的 sandwich 攻击检测模块。

## 功能

- 通过 RPC 下载区块，或读取本地 Parquet 交易
- 基于 IDL 解析 DEX 指令，并解析 SPL Token、SOL 转账
- 构建单交易图和 Slot 级合并图，集成 ClickHouse 标签
- 转换为 PyTorch Geometric 异构数据集
- 训练 GraphSAGE、GCN、GAT、GIN、MLP 及传统机器学习模型
- 可视化交易图、训练历史与数据集
- 导出各方法（GNN / 启发式 / ClickHouse 标签）的检测结果并做集合比较

## 快速开始

安装和完整流程见 [QUICKSTART.md](QUICKSTART.md)。核心链路如下，所有命令在 `platform/` 目录执行：

```bash
uv run python -m sandwich.cli collect graphs --max-slots 100
uv run python -m sandwich.cli transform pyg \
    --graph-dir output/graphs --output output/pyg_dataset
uv run python -m sandwich.cli transform balance \
    --dataset-dir output/pyg_dataset \
    --output-dir output/pyg_dataset_balanced --ratio 2.0
uv run python -m sandwich.cli train gnn \
    --dataset-dir output/pyg_dataset_balanced \
    --use-focal-loss --epochs 30
```

统一入口：

```text
sandwich.cli
├── collect    blocks / graphs / labels
├── transform  pyg / balance / hard
├── train      gnn / ml
├── visualize  transaction / slot / graph / history / dataset
└── evaluate   predict / heuristic / compare / report
```

查看命令参数：

```bash
uv run python -m sandwich.cli --help
uv run python -m sandwich.cli <命令组> <子命令> --help
```

## 目录结构

```text
sandwich/
├── cli.py                  # 统一 CLI 入口
├── commands/               # 参数定义和命令分发
│   ├── collect.py
│   ├── transform.py
│   ├── train.py
│   ├── visualize.py
│   └── evaluate.py
├── data/                   # 数据获取与数据集处理
│   ├── fetcher.py          # RPC 区块下载、重试与 checkpoint
│   ├── loader.py           # Parquet 交易读取
│   ├── labels.py           # ClickHouse 标签
│   ├── batch.py            # Slot 图批处理
│   ├── conversion.py       # PyG 转换与数据集加载
│   ├── sampling.py         # 负样本下采样
│   └── augmentation.py     # 难样本数据增强
├── parsing/                # 交易与指令解析
│   ├── transaction.py      # 交易解析编排
│   ├── transfers.py        # Token、SOL 与 ATA 解析
│   ├── instructions.py     # 指令调用树
│   ├── idl.py              # 基于 IDL 的指令解码
│   ├── programs.py         # 程序地址与公共定义
│   └── idls/               # IDL JSON 与解析说明
├── graphs/
│   ├── transaction.py      # 单交易图
│   ├── slot.py             # Slot 图合并
│   └── converter.py        # NetworkX 到 PyG 的特征与关系转换
├── models/
│   ├── gnn.py              # GNN/MLP 架构与模型工厂
│   ├── traditional.py      # 传统模型及图特征提取
│   ├── heuristic.py        # 启发式检测算法
│   ├── training.py         # GNN 训练、阈值选择与测试
│   ├── losses.py           # 多任务交叉熵与 Focal Loss
│   └── metrics.py          # 图级与节点级指标
├── evaluation/             # 检测结果导出、比较与明细
│   ├── cases.py            # 统一 case 格式与 JSONL 读写
│   ├── compare.py          # 多方法集合比较
│   ├── report.py           # 交易明细渲染
│   └── methods/            # gnn / heuristic / ck 推理 adapter
├── visualization/          # 图、训练历史、数据集可视化
├── docx/                   # 设计文档
├── patent/                 # 专利材料
└── tests/                  # 测试
```

## 环境

- Python 3.12
- PyTorch 2.3.0、PyTorch Geometric 2.5.3
- NetworkX、Pandas、PyArrow
- ClickHouse 标签数据

`SANDWICH_BLOCK_PATH` 和 ClickHouse 配置见 [QUICKSTART.md](QUICKSTART.md#1-安装与配置)。

## 测试

```bash
uv run pytest sandwich/tests -q
```
