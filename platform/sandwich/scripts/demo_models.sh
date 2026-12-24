#!/bin/bash
# 模型对比演示脚本
# 使用少量epochs快速测试所有模型（GNN + Traditional ML）

set -e

DATASET_DIR=${1:-"output/pyg_dataset_balanced"}
EPOCHS=${2:-5}
OUTPUT_BASE="output/demo_models"

echo "=================================================="
echo "模型对比演示（GNN + Traditional ML）"
echo "=================================================="
echo "数据集: $DATASET_DIR"
echo "GNN训练轮数: $EPOCHS (快速测试)"
echo "输出目录: $OUTPUT_BASE"
echo ""

# 检查数据集是否存在
if [ ! -d "$DATASET_DIR" ]; then
    echo "❌ 数据集不存在: $DATASET_DIR"
    echo "请先运行数据处理流程"
    exit 1
fi

echo "=================================================="
echo "Part 1: GNN模型训练"
echo "=================================================="

# 1. GraphSAGE
echo ""
echo "1/8 训练 GraphSAGE..."
echo "=================================================="
uv run python sandwich/scripts/train_gnn_simple.py \
    --model_type graphsage \
    --dataset_dir "$DATASET_DIR" \
    --epochs "$EPOCHS" \
    --output_dir "$OUTPUT_BASE/graphsage" \
    --use_focal_loss

# 2. GCN
echo ""
echo "2/8 训练 GCN..."
echo "=================================================="
uv run python sandwich/scripts/train_gnn_simple.py \
    --model_type gcn \
    --dataset_dir "$DATASET_DIR" \
    --epochs "$EPOCHS" \
    --output_dir "$OUTPUT_BASE/gcn" \
    --use_focal_loss

# 3. GAT
echo ""
echo "3/8 训练 GAT..."
echo "=================================================="
uv run python sandwich/scripts/train_gnn_simple.py \
    --model_type gat \
    --dataset_dir "$DATASET_DIR" \
    --epochs "$EPOCHS" \
    --gat_heads 4 \
    --output_dir "$OUTPUT_BASE/gat" \
    --use_focal_loss

# 4. GIN
echo ""
echo "4/8 训练 GIN..."
echo "=================================================="
uv run python sandwich/scripts/train_gnn_simple.py \
    --model_type gin \
    --dataset_dir "$DATASET_DIR" \
    --epochs "$EPOCHS" \
    --output_dir "$OUTPUT_BASE/gin" \
    --use_focal_loss

# 5. MLP
echo ""
echo "5/8 训练 MLP (Baseline)..."
echo "=================================================="
uv run python sandwich/scripts/train_gnn_simple.py \
    --model_type mlp \
    --dataset_dir "$DATASET_DIR" \
    --epochs "$EPOCHS" \
    --output_dir "$OUTPUT_BASE/mlp" \
    --use_focal_loss

echo ""
echo "=================================================="
echo "Part 2: Traditional ML模型训练"
echo "=================================================="

# 6. Random Forest
echo ""
echo "6/8 训练 Random Forest..."
echo "=================================================="
uv run python sandwich/scripts/train_traditional_ml.py \
    --model_type random_forest \
    --dataset_dir "$DATASET_DIR" \
    --output_dir "$OUTPUT_BASE/random_forest"

# 7. XGBoost
echo ""
echo "7/8 训练 XGBoost..."
echo "=================================================="
uv run python sandwich/scripts/train_traditional_ml.py \
    --model_type xgboost \
    --dataset_dir "$DATASET_DIR" \
    --output_dir "$OUTPUT_BASE/xgboost" 2>/dev/null || echo "⚠️  XGBoost not available, skipped"

# 8. Logistic Regression
echo ""
echo "8/8 训练 Logistic Regression..."
echo "=================================================="
uv run python sandwich/scripts/train_traditional_ml.py \
    --model_type logistic \
    --dataset_dir "$DATASET_DIR" \
    --output_dir "$OUTPUT_BASE/logistic"

# 生成对比报告
echo ""
echo "=================================================="
echo "生成对比报告..."
echo "=================================================="

python3 << 'EOF'
import json
from pathlib import Path

output_base = Path("output/demo_models")
all_models = ["graphsage", "gcn", "gat", "gin", "mlp", "random_forest", "xgboost", "logistic"]

print("\n" + "="*110)
print("模型对比结果（GNN + Traditional ML）")
print("="*110 + "\n")
print(f"{'模型':<15} {'类型':<12} {'Graph F1':<12} {'Graph Prec':<13} {'Graph Rec':<12} {'Node F1':<10}")
print("-"*110)

results = []
for model in all_models:
    test_file = output_base / model / "test_results.json"
    if test_file.exists():
        with open(test_file) as f:
            metrics = json.load(f)

        # 判断模型类型
        if model in ["random_forest", "xgboost", "lightgbm", "logistic", "svm"]:
            model_type = "Traditional"
        else:
            model_type = "GNN"

        results.append((model, model_type, metrics))
        print(f"{model.upper():<15} "
              f"{model_type:<12} "
              f"{metrics['graph_f1']:<12.3f} "
              f"{metrics['graph_precision']:<13.3f} "
              f"{metrics['graph_recall']:<12.3f} "
              f"{metrics['node_f1']:<10.3f}")

print("-"*110)

if results:
    # Best overall
    best = max(results, key=lambda x: x[2]['graph_f1'])
    print(f"\n🏆 最佳模型: {best[0].upper()} ({best[1]}) (Graph F1={best[2]['graph_f1']:.3f})")

    # Best GNN
    gnn_results = [r for r in results if r[1] == "GNN"]
    if gnn_results:
        best_gnn = max(gnn_results, key=lambda x: x[2]['graph_f1'])
        print(f"🥇 最佳GNN: {best_gnn[0].upper()} (Graph F1={best_gnn[2]['graph_f1']:.3f})")

    # Best Traditional ML
    ml_results = [r for r in results if r[1] == "Traditional"]
    if ml_results:
        best_ml = max(ml_results, key=lambda x: x[2]['graph_f1'])
        print(f"🥇 最佳Traditional ML: {best_ml[0].upper()} (Graph F1={best_ml[2]['graph_f1']:.3f})")

    print(f"\n✅ 结果保存在: {output_base}/")
else:
    print("\n❌ 未找到测试结果")
EOF

echo ""
echo "=================================================="
echo "✅ 演示完成！"
echo "=================================================="
