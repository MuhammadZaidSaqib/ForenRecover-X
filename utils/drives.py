"""
Enumerate fixed and removable storage (Windows-focused with psutil fallback).
"""

from __future__ import annotations

import string
from pathlib import Path
from typing import Any, Dict, List

try:
    import psutil  # type: ignore
except ImportError:
    psutil = None


def list_storage_devices() -> List[Dict[str, Any]]:
    """
    Return connected volumes: letter, mountpoint, label, fstype, opts.
    On Windows includes drive letters; on Unix, mount points.
    """
    out: List[Dict[str, Any]] = []
    if psutil:
        for p in psutil.disk_partitions(all=True):
            try:
                usage = psutil.disk_usage(p.mountpoint)
                total = usage.total
                free = usage.free
            except OSError:
                total = free = 0
            out.append(
                {
                    "device": p.device,
                    "mountpoint": p.mountpoint,
                    "fstype": p.fstype or "unknown",
                    "opts": p.opts or "",
                    "total_bytes": total,
                    "free_bytes": free,
                }
            )
        return out

    # Minimal fallback: Windows drive letters
    for letter in string.ascii_uppercase:
        root = f"{letter}:\\"
        if Path(root).exists():
            out.append(
                {
                    "device": root,
                    "mountpoint": root,
                    "fstype": "unknown",
                    "opts": "",
                    "total_bytes": 0,
                    "free_bytes": 0,
                }
            )
    return out
