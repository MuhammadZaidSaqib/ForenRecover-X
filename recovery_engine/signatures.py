"""
File signature (magic number) database for carving and forensic identification.
Headers are bytes; footers are optional end markers for bounded extraction.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Tuple


@dataclass(frozen=True)
class SignatureDef:
    """Single file type signature definition."""

    ext: str
    mime_hint: str
    headers: Tuple[bytes, ...]  # any match starts a candidate
    footers: Tuple[bytes, ...] = ()  # optional end markers
    max_scan_bytes: int = 50 * 1024 * 1024  # default cap per carved file
    min_size: int = 16


# Ordered: more specific signatures before generic ones where overlap matters.
FILE_SIGNATURES: List[SignatureDef] = [
    SignatureDef("pdf", "application/pdf", (b"%PDF-",), (b"%%EOF",), max_scan_bytes=256 * 1024 * 1024),
    SignatureDef("png", "image/png", (b"\x89PNG\r\n\x1a\n",), (b"IEND\xaeB`\x82",), max_scan_bytes=100 * 1024 * 1024),
    SignatureDef("jpg", "image/jpeg", (b"\xff\xd8\xff",), (b"\xff\xd9",), max_scan_bytes=50 * 1024 * 1024),
    SignatureDef("gif", "image/gif", (b"GIF87a", b"GIF89a"), max_scan_bytes=20 * 1024 * 1024),
    # Office Open XML shares PK\x03\x04 with ZIP; carver promotes to docx when [Content_Types].xml is present
    SignatureDef("zip", "application/zip", (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08"), max_scan_bytes=512 * 1024 * 1024),
    SignatureDef("rar", "application/x-rar-compressed", (b"Rar!\x1a\x07\x00", b"Rar!\x1a\x07\x01"), max_scan_bytes=512 * 1024 * 1024),
    SignatureDef("7z", "application/x-7z-compressed", (b"7z\xbc\xaf\x27\x1c",), max_scan_bytes=512 * 1024 * 1024),
    # MP4 ftyp boxes detected in carver via _MP4_FTYP (not listed here to avoid false positives)
    SignatureDef("doc", "application/msword", (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1",), max_scan_bytes=50 * 1024 * 1024),
    SignatureDef("exe", "application/x-msdownload", (b"MZ",), max_scan_bytes=200 * 1024 * 1024),
    SignatureDef("elf", "application/x-executable", (b"\x7fELF",), max_scan_bytes=200 * 1024 * 1024),
    SignatureDef("wav", "audio/wav", (b"RIFF",), max_scan_bytes=500 * 1024 * 1024),
    SignatureDef("bmp", "image/bmp", (b"BM",), max_scan_bytes=100 * 1024 * 1024),
    # Web / code (weak headers — use with directory context)
    SignatureDef("html", "text/html", (b"<!DOCTYPE html", b"<!doctype html", b"<html"), max_scan_bytes=5 * 1024 * 1024),
    SignatureDef("xml", "application/xml", (b"<?xml ",), max_scan_bytes=20 * 1024 * 1024),
    # Generic binary carve bucket (no strong header — used for unknown tail recovery)
    SignatureDef("bin", "application/octet-stream", (), max_scan_bytes=10 * 1024 * 1024),
]


def get_signature_for_extension(ext: str) -> List[SignatureDef]:
    """Return all signature definitions matching extension (lowercase, no dot)."""
    e = ext.lower().lstrip(".")
    return [s for s in FILE_SIGNATURES if s.ext == e]


def build_header_index() -> List[Tuple[bytes, SignatureDef]]:
    """Flatten headers with their defs for Boyer-Moore-style scanning."""
    out: List[Tuple[bytes, SignatureDef]] = []
    for sig in FILE_SIGNATURES:
        if not sig.headers:
            continue
        for h in sig.headers:
            if len(h) > 0:
                out.append((h, sig))
    # Longer headers first to prefer specificity
    out.sort(key=lambda x: len(x[0]), reverse=True)
    return out
