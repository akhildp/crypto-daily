"""OHLCV data fetching with incremental updates and timing."""

import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from typing import Dict, List, Optional, Tuple

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from crypto_pipeline.config import TIMEFRAMES
from crypto_pipeline.db.connection import get_session
from crypto_pipeline.db.models import CANDLE_MODELS, Symbol
from crypto_pipeline.exchanges.base import OHLCV
from crypto_pipeline.exchanges.binance import BinanceExchange
from crypto_pipeline.exchanges.bybit import BybitExchange
from crypto_pipeline.timing import get_profiler

logger = logging.getLogger(__name__)


class OHLCVFetcher:
    """Fetches OHLCV data with incremental update support."""
    
    def __init__(self):
        self.binance = BinanceExchange()
        self.bybit = BybitExchange()
    
    def fetch_ohlcv_for_symbol(
        self,
        symbol: Symbol,
        timeframe: str,
        since: Optional[datetime] = None,
    ) -> List[OHLCV]:
        """
        Fetch OHLCV data for a single symbol using the correct market type.
        
        Args:
            symbol: Symbol database model
            timeframe: Candle timeframe (1h, 4h, 1d)
            since: Start timestamp (uses config default if not provided)
            
        Returns:
            List of OHLCV candles
        """
        profiler = get_profiler()
        
        # Use config default if not provided
        if since is None:
            since = TIMEFRAMES[timeframe]["start"]
        
        try:
            with profiler.track("ohlcv", f"fetch_{symbol.exchange}_{timeframe}", symbol.symbol):
                # Use the correct exchange and market type
                if symbol.exchange == "binance":
                    candles = self.binance.fetch_all_ohlcv(
                        symbol=symbol.exchange_symbol,
                        timeframe=timeframe,
                        since=since,
                        market_type=symbol.market_type,
                    )
                elif symbol.exchange == "bybit":
                    candles = self.bybit.fetch_all_ohlcv(
                        symbol=symbol.exchange_symbol,
                        timeframe=timeframe,
                        since=since,
                        market_type=symbol.market_type,
                    )
                else:
                    logger.error(f"Unknown exchange: {symbol.exchange}")
                    return []
            
            logger.debug(f"Fetched {len(candles)} {timeframe} candles for {symbol.symbol} ({symbol.market_type})")
            return candles
            
        except Exception as e:
            logger.error(f"Error fetching OHLCV for {symbol.symbol} ({symbol.market_type}): {e}")
            return []
    
    def get_last_timestamp(
        self,
        session: Session,
        symbol: str,
        timeframe: str,
    ) -> Optional[datetime]:
        """
        Get the last candle timestamp for a symbol/timeframe.
        
        Args:
            session: Database session
            symbol: Symbol string (e.g., BTCUSDT)
            timeframe: Candle timeframe
            
        Returns:
            Last timestamp or None if no data
        """
        model = CANDLE_MODELS.get(timeframe)
        if not model:
            return None
        
        result = session.execute(
            select(func.max(model.timestamp)).where(model.symbol == symbol)
        ).scalar()
        
        return result
    
    def fetch_incremental(
        self,
        symbol: Symbol,
        timeframe: str,
        session: Session,
    ) -> List[OHLCV]:
        """
        Fetch only new candles since last stored timestamp.
        
        Args:
            symbol: Symbol database model
            timeframe: Candle timeframe
            session: Database session
            
        Returns:
            List of new OHLCV candles
        """
        profiler = get_profiler()
        
        with profiler.track("database", "get_last_timestamp", f"{symbol.symbol}_{timeframe}"):
            last_ts = self.get_last_timestamp(session, symbol.symbol, timeframe)
        
        if last_ts is None:
            # No data, do full backfill from config start date
            since = TIMEFRAMES[timeframe]["start"]
            logger.debug(f"No data for {symbol.symbol}/{timeframe}, backfilling from {since}")
        else:
            # Fetch from last timestamp (will include overlap, handle in upsert)
            since = last_ts
            logger.debug(f"Incremental fetch for {symbol.symbol}/{timeframe} from {since}")
        
        return self.fetch_ohlcv_for_symbol(symbol, timeframe, since)
    
    def fetch_batch(
        self,
        symbols: List[Symbol],
        timeframe: str,
        mode: str = "incremental",
        max_workers: int = 4,
        since_override: Optional[datetime] = None,
    ) -> Dict[str, List[OHLCV]]:
        """
        Fetch OHLCV data for multiple symbols in parallel.
        
        Args:
            symbols: List of Symbol models
            timeframe: Candle timeframe
            mode: 'backfill' or 'incremental'
            max_workers: Number of parallel workers per exchange
            since_override: Optional override for start date (used by refresh_days)
            
        Returns:
            Dict mapping symbol string to OHLCV list
        """
        profiler = get_profiler()
        results: Dict[str, List[OHLCV]] = {}
        
        # Group symbols by exchange for parallel processing
        by_exchange: Dict[str, List[Symbol]] = {}
        for sym in symbols:
            if sym.exchange not in by_exchange:
                by_exchange[sym.exchange] = []
            by_exchange[sym.exchange].append(sym)
        
        def fetch_for_symbol(symbol: Symbol) -> Tuple[str, List[OHLCV]]:
            with get_session() as session:
                if since_override:
                    # Use override date (for refresh_days feature)
                    candles = self.fetch_ohlcv_for_symbol(symbol, timeframe, since_override)
                elif mode == "backfill":
                    candles = self.fetch_ohlcv_for_symbol(
                        symbol, timeframe, TIMEFRAMES[timeframe]["start"]
                    )
                else:
                    candles = self.fetch_incremental(symbol, timeframe, session)
                return symbol.symbol, candles
        
        # Process each exchange's symbols in parallel
        for exchange_name, exchange_symbols in by_exchange.items():
            logger.info(f"Fetching {len(exchange_symbols)} symbols from {exchange_name}")
            
            with profiler.track("ohlcv", f"parallel_fetch_{exchange_name}", f"{len(exchange_symbols)} symbols"):
                with ThreadPoolExecutor(max_workers=max_workers) as executor:
                    futures = {
                        executor.submit(fetch_for_symbol, sym): sym
                        for sym in exchange_symbols
                    }
                    
                    for future in as_completed(futures):
                        sym = futures[future]
                        try:
                            symbol_key, candles = future.result()
                            results[symbol_key] = candles
                        except Exception as e:
                            logger.error(f"Error fetching {sym.symbol}: {e}")
                            results[sym.symbol] = []
        
        return results
