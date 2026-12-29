# GNN 检测解释分析报告

- **日期**：2026-12-29
- **分析对象**：`platform/output/gnn_models_simple/best_model.pt`（GraphSAGE 异构模型）
- **数据集**：`platform/output/pyg_dataset`（test split，597 张图 / 85,922 个有标签交易节点）
- **运行范围**：`--scope pyg-test`（与 `evaluate predict` 完全相同的输入批次）
- **环境**：torch 2.6.0+cu124、torch-geometric 2.7.0、scikit-learn 1.10.0、Python 3.12

> 环境说明：本轮升级 torch/PyG 后 `scikit-learn` 曾因未在 `pyproject.toml` 声明而被 `uv sync` 清除，导致训练日志里 AUC/PR-AUC 静默变成 0。已补充 `scikit-learn>=1.5` 依赖，并把 `models/metrics.py` 的 sklearn 导入移到模块顶层，依赖缺失时会立即报错。

## 1. 背景与目标

GNN 检测当前的图级 F1 约 0.77、节点级 F1 约 0.53（precision 0.447 / recall 0.666），节点级误报偏多但原因不明。为了给优化提供依据，本轮新增 `sandwich.cli explain` 命令组，回答三个问题：

1. 哪些特征/节点类型/边关系在支撑检测结果（全局归因）
2. 分数分布是否可分、阈值是否合理、分数能否当置信度用（检测分布）
3. 单个 slot 为什么被判为三明治（单图解释）

目标是把"调参靠感觉"换成"有量化依据的特征与阈值决策"。

## 2. 本轮交付的命令

| 命令 | 作用 | 产物 |
|---|---|---|
| `explain importance` | 特征置换重要性 + 节点类型/边关系消融 | `importance.json` / `importance.png` |
| `explain distribution` | 分数分布、PR 曲线、阈值扫描、校准 | `scores.json` / `threshold_sweep.csv` / `hist.png` / `pr_curve.png` / `calibration.png` |
| `explain gnnexplainer` | 单 slot 的图级 GNNExplainer 解释（PyG>=2.7 异构支持） | `slot_<slot>.json` / `slot_<slot>.png` |

三个子命令共用 `evaluate predict` 的范围参数（`--scope` / `--slots` / `--slot-start` / `--slot-end` / `--model-dir` / `--dataset-dir` / `--graph-dir`），保证解释对象与评估对象是同一批数据。

## 3. 基线一致性校验

归因前先用同一推理路径复算 baseline，与训练产物对比：

| 指标 | 本次复算 | `test_results.json` |
|---|---|---|
| graph AUC | 0.9461 | 0.9461 |
| graph AP | 0.8304 | 0.8304 |
| node AUC | 0.9941 | 0.9941 |
| node AP | 0.5977 | 0.5977 |

两者完全一致，说明解释结果是作用在评估时那个模型与那条推理路径上，而不是一个"近似的 demo 模型"。

## 4. 结果

### 4.1 检测分布与阈值

| 级别 | 样本 | 正例 | AUC | AP | ECE | 训练阈值 | 该阈值 P / R / F1 |
|---|---|---|---|---|---|---|---|
| 图级 | 597 | 91 | 0.9461 | 0.8304 | 0.0536 | 0.65 | 0.649 / 0.934 / 0.766 |
| 节点级 | 85,922 | 647 | 0.9941 | 0.5977 | 0.0211 | 0.74 | 0.447 / 0.666 / 0.535 |

阈值扫描（节选）：

| 阈值 | 图级 P | 图级 R | 图级 F1 | 节点级 P | 节点级 R | 节点级 F1 |
|---|---|---|---|---|---|---|
| 0.60 | 0.620 | 0.934 | 0.746 | 0.261 | 0.971 | 0.412 |
| 0.65（训练） | 0.649 | 0.934 | 0.766 | — | — | — |
| 0.70 | 0.672 | 0.923 | **0.778** | 0.359 | 0.842 | 0.503 |
| 0.74（训练） | — | — | — | 0.447 | 0.666 | 0.535 |
| 0.75 | 0.681 | 0.868 | 0.763 | 0.486 | 0.607 | **0.540** |
| 0.80 | 0.726 | 0.758 | 0.742 | 0.649 | 0.397 | 0.493 |
| 0.85 | — | — | — | 0.715 | 0.365 | 0.483 |
| 0.90 | — | — | — | 0.810 | 0.289 | 0.426 |

读数要点：

- 图级训练阈值 0.65 略偏低，最佳 F1 阈值在 0.70（F1 0.778 vs 0.766），提升有限但稳定。
- 节点级 F1 曲线很平（0.49–0.54），说明**靠调阈值解决不了节点级 precision 偏低**，问题在特征/结构信号本身。
- ECE：图级 0.054、节点级 0.021。节点级 ECE 偏低与负例占绝大多数（85,275 vs 647）、分数集中在低区间有关，不宜直接解读为"校准极好"；图级分箱更均衡，0.054 更可信。

### 4.2 全局特征重要性（置换，597 图 × repeat 2）

指标口径：`Δ = baseline − 置换后`，正值表示该特征对检测有正贡献。`ΔnodeAP` 反映节点级判定依赖度，`ΔgraphAUC` 反映图级依赖度。

| 排名 | 特征 | ΔnodeAP | ΔgraphAUC |
|---|---|---|---|
| 1 | `token_account:transfers_in` | +0.2265 ± 0.0106 | +0.0369 ± 0.0069 |
| 2 | `transaction:signer_prev_gap` | +0.1640 ± 0.0099 | +0.0442 ± 0.0027 |
| 3 | `token_account:num_transactions` | +0.1022 ± 0.0108 | +0.0175 ± 0.0037 |
| 4 | `transaction:signer_next_gap` | +0.0995 ± 0.0048 | +0.0090 ± 0.0008 |
| 5 | `token_account:token_out_volume` | +0.0316 ± 0.0173 | +0.0301 ± 0.0024 |
| 6 | `token_account:token_in_volume` | +0.0274 ± 0.0107 | +0.0258 ± 0.0029 |
| 7 | `wallet:sol_out_volume` | +0.0256 ± 0.0048 | +0.0005 ± 0.0021 |
| 8 | `program:num_transactions` | +0.0222 ± 0.0019 | +0.0226 ± 0.0029 |
| 9 | `mint:num_transactions` | +0.0166 ± 0.0065 | +0.0021 ± 0.0001 |
| 10 | `mint:num_holders` | +0.0098 ± 0.0014 | −0.0003 ± 0.0000 |
| 11 | `swap:inner_index` | +0.0095 ± 0.0004 | +0.0027 ± 0.0004 |
| 12 | `wallet:out_degree` | +0.0081 ± 0.0014 | +0.0081 ± 0.0030 |

**56 个特征中有 31 个贡献接近 0**（|ΔnodeAP| < 0.005 且 |ΔgraphAUC| < 0.005），包括 `transaction` 的 `position`、`fee_log`、`num_transfers`、`num_token_transfers`、`num_sol_transfers`、`num_instructions`、`num_swaps`、`num_unique_mints`、`num_initiated_programs`、`success`、`signer_tx_count`、`mint_tx_count`，几乎全部 `swap` 特征（`dex_id`、`kind_*`、`is_inner`、`stack_height`、`outer_index`、`sol_volume`、`token_volume`、`arg_amount_*`、`num_sol_transfers`），`wallet` 的多数存量类特征（`transfers_in`、`token_out_volume`、`sol_in_volume`、`num_transactions`），以及 `program:is_builtin`、`token_account:num_owner_wallets`。

### 4.3 节点类型与边关系

按节点类型打乱整块特征（ΔgraphAUC）：

| 节点类型 | ΔgraphAUC | ΔnodeAP |
|---|---|---|
| `token_account` | +0.1822 ± 0.0078 | +0.3174 |
| `transaction` | +0.0773 ± 0.0050 | +0.2909 |
| `wallet` | +0.0706 ± 0.0189 | +0.1384 |
| `program` | +0.0359 ± 0.0120 | +0.0295 |
| `swap` | +0.0005 ± 0.0014 | +0.0093 |
| `mint` | −0.0059 ± 0.0002 | −0.0022 |

按边关系删除（ΔgraphAUC，前 8）：

| 关系 | ΔgraphAUC | ΔnodeAP |
|---|---|---|
| 全部边（ALL） | +0.3418 | +0.5784 |
| `swap-[executes]->transaction` | +0.0488 | +0.0017 |
| `transaction-[executes]->swap` | +0.0397 | +0.0604 |
| `token_account-[touches_token_account]->transaction` | +0.0304 | +0.2366 |
| `wallet-[touches_wallet]->transaction` | −0.0079 | +0.0037 |
| `program-[initiates]->transaction` | −0.0076 | −0.0048 |
| `mint-[touches_mint]->transaction` | −0.0065 | +0.0022 |
| `wallet-[signer]->transaction` | −0.0063 | +0.0159 |

读数要点：

- 模型主要依赖 `token_account` 与 `transaction` 两类节点的特征；`swap` 与 `mint` 的整体信息贡献接近 0。
- 删除全部边会让 graph AUC 掉 0.34、node AP 掉 0.58，说明图结构总体有效；但**逐条关系删除几乎都没有明显影响**（最大 0.049），说明关系之间高度冗余，单条边不是瓶颈。
- `wallet-[signer]->transaction` 单删影响为负（−0.0063），与"signer 边很重要"的直觉相反，属于冗余下的噪声，不宜按单条关系下结论。

### 4.4 单 slot 解释（GNNExplainer）

样本：slot `345600067`，标签=1，图分 0.9258（阈值 0.65，预测为正），128 笔交易，`epochs=80`。

节点特征 mask 重要度（前 5）：

| 特征 | 重要度 |
|---|---|
| `transaction:position` | 0.5757 |
| `token_account:num_transactions` | 0.4731 |
| `swap:num_transfers` | 0.4671 |
| `swap:outer_index` | 0.4532 |
| `swap:inner_index` | 0.3974 |

边关系 mask 重要度（前 5）：

| 关系 | 均值 | 最大值 | 边数 |
|---|---|---|---|
| `mint-[touches_mint]->transaction` | 0.4032 | 0.7318 | 129 |
| `wallet-[signer]->transaction` | 0.3947 | 0.7316 | 128 |
| `token_account-[transfer]->wallet` | 0.3735 | 0.7578 | 11 |
| `swap-[executes]->transaction` | 0.3579 | 0.7287 | 126 |
| `wallet-[touches_wallet]->transaction` | 0.3517 | 0.7222 | 358 |

与全局归因的差异值得注意：`swap:*` 在全局置换里贡献接近 0，但在**这一张图**里排在前列。这说明这类特征是"单图特化证据"而非模型的通用依赖，两个视角互补：`importance` 看整体依赖，`gnnexplainer` 看单图依据。

## 5. 结论与优化建议

1. **特征集可以大幅精简**：31/56 个特征贡献≈0，尤其整个 `swap` 特征族（16 维）与 `transaction` 的计数类特征。先用置换结果做筛选，再决定是否真正删除。
2. **真正的主信号是 4 个**：`token_account` 的转移次数与交易次数、`transaction` 的 signer 前后间隔。若要做特征工程，应围绕"token_account 的资金流强度"与"同 signer 的交易间隔"扩展，而不是继续堆 swap 数量类特征。
3. **节点级 precision 的瓶颈不在阈值**：F1 在 0.70–0.75 区间几乎持平（0.503→0.540），当前 0.74 已接近最优。要提升 precision 需要新信号或更细的标签（例如区分 frontrun / victim / backrun）。
4. **图级阈值可从 0.65 调到 0.70**：F1 从 0.766 提升到 0.778，recall 仅从 0.934 降到 0.923，代价很小。
5. **边关系的改进空间不在"加关系"**：全部边贡献 0.34，但逐条关系最大只有 0.049，说明结构信息冗余、当前关系已覆盖主要信号；提升方向更可能是节点特征与标签质量。
6. **下一步（可选）**：用同样的筛选结果做 3–5 组**重训消融**（去掉近零特征组、只保留 top-k、去掉 signer gap 组），验证这些特征在"重新训练"条件下的必要性。这需要给 `train gnn` / 数据集转换新增"丢弃特征列"的参数。

## 6. 方法与局限

- **置换而非置零**：单列特征在图内打乱、节点类型整块在图内打乱、边关系直接删除。置零会让 `position` 这类原始量级特征跑出训练分布，在 BatchNorm 下指标反而变好，得出错误结论（实测零化 `position` 曾让 graph AUC 上升 0.09）。
- **推理期干预，不是重训消融**：固定 checkpoint、只改输入，衡量的是"这个已训练模型对某条信息的依赖度"，不是"删掉该特征重新训练后能达到的性能"。两者会因特征可替代性而不同（例如 signer 两个 gap 很可能互相备份）。
- **单列置换会破坏列间相关性**，因此数值应视为近似依赖度，而非因果效应。
- **边关系删除几乎无影响**不代表该关系无用，只说明在当前权重下它可被其他关系补偿；要判断必要性同样需要重训。
- GNNExplainer 输出是 sigmoid 后的 mask 重要度（0–1），可比较相对大小，不能直接解释为概率。
- 解释类别取模型自身预测（`explanation_type="model"`），解释负分 slot 时得到的是"为什么判为正常"。

## 7. 复现命令

```bash
cd platform

# 全局归因（全量约十几分钟；快速版加 --limit 200 --repeat 1）
uv run python -m sandwich.cli explain importance \
    --scope pyg-test \
    --model-dir output/gnn_models_simple \
    --dataset-dir output/pyg_dataset \
    --output-dir output/explain/importance

# 检测分布、PR 与阈值扫描
uv run python -m sandwich.cli explain distribution \
    --scope pyg-test \
    --model-dir output/gnn_models_simple \
    --dataset-dir output/pyg_dataset \
    --output-dir output/explain/distribution

# 单 slot GNNExplainer
uv run python -m sandwich.cli explain gnnexplainer \
    --slot 345600067 \
    --epochs 200 \
    --output-dir output/explain/gnnexplainer
```

## 8. 产物清单

| 路径 | 内容 |
|---|---|
| `output/explain/importance/importance.json` | 特征/节点类型/边关系完整归因结果（含标准差） |
| `output/explain/importance/importance.png` | 三联条形图 |
| `output/explain/distribution/scores.json` | 图级/节点级分布、校准、阈值指标 |
| `output/explain/distribution/threshold_sweep.csv` | 0.05–0.95 阈值扫描表 |
| `output/explain/distribution/{hist,pr_curve,calibration}.png` | 分布、PR、校准图 |
| `output/explain/gnnexplainer/slot_345600067.json` | 单 slot 特征/关系 mask 重要度 |
| `output/explain/gnnexplainer/slot_345600067.png` | 单 slot 解释条形图 |
