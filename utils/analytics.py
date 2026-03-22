"""
Recovery analytics: success rates, type distribution, optional success probability estimate.
"""

from __future__ import annotations

from collections import Counter
from typing import Any, Dict, List, Tuple


def summarize_recovery(carved: List[Dict[str, Any]], bytes_scanned: int, elapsed_sec: float) -> Dict[str, Any]:
    """Aggregate stats from a list of carved file dicts (serialized CarvedFile)."""
    total = len(carved)
    if total == 0:
        return {
            "total_recovered": 0,
            "by_status": {},
            "by_extension": {},
            "recovery_rate_percent": 0.0,
            "bytes_scanned": bytes_scanned,
            "elapsed_sec": elapsed_sec,
            "success_probability_estimate": 0.0,
        }

    by_status = Counter(c.get("status", "unknown") for c in carved)
    by_ext = Counter(c.get("ext", "unknown") for c in carved)
    ok = by_status.get("recovered", 0)
    rate = 100.0 * ok / total

    # Heuristic "probability" for future similar scans: blend integrity + footprint
    partial_ratio = by_status.get("partial", 0) / total
    corrupt_ratio = by_status.get("corrupted", 0) / total
    estimate = max(0.0, min(100.0, rate * (1 - 0.5 * partial_ratio - 0.8 * corrupt_ratio)))

    return {
        "total_recovered": total,
        "by_status": dict(by_status),
        "by_extension": dict(by_ext),
        "recovery_rate_percent": round(rate, 2),
        "bytes_scanned": bytes_scanned,
        "sectors_approx": max(1, bytes_scanned // 512),
        "elapsed_sec": round(elapsed_sec, 3),
        "success_probability_estimate": round(estimate, 2),
        "fragmentation_signal": round(100.0 * partial_ratio, 2),
    }


def flag_suspect_files(carved: List[Dict[str, Any]]) -> List[str]:
    """Return paths or notes for likely corrupted / fragmented items."""
    out: List[str] = []
    for c in carved:
        if c.get("status") in ("corrupted", "partial"):
            out.append(f"{c.get('path')} — {c.get('status')}: {c.get('notes', '')}")
    return out
