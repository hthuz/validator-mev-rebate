"""方法检测结果导出、比较与明细命令。"""

import json
import os
from pathlib import Path

METHOD_CHOICES = ["gnn", "heuristic", "ck"]


def register(subparsers):
    parser = subparsers.add_parser("evaluate", help="导出各方法检测结果并比较")
    actions = parser.add_subparsers(dest="action", required=True)

    predict = actions.add_parser("predict", help="用指定方法推理并导出 cases（只读模型，不训练）")
    predict.add_argument("--method", required=True, choices=METHOD_CHOICES)
    predict.add_argument("--out", required=True, help="cases 输出路径（按 JSONL 落盘）")
    predict.add_argument("--scope", choices=["graph", "pyg-test"], default="graph",
                         help="graph: graph-dir 下全部图；pyg-test: 仅 PyG 数据集的 test split")
    predict.add_argument("--graph-dir", default="output/graphs")
    predict.add_argument("--dataset-dir", default="output/pyg_dataset")
    predict.add_argument("--slots", nargs="+", type=int, default=[],
                         help="只跑这些 slot，仅 --scope graph 可用")
    predict.add_argument("--slot-start", type=int,
                         help="起始 slot（含），仅 --scope graph 可用")
    predict.add_argument("--slot-end", type=int,
                         help="结束 slot（含），仅 --scope graph 可用")
    predict.add_argument("--model-dir", default="output/gnn_models_simple")
    predict.add_argument("--threshold", type=float,
                         help="GNN 判定阈值，默认取训练时保存的 node 阈值")
    predict.set_defaults(handler=run_predict)

    heuristic = actions.add_parser(
        "heuristic", help="单独运行启发式规则，并与图标签对比打印指标"
    )
    heuristic.add_argument("--scope", choices=["graph", "pyg-test"], default="graph",
                           help="graph: graph-dir 下全部图；pyg-test: 仅 PyG 数据集的 test split")
    heuristic.add_argument("--graph-dir", default="output/graphs")
    heuristic.add_argument("--dataset-dir", default="output/pyg_dataset")
    heuristic.add_argument("--slots", nargs="+", type=int, default=[],
                           help="只跑这些 slot，仅 --scope graph 可用")
    heuristic.add_argument("--slot-start", type=int,
                           help="起始 slot（含），仅 --scope graph 可用")
    heuristic.add_argument("--slot-end", type=int,
                           help="结束 slot（含），仅 --scope graph 可用")
    heuristic.set_defaults(handler=run_heuristic)

    compare = actions.add_parser("compare", help="比较多个方法的 cases")
    compare.add_argument("--cases", nargs="+", required=True)
    compare.add_argument("--only", action="append", default=[],
                         help="要求检出的方法，可重复指定")
    compare.add_argument("--without", action="append", default=[],
                         help="要求未检出的方法，可重复指定")
    compare.add_argument("--slots", nargs="+", type=int, default=[])
    compare.add_argument("--reference", help="作为基准计算 precision/recall 的方法")
    compare.add_argument("--top", type=int, default=10, help="打印的示例条数")
    compare.add_argument("--out", help="比较结果 JSON 路径")
    compare.set_defaults(handler=run_compare)

    report = actions.add_parser("report", help="按 compare 结果渲染交易明细")
    report.add_argument("--compare", required=True, help="compare 输出的 JSON")
    report.add_argument("--graph-dir", default="output/graphs")
    report.add_argument("--top", type=int, default=10)
    report.add_argument("--window", type=int, default=15, help="同 mint 事件的位置窗口")
    report.add_argument("--out", help="明细 JSON 输出路径")
    report.set_defaults(handler=run_report)


def run_heuristic(args):
    from sandwich.evaluation.heuristic_eval import run
    from sandwich.evaluation.methods.base import PreflightError
    from sandwich.evaluation.scope import resolve

    try:
        scope = resolve(args)
    except PreflightError as exc:
        print(f"[heuristic] 预检失败：{exc}")
        return 2
    return run(args, scope)


def run_predict(args):
    from sandwich.evaluation import methods
    from sandwich.evaluation.cases import write_cases
    from sandwich.evaluation.methods.base import PreflightError
    from sandwich.evaluation.scope import resolve

    module = methods.base.get(args.method)
    try:
        scope = resolve(args)
        ctx = module.preflight(args, scope)
    except PreflightError as exc:
        print(f"[{args.method}] 预检失败：{exc}")
        return 2

    cases, skipped = module.predict(args, ctx)

    meta = {
        "scope": scope["mode"],
        "scoped_slots": len(scope["slots"]),
        "skipped_count": len(skipped),
        "skipped": skipped,
    }
    if args.method == "gnn":
        meta.update({
            "model_dir": args.model_dir,
            "dataset_dir": args.dataset_dir,
            "graph_dir": args.graph_dir,
            "threshold": ctx["threshold"],
            "threshold_source": ctx["threshold_source"],
        })
        split = "test" if scope["mode"] == "pyg-test" else "all"
    else:
        meta["graph_dir"] = args.graph_dir
        split = "all"

    path = write_cases(args.out, args.method, split, cases, meta)
    print(f"[{args.method}] 范围={scope['mode']}（{len(scope['slots'])} 个 slot）")
    print(f"[{args.method}] 导出 {len(cases)} 条 cases -> {path}")
    if args.method == "gnn":
        print(f"[{args.method}] 阈值={ctx['threshold']}（来源：{ctx['threshold_source']}）")
    if skipped:
        print(f"[{args.method}] 跳过 {len(skipped)} 个 slot，详见 {path.with_suffix('.meta.json')}")
    return 0


def run_compare(args):
    from sandwich.evaluation.compare import compare, format_summary

    try:
        payload = compare(
            args.cases,
            only=args.only,
            without=args.without,
            slots=args.slots,
            reference=args.reference,
        )
    except (ValueError, FileNotFoundError) as exc:
        print(f"无法比较：{exc}")
        return 1

    print(format_summary(payload))
    for case in payload["selection"][:args.top]:
        print(f"  slot={case['slot']} methods={'+'.join(case['methods'])} sig={case['sig']}")

    if args.out:
        os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
        Path(args.out).write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"比较结果已保存: {args.out}")
    return 0


def run_report(args):
    from sandwich.evaluation.report import build, write

    payload = json.loads(Path(args.compare).read_text(encoding="utf-8"))
    details = build(payload, args.graph_dir, top=args.top, window=args.window)

    for detail in details:
        if "error" in detail:
            print(f"slot={detail['slot']} sig={detail['sig']} 跳过：{detail['error']}")
            continue
        print(f"\nslot={detail['slot']} pos={detail['pos']} "
              f"methods={'+'.join(detail['methods'])}")
        print(f"  sig={detail['sig']}")
        for swap in detail["swaps"]:
            print(f"  swap {swap['kind']:<8} volume={swap['volume']}")
        for mint, events in detail["mints"].items():
            print(f"  mint {mint} 周边 {args.window} 个位置内：")
            for event in events:
                mark = "+".join(event["methods"]) or "未检出"
                print(f"    pos={event['pos']:4d} {event['kind']:<8} "
                      f"vol={event['volume']:>10} {mark}")

    if args.out:
        write(details, args.out)
        print(f"\n明细已保存: {args.out}")
    return 0
