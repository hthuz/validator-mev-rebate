"""GNN 检测解释命令：全局归因与检测分布。

分析逻辑在 evaluation/explain 下，这里只做参数解析、预检和结果打印。
预检复用 evaluate predict 的 preflight 和 scope，保证解释对象与评估对象是同一批数据。
"""


def _add_scope_options(parser, with_limit=True):
    parser.add_argument("--model-dir", default="output/gnn_models_simple")
    parser.add_argument("--dataset-dir", default="output/pyg_dataset")
    parser.add_argument("--graph-dir", default="output/graphs")
    parser.add_argument("--scope", choices=["graph", "pyg-test"], default="pyg-test",
                        help="graph: graph-dir 下全部图；pyg-test: 仅 PyG 数据集的 test split")
    parser.add_argument("--slots", nargs="+", type=int, default=[],
                        help="只跑这些 slot，仅 --scope graph 可用")
    parser.add_argument("--slot-start", type=int,
                        help="起始 slot（含），仅 --scope graph 可用")
    parser.add_argument("--slot-end", type=int,
                        help="结束 slot（含），仅 --scope graph 可用")
    if with_limit:
        parser.add_argument("--limit", type=int, default=0,
                            help="只分析前 N 张图（按 slot 排序）；0 表示全部，全量归因约需十几分钟")


def register(subparsers):
    parser = subparsers.add_parser("explain", help="解释 GNN 检测：归因与分数分布")
    actions = parser.add_subparsers(dest="action", required=True)

    importance = actions.add_parser(
        "importance", help="特征置换重要性与节点类型/关系消融"
    )
    _add_scope_options(importance)
    importance.add_argument("--repeat", type=int, default=2,
                            help="置换重复次数，越多越稳也越慢")
    importance.add_argument("--seed", type=int, default=42)
    importance.add_argument("--output-dir", default="output/explain/importance")
    importance.set_defaults(handler=run_importance)

    distribution = actions.add_parser(
        "distribution", help="分数分布、PR 曲线、阈值扫描与校准"
    )
    _add_scope_options(distribution)
    distribution.add_argument("--output-dir", default="output/explain/distribution")
    distribution.set_defaults(handler=run_distribution)

    gnnexplainer = actions.add_parser(
        "gnnexplainer", help="用 GNNExplainer 解释单个 slot 的图级判定（PyG>=2.7）"
    )
    _add_scope_options(gnnexplainer, with_limit=False)
    gnnexplainer.add_argument("--slot", type=int, required=True, help="要解释的 slot")
    gnnexplainer.add_argument("--epochs", type=int, default=200, help="mask 优化轮数")
    gnnexplainer.add_argument("--top", type=int, default=10, help="打印/绘图的条数")
    gnnexplainer.add_argument("--output-dir", default="output/explain/gnnexplainer")
    gnnexplainer.set_defaults(handler=run_gnnexplainer)


def _preflight(args):
    from sandwich.evaluation import methods
    from sandwich.evaluation.methods.base import PreflightError
    from sandwich.evaluation.scope import resolve

    module = methods.base.get("gnn")
    try:
        scope = resolve(args)
        return module.preflight(args, scope)
    except PreflightError as exc:
        print(f"[explain] 预检失败：{exc}")
        return None


def run_importance(args):
    from sandwich.evaluation.explain.importance import analyze, format_summary

    ctx = _preflight(args)
    if ctx is None:
        return 2

    payload = analyze(args, ctx)
    print(format_summary(payload))
    if payload["meta"]["skipped"]:
        print(f"跳过 {len(payload['meta']['skipped'])} 个缺图 slot")
    print(f"\n结果已保存: {args.output_dir}/importance.json, importance.png")
    return 0


def run_distribution(args):
    from sandwich.evaluation.explain.distribution import analyze, format_summary

    ctx = _preflight(args)
    if ctx is None:
        return 2

    payload = analyze(args, ctx)
    print(format_summary(payload))
    if payload["meta"]["skipped"]:
        print(f"跳过 {len(payload['meta']['skipped'])} 个缺图 slot")
    print(
        f"\n结果已保存: {args.output_dir}/scores.json, threshold_sweep.csv, "
        "hist.png, pr_curve.png, calibration.png"
    )
    return 0


def run_gnnexplainer(args):
    from sandwich.evaluation.explain.gnnexplainer import analyze, format_summary
    from sandwich.evaluation.methods.base import PreflightError

    ctx = _preflight(args)
    if ctx is None:
        return 2

    try:
        payload = analyze(args, ctx)
    except PreflightError as exc:
        print(f"[explain] {exc}")
        return 2

    print(format_summary(payload))
    print(f"\n结果已保存: {args.output_dir}/slot_{args.slot}.json, slot_{args.slot}.png")
    return 0
