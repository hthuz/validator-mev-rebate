#!/usr/bin/env python3
"""
Solana 区块数据获取脚本

功能：
- 获取指定范围的区块数据
- 每个区块保存为单独的 Parquet 文件（gzip 压缩）
- 支持断点续传
- 自动重试失败的请求
- 显示进度条
"""
import requests
import pandas as pd
import json
import os
import time
import argparse
from pathlib import Path
from typing import Optional
from tqdm import tqdm


class SolanaBlockFetcher:
    """Solana 区块数据获取器"""

    def __init__(
        self,
        rpc_url: str,
        output_dir: str = "data/",
        max_retries: int = 3,
        retry_delay: int = 2
    ):
        """
        Args:
            rpc_url: Solana RPC 端点 URL（包含 API key）
            output_dir: 输出目录
            max_retries: 最大重试次数
            retry_delay: 重试延迟（秒）
        """
        self.rpc_url = rpc_url
        self.output_dir = Path(output_dir)
        self.max_retries = max_retries
        self.retry_delay = retry_delay

        # 创建输出目录
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def get_block(self, slot: int) -> Optional[dict]:
        """
        获取单个区块数据

        Args:
            slot: 区块槽位号

        Returns:
            区块数据字典，失败返回 None
        """
        payload = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "getBlock",
            "params": [
                slot,
                {
                    "encoding": "jsonParsed",
                    "transactionDetails": "full",
                    "rewards": True,
                    "maxSupportedTransactionVersion": 1
                }
            ]
        }

        headers = {
            "Content-Type": "application/json"
        }

        for attempt in range(self.max_retries):
            try:
                response = requests.post(
                    self.rpc_url,
                    json=payload,
                    headers=headers,
                    timeout=30
                )
                response.raise_for_status()

                data = response.json()

                # 检查是否有错误
                if "error" in data:
                    error_msg = data["error"].get("message", "Unknown error")
                    # 如果区块不存在或被跳过，不重试
                    if "slot was skipped" in error_msg or "not available" in error_msg:
                        return None
                    raise Exception(f"RPC error: {error_msg}")

                return data

            except requests.exceptions.RequestException as e:
                if attempt < self.max_retries - 1:
                    time.sleep(self.retry_delay)
                    continue
                else:
                    print(f"\n❌ 获取区块 {slot} 失败: {e}")
                    return None

            except Exception as e:
                print(f"\n❌ 处理区块 {slot} 时出错: {e}")
                return None

        return None

    def save_block(self, slot: int, data: dict) -> bool:
        """
        保存区块数据到 parquet 文件

        Args:
            slot: 区块槽位号
            data: 区块数据

        Returns:
            是否保存成功
        """
        try:
            # 使用槽位号作为文件名
            file_path = self.output_dir / f"block_{slot}.parquet"

            # 将整个区块数据作为一行保存到 DataFrame
            # 使用 json.dumps 将嵌套结构转换为字符串存储
            df = pd.DataFrame([{
                'slot': slot,
                'block_data': json.dumps(data)
            }])

            # 保存为 parquet 格式，使用 gzip 压缩
            df.to_parquet(file_path, index=False, compression='gzip')

            return True

        except Exception as e:
            print(f"\n❌ 保存区块 {slot} 失败: {e}")
            return False

    def is_block_downloaded(self, slot: int) -> bool:
        """检查区块是否已下载"""
        file_path = self.output_dir / f"block_{slot}.parquet"
        return file_path.exists()

    def fetch_blocks(
        self,
        start_slot: int,
        end_slot: int,
        skip_existing: bool = True,
        rate_limit_delay: float = 0.1
    ):
        """
        获取指定范围的区块

        Args:
            start_slot: 起始槽位
            end_slot: 结束槽位（包含）
            skip_existing: 是否跳过已下载的区块
            rate_limit_delay: 请求间隔（秒）
        """
        total_slots = end_slot - start_slot + 1

        print(f"\n{'='*60}")
        print(f"开始获取区块数据")
        print(f"{'='*60}")
        print(f"起始槽位: {start_slot}")
        print(f"结束槽位: {end_slot}")
        print(f"总数量: {total_slots}")
        print(f"输出目录: {self.output_dir}")
        print(f"跳过已存在: {skip_existing}")
        print(f"{'='*60}\n")

        success_count = 0
        skip_count = 0
        fail_count = 0

        # 进度条
        with tqdm(total=total_slots, desc="获取区块") as pbar:
            for slot in range(start_slot, end_slot + 1):
                # 检查是否已下载
                if skip_existing and self.is_block_downloaded(slot):
                    skip_count += 1
                    pbar.update(1)
                    pbar.set_postfix({
                        '成功': success_count,
                        '跳过': skip_count,
                        '失败': fail_count
                    })
                    continue

                # 获取区块
                data = self.get_block(slot)

                if data is not None:
                    # 保存区块
                    if self.save_block(slot, data):
                        success_count += 1
                    else:
                        fail_count += 1
                else:
                    # 区块不存在或获取失败
                    fail_count += 1

                pbar.update(1)
                pbar.set_postfix({
                    '成功': success_count,
                    '跳过': skip_count,
                    '失败': fail_count
                })

                # 速率限制
                time.sleep(rate_limit_delay)

        # 总结
        print(f"\n{'='*60}")
        print(f"获取完成")
        print(f"{'='*60}")
        print(f"✓ 成功: {success_count}")
        print(f"⊘ 跳过: {skip_count}")
        print(f"✗ 失败: {fail_count}")
        print(f"{'='*60}\n")


def main():
    parser = argparse.ArgumentParser(
        description="Solana 区块数据获取脚本",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  # 获取单个区块
  python fetch_blocks.py --start 361226561 --end 361226561

  # 获取区块范围
  python fetch_blocks.py --start 361226561 --end 361226600

  # 指定输出目录
  python fetch_blocks.py --start 361226561 --end 361226600 --output blocks_custom

  # 使用自定义 RPC
  python fetch_blocks.py --start 361226561 --end 361226600 --rpc https://api.mainnet-beta.solana.com

  # 不跳过已存在的区块（重新下载）
  python fetch_blocks.py --start 361226561 --end 361226600 --no-skip
        """
    )

    parser.add_argument(
        '--start',
        type=int,
        required=True,
        help='起始区块槽位号'
    )

    parser.add_argument(
        '--end',
        type=int,
        required=True,
        help='结束区块槽位号（包含）'
    )

    parser.add_argument(
        '--rpc',
        type=str,
        default='https://mainnet.helius-rpc.com/?api-key=9e3d66ba-9a2a-4576-bfc7-e60470fcbc95',
        help='Solana RPC 端点 URL'
    )

    parser.add_argument(
        '--output',
        type=str,
        default='data',
        help='输出目录路径（默认: data）'
    )

    parser.add_argument(
        '--no-skip',
        action='store_true',
        help='不跳过已存在的区块（重新下载）'
    )

    parser.add_argument(
        '--retries',
        type=int,
        default=3,
        help='失败重试次数（默认: 3）'
    )

    parser.add_argument(
        '--delay',
        type=float,
        default=0.1,
        help='请求间隔延迟（秒，默认: 0.1）'
    )

    args = parser.parse_args()

    # 验证参数
    if args.start > args.end:
        print("❌ 错误: 起始槽位不能大于结束槽位")
        return

    if args.start < 0 or args.end < 0:
        print("❌ 错误: 槽位号必须为正数")
        return

    # 创建获取器
    fetcher = SolanaBlockFetcher(
        rpc_url=args.rpc,
        output_dir=args.output,
        max_retries=args.retries
    )

    # 获取区块
    fetcher.fetch_blocks(
        start_slot=args.start,
        end_slot=args.end,
        skip_existing=not args.no_skip,
        rate_limit_delay=args.delay
    )


if __name__ == '__main__':
    main()
