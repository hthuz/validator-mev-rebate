"""检测方法 adapter。"""

from sandwich.evaluation.methods import base, ck, gnn, heuristic

for _name, _module in (("gnn", gnn), ("heuristic", heuristic), ("ck", ck)):
    base.register(_name)(_module)

__all__ = ["base", "ck", "gnn", "heuristic"]
