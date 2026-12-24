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
import threading
import time
import argparse
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path
from typing import Optional
from tqdm import tqdm


# 永久性错误：区块被跳过或在长期存储中缺失，重试没有意义
SKIPPED_SLOT_PATTERNS = (
    "was skipped, or missing in long-term storage",
    "slot was skipped",
    "not available",
)


class SlotUnavailable(Exception):
    """区块永久不可用（被跳过 / 长期存储缺失），无需再次请求"""


class Checkpoint:
    """记录永久不可用的区块，重启后可直接跳过"""

    def __init__(self, path: Path, flush_interval: float = 2.0):
        self.path = Path(path)
        self.flush_interval = flush_interval
        self.unavailable = {}
        self._last_flush = 0.0
        self._lock = threading.Lock()

        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._load()

    def _load(self):
        if not self.path.exists():
            return
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                data = json.load(f)
            raw = data.get("unavailable", {})
            self.unavailable = {str(k): str(v) for k, v in raw.items()}
            print(f"✓ 已加载 checkpoint: {self.path}（{len(self.unavailable)} 个不可用区块）")
        except Exception as e:
            print(f"⚠️  读取 checkpoint {self.path} 失败，将忽略: {e}")
            self.unavailable = {}

    def is_unavailable(self, slot: int) -> bool:
        return str(slot) in self.unavailable

    def mark_unavailable(self, slot: int, reason: str):
        """记录永久不可用区块，并按间隔落盘"""
        with self._lock:
            self.unavailable[str(slot)] = reason
            now = time.time()
            if now - self._last_flush >= self.flush_interval:
                self._flush_locked()

    def save(self):
        with self._lock:
            self._flush_locked()

    def _flush_locked(self):
        tmp_path = self.path.with_name(self.path.name + ".tmp")
        payload = {
            "version": 1,
            "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "unavailable": self.unavailable,
        }
        tmp_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8"
        )
        os.replace(tmp_path, self.path)
        self._last_flush = time.time()


class SolanaBlockFetcher:
    """Solana 区块数据获取器"""

    def __init__(
        self,
        rpc_url: str,
        output_dir: str = "data/",
        max_retries: int = 3,
        retry_delay: int = 2,
        workers: int = 4,
        checkpoint_path: Optional[str] = None
    ):
        """
        Args:
            rpc_url: Solana RPC 端点 URL（包含 API key）
            output_dir: 输出目录
            max_retries: 最大重试次数
            retry_delay: 重试延迟（秒）
            workers: 并发请求数（1 表示串行）
            checkpoint_path: checkpoint 文件路径，默认 <output_dir>/checkpoint.json
        """
        self.rpc_url = rpc_url
        self.output_dir = Path(output_dir)
        self.max_retries = max_retries
        self.retry_delay = retry_delay
        self.workers = max(1, workers)
        self.checkpoint_path = (
            Path(checkpoint_path) if checkpoint_path
            else self.output_dir / "checkpoint.json"
        )

        # 创建输出目录
        self.output_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _is_permanently_unavailable(error_msg: str) -> bool:
        lowered = error_msg.lower()
        return any(pattern in lowered for pattern in SKIPPED_SLOT_PATTERNS)

    def get_block(self, slot: int) -> Optional[dict]:
        """
        获取单个区块数据

        Args:
            slot: 区块槽位号

        Returns:
            区块数据字典；瞬时失败返回 None

        Raises:
            SlotUnavailable: 区块被跳过或在长期存储中缺失，不应再次请求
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
                    # 如果区块不存在或被跳过，记录后不再重试
                    if self._is_permanently_unavailable(error_msg):
                        raise SlotUnavailable(error_msg)
                    raise Exception(f"RPC error: {error_msg}")

                return data

            except SlotUnavailable:
                raise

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

    def _fetch_one(self, slot: int, rate_limit_delay: float):
        """
        并发任务单元：获取并保存单个区块

        Returns:
            (状态, 说明)，状态取值：success / unavailable / failed
        """
        try:
            data = self.get_block(slot)
        except SlotUnavailable as e:
            return "unavailable", str(e)
        except Exception as e:
            return "failed", f"请求异常: {e}"
        finally:
            if rate_limit_delay > 0:
                time.sleep(rate_limit_delay)

        if data is None:
            return "failed", "获取失败"
        if not self.save_block(slot, data):
            return "failed", "保存失败"
        return "success", ""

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
            rate_limit_delay: 每个请求之间的间隔（秒）
        """
        total_slots = end_slot - start_slot + 1
        checkpoint = Checkpoint(self.checkpoint_path)

        print(f"\n{'='*60}")
        print(f"开始获取区块数据")
        print(f"{'='*60}")
        print(f"起始槽位: {start_slot}")
        print(f"结束槽位: {end_slot}")
        print(f"总数量: {total_slots}")
        print(f"输出目录: {self.output_dir}")
        print(f"并发数: {self.workers}")
        print(f"Checkpoint: {self.checkpoint_path}")
        print(f"跳过已存在: {skip_existing}")
        print(f"{'='*60}\n")

        success_count = 0
        skip_count = 0
        checkpoint_skip_count = 0
        unavailable_count = 0
        fail_count = 0

        def postfix():
            return {
                '成功': success_count,
                '已存在': skip_count,
                '失效': checkpoint_skip_count,
                '失败': fail_count
            }

        # 进度条（只在主线程更新）
        try:
            with tqdm(total=total_slots, desc="获取区块") as pbar:
                with ThreadPoolExecutor(max_workers=self.workers) as executor:
                    futures = {}
                    slots = iter(range(start_slot, end_slot + 1))
                    exhausted = False
                    max_pending = self.workers * 4

                    while not exhausted or futures:
                        # 提交新任务，保持有限的任务窗口
                        while not exhausted and len(futures) < max_pending:
                            try:
                                slot = next(slots)
                            except StopIteration:
                                exhausted = True
                                break

                            # 检查是否已下载
                            if skip_existing and self.is_block_downloaded(slot):
                                skip_count += 1
                                pbar.update(1)
                                continue

                            # 检查是否已被 checkpoint 标记为永久不可用
                            if checkpoint.is_unavailable(slot):
                                checkpoint_skip_count += 1
                                pbar.update(1)
                                continue

                            futures[executor.submit(
                                self._fetch_one, slot, rate_limit_delay
                            )] = slot

                        if not futures:
                            continue

                        # 等待任意一个任务完成
                        done, _ = wait(
                            futures, return_when=FIRST_COMPLETED
                        )
                        for future in done:
                            slot = futures.pop(future)
                            status, reason = future.result()

                            if status == "success":
                                success_count += 1
                            elif status == "unavailable":
                                unavailable_count += 1
                                checkpoint.mark_unavailable(slot, reason)
                            else:
                                fail_count += 1
                                print(f"\n❌ 区块 {slot} 失败: {reason}")

                            pbar.update(1)

                        pbar.set_postfix(postfix())

        finally:
            # 落盘 checkpoint（记录本次运行发现的永久不可用区块）
            checkpoint.save()

        # 总结
        print(f"\n{'='*60}")
        print(f"获取完成")
        print(f"{'='*60}")
        print(f"✓ 成功: {success_count}")
        print(f"⊘ 已存在跳过: {skip_count}")
        print(f"⊘ checkpoint 跳过: {checkpoint_skip_count}")
        print(f"⊘ 本次标记失效: {unavailable_count}")
        print(f"✗ 失败（可重试）: {fail_count}")
        print(f"Checkpoint: {self.checkpoint_path}")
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

  # 并发请求（默认 4），并指定 checkpoint 文件
  python fetch_blocks.py --start 361226561 --end 361226600 --workers 8 --checkpoint data/checkpoint.json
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

    parser.add_argument(
        '--workers',
        type=int,
        default=4,
        help='并发请求数（默认: 4，1 表示串行）'
    )

    parser.add_argument(
        '--checkpoint',
        type=str,
        default=None,
        help='checkpoint 文件路径（默认: <output>/checkpoint.json），'
             '记录被跳过/缺失的区块，重启后自动跳过'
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
        max_retries=args.retries,
        workers=args.workers,
        checkpoint_path=args.checkpoint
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
