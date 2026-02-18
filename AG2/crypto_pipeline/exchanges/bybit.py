"""Bybit exchange connector."""

import logging
from datetime import datetime
from typing import List, Optional

import ccxt

from crypto_pipeline.exchanges.base import BaseExchange, SymbolInfo, OHLCV

logger = logging.getLogger(__name__)


class BybitExchange(BaseExchange):
    """Bybit exchange connector for spot and perpetual markets."""
    
    exchange_name = "bybit"
    
    def __init__(self):
        super().__init__()
        # Create separate spot exchange instance for spot OHLCV fetching
        self.spot_exchange = ccxt.bybit({
            "enableRateLimit": True,
            "options": {"defaultType": "spot"},
        })
        logger.info("Initialized Bybit spot exchange connector")
    
    def _create_exchange(self) -> ccxt.Exchange:
        """Create Bybit exchange with rate limiting (linear by default)."""
        return ccxt.bybit({
            "enableRateLimit": True,
            "options": {
                "defaultType": "linear",  # Linear perpetuals (USDT-margined)
            },
        })
    
    def fetch_usdt_symbols(self) -> List[SymbolInfo]:
        """Fetch all USDT trading pairs from spot and perpetual markets."""
        symbols = []
        
        # Fetch spot markets
        symbols.extend(self._fetch_spot_symbols())
        
        # Fetch perpetual markets
        symbols.extend(self._fetch_perpetual_symbols())
        
        logger.info(f"Fetched {len(symbols)} USDT symbols from Bybit")
        return symbols
    
    def _fetch_spot_symbols(self) -> List[SymbolInfo]:
        """Fetch spot USDT pairs."""
        symbols = []
        
        try:
            markets = self.spot_exchange.load_markets()
            
            for market_id, market in markets.items():
                if not market.get("active", False):
                    continue
                
                quote = market.get("quote", "")
                if quote != "USDT":
                    continue
                
                base = market.get("base", "")
                if not base:
                    continue
                
                # Bybit doesn't always provide listing date (as naive UTC)
                listing_date = None
                info = market.get("info", {})
                if "launchTime" in info:
                    try:
                        listing_date = datetime.utcfromtimestamp(
                            int(info["launchTime"]) / 1000
                        )
                    except (ValueError, TypeError):
                        pass
                
                symbols.append(SymbolInfo(
                    symbol=self.normalize_symbol(base, quote),
                    base_asset=base,
                    quote_asset=quote,
                    exchange="bybit",
                    market_type="spot",
                    exchange_symbol=market["symbol"],
                    listing_date=listing_date,
                ))
                
        except Exception as e:
            logger.error(f"Error fetching Bybit spot symbols: {e}")
            raise
        
        logger.debug(f"Fetched {len(symbols)} spot USDT pairs from Bybit")
        return symbols
    
    def _fetch_perpetual_symbols(self) -> List[SymbolInfo]:
        """Fetch perpetual USDT pairs (linear contracts)."""
        symbols = []
        
        try:
            # Use the default linear exchange
            markets = self.exchange.load_markets()
            
            for market_id, market in markets.items():
                if not market.get("active", False):
                    continue
                
                # Only linear perpetuals (USDT-margined)
                if market.get("type") != "swap":
                    continue
                
                if not market.get("linear", False):
                    continue
                
                settle = market.get("settle", "")
                if settle != "USDT":
                    continue
                
                base = market.get("base", "")
                if not base:
                    continue
                
                # Get listing date if available (as naive UTC)
                listing_date = None
                info = market.get("info", {})
                if "launchTime" in info:
                    try:
                        listing_date = datetime.utcfromtimestamp(
                            int(info["launchTime"]) / 1000
                        )
                    except (ValueError, TypeError):
                        pass
                
                symbols.append(SymbolInfo(
                    symbol=self.normalize_symbol(base, "USDT"),
                    base_asset=base,
                    quote_asset="USDT",
                    exchange="bybit",
                    market_type="perpetual",
                    exchange_symbol=market["symbol"],
                    listing_date=listing_date,
                ))
                
        except Exception as e:
            logger.error(f"Error fetching Bybit perpetual symbols: {e}")
            raise
        
        logger.debug(f"Fetched {len(symbols)} perpetual USDT pairs from Bybit")
        return symbols
    
    def fetch_ohlcv(
        self,
        symbol: str,
        timeframe: str,
        since: Optional[datetime] = None,
        limit: int = 1000,
        market_type: str = "perpetual",
    ) -> List[OHLCV]:
        """
        Fetch OHLCV candles for a symbol, using the correct exchange type.
        
        Args:
            symbol: Exchange symbol
            timeframe: Candle timeframe (1h, 4h, 1d)
            since: Start timestamp (UTC naive)
            limit: Maximum candles to fetch per request
            market_type: 'spot' or 'perpetual' to determine which exchange to use
            
        Returns:
            List of OHLCV datapoints
        """
        from crypto_pipeline.exchanges.base import to_utc_naive
        
        try:
            # Use the appropriate exchange based on market type
            if market_type == "spot":
                exchange = self.spot_exchange
                # Ensure markets are loaded for spot exchange
                if not exchange.markets:
                    exchange.load_markets()
            else:
                exchange = self.exchange
                # Ensure markets are loaded for perpetual exchange
                if not exchange.markets:
                    exchange.load_markets()
            
            # Check if symbol exists in this market
            if symbol not in exchange.markets:
                logger.warning(f"Symbol {symbol} not found in Bybit {market_type} markets, skipping")
                return []
            
            # Ensure since is naive UTC
            since = to_utc_naive(since)
            since_ms = int(since.timestamp() * 1000) if since else None
            
            raw_candles = exchange.fetch_ohlcv(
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
            logger.error(f"Error fetching OHLCV for {symbol} on Bybit ({market_type}): {e}")
            return []  # Return empty list instead of raising to continue with other symbols
    
    def fetch_all_ohlcv(
        self,
        symbol: str,
        timeframe: str,
        since: datetime,
        until: Optional[datetime] = None,
        market_type: str = "perpetual",
    ) -> List[OHLCV]:
        """
        Fetch all OHLCV candles from 'since' to 'until' with pagination.
        
        Args:
            symbol: Exchange symbol
            timeframe: Candle timeframe
            since: Start timestamp (UTC naive)
            until: End timestamp (UTC naive, default: now)
            market_type: 'spot' or 'perpetual'
            
        Returns:
            List of all OHLCV candles
        """
        from crypto_pipeline.exchanges.base import to_utc_naive, utc_now
        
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
        
        limit = 1000
        
        while current_since < until:
            candles = self.fetch_ohlcv(
                symbol=symbol,
                timeframe=timeframe,
                since=current_since,
                limit=limit,
                market_type=market_type,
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
