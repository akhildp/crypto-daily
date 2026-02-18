# Crypto Exchange Data Pipeline

A Python data pipeline that fetches OHLCV candles from Binance and Bybit (spot + perpetuals), stores in PostgreSQL, and calculates 22 technical indicators.

## Features

- **Multi-exchange support**: Binance and Bybit (spot + perpetual USDT pairs)
- **Smart deduplication**: Unique symbols using oldest listing → Binance → perpetual priority
- **Multiple timeframes**: D1, H4, H1 with configurable historical start dates
- **22 Technical indicators**: EMAs, Bollinger Bands, RSI, Supertrend, TD Sequential, and more
- **Incremental updates**: Only fetches new data after initial backfill
- **Scheduled execution**: Runs every 4 hours via APScheduler
- **PostgreSQL storage**: Efficient upsert operations with proper indexing

## Quick Start

### 1. Setup PostgreSQL

Using Docker (recommended for development):
```bash
docker-compose up -d
```

Or connect to your existing PostgreSQL instance by setting the `DATABASE_URL` environment variable.

### 2. Install Dependencies

```bash
pip install -r requirements.txt
```

### 3. Configure Environment

```bash
cp .env.example .env
# Edit .env with your database credentials
```

### 4. Initialize Database

```bash
python scripts/init_database.py
```

python scripts/run_pipeline.py --symbol BTCUSDT --verbose
```

## Project Structure

```
crypto_pipeline/
├── config.py              # Configuration settings
├── db/
│   ├── models.py          # SQLAlchemy models (symbols, candles, indicators)
│   ├── connection.py      # Database connection pooling
│   └── init_db.py         # Schema initialization
├── exchanges/
│   ├── base.py            # Base exchange interface
│   ├── binance.py         # Binance connector
│   └── bybit.py           # Bybit connector
├── fetchers/
│   ├── symbols.py         # Symbol fetching + deduplication
│   └── ohlcv.py           # OHLCV data fetching
├── indicators/
│   └── calculator.py      # All 22 indicators via pandas_ta
└── pipeline.py            # Main pipeline orchestrator
scripts/
├── init_database.py       # One-time DB setup
└── run_pipeline.py        # Manual/on-demand trigger
```

## Technical Indicators (22 total)

| Category | Indicators |
|----------|------------|
| Trend | EMA 10, 36, 100, 200 |
| Volatility | BB Basis 20, BB Upper 20, BB Lower 20 |
| Momentum | RSI 14 |
| Hybrid | Supertrend (7, 3.0), Supertrend Direction |
| Custom | TD Sequential (clamped -13 to +13) |
| Candle Metrics | Body Range %, Full Range % |
| Distance | % from EMA 10/36/100/200, % from BB Basis |
| Streaks | Streak BB Basis 20, Streak EMA 36/100/200 |

- **candles_d1**: Daily candles with all indicators
- **candles_h4**: 4-hour candles with all indicators
- **candles_h1**: 1-hour candles with all indicators
- **pipeline_runs**: Audit log of pipeline executions

## Configuration

Key settings in `config.py`:

| Setting | Default | Description |
|---------|---------|-------------|
| `HISTORICAL_START_D1` | Jan 1, 2025 | D1 backfill start date |
| `HISTORICAL_START_H4` | Jan 1, 2025 | H4 backfill start date |
| `HISTORICAL_START_H1` | Oct 1, 2025 | H1 backfill start date |
| `SCHEDULER_INTERVAL_HOURS` | 4 | Pipeline run frequency |

## Timing Profiler

The pipeline includes built-in timing profiling to identify bottlenecks:

```bash
# Run with timing summary (default)
python scripts/run_pipeline.py --mode incremental

# Disable timing output
python scripts/run_pipeline.py --no-timing

# Export timing to JSON for analysis
python scripts/run_pipeline.py --timing-json timing_report.json
```

**Sample output:**
```
======================================================================
PIPELINE TIMING SUMMARY
======================================================================

Total Pipeline Time: 45.23s (0.8 min)

----------------------------------------------------------------------
BY COMPONENT:
----------------------------------------------------------------------
Component            Total        Calls    Avg        % of Total
----------------------------------------------------------------------
ohlcv                   32.15s   150       0.214s     71.1%
indicators               8.42s   150       0.056s     18.6%
database                 3.21s   151       0.021s      7.1%
symbols                  1.45s   4         0.363s      3.2%

----------------------------------------------------------------------
TOP 10 SLOWEST INDIVIDUAL OPERATIONS:
----------------------------------------------------------------------
      2.34s  ohlcv.fetch_binance_1d (BTCUSDT)
      1.98s  ohlcv.fetch_binance_1d (ETHUSDT)
      ...
======================================================================
```

## License

MIT
