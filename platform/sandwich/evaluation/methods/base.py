"""检测方法 registry。

每个方法模块提供两个函数：
- preflight(args) -> ctx：校验输入（模型、数据集、图目录），失败抛 PreflightError
- predict(args, ctx) -> (cases, skipped)：只推理，不训练
"""

_REGISTRY = {}


class PreflightError(RuntimeError):
    """推理前置条件不满足。"""


def register(name):
    """把方法模块登记到 registry。"""

    def decorator(module):
        _REGISTRY[name] = module
        return module

    return decorator


def get(name):
    if name not in _REGISTRY:
        raise KeyError(f"未知方法: {name}，可用方法: {available()}")
    return _REGISTRY[name]


def available():
    return sorted(_REGISTRY)
