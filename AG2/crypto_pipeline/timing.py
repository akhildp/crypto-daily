"""Timing utilities for profiling pipeline components."""

import logging
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)


@dataclass
class TimingRecord:
    """Individual timing record."""
    component: str
    operation: str
    duration_seconds: float
    timestamp: datetime
    details: Optional[str] = None


@dataclass
class ComponentTiming:
    """Aggregated timing for a component."""
    component: str
    total_seconds: float = 0.0
    call_count: int = 0
    min_seconds: float = float('inf')
    max_seconds: float = 0.0
    
    @property
    def avg_seconds(self) -> float:
        return self.total_seconds / self.call_count if self.call_count > 0 else 0.0


class PipelineProfiler:
    """
    Profiler for tracking pipeline component timings.
    
    Usage:
        profiler = PipelineProfiler()
        
        with profiler.track("symbols", "fetch_binance"):
            # do work
            pass
        
        profiler.print_summary()
    """
    
    _instance: Optional['PipelineProfiler'] = None
    
    def __init__(self):
        self.records: List[TimingRecord] = []
        self.start_time: Optional[datetime] = None
        self.end_time: Optional[datetime] = None
    
    @classmethod
    def get_instance(cls) -> 'PipelineProfiler':
        """Get singleton instance."""
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance
    
    @classmethod
    def reset_instance(cls):
        """Reset singleton instance for new pipeline run."""
        cls._instance = cls()
        return cls._instance
    
    def start_pipeline(self):
        """Mark pipeline start."""
        self.start_time = datetime.now()
        self.records = []
        logger.info(f"Pipeline started at {self.start_time}")
    
    def end_pipeline(self):
        """Mark pipeline end."""
        self.end_time = datetime.now()
        logger.info(f"Pipeline ended at {self.end_time}")
    
    @contextmanager
    def track(self, component: str, operation: str, details: Optional[str] = None):
        """
        Context manager to track timing of an operation.
        
        Args:
            component: Component name (e.g., 'symbols', 'ohlcv', 'indicators')
            operation: Operation name (e.g., 'fetch_binance', 'calculate_ema')
            details: Optional additional details
        """
        start = time.perf_counter()
        timestamp = datetime.now()
        
        try:
            yield
        finally:
            duration = time.perf_counter() - start
            
            record = TimingRecord(
                component=component,
                operation=operation,
                duration_seconds=duration,
                timestamp=timestamp,
                details=details,
            )
            self.records.append(record)
            
            # Log if operation took more than 1 second
            if duration > 1.0:
                logger.debug(f"[TIMING] {component}.{operation}: {duration:.2f}s")
    
    def get_component_summary(self) -> Dict[str, ComponentTiming]:
        """Get aggregated timing by component."""
        summary: Dict[str, ComponentTiming] = {}
        
        for record in self.records:
            if record.component not in summary:
                summary[record.component] = ComponentTiming(component=record.component)
            
            ct = summary[record.component]
            ct.total_seconds += record.duration_seconds
            ct.call_count += 1
            ct.min_seconds = min(ct.min_seconds, record.duration_seconds)
            ct.max_seconds = max(ct.max_seconds, record.duration_seconds)
        
        return summary
    
    def get_operation_summary(self) -> Dict[str, ComponentTiming]:
        """Get aggregated timing by component.operation."""
        summary: Dict[str, ComponentTiming] = {}
        
        for record in self.records:
            key = f"{record.component}.{record.operation}"
            if key not in summary:
                summary[key] = ComponentTiming(component=key)
            
            ct = summary[key]
            ct.total_seconds += record.duration_seconds
            ct.call_count += 1
            ct.min_seconds = min(ct.min_seconds, record.duration_seconds)
            ct.max_seconds = max(ct.max_seconds, record.duration_seconds)
        
        return summary
    
    def get_total_time(self) -> float:
        """Get total pipeline execution time in seconds."""
        if self.start_time and self.end_time:
            return (self.end_time - self.start_time).total_seconds()
        return sum(r.duration_seconds for r in self.records)
    
    def get_summary_report(self) -> str:
        """Generate a formatted summary report."""
        lines = []
        lines.append("\n" + "=" * 70)
        lines.append("PIPELINE TIMING SUMMARY")
        lines.append("=" * 70)
        
        total_time = self.get_total_time()
        lines.append(f"\nTotal Pipeline Time: {total_time:.2f}s ({total_time/60:.1f} min)")
        
        if self.start_time:
            lines.append(f"Started: {self.start_time.strftime('%Y-%m-%d %H:%M:%S')}")
        if self.end_time:
            lines.append(f"Ended: {self.end_time.strftime('%Y-%m-%d %H:%M:%S')}")
        
        # Component summary
        lines.append("\n" + "-" * 70)
        lines.append("BY COMPONENT:")
        lines.append("-" * 70)
        lines.append(f"{'Component':<20} {'Total':<12} {'Calls':<8} {'Avg':<10} {'% of Total':<10}")
        lines.append("-" * 70)
        
        component_summary = self.get_component_summary()
        sorted_components = sorted(
            component_summary.values(),
            key=lambda x: x.total_seconds,
            reverse=True
        )
        
        for ct in sorted_components:
            pct = (ct.total_seconds / total_time * 100) if total_time > 0 else 0
            lines.append(
                f"{ct.component:<20} {ct.total_seconds:>8.2f}s   "
                f"{ct.call_count:<8} {ct.avg_seconds:>6.3f}s   {pct:>6.1f}%"
            )
        
        # Top operations by total time
        lines.append("\n" + "-" * 70)
        lines.append("TOP 15 OPERATIONS BY TOTAL TIME:")
        lines.append("-" * 70)
        lines.append(f"{'Operation':<40} {'Total':<10} {'Calls':<8} {'Avg':<10}")
        lines.append("-" * 70)
        
        op_summary = self.get_operation_summary()
        sorted_ops = sorted(
            op_summary.values(),
            key=lambda x: x.total_seconds,
            reverse=True
        )[:15]
        
        for ct in sorted_ops:
            lines.append(
                f"{ct.component:<40} {ct.total_seconds:>6.2f}s   "
                f"{ct.call_count:<8} {ct.avg_seconds:>6.3f}s"
            )
        
        # Slowest individual operations
        lines.append("\n" + "-" * 70)
        lines.append("TOP 10 SLOWEST INDIVIDUAL OPERATIONS:")
        lines.append("-" * 70)
        
        slowest = sorted(self.records, key=lambda x: x.duration_seconds, reverse=True)[:10]
        for r in slowest:
            detail_str = f" ({r.details})" if r.details else ""
            lines.append(f"  {r.duration_seconds:>8.2f}s  {r.component}.{r.operation}{detail_str}")
        
        lines.append("\n" + "=" * 70)
        
        return "\n".join(lines)
    
    def print_summary(self):
        """Print timing summary to logger and stdout."""
        report = self.get_summary_report()
        print(report)
        logger.info(report)
    
    def to_dict(self) -> dict:
        """Export timing data as dictionary."""
        return {
            "total_seconds": self.get_total_time(),
            "start_time": self.start_time.isoformat() if self.start_time else None,
            "end_time": self.end_time.isoformat() if self.end_time else None,
            "components": {
                k: {
                    "total_seconds": v.total_seconds,
                    "call_count": v.call_count,
                    "avg_seconds": v.avg_seconds,
                    "min_seconds": v.min_seconds if v.min_seconds != float('inf') else None,
                    "max_seconds": v.max_seconds,
                }
                for k, v in self.get_component_summary().items()
            },
            "operations": {
                k: {
                    "total_seconds": v.total_seconds,
                    "call_count": v.call_count,
                    "avg_seconds": v.avg_seconds,
                }
                for k, v in self.get_operation_summary().items()
            },
        }


# Convenience functions for global profiler
def get_profiler() -> PipelineProfiler:
    """Get the global profiler instance."""
    return PipelineProfiler.get_instance()


def reset_profiler() -> PipelineProfiler:
    """Reset and get fresh profiler instance."""
    return PipelineProfiler.reset_instance()


@contextmanager
def track(component: str, operation: str, details: Optional[str] = None):
    """Convenience wrapper for global profiler tracking."""
    with get_profiler().track(component, operation, details):
        yield
