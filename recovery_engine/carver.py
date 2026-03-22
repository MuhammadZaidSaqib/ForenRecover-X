"""
Low-level file carving: scan raw bytes for magic signatures, reconstruct files.
Supports header/footer bounds and generic binary segments for unknown types.
"""

from __future__ import annotations

import hashlib
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import BinaryIO, Callable, List, Optional, Tuple

from recovery_engine.signatures import FILE_SIGNATURES, SignatureDef, build_header_index


@dataclass
class CarvedFile:
    """One recovered carved artifact."""

    path: str
    ext: str
    size: int
    offset_start: int
    md5: str
    sha256: str
    status: str  # recovered | partial | corrupted
    mime_hint: str
    notes: str = ""


@dataclass
class RecoveryResult:
    """Aggregate result of a carving session."""

    carved: List[CarvedFile] = field(default_factory=list)
    bytes_scanned: int = 0
    sectors_approx: int = 0  # bytes_scanned // 512
    errors: List[str] = field(default_factory=list)
    started_at: str = ""
    finished_at: str = ""
    forensic_log: List[str] = field(default_factory=list)


def _hash_file(path: Path) -> Tuple[str, str]:
    h_md5 = hashlib.md5()
    h_sha = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h_md5.update(chunk)
            h_sha.update(chunk)
    return h_md5.hexdigest(), h_sha.hexdigest()


def _find_subsequence(haystack: bytes, needle: bytes, start: int = 0) -> int:
    """Return index of needle in haystack or -1."""
    if not needle:
        return -1
    return haystack.find(needle, start)


def _find_all(haystack: bytes, needle: bytes) -> List[int]:
    if not needle:
        return []
    out: List[int] = []
    i = 0
    while True:
        j = haystack.find(needle, i)
        if j < 0:
            break
        out.append(j)
        i = j + 1
    return out


# MP4 / ISO BMFF: find 'ftyp' box (size big-endian 4 bytes then 'ftyp')
_MP4_FTYP = re.compile(rb"\x00\x00\x00[\x14-\x40]ftyp[\x20-\x7a]{4}")

_MP4_SIG = SignatureDef("mp4", "video/mp4", (b"",), max_scan_bytes=2 * 1024 * 1024 * 1024)


def _mp4_ftyp_offsets(chunk: bytes, base_offset: int) -> List[Tuple[int, SignatureDef, int]]:
    """Return (absolute_offset, sig, header_len) for ISO BMFF / MP4 starts."""
    out: List[Tuple[int, SignatureDef, int]] = []
    for m in _MP4_FTYP.finditer(chunk):
        rel = m.start() - 4
        if rel >= 0:
            out.append((base_offset + rel, _MP4_SIG, 8))
    return out


class FileCarver:
    """
    Stream-oriented carver: reads path in chunks, emits carved files to output_dir.
    """

    CHUNK_SIZE = 4 * 1024 * 1024
    OVERLAP = 65536  # max header length safety

    def __init__(
        self,
        output_dir: Path,
        progress_cb: Optional[Callable[[int, int], None]] = None,
        forensic_mode: bool = False,
    ):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.progress_cb = progress_cb
        self.forensic_mode = forensic_mode
        self._header_index = build_header_index()

    def carve_path(
        self,
        source_path: Path,
        read_only: bool = True,
    ) -> RecoveryResult:
        """Carve a file or raw image. Opens read-only when read_only=True."""
        result = RecoveryResult(started_at=datetime.now(timezone.utc).isoformat())
        log = result.forensic_log
        source_path = Path(source_path)
        if not source_path.exists():
            result.errors.append(f"Source not found: {source_path}")
            result.finished_at = datetime.now(timezone.utc).isoformat()
            return result

        size = source_path.stat().st_size
        result.bytes_scanned = size
        result.sectors_approx = max(1, size // 512)
        log.append(f"OPEN read_only={read_only} path={source_path} size={size}")

        used_ranges: List[Tuple[int, int]] = []  # merged occupied [start, end)

        def overlaps(a0: int, a1: int, b0: int, b1: int) -> bool:
            return not (a1 <= b0 or b1 <= a0)

        def mark_used(start: int, end: int) -> bool:
            for u0, u1 in used_ranges:
                if overlaps(start, end, u0, u1):
                    return False
            used_ranges.append((start, end))
            used_ranges.sort()
            return True

        subdirs = {
            "documents": self.output_dir / "documents",
            "media": self.output_dir / "media",
            "archives": self.output_dir / "archives",
            "code": self.output_dir / "code",
            "other": self.output_dir / "other",
        }
        for d in subdirs.values():
            d.mkdir(parents=True, exist_ok=True)

        def category_for(ext: str) -> Path:
            e = ext.lower()
            if e in ("txt", "pdf", "doc", "docx", "xml", "html"):
                return subdirs["documents"]
            if e in ("jpg", "png", "gif", "bmp", "mp4", "wav"):
                return subdirs["media"]
            if e in ("zip", "rar", "7z"):
                return subdirs["archives"]
            if e in ("py", "js", "ts", "java", "c", "cpp", "h", "go", "rs"):
                return subdirs["code"]
            return subdirs["other"]

        with open(source_path, "rb") as f:
            offset = 0
            carry = b""

            while True:
                chunk = f.read(self.CHUNK_SIZE)
                if not chunk and not carry:
                    break
                data = carry + chunk
                scan_end = len(data) - self.OVERLAP if len(chunk) == self.CHUNK_SIZE else len(data)
                if scan_end < 0:
                    scan_end = 0

                # Collect candidate starts: (abs_offset, sig, header_len) — longer headers win ties
                candidates: List[Tuple[int, SignatureDef, int]] = []

                scan_slice = data[:scan_end]
                for header, sig in self._header_index:
                    for pos in _find_all(scan_slice, header):
                        abs_off = offset + pos
                        candidates.append((abs_off, sig, len(header)))

                for abs_off, sig, hlen in _mp4_ftyp_offsets(scan_slice, offset):
                    candidates.append((abs_off, sig, hlen))

                candidates.sort(key=lambda x: (x[0], -x[2]))

                for abs_start, sig, _hlen in candidates:
                    rel_start = abs_start - offset
                    if rel_start < 0 or rel_start >= len(data):
                        continue
                    carved = self._extract_from_buffer(
                        data,
                        rel_start,
                        sig,
                        f,
                        offset,
                        size,
                    )
                    if not carved:
                        continue
                    raw_bytes, end_abs, status, notes, out_ext, mime_hint = carved
                    if not mark_used(abs_start, end_abs):
                        continue

                    uid = uuid.uuid4().hex[:12]
                    out_folder = category_for(out_ext)
                    out_name = f"carved_{out_ext}_{uid}.{out_ext}"
                    out_path = out_folder / out_name

                    if self.forensic_mode:
                        log.append(f"WRITE carved bytes={len(raw_bytes)} -> {out_path}")

                    with open(out_path, "wb") as out:
                        out.write(raw_bytes)

                    md5, sha256 = _hash_file(out_path)
                    cf = CarvedFile(
                        path=str(out_path.resolve()),
                        ext=out_ext,
                        size=len(raw_bytes),
                        offset_start=abs_start,
                        md5=md5,
                        sha256=sha256,
                        status=status,
                        mime_hint=mime_hint,
                        notes=notes,
                    )
                    result.carved.append(cf)

                if self.progress_cb and size:
                    self.progress_cb(min(offset + len(chunk), size), size)

                if len(chunk) < self.CHUNK_SIZE:
                    break
                carry = data[scan_end:]
                offset += scan_end

        result.finished_at = datetime.now(timezone.utc).isoformat()
        return result

    def _extract_from_buffer(
        self,
        buffer: bytes,
        rel_start: int,
        sig: SignatureDef,
        file_handle: BinaryIO,
        buffer_base_offset: int,
        total_size: int,
    ) -> Optional[Tuple[bytes, int, str, str, str, str]]:
        """
        Extract one file starting at rel_start in buffer.
        Returns (data, end_absolute_offset_exclusive, status, notes, ext, mime_hint).
        """
        abs_start = buffer_base_offset + rel_start
        max_len = sig.max_scan_bytes
        need_from_file = min(max_len, total_size - abs_start)

        if rel_start + need_from_file <= len(buffer):
            segment = buffer[rel_start : rel_start + need_from_file]
        else:
            file_handle.seek(abs_start)
            segment = file_handle.read(need_from_file)

        min_sz = sig.min_size if sig.headers else 32
        if len(segment) < min_sz:
            return None

        end_rel = len(segment)
        status = "recovered"
        notes = ""
        hdr_skip = 1
        if sig.headers:
            hdr_skip = max(len(h) for h in sig.headers)

        if sig.footers:
            best_end = -1
            for foot in sig.footers:
                idx = segment.find(foot, hdr_skip)
                if idx >= 0:
                    end_candidate = idx + len(foot)
                    if best_end < 0 or end_candidate < best_end:
                        best_end = end_candidate
            if best_end > 0:
                end_rel = min(best_end, end_rel)
            else:
                status = "partial"
                notes = "footer not found; capped at max_scan_bytes"

        # ZIP-family without reliable footer: cap to next PK header or 16 MiB
        if sig.ext == "zip" and not sig.footers:
            cap = 16 * 1024 * 1024
            next_local = segment.find(b"PK\x03\x04", 4)
            if next_local > 0:
                end_rel = min(end_rel, next_local)
            else:
                end_rel = min(end_rel, cap)
                if end_rel < len(segment):
                    status = "partial"
                    notes = (notes + "; zip boundary heuristic").strip("; ")

        ext = sig.ext
        mime = sig.mime_hint
        if segment.startswith(b"PK\x03\x04") and b"[Content_Types].xml" in segment[:8192]:
            ext = "docx"
            mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

        # MP4: no footers in def — cap to max_scan_bytes (often partial without moov)
        if ext == "mp4" and end_rel == len(segment) and len(segment) >= sig.max_scan_bytes:
            status = "partial"
            notes = (notes + "; mp4 size capped").strip("; ")

        raw = segment[:end_rel]
        end_abs = abs_start + len(raw)

        if ext in ("pdf", "png") and len(raw) < 64:
            status = "corrupted"
            notes = (notes + "; unusually small").strip("; ")

        return raw, end_abs, status, notes, ext, mime
