"""
Detect and invoke external recovery tools (Recuva, TestDisk, PhotoRec).
Recuva is primarily GUI; we detect presence and return launch guidance.
PhotoRec/TestDisk support non-interactive batch modes where available.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional


@dataclass
class ToolDetection:
    name: str
    found: bool
    path: Optional[str] = None
    notes: str = ""


@dataclass
class ExternalToolRunner:
    """Resolve tool paths on Windows and common install locations."""

    extra_paths: List[str] = field(default_factory=list)

    def _candidates(self) -> Dict[str, List[str]]:
        pf = os.environ.get("ProgramFiles", r"C:\Program Files")
        pfx86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
        local = os.environ.get("LOCALAPPDATA", "")
        return {
            "photorec": [
                shutil.which("photorec") or "",
                shutil.which("photorec_win") or "",
                os.path.join(pf, "TestDisk", "photorec_win.exe"),
                os.path.join(pfx86, "TestDisk", "photorec_win.exe"),
                os.path.join(pf, "QPhotoRec", "qphotorec_win.exe"),
            ]
            + self.extra_paths,
            "testdisk": [
                shutil.which("testdisk") or "",
                shutil.which("testdisk_win") or "",
                os.path.join(pf, "TestDisk", "testdisk_win.exe"),
                os.path.join(pfx86, "TestDisk", "testdisk_win.exe"),
            ]
            + self.extra_paths,
            "recuva": [
                shutil.which("recuva") or "",
                os.path.join(pfx86, "Recuva", "Recuva.exe"),
                os.path.join(pf, "Recuva", "Recuva.exe"),
            ]
            + self.extra_paths,
        }

    def detect_all(self) -> Dict[str, ToolDetection]:
        c = self._candidates()
        out: Dict[str, ToolDetection] = {}
        for key, paths in c.items():
            found_path = next((p for p in paths if p and Path(p).is_file()), None)
            notes = ""
            if key == "recuva":
                notes = "Recuva is GUI-first; use for interactive recovery or launch manually."
            out[key] = ToolDetection(
                name=key,
                found=bool(found_path),
                path=found_path,
                notes=notes,
            )
        return out

    def run_photorec_brief(
        self,
        work_dir: Path,
        timeout_sec: int = 120,
    ) -> Dict[str, Any]:
        """
        Run PhotoRec in log-only / help mode to verify binary responds.
        Full unattended recovery requires device-specific batch files; we document that in README.
        """
        det = self.detect_all().get("photorec")
        if not det or not det.found or not det.path:
            return {"ok": False, "error": "PhotoRec not found", "detection": None}
        work_dir = Path(work_dir)
        work_dir.mkdir(parents=True, exist_ok=True)
        try:
            # /cmd is advanced; /version often prints help on win builds
            kwargs: Dict[str, Any] = {}
            if os.name == "nt":
                kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            proc = subprocess.run(
                [det.path, "/version"],
                capture_output=True,
                text=True,
                timeout=timeout_sec,
                cwd=str(work_dir),
                **kwargs,
            )
            return {
                "ok": proc.returncode in (0, 1),
                "returncode": proc.returncode,
                "stdout": (proc.stdout or "")[:8000],
                "stderr": (proc.stderr or "")[:8000],
                "path": det.path,
            }
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": "timeout", "path": det.path}
        except OSError as e:
            return {"ok": False, "error": str(e), "path": det.path}

    def suggest_recuva_cli(self) -> Dict[str, str]:
        """Return human-readable integration notes for Recuva."""
        return {
            "recuva": "Install from https://www.ccleaner.com/recuva — run GUI and select drive; "
            "this dashboard records chosen external tool in the session report."
        }
