"""检测结果的统一 case 格式与 JSONL 读写。

所有方法只导出自己判为 sandwich 的交易。因此某个 (slot, signature) 出现在
某个方法的 cases 文件里，就表示该方法检出了它；不在文件里即表示未检出。
这样不同方法的输出天然可做集合运算，也不需要为每个方法写单独的比较代码。
"""

import json
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass(frozen=True)
class Case:
    """单条交易级检测结果。"""

    method: str
    slot: int
    sig: str
    score: float = 1.0
    detected: bool = True
    position: int = -1
    signer: str = ""

    @property
    def key(self):
        """用于跨方法对齐的键。"""
        return (self.slot, self.sig)


def cases_path(path):
    """把用户给的路径规范成 .jsonl。"""
    path = Path(path)
    if path.suffix != ".jsonl":
        path = path.with_name(path.name + ".jsonl")
    return path


def meta_path(path):
    """cases 文件的元信息路径。"""
    return cases_path(path).with_suffix(".meta.json")


def write_cases(path, method, split, cases, meta=None):
    """写出 cases 与元信息，返回实际写入的路径。"""
    target = cases_path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8") as f:
        for case in cases:
            f.write(json.dumps(asdict(case), ensure_ascii=False) + "\n")

    payload = {
        "method": method,
        "split": split,
        "count": len(cases),
        "slots": len({case.slot for case in cases}),
    }
    payload.update(meta or {})
    meta_path(target).write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return target


def read_cases(path):
    """读取 cases 与元信息。字段不符会直接报错，避免静默读错格式。"""
    target = cases_path(path)
    if not target.exists():
        raise FileNotFoundError(f"cases 文件不存在: {target}")

    cases = []
    with target.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                cases.append(Case(**json.loads(line)))

    meta = {}
    mpath = meta_path(target)
    if mpath.exists():
        meta = json.loads(mpath.read_text(encoding="utf-8"))
    return cases, meta
