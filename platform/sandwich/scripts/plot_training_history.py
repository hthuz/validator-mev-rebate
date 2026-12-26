"""从 train_gnn_simple.py 生成的 history.json 绘制训练曲线。"""

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt


def parse_args():
    parser = argparse.ArgumentParser(description="绘制 GNN 训练 Loss 和指标曲线")
    parser.add_argument(
        "--history",
        type=Path,
        default=Path("output/gnn_models_simple/history.json"),
        help="训练脚本生成的 history.json 路径",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("output/training_plots"),
        help="图片输出目录",
    )
    parser.add_argument(
        "--prefix",
        default="training",
        help="输出文件名前缀，默认为 training",
    )
    return parser.parse_args()


def style_axis(ax, title, ylabel):
    ax.set_title(title)
    ax.set_xlabel("Epoch")
    ax.set_ylabel(ylabel)
    ax.grid(True, linestyle="--", linewidth=0.7, alpha=0.35)
    ax.spines[["top", "right"]].set_visible(False)


def save_figure(fig, path):
    fig.tight_layout()
    fig.savefig(path, dpi=160, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print(f"已生成：{path}")


def plot_loss(history, output_path):
    epochs = [item["epoch"] for item in history]
    losses = [item["train_loss"] for item in history]

    fig, ax = plt.subplots(figsize=(9.6, 5.6))
    ax.plot(
        epochs,
        losses,
        color="#2563eb",
        linewidth=2.2,
        marker="o",
        markersize=4,
        label="Total training loss",
    )

    if all("graph_f1" in item.get("train_metrics", {}) for item in history):
        best = max(history, key=lambda item: item["train_metrics"]["graph_f1"])
        best_epoch = best["epoch"]
        ax.axvline(
            best_epoch,
            color="#d97706",
            linestyle="--",
            linewidth=1.5,
            label=f"Best graph F1: epoch {best_epoch}",
        )
        ax.scatter(
            [best_epoch],
            [best["train_loss"]],
            color="#d97706",
            s=45,
            zorder=5,
        )

    style_axis(ax, "Training Loss by Epoch", "Total loss")
    ax.set_xticks(epochs[:: max(1, len(epochs) // 10)])
    if ax.lines or ax.collections:
        ax.legend(frameon=False)
    save_figure(fig, output_path)


def plot_metrics(history, output_path):
    panels = [
        (
            "Graph-level Classification",
            ["graph_acc", "graph_precision", "graph_recall", "graph_f1"],
        ),
        ("Graph-level AUC", ["graph_auc", "graph_pr_auc"]),
        (
            "Node-level Classification",
            ["node_acc", "node_precision", "node_recall", "node_f1"],
        ),
        ("Node-level AUC", ["node_auc", "node_pr_auc"]),
    ]
    fig, axes = plt.subplots(2, 2, figsize=(12, 8))
    has_data = False

    for ax, (title, keys) in zip(axes.flat, panels):
        for key in keys:
            points = [
                (item["epoch"], item["train_metrics"][key])
                for item in history
                if key in item.get("train_metrics", {})
            ]
            if not points:
                continue
            has_data = True
            epochs, values = zip(*points)
            ax.plot(epochs, values, linewidth=1.8, marker="o", markersize=3, label=key)
        style_axis(ax, title, "Score")
        ax.set_ylim(-0.02, 1.02)
        if ax.lines:
            ax.legend(frameon=False, fontsize=8)

    if not has_data:
        plt.close(fig)
        print("history.json 中没有 train_metrics，跳过指标图")
        return
    save_figure(fig, output_path)


def plot_time(history, output_path):
    points = [(item["epoch"], item["time"]) for item in history if "time" in item]
    if not points:
        print("history.json 中没有 time，跳过耗时图")
        return

    epochs, seconds = zip(*points)
    fig, ax = plt.subplots(figsize=(9.6, 4.8))
    ax.plot(epochs, seconds, color="#059669", linewidth=2, marker="o", markersize=4)
    style_axis(ax, "Training Time by Epoch", "Seconds")
    save_figure(fig, output_path)


def main():
    args = parse_args()
    history = json.loads(args.history.read_text(encoding="utf-8"))
    if not isinstance(history, list) or not history:
        raise ValueError("history.json 必须是非空的训练记录数组")

    history = sorted(history, key=lambda item: item["epoch"])
    args.output_dir.mkdir(parents=True, exist_ok=True)
    plot_loss(history, args.output_dir / f"{args.prefix}_loss.png")
    plot_metrics(history, args.output_dir / f"{args.prefix}_metrics.png")
    plot_time(history, args.output_dir / f"{args.prefix}_time.png")


if __name__ == "__main__":
    main()
