"""
Data loader for reading transaction data from parquet files
"""
import json
from pathlib import Path
from typing import List, Dict, Any, Optional
import pandas as pd

from config import SANDWICH_BLOCK_PATH
from log import setup_logger

logger = setup_logger(__name__)


class TransactionDataLoader:
    """Load and parse transaction data from parquet files"""

    def __init__(self, data_path: Optional[str] = None):
        """
        Initialize data loader

        Args:
            data_path: Path to directory containing parquet files.
                      If None, uses SANDWICH_BLOCK_PATH from config
        """
        self.data_path = Path(data_path) if data_path else Path(SANDWICH_BLOCK_PATH)
        logger.info(f"Initialized TransactionDataLoader with path: {self.data_path}")

    def load_parquet_file(self, filename: str) -> pd.DataFrame:
        """
        Load a single parquet file

        Args:
            filename: Name of parquet file

        Returns:
            DataFrame with slot and block_data columns
        """
        filepath = self.data_path / filename
        if not filepath.exists():
            raise FileNotFoundError(f"Parquet file not found: {filepath}")

        logger.info(f"Loading parquet file: {filepath}")
        df = pd.read_parquet(filepath)
        logger.info(f"Loaded {len(df)} blocks from {filename}")
        return df

    def extract_transactions_from_block(self, block_data: str) -> List[Dict[str, Any]]:
        """
        Extract transactions from block data JSON string

        Args:
            block_data: JSON string containing block data

        Returns:
            List of transaction dictionaries
        """
        try:
            block = json.loads(block_data)
            result = block.get('result', {})
            transactions = result.get('transactions', [])

            if not transactions:
                logger.warning("No transactions found in block")
                return []

            logger.debug(f"Extracted {len(transactions)} transactions from block")
            return transactions

        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse block data JSON: {e}")
            return []
        except Exception as e:
            logger.error(f"Error extracting transactions: {e}")
            return []

    def load_transactions(self, filename: str) -> List[Dict[str, Any]]:
        """
        Load all transactions from a parquet file

        Args:
            filename: Name of parquet file

        Returns:
            List of all transactions from all blocks in the file
        """
        df = self.load_parquet_file(filename)
        all_transactions = []

        for idx, row in df.iterrows():
            slot = row['slot']
            block_data = row['block_data']

            transactions = self.extract_transactions_from_block(block_data)

            # Add slot information to each transaction
            for tx in transactions:
                tx['_slot'] = slot

            all_transactions.extend(transactions)

        logger.info(f"Loaded total {len(all_transactions)} transactions")
        return all_transactions

    def get_transaction_by_signature(self, filename: str, signature: str) -> Optional[Dict[str, Any]]:
        """
        Get a specific transaction by its signature

        Args:
            filename: Name of parquet file
            signature: Transaction signature to search for

        Returns:
            Transaction dictionary or None if not found
        """
        transactions = self.load_transactions(filename)

        for tx in transactions:
            tx_signatures = tx.get('transaction', {}).get('signatures', [])
            if signature in tx_signatures:
                logger.info(f"Found transaction with signature: {signature}")
                return tx

        logger.warning(f"Transaction with signature {signature} not found")
        return None
