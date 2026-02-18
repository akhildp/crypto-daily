"""Main pipeline orchestrator with timing profiling."""

import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Dict, List, Optional

import pandas as pd
from sqlalchemy.dialects.postgresql import insert

from crypto_pipeline.config import TIMEFRAMES
from crypto_pipeline.db.connection import get_session
from crypto_pipeline.db.models import CANDLE_MODELS, PipelineRun, Symbol
from crypto_pipeline.exchanges.base import to_utc_naive, utc_now
from crypto_pipeline.fetchers.ohlcv import OHLCVFetcher
from crypto_pipeline.fetchers.symbols import SymbolFetcher
from crypto_pipeline.indicators.calculator import IndicatorCalculator
from crypto_pipeline.timing import get_profiler, reset_profiler

logger = logging.getLogger(__name__)


@dataclass
class PipelineResult:
    """Result of a pipeline run (detached from session)."""
    run_id: int
    status: str
    mode: str
    symbols_processed: int
    candles_d1_added: int
    candles_h4_added: int
    candles_h1_added: int
    started_at: datetime
    completed_at: Optional[datetime] = None
    error_message: Optional[str] = None


class CryptoPipeline:
    """
    Main pipeline orchestrator.
    
    Coordinates symbol fetching, OHLCV data retrieval,
    indicator calculation, and database storage.
    Includes timing profiling for all components.
    """
    
    def __init__(self):
        self.symbol_fetcher = SymbolFetcher()
        self.ohlcv_fetcher = OHLCVFetcher()
        self.indicator_calculator = IndicatorCalculator()
    
    def run(
        self,
        mode: str = "incremental",
        symbols_filter: Optional[List[str]] = None,
        timeframes: Optional[List[str]] = None,
        show_timing: bool = True,
        refresh_days: Optional[int] = None,
    ) -> PipelineResult:
        """
        Run the full pipeline.
        
        Args:
            mode: 'backfill' for full historical, 'incremental' for new data only
            symbols_filter: Optional list of symbols to process (e.g., ['BTCUSDT'])
            timeframes: Optional list of timeframes (default: all)
            show_timing: Whether to print timing summary at the end
            refresh_days: If set, delete records from last N days and re-fetch.
                          For incremental mode, auto-computed as max(2, gap) if not specified.
            
        Returns:
            PipelineResult with stats (detached from database session)
        """
        from datetime import timedelta
        
        # Initialize profiler
        profiler = reset_profiler()
        profiler.start_pipeline()
        
        started_at = utc_now()
        run_id = None
        
        # Use all timeframes if not specified
        if timeframes is None:
            timeframes = list(TIMEFRAMES.keys())
        
        try:
            with profiler.track("database", "save_run_record"):
                with get_session() as session:
                    # Create and save initial run record
                    run_record = PipelineRun(
                        started_at=started_at,
                        mode=mode,
                        status="running",
                    )
                    session.add(run_record)
                    session.flush()
                    run_id = run_record.id
            
            # Step 1: Fetch and sync symbols
            logger.info("Step 1: Fetching symbols from exchanges...")
            with profiler.track("symbols", "sync_all"):
                symbols = self._sync_symbols()
            
            # Filter if specified
            if symbols_filter:
                symbols = [s for s in symbols if s.symbol in symbols_filter]
            
            logger.info(f"Processing {len(symbols)} symbols")
            
            # For incremental mode, auto-compute refresh_days if not specified
            # Always delete+refetch at least 2 days to ensure clean data
            if mode == "incremental" and refresh_days is None:
                with profiler.track("database", "compute_refresh_days"):
                    refresh_days = self._get_refresh_days(timeframes, symbols_filter, min_days=2)
                logger.info(f"Auto-computed refresh period: {refresh_days} days")
            
            # Delete recent records before re-fetching
            if refresh_days:
                cutoff_date = utc_now() - timedelta(days=refresh_days)
                logger.info(f"Deleting records from last {refresh_days} days (since {cutoff_date})...")
                with profiler.track("database", "delete_recent_records"):
                    deleted_counts = self._delete_recent_records(timeframes, cutoff_date, symbols_filter)
                logger.info(f"Deleted records: {deleted_counts}")
            
            # Step 2: Process each timeframe
            stats = {
                "symbols_processed": len(symbols),
                "candles_d1_added": 0,
                "candles_h4_added": 0,
                "candles_h1_added": 0,
            }
            
            for timeframe in timeframes:
                logger.info(f"Step 2: Processing timeframe {timeframe}...")
                with profiler.track("timeframe", f"process_{timeframe}"):
                    if refresh_days:
                        cutoff_date = utc_now() - timedelta(days=refresh_days)
                        added = self._process_timeframe(symbols, timeframe, "backfill", since_override=cutoff_date)
                    else:
                        added = self._process_timeframe(symbols, timeframe, mode)
                
                if timeframe == "1d":
                    stats["candles_d1_added"] = added
                elif timeframe == "4h":
                    stats["candles_h4_added"] = added
                elif timeframe == "1h":
                    stats["candles_h1_added"] = added
            
            completed_at = utc_now()
            
            # Update run record
            with profiler.track("database", "update_run_record"):
                with get_session() as session:
                    run_record = session.get(PipelineRun, run_id)
                    run_record.completed_at = completed_at
                    run_record.status = "completed"
                    run_record.symbols_processed = stats["symbols_processed"]
                    run_record.candles_d1_added = stats["candles_d1_added"]
                    run_record.candles_h4_added = stats["candles_h4_added"]
                    run_record.candles_h1_added = stats["candles_h1_added"]
            
            logger.info(f"Pipeline completed: {stats}")
            
            # End profiling and show summary
            profiler.end_pipeline()
            if show_timing:
                profiler.print_summary()
            
            # Return detached result object
            return PipelineResult(
                run_id=run_id,
                status="completed",
                mode=mode,
                symbols_processed=stats["symbols_processed"],
                candles_d1_added=stats["candles_d1_added"],
                candles_h4_added=stats["candles_h4_added"],
                candles_h1_added=stats["candles_h1_added"],
                started_at=started_at,
                completed_at=completed_at,
            )
            
        except Exception as e:
            logger.error(f"Pipeline failed: {e}")
            
            profiler.end_pipeline()
            if show_timing:
                profiler.print_summary()
            
            completed_at = utc_now()
            
            if run_id:
                with get_session() as session:
                    run_record = session.get(PipelineRun, run_id)
                    if run_record:
                        run_record.completed_at = completed_at
                        run_record.status = "failed"
                        run_record.error_message = str(e)[:1000]
            
            raise
    
    def recalc_indicators(
        self,
        symbols_filter: Optional[List[str]] = None,
        timeframes: Optional[List[str]] = None,
        show_timing: bool = True,
    ) -> Dict[str, int]:
        """
        Recalculate indicators on existing DB data without fetching from exchanges.
        
        Args:
            symbols_filter: Optional list of symbols to process
            timeframes: Optional list of timeframes (default: all)
            show_timing: Whether to print timing summary
            
        Returns:
            Dict mapping timeframe to number of rows updated
        """
        from crypto_pipeline.exchanges.base import OHLCV
        
        profiler = reset_profiler()
        profiler.start_pipeline()
        
        if timeframes is None:
            timeframes = list(TIMEFRAMES.keys())
        
        results: Dict[str, int] = {}
        
        # Get symbols from DB
        with get_session() as session:
            query = session.query(Symbol).filter(Symbol.is_active == True)
            if symbols_filter:
                query = query.filter(Symbol.symbol.in_(symbols_filter))
            symbols = query.all()
            session.expunge_all()
        
        logger.info(f"Recalculating indicators for {len(symbols)} symbols across {timeframes}")
        
        for timeframe in timeframes:
            model = CANDLE_MODELS.get(timeframe)
            if not model:
                continue
            
            total_updated = 0
            
            for symbol in symbols:
                # Load ALL candles for this symbol from DB
                with profiler.track("database", f"load_all_{timeframe}", symbol.symbol):
                    with get_session() as session:
                        rows = (
                            session.query(model)
                            .filter(model.symbol == symbol.symbol)
                            .order_by(model.timestamp.asc())
                            .all()
                        )
                        
                        if not rows:
                            continue
                        
                        candles = [
                            OHLCV(
                                timestamp=row.timestamp,
                                open=row.open,
                                high=row.high,
                                low=row.low,
                                close=row.close,
                                volume=row.volume,
                            )
                            for row in rows
                        ]
                
                # Recalculate indicators
                with profiler.track("indicators", "recalculate", symbol.symbol):
                    df = self.indicator_calculator.calculate_all(candles)
                
                if df.empty:
                    continue
                
                df["symbol"] = symbol.symbol
                
                # Upsert all rows back with fresh indicators
                with profiler.track("database", f"upsert_{timeframe}", symbol.symbol):
                    updated = self._upsert_candles(df, model)
                total_updated += updated
                
                logger.debug(f"Recalculated {updated} candles for {symbol.symbol}/{timeframe}")
            
            results[timeframe] = total_updated
            logger.info(f"Timeframe {timeframe}: recalculated {total_updated} candles")
        
        profiler.end_pipeline()
        if show_timing:
            profiler.print_summary()
        
        return results
    
    def _get_refresh_days(
        self,
        timeframes: List[str],
        symbols_filter: Optional[List[str]] = None,
        min_days: int = 2,
    ) -> int:
        """
        Compute how many days to refresh based on the data gap.
        
        Checks the most recent timestamp across all timeframes.
        Returns max(min_days, days_since_last_data + 1).
        
        Args:
            timeframes: List of timeframes to check
            symbols_filter: Optional symbol filter
            min_days: Minimum refresh period (default: 2)
            
        Returns:
            Number of days to refresh
        """
        from datetime import timedelta
        from sqlalchemy import func as sqla_func
        
        latest_timestamp = None
        
        with get_session() as session:
            for timeframe in timeframes:
                model = CANDLE_MODELS.get(timeframe)
                if not model:
                    continue
                
                query = session.query(sqla_func.max(model.timestamp))
                
                if symbols_filter:
                    query = query.filter(model.symbol.in_(symbols_filter))
                
                result = query.scalar()
                
                if result is not None:
                    # Normalize to naive UTC (PostgreSQL may return tz-aware)
                    result = to_utc_naive(result)
                    if latest_timestamp is None or result > latest_timestamp:
                        latest_timestamp = result
        
        if latest_timestamp is None:
            # No data at all — just use min_days
            logger.info(f"No existing data found, using minimum refresh of {min_days} days")
            return min_days
        
        # Calculate gap
        now = utc_now()
        gap = now - latest_timestamp
        gap_days = int(gap.total_seconds() / 86400) + 1  # +1 to include the boundary day
        
        refresh = max(min_days, gap_days)
        logger.info(
            f"Latest data: {latest_timestamp}, gap: {gap_days} days, "
            f"refresh period: {refresh} days"
        )
        return refresh
    
    def _sync_symbols(self) -> List[Symbol]:
        """
        Fetch symbols from exchanges and sync to database.
        
        Returns:
            List of Symbol models
        """
        profiler = get_profiler()
        
        # Fetch and deduplicate
        with profiler.track("symbols", "fetch_from_exchanges"):
            symbol_infos = self.symbol_fetcher.fetch_deduplicated_symbols()
        
        # Get set of current symbols from exchanges
        current_symbols = {info.symbol for info in symbol_infos}
        
        # Upsert to database
        with profiler.track("symbols", "upsert_to_database"):
            with get_session() as session:
                for info in symbol_infos:
                    stmt = insert(Symbol).values(
                        symbol=info.symbol,
                        base_asset=info.base_asset,
                        quote_asset=info.quote_asset,
                        exchange=info.exchange,
                        market_type=info.market_type,
                        exchange_symbol=info.exchange_symbol,
                        listing_date=info.listing_date,
                        is_active=True,
                    ).on_conflict_do_update(
                        index_elements=["symbol"],
                        set_={
                            "exchange": info.exchange,
                            "market_type": info.market_type,
                            "exchange_symbol": info.exchange_symbol,
                            "listing_date": info.listing_date,
                            "is_active": True,
                        },
                    )
                    session.execute(stmt)
                
                # Mark symbols not in current fetch as inactive (delisted)
                inactive_count = session.query(Symbol).filter(
                    Symbol.is_active == True,
                    ~Symbol.symbol.in_(current_symbols)
                ).update({"is_active": False}, synchronize_session=False)
                
                if inactive_count > 0:
                    logger.info(f"Marked {inactive_count} delisted symbols as inactive")
                
                # Return all active symbols
                symbols = session.query(Symbol).filter(Symbol.is_active == True).all()
                # Detach from session
                session.expunge_all()
                return symbols
    
    def _delete_recent_records(
        self,
        timeframes: List[str],
        cutoff_date: datetime,
        symbols_filter: Optional[List[str]] = None,
    ) -> Dict[str, int]:
        """
        Delete records from specified timeframes since cutoff date.
        
        Args:
            timeframes: List of timeframes to delete from
            cutoff_date: Delete records with timestamp >= this date
            symbols_filter: Optional list of symbols to filter by
            
        Returns:
            Dict mapping timeframe to number of deleted records
        """
        deleted_counts = {}
        
        with get_session() as session:
            for timeframe in timeframes:
                model = CANDLE_MODELS.get(timeframe)
                if not model:
                    continue
                
                # Build delete query
                query = session.query(model).filter(model.timestamp >= cutoff_date)
                
                if symbols_filter:
                    query = query.filter(model.symbol.in_(symbols_filter))
                
                count = query.delete(synchronize_session=False)
                deleted_counts[timeframe] = count
                
        return deleted_counts
    
    def _process_timeframe(
        self,
        symbols: List[Symbol],
        timeframe: str,
        mode: str,
        since_override: Optional[datetime] = None,
    ) -> int:
        """
        Process a single timeframe for all symbols.
        
        Args:
            symbols: List of Symbol models
            timeframe: Candle timeframe
            mode: 'backfill' or 'incremental'
            since_override: Optional override for start date (used by refresh_days)
            
        Returns:
            Number of candles added
        """
        profiler = get_profiler()
        total_added = 0
        model = CANDLE_MODELS.get(timeframe)
        
        if not model:
            logger.error(f"Unknown timeframe: {timeframe}")
            return 0
        
        # Lookback needed for indicators (EMA 200 is the longest)
        INDICATOR_LOOKBACK = 250
        
        # Process in batches to manage memory
        batch_size = 50
        total_batches = (len(symbols) + batch_size - 1) // batch_size
        
        for i in range(0, len(symbols), batch_size):
            batch = symbols[i:i + batch_size]
            batch_num = i // batch_size + 1
            logger.info(f"Processing batch {batch_num}/{total_batches}")
            
            # Fetch OHLCV data
            with profiler.track("ohlcv", f"fetch_batch_{timeframe}", f"batch_{batch_num}"):
                ohlcv_data = self.ohlcv_fetcher.fetch_batch(batch, timeframe, mode, since_override=since_override)
            
            # Calculate indicators and save
            for symbol in batch:
                new_candles = ohlcv_data.get(symbol.symbol, [])
                new_candle_count = len(new_candles)
                
                if not new_candles:
                    logger.debug(f"No candles for {symbol.symbol}/{timeframe}")
                    continue
                
                # Load existing candles for lookback when we don't have enough
                # history for indicators (needed for incremental AND refresh modes)
                needs_lookback = new_candle_count < INDICATOR_LOOKBACK
                is_refresh = since_override is not None
                
                if needs_lookback and (mode == "incremental" or is_refresh):
                    with profiler.track("database", f"load_lookback_{timeframe}", symbol.symbol):
                        existing_candles = self._load_existing_candles(
                            symbol.symbol, model, INDICATOR_LOOKBACK
                        )
                    
                    if existing_candles:
                        # Combine: existing + new (avoiding duplicates)
                        combined_candles = self._merge_candles(existing_candles, new_candles)
                        candles_for_indicators = combined_candles
                        logger.debug(
                            f"Combined {len(existing_candles)} existing + {new_candle_count} new = "
                            f"{len(combined_candles)} candles for {symbol.symbol}/{timeframe}"
                        )
                    else:
                        candles_for_indicators = new_candles
                else:
                    candles_for_indicators = new_candles
                
                # Calculate indicators on full dataset
                with profiler.track("indicators", "calculate", symbol.symbol):
                    df = self.indicator_calculator.calculate_all(candles_for_indicators)
                
                if df.empty:
                    continue
                
                # Add symbol column
                df["symbol"] = symbol.symbol
                
                # Only upsert the NEW candles (not lookback data) when lookback was used
                if (mode == "incremental" or is_refresh) and new_candle_count < len(df):
                    # Get timestamps of new candles
                    new_timestamps = {c.timestamp for c in new_candles}
                    df_to_save = df[df["timestamp"].isin(new_timestamps)]
                else:
                    df_to_save = df
                
                # Upsert to database
                with profiler.track("database", f"upsert_{timeframe}", symbol.symbol):
                    added = self._upsert_candles(df_to_save, model)
                total_added += added
        
        logger.info(f"Timeframe {timeframe}: added/updated {total_added} candles")
        return total_added
    
    def _load_existing_candles(self, symbol: str, model, limit: int) -> List:
        """
        Load existing candles from database for indicator lookback.
        
        Args:
            symbol: Symbol string
            model: SQLAlchemy model class
            limit: Number of candles to load
            
        Returns:
            List of OHLCV objects
        """
        from crypto_pipeline.exchanges.base import OHLCV, to_utc_naive
        
        with get_session() as session:
            rows = (
                session.query(model)
                .filter(model.symbol == symbol)
                .order_by(model.timestamp.desc())
                .limit(limit)
                .all()
            )
            
            # Convert to OHLCV objects and reverse to chronological order
            # Ensure timestamps are naive UTC for consistency
            candles = [
                OHLCV(
                    timestamp=to_utc_naive(row.timestamp),
                    open=row.open,
                    high=row.high,
                    low=row.low,
                    close=row.close,
                    volume=row.volume,
                )
                for row in reversed(rows)
            ]
            
            return candles
    
    def _merge_candles(self, existing: List, new: List) -> List:
        """
        Merge existing and new candles, removing duplicates.
        
        Args:
            existing: Existing candles from DB
            new: New candles from API
            
        Returns:
            Combined list in chronological order
        """
        from crypto_pipeline.exchanges.base import to_utc_naive
        
        # Use timestamp as key to avoid duplicates (normalize to naive UTC)
        seen_timestamps = set()
        combined = []
        
        # Add existing first (older)
        for candle in existing:
            ts = to_utc_naive(candle.timestamp)
            if ts not in seen_timestamps:
                seen_timestamps.add(ts)
                combined.append(candle)
        
        # Add new candles (newer, may overlap)
        for candle in new:
            ts = to_utc_naive(candle.timestamp)
            if ts not in seen_timestamps:
                seen_timestamps.add(ts)
                combined.append(candle)
        
        # Sort by timestamp (all should be naive UTC now)
        combined.sort(key=lambda c: to_utc_naive(c.timestamp))
        
        return combined
    
    def _upsert_candles(self, df: pd.DataFrame, model) -> int:
        """
        Save candle data using delete+insert strategy.
        
        Deletes existing rows for the same symbol/timestamps, then inserts fresh.
        This avoids upsert issues and ensures clean data.
        
        Args:
            df: DataFrame with OHLCV + indicators
            model: SQLAlchemy model class
            
        Returns:
            Number of rows inserted
        """
        if df.empty:
            return 0
        
        # Define all columns to insert
        columns = [
            "symbol", "timestamp", "open", "high", "low", "close", "volume",
            "ema_10", "ema_36", "ema_100", "ema_200",
            "bb_basis_20", "bb_upper_20", "bb_lower_20",
            "rsi_14",
            "supertrend_7_3", "supertrend_direction",
            "td_seq",
            "pct_body_range", "pct_full_range",
            "pct_from_ema_10", "pct_from_ema_36", "pct_from_ema_100", "pct_from_ema_200",
            "pct_from_bb_basis_20",
            "streak_bb_basis_20", "streak_ema_36", "streak_ema_100", "streak_ema_200",
        ]
        
        # Filter to only existing columns
        available_columns = [c for c in columns if c in df.columns]
        
        # Convert NaN to None for proper NULL handling
        df_to_insert = df[available_columns].copy()
        df_to_insert = df_to_insert.where(pd.notnull(df_to_insert), None)
        
        records = df_to_insert.to_dict("records")
        
        with get_session() as session:
            # Group by symbol for efficient deletes
            symbols_in_df = df["symbol"].unique()
            timestamps_in_df = df["timestamp"].tolist()
            
            # Delete existing rows for these symbol+timestamp combos
            for sym in symbols_in_df:
                sym_timestamps = df[df["symbol"] == sym]["timestamp"].tolist()
                if sym_timestamps:
                    session.query(model).filter(
                        model.symbol == sym,
                        model.timestamp.in_(sym_timestamps),
                    ).delete(synchronize_session=False)
            
            # Bulk insert fresh records
            session.bulk_insert_mappings(model, records)
        
        return len(records)
