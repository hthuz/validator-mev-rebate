"""检测分布：分数分布、PR 曲线、阈值扫描与校准。

用来回答"模型判得有多稳、阈值该定在哪、分数能不能直接当置信度"。所有统计都基于
与 evaluate predict 相同的输入批次，阈值扫描也复用训练时保存的运行点做对照。
"""

import csv
import json
from pathlib import Path

import numpy as np

from sandwich.evaluation.explain.inference import (
    load_scope_graphs,
    predict_batch,
    resolve_thresholds,
)

THRESHOLD_GRID = np.round(np.arange(0.05, 0.96, 0.05), 2)
CALIBRATION_BINS = 10


def _prepare_labels(scores, labels, mask_negative):
    scores = np.asarray(scores, dtype=float)
    labels = np.asarray(labels, dtype=int)
    if mask_negative:
        labeled = labels != -1
        scores, labels = scores[labeled], (labels[labeled] > 0).astype(int)
    return scores, labels


def _confusion(scores, labels, threshold):
    predicted = scores >= threshold
    tp = int((predicted & (labels == 1)).sum())
    fp = int((predicted & (labels == 0)).sum())
    fn = int((~predicted & (labels == 1)).sum())
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    return {
        "threshold": round(float(threshold), 4),
        "tp": tp,
        "fp": fp,
        "tn": int((~predicted & (labels == 0)).sum()),
        "fn": fn,
        "precision": precision,
        "recall": recall,
        "f1": 2 * precision * recall / (precision + recall)
        if precision + recall else 0.0,
    }


def _calibration(scores, labels):
    """可靠性曲线分箱：每箱的平均分数、正例比例与样本数。"""
    edges = np.linspace(0.0, 1.0, CALIBRATION_BINS + 1)
    bins = []
    ece = 0.0
    total = max(len(scores), 1)
    for index, (low, high) in enumerate(zip(edges[:-1], edges[1:])):
        last = index == len(edges) - 2
        selected = (scores >= low) & (scores <= high if last else scores < high)
        count = int(selected.sum())
        if count == 0:
            continue
        confidence = float(scores[selected].mean())
        accuracy = float(labels[selected].mean())
        bins.append({
            "low": round(float(low), 2),
            "high": round(float(high), 2),
            "count": count,
            "confidence": confidence,
            "accuracy": accuracy,
        })
        ece += count / total * abs(accuracy - confidence)
    return bins, ece


def _level(scores, labels, saved_threshold):
    from sklearn.metrics import average_precision_score, roc_auc_score

    info = {
        "count": int(labels.size),
        "positives": int(labels.sum()),
        "negatives": int((labels == 0).sum()),
        "saved_threshold": float(saved_threshold),
    }
    if len(np.unique(labels)) > 1:
        info["auc"] = float(roc_auc_score(labels, scores))
        info["ap"] = float(average_precision_score(labels, scores))

    info["at_saved"] = _confusion(scores, labels, saved_threshold)
    sweep = [_confusion(scores, labels, value) for value in THRESHOLD_GRID]
    best = max(sweep, key=lambda row: (row["f1"], -row["threshold"]))
    info["best_f1_threshold"] = best["threshold"]
    info["best_f1"] = best["f1"]
    info["calibration"], info["ece"] = _calibration(scores, labels)
    return info, sweep


def analyze(args, ctx):
    graphs, skipped = load_scope_graphs(ctx)
    if args.limit:
        graphs = graphs[:args.limit]

    thresholds = resolve_thresholds(args, ctx)
    scores = predict_batch(ctx["model"], graphs, ctx["edge_types"])

    labeled = {
        "graph": _prepare_labels(scores[0], scores[1], mask_negative=False),
        "node": _prepare_labels(scores[2], scores[3], mask_negative=True),
    }

    payload = {
        "meta": {
            "model_dir": args.model_dir,
            "dataset_dir": args.dataset_dir,
            "scope": args.scope,
            "graphs": len(graphs),
            "skipped": skipped,
            "limit": args.limit,
            "thresholds": thresholds,
        },
        "sweep": [],
    }

    for level in ("graph", "node"):
        level_scores, level_labels = labeled[level]
        info, sweep = _level(level_scores, level_labels, thresholds[level])
        info["level"] = level
        payload[level] = info
        payload["sweep"].extend(dict(row, level=level) for row in sweep)

    write(payload, labeled, Path(args.output_dir))
    return payload


def write(payload, labeled, output_dir):
    output_dir.mkdir(parents=True, exist_ok=True)
    with open(output_dir / "scores.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    fieldnames = [
        "level", "threshold", "tp", "fp", "tn", "fn", "precision", "recall", "f1",
    ]
    with open(output_dir / "threshold_sweep.csv", "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(payload["sweep"])

    _plot(payload, labeled, output_dir)


def _plot(payload, labeled, output_dir):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from sklearn.metrics import precision_recall_curve

    figure, axes = plt.subplots(1, 2, figsize=(14, 5))
    for ax, level in zip(axes, ("graph", "node")):
        scores, labels = labeled[level]
        ax.hist(scores[labels == 0], bins=40, density=True, alpha=0.6,
                label=f"negative (n={int((labels == 0).sum())})")
        ax.hist(scores[labels == 1], bins=40, density=True, alpha=0.6,
                label=f"positive (n={int(labels.sum())})")
        ax.set_yscale("log")
        ax.set_title(f"{level}-level score distribution")
        ax.set_xlabel("score")
        ax.legend(fontsize=8)
    figure.tight_layout()
    figure.savefig(output_dir / "hist.png", dpi=150)
    plt.close(figure)

    figure, axes = plt.subplots(1, 2, figsize=(14, 5))
    for ax, level in zip(axes, ("graph", "node")):
        info = payload[level]
        scores, labels = labeled[level]
        precision, recall, _ = precision_recall_curve(labels, scores)
        ax.step(recall, precision, where="post")
        ax.axhline(labels.mean(), linestyle="--", color="gray",
                   label=f"positive rate={labels.mean():.3f}")
        saved = info["at_saved"]
        ax.scatter(saved["recall"], saved["precision"], color="red", zorder=3,
                   label=f"saved thr={info['saved_threshold']:.2f}")
        ax.set_title(f"{level}-level PR (AP={info.get('ap', float('nan')):.4f})")
        ax.set_xlabel("recall")
        ax.set_ylabel("precision")
        ax.legend(fontsize=8)
    figure.tight_layout()
    figure.savefig(output_dir / "pr_curve.png", dpi=150)
    plt.close(figure)

    figure, axes = plt.subplots(1, 2, figsize=(14, 5))
    for ax, level in zip(axes, ("graph", "node")):
        info = payload[level]
        bins = info["calibration"]
        if not bins:
            ax.set_axis_off()
            continue
        ax.plot([0, 1], [0, 1], linestyle="--", color="gray")
        ax.bar(
            [row["confidence"] for row in bins],
            [row["accuracy"] for row in bins],
            width=0.08,
        )
        ax.set_title(f"{level}-level calibration (ECE={info['ece']:.4f})")
        ax.set_xlabel("mean predicted score")
        ax.set_ylabel("fraction positive")
    figure.tight_layout()
    figure.savefig(output_dir / "calibration.png", dpi=150)
    plt.close(figure)


def format_summary(payload):
    meta = payload["meta"]
    lines = [
        f"图数={meta['graphs']}  阈值: graph={meta['thresholds']['graph']:.2f} "
        f"node={meta['thresholds']['node']:.2f}"
    ]
    for level in ("graph", "node"):
        info = payload[level]
        saved = info["at_saved"]
        lines.append(
            f"{level}: 样本={info['count']} 正例={info['positives']} "
            f"AUC={info.get('auc', float('nan')):.4f} "
            f"AP={info.get('ap', float('nan')):.4f} ECE={info['ece']:.4f}"
        )
        lines.append(
            f"  训练阈值 {info['saved_threshold']:.2f}: "
            f"precision={saved['precision']:.3f} recall={saved['recall']:.3f} "
            f"f1={saved['f1']:.3f} (tp={saved['tp']} fp={saved['fp']} fn={saved['fn']})"
        )
        lines.append(
            f"  本批次最佳 F1 阈值 {info['best_f1_threshold']:.2f}: f1={info['best_f1']:.3f}"
        )
    return "\n".join(lines)
