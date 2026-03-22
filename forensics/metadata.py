"""
Read-only metadata extraction for forensic mode (size, timestamps, signature sniff).
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

from recovery_engine.signatures import build_header_index


def _sniff_signature(path: Path, max_read: int = 512) -> Dict[str, Any]:
    """Identify first matching magic signature at the start of the file."""
    with open(path, "rb") as f:
        head = f.read(max_read)
    matches = []
    for header, sig in build_header_index():
        if not header:
            continue
        if head.startswith(header):
            matches.append(
                {
                    "ext": sig.ext,
                    "mime_hint": sig.mime_hint,
                    "offset": 0,
                    "header_hex": header[:16].hex(),
                }
            )
            break
    if not matches and head.startswith(b"PK\x03\x04") and b"[Content_Types].xml" in head[:8192]:
        matches.append(
            {
                "ext": "docx",
                "mime_hint": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                "offset": 0,
                "header_hex": head[:4].hex(),
            }
        )
    return {"signature_hits": matches}


def extract_file_metadata(path: Path, hash_algorithms: Optional[tuple] = None) -> Dict[str, Any]:
    """
    Build a forensic metadata dict without modifying the file.
    Includes MD5/SHA256 of full content when hashes requested.
    """
    path = Path(path)
    hash_algorithms = hash_algorithms or ("md5", "sha256")
    st = path.stat()
    out: Dict[str, Any] = {
        "path": str(path.resolve()),
        "size": st.st_size,
        "mtime_utc": datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).isoformat(),
        "ctime_utc": datetime.fromtimestamp(st.st_ctime, tz=timezone.utc).isoformat(),
        "atime_utc": datetime.fromtimestamp(st.st_atime, tz=timezone.utc).isoformat(),
    }
    sniff = _sniff_signature(path)
    out.update(sniff)

    if hash_algorithms:
        h_md5 = hashlib.md5()
        h_sha = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                h_md5.update(chunk)
                h_sha.update(chunk)
        if "md5" in hash_algorithms:
            out["md5"] = h_md5.hexdigest()
        if "sha256" in hash_algorithms:
            out["sha256"] = h_sha.hexdigest()
    return out
