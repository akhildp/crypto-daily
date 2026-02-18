"""Base exchange interface."""

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import List, Optional

import ccxt

logger = logging.getLogger(__name__)


@dataclass
class SymbolInfo:
    """Information about a trading symbol."""
    symbol: str  # Normalized symbol (e.g., BTCUSDT)
    base_asset: str
    quote_asset: str
    exchange: str
    market_type: str  # spot, perpetual
    exchange_symbol: str  # Original symbol on exchange
    listing_date: Optional[datetime] = None  # UTC naive datetime


@dataclass
class OHLCV:
    """OHLCV candle data."""
    timestamp: datetime  # UTC naive datetime
    open: float
    high: float
    low: float
    close: float
    volume: float


def to_utc_naive(dt: Optional[datetime]) -> Optional[datetime]:
    """Convert any datetime to UTC naive datetime."""
    if dt is None:
        return None
    if dt.tzinfo is not None:
        # Convert to UTC then strip timezone
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def utc_now() -> datetime:
    """Get current UTC time as naive datetime."""
    return datetime.utcnow()


class BaseExchange(ABC):
    """Base class for exchange connectors."""
    
    exchange_name: str = ""
    
    def __init__(self):
        self.exchange: ccxt.Exchange = self._create_exchange()
        logger.info(f"Initialized {self.exchange_name} exchange connector")
    
    @abstractmethod
    def _create_exchange(self) -> ccxt.Exchange:
        """Create and configure the ccxt exchange instance."""
        pass
    
    @abstractmethod
    def fetch_usdt_symbols(self) -> List[SymbolInfo]:
        """Fetch all USDT trading pairs (spot + perpetual)."""
        pass
    
    def fetch_ohlcv(
        self,
        symbol: str,
        timeframe: str,
        since: Optional[datetime] = None,
        limit: int = 1000,
    ) -> List[OHLCV]:
        """
        Fetch OHLCV candles for a symbol.
        
        Args:
            symbol: Exchange symbol (e.g., BTC/USDT or BTC/USDT:USDT)
            timeframe: Candle timeframe (1h, 4h, 1d)
            since: Start timestamp (UTC naive)
            limit: Maximum candles to fetch per request
            
        Returns:
            List of OHLCV datapoints
        """
        try:
            # Ensure since is naive UTC
            since = to_utc_naive(since)
            since_ms = int(since.timestamp() * 1000) if since else None
            
            raw_candles = self.exchange.fetch_ohlcv(
                symbol=symbol,
                timeframe=timeframe,
                since=since_ms,
                limit=limit,
            )
            
            candles = []
            for candle in raw_candles:
                # Convert ms timestamp to naive UTC datetime
                candles.append(OHLCV(
                    timestamp=datetime.utcfromtimestamp(candle[0] / 1000),
                    open=float(candle[1]),
                    high=float(candle[2]),
                    low=float(candle[3]),
                    close=float(candle[4]),
                    volume=float(candle[5]),
                ))
            
            return candles
            
        except Exception as e:
            logger.error(f"Error fetching OHLCV for {symbol} on {self.exchange_name}: {e}")
            raise
    
    def fetch_all_ohlcv(
        self,
        symbol: str,
        timeframe: str,
        since: datetime,
        until: Optional[datetime] = None,
    ) -> List[OHLCV]:
        """
        Fetch all OHLCV candles from 'since' to 'until' with pagination.
        
        Args:
            symbol: Exchange symbol
            timeframe: Candle timeframe
            since: Start timestamp (UTC naive)
            until: End timestamp (UTC naive, default: now)
            
        Returns:
            List of all OHLCV candles
        """
        all_candles = []
        
        # Ensure all datetimes are naive UTC
        current_since = to_utc_naive(since)
        until = to_utc_naive(until) if until else utc_now()
        
        # Timeframe to milliseconds mapping
        tf_ms = {
            "1h": 60 * 60 * 1000,
            "4h": 4 * 60 * 60 * 1000,
            "1d": 24 * 60 * 60 * 1000,
        }
        
        limit = 1000  # Most exchanges allow up to 1000 candles per request
        
        while current_since < until:
            candles = self.fetch_ohlcv(
                symbol=symbol,
                timeframe=timeframe,
                since=current_since,
                limit=limit,
            )
            
            if not candles:
                break
                
            all_candles.extend(candles)
            
            # Move to next batch
            last_timestamp = candles[-1].timestamp
            next_since = datetime.utcfromtimestamp(
                last_timestamp.timestamp() + tf_ms.get(timeframe, tf_ms["1h"]) / 1000
            )
            
            if next_since <= current_since:
                break
                
            current_since = next_since
            
            # Small progress log
            if len(all_candles) % 5000 == 0:
                logger.debug(f"Fetched {len(all_candles)} candles for {symbol}")
        
        return all_candles
    
    def normalize_symbol(self, base: str, quote: str) -> str:
        """Normalize symbol to standard format (e.g., BTCUSDT)."""
        return f"{base.upper()}{quote.upper()}"
