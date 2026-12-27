"""确定 evaluate predict 的输入范围。

两种互斥模式：
- graph：graph_dir 下的 slot_*.pkl，可用 --slots / --slot-start / --slot-end 收窄
- pyg-test：PyG 数据集的 test split

两种模式最终都归一成同一批 slot，保证不同方法检测的是同一批数据。
"""

import glob
import json
import os
import re

from sandwich.evaluation.methods.base import PreflightError

_GRAPH_PATTERN = re.compile(r"slot_(\d+)\.pkl$")


def graph_slots(graph_dir):
    """graph_dir 下所有 slot_<n>.pkl 的 slot 到路径映射。"""
    slots = {}
    for path in sorted(glob.glob(os.path.join(graph_dir, "slot_*.pkl"))):
        match = _GRAPH_PATTERN.search(path)
        if match:
            slots[int(match.group(1))] = path
    if not slots:
        raise PreflightError(f"未在 {graph_dir} 找到 slot_*.pkl 图")
    return slots


def pyg_test_slots(dataset_dir):
    """PyG 数据集 test split 覆盖的 slot 列表。"""
    processed = os.path.join(dataset_dir, "processed")
    split_file = os.path.join(processed, "split.json")
    if not os.path.exists(split_file):
        raise PreflightError(f"未找到 {split_file}，请先运行 `sandwich.cli transform pyg`")

    with open(split_file, encoding="utf-8") as f:
        split = json.load(f)
    if "test" not in split:
        raise PreflightError(f"split.json 中没有 test，可用: {sorted(split)}")

    import torch

    slots = []
    for idx in split["test"]:
        path = os.path.join(processed, f"data_{idx}.pt")
        if not os.path.exists(path):
            raise PreflightError(f"未找到 {path}，split 索引与数据集不一致")
        slots.append(int(torch.load(path, weights_only=False).slot))
    return sorted(set(slots))


def graph_files(args, scope):
    """按范围返回待处理的图文件，以及缺图的 slot。"""
    if scope["mode"] == "graph":
        return scope["graph_files"], []

    files, missing = [], []
    for slot in scope["slot_list"]:
        path = os.path.join(args.graph_dir, f"slot_{slot}.pkl")
        if os.path.exists(path):
            files.append(path)
        else:
            missing.append(slot)
    if not files:
        raise PreflightError(
            f"test split 的 slot 在 {args.graph_dir} 下都没有图文件，"
            "请确认 graph-dir 与 dataset-dir 来自同一批数据"
        )
    return files, missing


def resolve(args):
    """按 --scope 计算本次预测的 slot 范围。"""
    if args.scope == "pyg-test":
        if args.slots or args.slot_start is not None or args.slot_end is not None:
            raise PreflightError(
                "--scope pyg-test 与 --slots / --slot-start / --slot-end 互斥，"
                "test 范围已由 split.json 决定"
            )
        slots = pyg_test_slots(args.dataset_dir)
        return {"mode": "pyg-test", "slots": set(slots), "slot_list": slots}

    slots = graph_slots(args.graph_dir)
    if args.slots:
        wanted = set(args.slots)
        missing = sorted(wanted - set(slots))
        if missing:
            raise PreflightError(
                f"这些 slot 在 {args.graph_dir} 下没有图文件: {missing[:5]}"
            )
        slots = {slot: path for slot, path in slots.items() if slot in wanted}

    if args.slot_start is not None or args.slot_end is not None:
        low = args.slot_start if args.slot_start is not None else min(slots)
        high = args.slot_end if args.slot_end is not None else max(slots)
        if low > high:
            raise PreflightError("--slot-start 不能大于 --slot-end")
        slots = {slot: path for slot, path in slots.items() if low <= slot <= high}

    if not slots:
        raise PreflightError("按给定范围过滤后没有剩余的 slot")

    ordered = sorted(slots)
    return {
        "mode": "graph",
        "slots": set(ordered),
        "slot_list": ordered,
        "graph_files": [slots[slot] for slot in ordered],
    }
