"""Configuration settings for the crypto pipeline."""

import os
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Database
# Fallback to postmorty env vars if DATABASE_URL is not set
DB_USER = os.getenv("DB_USER", "postgres")
DB_PASSWORD = os.getenv("DB_PASSWORD", "postgres")
DB_HOST = os.getenv("DB_HOST", "localhost")
DB_PORT = os.getenv("DB_PORT", "5432")
DB_NAME = os.getenv("DB_NAME", "crypto_data")

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    f"postgresql://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}"
)

# Historical data start dates (UTC naive)
HISTORICAL_START_D1 = datetime(2025, 1, 1, 0, 0, 0)
HISTORICAL_START_H4 = datetime(2025, 1, 1, 0, 0, 0)
HISTORICAL_START_H1 = datetime(2025, 10, 1, 0, 0, 0)

# Timeframe configurations
TIMEFRAMES = {
    "1d": {"table": "crypto_candles_d1", "start": HISTORICAL_START_D1},
    "4h": {"table": "crypto_candles_h4", "start": HISTORICAL_START_H4},
    "1h": {"table": "crypto_candles_h1", "start": HISTORICAL_START_H1},
}

# Stablecoin base assets to exclude (these paired with USDT are meaningless)
STABLECOIN_BASES = {
    "USDC", "BUSD", "DAI", "TUSD", "FDUSD", "USDP", "GUSD",
    "USDD", "FRAX", "LUSD", "PYUSD", "CUSD", "SUSD", "EUSD",
    "USDE", "USDJ", "USDK", "USTC", "UST", "USDX",
    "EUR",  "GBP", "AUD", "BRL", "TRY",  # fiat-backed tokens
}

# Logging
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
LOG_FILE = os.getenv("LOG_FILE", "crypto_pipeline.log")

# Exchange priority (higher = preferred)
EXCHANGE_PRIORITY = {
    "binance": 2,
    "bybit": 1,
}

# Market type priority (higher = preferred)
MARKET_TYPE_PRIORITY = {
    "perpetual": 2,
    "spot": 1,
}
