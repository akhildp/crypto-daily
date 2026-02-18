"""Symbol fetching and deduplication logic with timing."""

import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from typing import Dict, List

from crypto_pipeline.config import EXCHANGE_PRIORITY, MARKET_TYPE_PRIORITY, STABLECOIN_BASES
from crypto_pipeline.exchanges.base import SymbolInfo, to_utc_naive
from crypto_pipeline.exchanges.binance import BinanceExchange
from crypto_pipeline.exchanges.bybit import BybitExchange
from crypto_pipeline.timing import get_profiler

logger = logging.getLogger(__name__)


class SymbolFetcher:
    """Fetches and deduplicates symbols from multiple exchanges."""
    
    def __init__(self):
        self.exchanges = [
            BinanceExchange(),
            BybitExchange(),
        ]
    
    def fetch_all_symbols(self) -> List[SymbolInfo]:
        """
        Fetch symbols from all exchanges in parallel.
        
        Returns:
            List of all symbols (with duplicates)
        """
        profiler = get_profiler()
        all_symbols = []
        
        with ThreadPoolExecutor(max_workers=len(self.exchanges)) as executor:
            futures = {
                executor.submit(self._fetch_with_timing, exchange): exchange
                for exchange in self.exchanges
            }
            
            for future in as_completed(futures):
                exchange = futures[future]
                try:
                    symbols = future.result()
                    all_symbols.extend(symbols)
                    logger.info(f"Fetched {len(symbols)} symbols from {exchange.exchange_name}")
                except Exception as e:
                    logger.error(f"Error fetching symbols from {exchange.exchange_name}: {e}")
                    # Continue with other exchanges
                    pass
        
        logger.info(f"Total symbols fetched: {len(all_symbols)}")
        return all_symbols
    
    def _fetch_with_timing(self, exchange) -> List[SymbolInfo]:
        """Fetch symbols with timing tracking."""
        profiler = get_profiler()
        with profiler.track("symbols", f"fetch_{exchange.exchange_name}"):
            return exchange.fetch_usdt_symbols()
    
    def fetch_deduplicated_symbols(self) -> List[SymbolInfo]:
        """
        Fetch symbols from all exchanges and deduplicate.
        
        Returns:
            List of unique symbols after deduplication
        """
        profiler = get_profiler()
        
        all_symbols = self.fetch_all_symbols()
        
        with profiler.track("symbols", "deduplicate"):
            return deduplicate_symbols(all_symbols)


def deduplicate_symbols(symbols: List[SymbolInfo]) -> List[SymbolInfo]:
    """
    Deduplicate symbols using priority rules:
    1. Oldest listing date first
    2. Binance over Bybit
    3. Perpetuals over Spot
    
    Args:
        symbols: List of all symbols (with duplicates)
        
    Returns:
        List of unique symbols
    """
    # Group by base asset (normalized symbol without quote)
    grouped: Dict[str, List[SymbolInfo]] = {}
    
    filtered_count = 0
    for sym in symbols:
        # Skip stablecoin base assets (e.g., USDCUSDT, DAIUSDT)
        if sym.base_asset.upper() in STABLECOIN_BASES:
            filtered_count += 1
            continue
        
        key = sym.symbol  # e.g., BTCUSDT
        if key not in grouped:
            grouped[key] = []
        grouped[key].append(sym)
    
    if filtered_count:
        logger.info(f"Filtered out {filtered_count} stablecoin pairs")
    
    deduplicated = []
    
    for symbol_key, candidates in grouped.items():
        if len(candidates) == 1:
            deduplicated.append(candidates[0])
            continue
        
        # Sort by priority rules
        # 1. Oldest listing date (None dates go last)
        # 2. Higher exchange priority (Binance > Bybit)
        # 3. Higher market type priority (Perpetual > Spot)
        
        def sort_key(sym: SymbolInfo):
            # Listing date: oldest first (None = far future)
            # Convert to naive UTC for consistent comparison
            if sym.listing_date is None:
                date_key = datetime.max
            else:
                date_key = to_utc_naive(sym.listing_date)
            
            # Exchange priority: higher is better (negate for descending)
            exchange_key = -EXCHANGE_PRIORITY.get(sym.exchange, 0)
            
            # Market type priority: higher is better (negate for descending)
            market_key = -MARKET_TYPE_PRIORITY.get(sym.market_type, 0)
            
            return (date_key, exchange_key, market_key)
        
        candidates.sort(key=sort_key)
        winner = candidates[0]
        deduplicated.append(winner)
        
        logger.debug(
            f"Dedup {symbol_key}: chose {winner.exchange}/{winner.market_type} "
            f"(listing: {winner.listing_date}) from {len(candidates)} candidates"
        )
    
    logger.info(f"Deduplicated to {len(deduplicated)} unique symbols from {len(symbols)} total")
    return deduplicated
