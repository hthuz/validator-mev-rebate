"""多方法检测结果的集合比较。

所有方法都以交易签名（signature）为对齐键，因此比较就是普通的集合运算：
检出、未检出、交集和差集。不需要为每个方法写单独的分支。
"""

from collections import Counter
from itertools import combinations
from pathlib import Path

from sandwich.evaluation.cases import read_cases


def load_detections(paths):
    """读取多个 cases 文件，按方法合并成 signature 集合。"""
    detections = {}
    methods = []
    for path in paths:
        cases, meta = read_cases(path)
        method = meta.get("method") or (cases[0].method if cases else Path(path).stem)
        if method not in detections:
            detections[method] = set()
            methods.append(method)
        detections[method].update(case.key for case in cases)
    return detections, methods


def _check_methods(methods, names):
    for name in names:
        if name not in methods:
            raise ValueError(f"未知方法 {name}，已加载的方法: {methods}")


def _scoped(keys, slots):
    return {key for key in keys if key[0] in slots} if slots else set(keys)


def _summary(detections, methods, slots):
    scoped = {method: _scoped(detections[method], slots) for method in methods}
    universe = set().union(*scoped.values()) if scoped else set()

    per_method = {
        method: {"cases": len(keys), "slots": len({key[0] for key in keys})}
        for method, keys in scoped.items()
    }
    combinations = Counter(
        tuple(method for method in methods if key in scoped[method]) for key in universe
    )
    pairs = {}
    for left, right in combinations_of(methods):
        both = len(scoped[left] & scoped[right])
        union = len(scoped[left] | scoped[right])
        pairs[f"{left}|{right}"] = {
            "both": both,
            f"only_{left}": len(scoped[left] - scoped[right]),
            f"only_{right}": len(scoped[right] - scoped[left]),
            "jaccard": round(both / union, 4) if union else 0.0,
        }

    return {
        "per_method": per_method,
        "combinations": {
            "+".join(combo) if combo else "none": count
            for combo, count in combinations.most_common()
        },
        "pairs": pairs,
        "union": len(universe),
    }


def combinations_of(methods):
    return list(combinations(methods, 2))


def _versus(detections, methods, reference, slots):
    """以某个方法为基准，计算其余方法的 precision/recall。"""
    truth = _scoped(detections[reference], slots)
    result = {}
    for method in methods:
        if method == reference:
            continue
        pred = _scoped(detections[method], slots)
        tp = len(pred & truth)
        fp = len(pred - truth)
        fn = len(truth - pred)
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        result[method] = {
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(2 * precision * recall / (precision + recall), 4)
            if precision + recall else 0.0,
        }
    return result


def compare(paths, only=(), without=(), slots=(), reference=None):
    """比较多个方法的 cases，返回汇总、筛选结果与逐签名检出标记。"""
    detections, methods = load_detections(paths)
    if not detections:
        raise ValueError("没有可比较的 cases")

    names = list(only) + list(without) + ([reference] if reference else [])
    _check_methods(detections, names)

    slot_filter = {int(slot) for slot in slots} if slots else None

    def methods_of(key):
        return [method for method in methods if key in detections[method]]

    universe = set().union(*detections.values())
    if slot_filter is not None:
        universe = {key for key in universe if key[0] in slot_filter}

    selection = []
    flags = {}
    for key in sorted(universe):
        found = methods_of(key)
        flags[f"{key[0]}:{key[1]}"] = found
        if any(method not in found for method in only):
            continue
        if any(method in found for method in without):
            continue
        selection.append({"slot": key[0], "sig": key[1], "methods": found})

    return {
        "methods": methods,
        "filters": {
            "only": list(only),
            "without": list(without),
            "slots": sorted(slot_filter) if slot_filter else [],
            "reference": reference,
        },
        "summary": _summary(detections, methods, slot_filter),
        "versus": _versus(detections, methods, reference, slot_filter) if reference else {},
        "count": len(selection),
        "selection": selection,
        "flags": flags,
    }


def format_summary(payload):
    """把 compare 结果整理成可直接打印的文本。"""
    lines = [
        "方法检出量：" + "  ".join(
            f"{method}={stats['cases']}(slots={stats['slots']})"
            for method, stats in payload["summary"]["per_method"].items()
        ),
        f"检出并集：{payload['summary']['union']} 条交易签名",
        "",
        "检出组合分布：",
    ]
    for combo, count in payload["summary"]["combinations"].items():
        lines.append(f"  {combo:<24} {count}")

    if payload["summary"]["pairs"]:
        lines.append("")
        lines.append("两两对比：")
        for pair, stats in payload["summary"]["pairs"].items():
            detail = "  ".join(f"{key}={value}" for key, value in stats.items())
            lines.append(f"  {pair:<20} {detail}")

    if payload["versus"]:
        lines.append("")
        lines.append(f"以 {payload['filters']['reference']} 为基准：")
        for method, stats in payload["versus"].items():
            lines.append(
                f"  {method:<12} precision={stats['precision']:.3f} "
                f"recall={stats['recall']:.3f} f1={stats['f1']:.3f} "
                f"(tp={stats['tp']} fp={stats['fp']} fn={stats['fn']})"
            )

    lines.append("")
    lines.append(f"筛选后 cases：{payload['count']}")
    return "\n".join(lines)
