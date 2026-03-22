"""
Generate TXT reports; PDF when fpdf2 is available.
PDF uses ASCII-safe JSON only — Helvetica cannot render arbitrary Unicode (paths, mime hints).
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

try:
    from fpdf import FPDF  # type: ignore

    _HAS_FPDF = True
except ImportError:
    _HAS_FPDF = False

_log = logging.getLogger("udr.reports")


def _make_json_safe(obj: Any) -> Any:
    """Recursively replace non-finite floats and unpaired surrogates so JSON + UTF-8 file writes never crash."""
    import math

    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, dict):
        return {str(k): _make_json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_make_json_safe(v) for v in obj]
    if isinstance(obj, str):
        return obj.encode("utf-8", errors="replace").decode("utf-8")
    if isinstance(obj, bytes):
        return obj.decode("utf-8", errors="replace")
    if isinstance(obj, Path):
        return str(obj)
    return obj


class ReportBuilder:
    def __init__(self, out_dir: Path):
        self.out_dir = Path(out_dir)
        self.out_dir.mkdir(parents=True, exist_ok=True)

    def build_txt(self, payload: Dict[str, Any]) -> Path:
        lines: List[str] = []
        lines.append("=" * 72)
        lines.append("Universal Data Recovery & Forensic Analysis — Report")
        lines.append(f"Generated (UTC): {datetime.now(timezone.utc).isoformat()}")
        lines.append("=" * 72)
        import json

        safe_payload = _make_json_safe(payload)
        for k, v in safe_payload.items():
            lines.append(f"\n[{k}]")
            if isinstance(v, (list, dict)):
                # ensure_ascii=True keeps TXT file valid UTF-8 even if paths contained surrogates
                lines.append(
                    json.dumps(
                        v,
                        indent=2,
                        ensure_ascii=True,
                        allow_nan=False,
                        default=str,
                    )
                )
            else:
                lines.append(str(v))
        path = self.out_dir / "recovery_report.txt"
        text = "\n".join(lines)
        path.write_text(text, encoding="utf-8", errors="replace")
        return path

    def build_pdf(self, payload: Dict[str, Any]) -> Optional[Path]:
        """
        Write a PDF summary. Uses ensure_ascii=True so all glyphs are Latin-1 compatible
        with core fonts (avoids crashes on Arabic/Unicode paths).
        """
        if not _HAS_FPDF:
            return None
        import json

        try:
            safe_payload = _make_json_safe(payload)
            pdf = FPDF()
            pdf.set_auto_page_break(auto=True, margin=15)
            pdf.add_page()
            pdf.set_font("Helvetica", size=12)
            pdf.multi_cell(0, 8, "Universal Data Recovery & Forensic Analysis Report")
            pdf.ln(4)
            pdf.set_font("Helvetica", size=10)
            body = json.dumps(
                safe_payload,
                indent=2,
                ensure_ascii=True,
                allow_nan=False,
                default=str,
            )
            chunk_size = 1800
            for i in range(0, len(body), chunk_size):
                chunk = body[i : i + chunk_size]
                pdf.multi_cell(0, 5, chunk)
            out = self.out_dir / "recovery_report.pdf"
            pdf.output(str(out))
            return out
        except Exception as e:
            _log.warning("PDF generation failed: %s", e, exc_info=True)
            return None
