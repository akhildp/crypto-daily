"""SQLAlchemy models for the crypto pipeline."""

from datetime import datetime
from typing import Optional

from sqlalchemy import (
    BigInteger,
    Column,
    DateTime,
    Float,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Base class for all models."""
    pass


class Symbol(Base):
    """Unique trading symbols after deduplication."""
    
    __tablename__ = "crypto_symbols"
    
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    symbol: Mapped[str] = mapped_column(String(50), unique=True, nullable=False, index=True)
    base_asset: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    quote_asset: Mapped[str] = mapped_column(String(20), nullable=False)
    exchange: Mapped[str] = mapped_column(String(20), nullable=False)  # binance, bybit
    market_type: Mapped[str] = mapped_column(String(20), nullable=False)  # spot, perpetual
    exchange_symbol: Mapped[str] = mapped_column(String(50), nullable=False)  # Original exchange symbol
    listing_date: Mapped[Optional[datetime]] = mapped_column(DateTime(), nullable=True)
    is_active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(), server_default=func.now(), onupdate=func.now())
    
    def __repr__(self) -> str:
        return f"<Symbol {self.symbol} ({self.exchange}/{self.market_type})>"


class CandleMixin:
    """Mixin with common candle columns and all 22 indicators."""
    
    # Primary key columns (defined in each subclass)
    # symbol: str
    # timestamp: datetime
    
    # OHLCV data
    open: Mapped[float] = mapped_column(Float, nullable=False)
    high: Mapped[float] = mapped_column(Float, nullable=False)
    low: Mapped[float] = mapped_column(Float, nullable=False)
    close: Mapped[float] = mapped_column(Float, nullable=False)
    volume: Mapped[float] = mapped_column(Float, nullable=False)
    
    # Trend indicators - EMAs
    ema_10: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    ema_36: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    ema_100: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    ema_200: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    
    # Volatility - Bollinger Bands
    bb_basis_20: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    bb_upper_20: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    bb_lower_20: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    
    # Momentum
    rsi_14: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    
    # Trend + Volatility Hybrid
    supertrend_7_3: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    supertrend_direction: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    
    # DeMark Sequential
    td_seq: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    
    # Candle metrics
    pct_body_range: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    pct_full_range: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    
    # Distance from trend metrics
    pct_from_ema_10: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    pct_from_ema_36: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    pct_from_ema_100: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    pct_from_ema_200: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    pct_from_bb_basis_20: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    
    # Streak indicators
    streak_bb_basis_20: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    streak_ema_36: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    streak_ema_100: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    streak_ema_200: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    
    # Timestamps
    created_at: Mapped[datetime] = mapped_column(DateTime(), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(), server_default=func.now(), onupdate=func.now())


class CandleD1(CandleMixin, Base):
    """Daily candles with indicators."""
    
    __tablename__ = "crypto_candles_d1"
    
    symbol: Mapped[str] = mapped_column(String(50), primary_key=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(), primary_key=True)
    
    __table_args__ = (
        Index("ix_crypto_candles_d1_symbol_timestamp", "symbol", "timestamp"),
    )


class CandleH4(CandleMixin, Base):
    """4-hour candles with indicators."""
    
    __tablename__ = "crypto_candles_h4"
    
    symbol: Mapped[str] = mapped_column(String(50), primary_key=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(), primary_key=True)
    
    __table_args__ = (
        Index("ix_crypto_candles_h4_symbol_timestamp", "symbol", "timestamp"),
    )


class CandleH1(CandleMixin, Base):
    """1-hour candles with indicators."""
    
    __tablename__ = "crypto_candles_h1"
    
    symbol: Mapped[str] = mapped_column(String(50), primary_key=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(), primary_key=True)
    
    __table_args__ = (
        Index("ix_crypto_candles_h1_symbol_timestamp", "symbol", "timestamp"),
    )


class PipelineRun(Base):
    """Audit log for pipeline executions."""
    
    __tablename__ = "crypto_pipeline_runs"
    
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(), nullable=False)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(), nullable=True)
    mode: Mapped[str] = mapped_column(String(20), nullable=False)  # backfill, incremental
    status: Mapped[str] = mapped_column(String(20), nullable=False)  # running, completed, failed
    symbols_processed: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    candles_d1_added: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    candles_h4_added: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    candles_h1_added: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(String(1000), nullable=True)
    
    def __repr__(self) -> str:
        return f"<PipelineRun {self.id} ({self.mode}/{self.status})>"




# Model mapping for dynamic access
CANDLE_MODELS = {
    "1d": CandleD1,
    "4h": CandleH4,
    "1h": CandleH1,
}
