#!/usr/bin/env python3
"""Data doctor script to verify and repair pipeline data."""

import argparse
import logging
import sys
from datetime import datetime, timedelta
from typing import Dict, List, Tuple

# Add parent directory to path
sys.path.insert(0, str(__file__).rsplit("/", 2)[0])

from sqlalchemy import func, text

from crypto_pipeline.config import TIMEFRAMES
from crypto_pipeline.db.connection import get_session
from crypto_pipeline.db.models import CANDLE_MODELS, CandleD1, CandleH4, CandleH1, Symbol
from crypto_pipeline.exchanges.base import utc_now, to_utc_naive
from crypto_pipeline.fetchers.ohlcv import OHLCVFetcher


logger = logging.getLogger(__name__)


class DataDoctor:
    """Diagnoses and repairs pipeline data issues."""
    
    def __init__(self, fix: bool = False):
        self.fix = fix
        self.issues = []
        self.ohlcv_fetcher = OHLCVFetcher()
    
    def run_all_checks(self) -> Dict:
        """Run all diagnostic checks."""
        results = {
            "duplicates": self.check_duplicates(),
            "missing_candles": self.check_missing_candles(),
            "orphan_candles": self.check_orphan_candles(),
            "stale_symbols": self.check_stale_symbols(),
        }
        return results
    
    def check_duplicates(self) -> Dict[str, int]:
        """Check for duplicate candles (same symbol + timestamp)."""
        print("\n=== Checking for Duplicates ===")
        duplicates = {}
        
        with get_session() as session:
            for tf_key, model in CANDLE_MODELS.items():
                # Find duplicates using GROUP BY
                query = text(f"""
                    SELECT symbol, timestamp, COUNT(*) as cnt
                    FROM {model.__tablename__}
                    GROUP BY symbol, timestamp
                    HAVING COUNT(*) > 1
                """)
                result = session.execute(query).fetchall()
                
                if result:
                    duplicates[tf_key] = len(result)
                    print(f"  {tf_key}: {len(result)} duplicate groups found")
                    
                    if self.fix:
                        # Remove duplicates keeping one
                        for row in result:
                            symbol, timestamp, cnt = row
                            # Delete all but one
                            delete_query = text(f"""
                                DELETE FROM {model.__tablename__}
                                WHERE ctid NOT IN (
                                    SELECT MIN(ctid)
                                    FROM {model.__tablename__}
                                    WHERE symbol = :symbol AND timestamp = :ts
                                )
                                AND symbol = :symbol AND timestamp = :ts
                            """)
                            session.execute(delete_query, {"symbol": symbol, "ts": timestamp})
                        session.commit()
                        print(f"    ✓ Fixed {len(result)} duplicate groups")
                else:
                    duplicates[tf_key] = 0
                    print(f"  {tf_key}: No duplicates found ✓")
        
        return duplicates
    
    def check_missing_candles(self) -> Dict[str, List[str]]:
        """Check for symbols with missing candles in expected date ranges."""
        print("\n=== Checking for Missing Candles ===")
        missing = {}
        
        with get_session() as session:
            symbols = session.query(Symbol).filter(Symbol.is_active == True).all()
            
            for tf_key, model in CANDLE_MODELS.items():
                config = TIMEFRAMES[tf_key]
                start_date = config["start"]
                missing_symbols = []
                
                for symbol in symbols:
                    # Get candle count and date range
                    result = session.query(
                        func.count(model.timestamp),
                        func.min(model.timestamp),
                        func.max(model.timestamp)
                    ).filter(model.symbol == symbol.symbol).first()
                    
                    count, min_ts, max_ts = result
                    
                    if count == 0:
                        missing_symbols.append(symbol.symbol)
                        continue
                    
                    # Check for gaps (simplified - just check if we have recent data)
                    if max_ts:
                        max_ts = to_utc_naive(max_ts)
                        expected_max = utc_now() - timedelta(days=2)  # Allow 2 day lag
                        if max_ts < expected_max:
                            missing_symbols.append(f"{symbol.symbol} (last: {max_ts.date()})")
                
                if missing_symbols:
                    missing[tf_key] = missing_symbols[:20]  # Limit to 20 for display
                    total = len(missing_symbols)
                    print(f"  {tf_key}: {total} symbols with missing/stale data")
                    if total <= 5:
                        for s in missing_symbols:
                            print(f"    - {s}")
                    
                    if self.fix and missing_symbols:
                        self._refetch_missing(tf_key, symbols[:5], session)  # Fix first 5
                else:
                    print(f"  {tf_key}: All symbols have data ✓")
        
        return missing
    
    def _refetch_missing(self, timeframe: str, symbols: List[Symbol], session):
        """Re-fetch missing candles for symbols."""
        print(f"    Refetching {len(symbols)} symbols...")
        
        for symbol in symbols:
            try:
                candles = self.ohlcv_fetcher.fetch_ohlcv_for_symbol(
                    symbol, timeframe, TIMEFRAMES[timeframe]["start"]
                )
                if candles:
                    print(f"      ✓ {symbol.symbol}: fetched {len(candles)} candles")
            except Exception as e:
                print(f"      ✗ {symbol.symbol}: {e}")
    
    def check_orphan_candles(self) -> Dict[str, int]:
        """Check for candles with no matching symbol in symbols table."""
        print("\n=== Checking for Orphan Candles ===")
        orphans = {}
        
        with get_session() as session:
            for tf_key, model in CANDLE_MODELS.items():
                # Find candles with symbols not in symbols table
                query = text(f"""
                    SELECT DISTINCT c.symbol
                    FROM {model.__tablename__} c
                    LEFT JOIN symbols s ON c.symbol = s.symbol
                    WHERE s.symbol IS NULL
                """)
                result = session.execute(query).fetchall()
                
                if result:
                    orphan_symbols = [r[0] for r in result]
                    orphans[tf_key] = len(orphan_symbols)
                    print(f"  {tf_key}: {len(orphan_symbols)} orphan symbols found")
                    for sym in orphan_symbols[:5]:
                        print(f"    - {sym}")
                    
                    if self.fix:
                        # Delete orphan candles
                        delete_query = text(f"""
                            DELETE FROM {model.__tablename__}
                            WHERE symbol NOT IN (SELECT symbol FROM symbols)
                        """)
                        session.execute(delete_query)
                        session.commit()
                        print(f"    ✓ Deleted orphan candles")
                else:
                    orphans[tf_key] = 0
                    print(f"  {tf_key}: No orphans found ✓")
        
        return orphans
    
    def check_stale_symbols(self) -> List[str]:
        """Check for symbols that haven't been updated recently."""
        print("\n=== Checking for Stale Symbols ===")
        stale = []
        threshold = utc_now() - timedelta(days=7)
        
        with get_session() as session:
            symbols = session.query(Symbol).filter(Symbol.is_active == True).all()
            
            for symbol in symbols:
                # Check if D1 has recent data
                latest = session.query(func.max(CandleD1.timestamp)).filter(
                    CandleD1.symbol == symbol.symbol
                ).scalar()
                
                if latest:
                    latest = to_utc_naive(latest)
                    if latest < threshold:
                        stale.append(f"{symbol.symbol} (last: {latest.date()})")
                else:
                    stale.append(f"{symbol.symbol} (no data)")
        
        if stale:
            print(f"  Found {len(stale)} stale symbols (no data in last 7 days):")
            for s in stale[:10]:
                print(f"    - {s}")
            if len(stale) > 10:
                print(f"    ... and {len(stale) - 10} more")
        else:
            print("  All symbols have recent data ✓")
        
        return stale
    
    def print_summary(self, results: Dict):
        """Print summary of all checks."""
        print("\n" + "=" * 50)
        print("DOCTOR SUMMARY")
        print("=" * 50)
        
        # Duplicates
        total_dupes = sum(results.get("duplicates", {}).values())
        print(f"Duplicates: {total_dupes} groups")
        
        # Missing
        total_missing = sum(len(v) for v in results.get("missing_candles", {}).values())
        print(f"Missing/Stale Data: {total_missing} symbols")
        
        # Orphans
        total_orphans = sum(results.get("orphan_candles", {}).values())
        print(f"Orphan Candles: {total_orphans} symbols")
        
        # Stale
        total_stale = len(results.get("stale_symbols", []))
        print(f"Stale Symbols: {total_stale}")
        
        if self.fix:
            print("\n✓ Fixes were applied where possible")
        else:
            print("\nRun with --fix to attempt repairs")
        
        print("=" * 50)


def main():
    parser = argparse.ArgumentParser(description="Data doctor - verify and repair pipeline data")
    parser.add_argument(
        "--fix",
        action="store_true",
        help="Attempt to fix issues found (default: just report)",
    )
    parser.add_argument(
        "--check",
        choices=["all", "duplicates", "missing", "orphans", "stale"],
        default="all",
        help="Which check to run (default: all)",
    )
    parser.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="Enable verbose logging",
    )
    
    args = parser.parse_args()
    
    # Setup logging
    log_level = logging.DEBUG if args.verbose else logging.INFO
    logging.basicConfig(
        level=log_level,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )
    logging.getLogger("sqlalchemy").setLevel(logging.WARNING)
    
    print("=" * 50)
    print("DATA DOCTOR")
    print(f"Mode: {'FIX' if args.fix else 'DIAGNOSE ONLY'}")
    print("=" * 50)
    
    doctor = DataDoctor(fix=args.fix)
    
    if args.check == "all":
        results = doctor.run_all_checks()
    elif args.check == "duplicates":
        results = {"duplicates": doctor.check_duplicates()}
    elif args.check == "missing":
        results = {"missing_candles": doctor.check_missing_candles()}
    elif args.check == "orphans":
        results = {"orphan_candles": doctor.check_orphan_candles()}
    elif args.check == "stale":
        results = {"stale_symbols": doctor.check_stale_symbols()}
    
    doctor.print_summary(results)


if __name__ == "__main__":
    main()
