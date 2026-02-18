#!/usr/bin/env python3
"""Run the pipeline manually (on-demand or backfill)."""

import argparse
import json
import logging
import sys

# Add parent directory to path
sys.path.insert(0, str(__file__).rsplit("/", 2)[0])

from crypto_pipeline.pipeline import CryptoPipeline
from crypto_pipeline.timing import get_profiler


def main():
    parser = argparse.ArgumentParser(description="Run the crypto data pipeline")
    parser.add_argument(
        "--mode",
        choices=["backfill", "incremental"],
        default="incremental",
        help="Run mode: 'backfill' for full historical, 'incremental' for new data only",
    )
    parser.add_argument(
        "--symbol",
        type=str,
        default=None,
        help="Optional: process only a specific symbol (e.g., BTCUSDT)",
    )
    
    # Timeframe flags
    parser.add_argument(
        "--d1",
        action="store_true",
        help="Process daily (D1) timeframe",
    )
    parser.add_argument(
        "--h4",
        action="store_true",
        help="Process 4-hour (H4) timeframe",
    )
    parser.add_argument(
        "--h1",
        action="store_true",
        help="Process 1-hour (H1) timeframe",
    )
    
    # Refresh days flag
    parser.add_argument(
        "--refresh-days",
        type=int,
        default=None,
        help="Delete and re-fetch data from the last N days (e.g., --refresh-days 5)",
    )
    
    parser.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="Enable verbose logging",
    )
    parser.add_argument(
        "--recalc-indicators",
        action="store_true",
        help="Recalculate indicators on existing DB data (no exchange API calls)",
    )
    parser.add_argument(
        "--no-timing",
        action="store_true",
        help="Disable timing summary output",
    )
    parser.add_argument(
        "--timing-json",
        type=str,
        default=None,
        help="Export timing data to JSON file",
    )
    
    args = parser.parse_args()
    
    # Setup logging
    log_level = logging.DEBUG if args.verbose else logging.INFO
    logging.basicConfig(
        level=log_level,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )
    
    # Reduce noise from some libraries
    logging.getLogger("ccxt").setLevel(logging.WARNING)
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    
    # Parse filters
    symbols_filter = [args.symbol] if args.symbol else None
    
    # Build timeframe list from flags
    timeframes = []
    if args.d1:
        timeframes.append("1d")
    if args.h4:
        timeframes.append("4h")
    if args.h1:
        timeframes.append("1h")
    
    # If no timeframe flags specified, process all
    if not timeframes:
        timeframes = None  # None means all timeframes
    
    print(f"Running crypto pipeline in '{args.mode}' mode...")
    if symbols_filter:
        print(f"Filtering to symbol: {symbols_filter}")
    if timeframes:
        print(f"Processing timeframes: {timeframes}")
    else:
        print("Processing all timeframes: D1, H4, H1")
    if args.refresh_days:
        print(f"Refreshing last {args.refresh_days} days (delete + re-fetch)")
    
    pipeline = CryptoPipeline()
    
    # Recalculate indicators mode (no API calls)
    if args.recalc_indicators:
        print("Recalculating indicators on existing DB data (no exchange API calls)...")
        results = pipeline.recalc_indicators(
            symbols_filter=symbols_filter,
            timeframes=timeframes,
            show_timing=not args.no_timing,
        )
        print(f"\nRecalculation completed!")
        for tf, count in results.items():
            print(f"  {tf}: {count} candles updated")
    else:
        # Normal pipeline run
        result = pipeline.run(
            mode=args.mode,
            symbols_filter=symbols_filter,
            timeframes=timeframes,
            show_timing=not args.no_timing,
            refresh_days=args.refresh_days,
        )
        
        print(f"\nPipeline completed!")
        print(f"  Status: {result.status}")
        print(f"  Symbols processed: {result.symbols_processed}")
        print(f"  D1 candles added: {result.candles_d1_added}")
        print(f"  H4 candles added: {result.candles_h4_added}")
        print(f"  H1 candles added: {result.candles_h1_added}")
    
    # Export timing to JSON if requested
    if args.timing_json:
        profiler = get_profiler()
        timing_data = profiler.to_dict()
        with open(args.timing_json, "w") as f:
            json.dump(timing_data, f, indent=2, default=str)
        print(f"\nTiming data exported to: {args.timing_json}")


if __name__ == "__main__":
    main()
