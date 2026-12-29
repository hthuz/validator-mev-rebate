"""Sandwich 检测工具的统一命令行入口。"""

import argparse
import sys

from sandwich.commands import collect, evaluate, explain, train, transform, visualize


def build_parser():
    parser = argparse.ArgumentParser(
        prog="sandwich",
        description="Solana sandwich 检测：数据获取、转换、训练、可视化与评估",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    for module in (collect, transform, train, visualize, evaluate, explain):
        module.register(subparsers)
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    return args.handler(args)


if __name__ == "__main__":
    sys.exit(main())
