"""
Virtual storage simulation for FAT32- and NTFS-style layouts (folder-based).
Generates sample files and applies delete / format / overwrite scenarios.

Real FAT32/NTFS volume creation requires OS-level privileges; this module
models behavior using a workspace directory plus metadata manifests so the
recovery engine can exercise carving on synthetic "slack" and raw dumps.
"""

from __future__ import annotations

import json
import os
import random
import shutil
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional


class FsFlavor(str, Enum):
    FAT32 = "FAT32"
    NTFS = "NTFS"


class LossScenario(str, Enum):
    NORMAL_DELETE = "normal_delete"  # move to $RECYCLE-style hidden store
    PERMANENT_DELETE = "permanent_delete"
    QUICK_FORMAT = "quick_format"  # remove directory listing; optional raw image kept
    PARTIAL_OVERWRITE = "partial_overwrite"


@dataclass
class SimulationConfig:
    root: Path
    flavor: FsFlavor = FsFlavor.NTFS
    scenario: Optional[LossScenario] = None
    overwrite_fraction: float = 0.15  # fraction of file to overwrite from start


class VirtualStorageSimulator:
    """Create and mutate a virtual volume directory."""

    MANIFEST = "volume_manifest.json"
    RAW_DUMP = "slack_and_unallocated.bin"

    def __init__(self, config: SimulationConfig):
        self.config = config
        self.root = Path(config.root)
        self.files_root = self.root / ("FAT32_ROOT" if config.flavor == FsFlavor.FAT32 else "NTFS_ROOT")
        self.recycle = self.root / ("RECYCLED" if config.flavor == FsFlavor.FAT32 else "$RECYCLE.BIN")

    def create_volume(self, with_samples: bool = True) -> Dict[str, Any]:
        """Initialize directory tree and optional sample files."""
        self.root.mkdir(parents=True, exist_ok=True)
        self.files_root.mkdir(parents=True, exist_ok=True)
        manifest: Dict[str, Any] = {
            "flavor": self.config.flavor.value,
            "created_utc": datetime.now(timezone.utc).isoformat(),
            "paths": [],
        }
        if with_samples:
            self._write_samples(self.files_root, manifest)
        (self.root / self.MANIFEST).write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        return manifest

    def _write_samples(self, base: Path, manifest: Dict[str, Any]) -> None:
        """Create representative documents, media placeholders, archives, code."""
        docs = base / "Documents"
        media = base / "Media"
        arch = base / "Archives"
        code = base / "Code"
        for d in (docs, media, arch, code):
            d.mkdir(parents=True, exist_ok=True)

        (docs / "readme.txt").write_text(
            "Universal Data Recovery — sample text document.\nLine 2\n", encoding="utf-8"
        )
        (docs / "notes.txt").write_text("Timestamps and metadata are logged in forensic mode.\n", encoding="utf-8")
        # Minimal PDF (valid structure for carving tests)
        pdf_bytes = (
            b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF"
        )
        (docs / "report.pdf").write_bytes(pdf_bytes)
        # DOCX is ZIP — create minimal zip with content types
        docx_path = docs / "memo.docx"
        with zipfile.ZipFile(docx_path, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types></Types>')
            z.writestr("word/document.xml", "<w:document></w:document>")

        # PNG 1x1
        png_1x1 = bytes.fromhex(
            "89504e470d0a1a0a0000000d49484452000100000108060000001f15c489"
            "0000000a49444154789c63000100000500001d0a2db40000000049454e44ae426082"
        )
        (media / "photo.png").write_bytes(png_1x1)
        # JPEG minimal SOI...EOI
        jpg = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xd9"
        (media / "thumb.jpg").write_bytes(jpg)
        # Fake MP4 ftyp header + padding (carver looks for ftyp box)
        mp4_head = b"\x00\x00\x00\x20ftypisom\x00\x00\x02\x00isomiso2mp41" + b"\x00" * 512
        (media / "clip.mp4").write_bytes(mp4_head)

        zip_path = arch / "bundle.zip"
        with zipfile.ZipFile(zip_path, "w") as z:
            z.writestr("inside.txt", "archived text")

        # Minimal RAR5 header stub for signature / carving drills (not a full archive)
        (arch / "stub.rar").write_bytes(b"Rar!\x1a\x07\x00" + b"\x00" * 128)

        (code / "app.py").write_text(
            'def main():\n    print("recovery")\n\nif __name__ == "__main__":\n    main()\n',
            encoding="utf-8",
        )
        (code / "utils.js").write_text("export const x = 1;\n", encoding="utf-8")

        for p in base.rglob("*"):
            if p.is_file():
                st = p.stat()
                manifest["paths"].append(
                    {
                        "rel": str(p.relative_to(self.root)).replace("\\", "/"),
                        "size": st.st_size,
                    }
                )

    def apply_scenario(self, scenario: LossScenario) -> Dict[str, Any]:
        """Apply a data-loss scenario to the virtual volume."""
        report: Dict[str, Any] = {"scenario": scenario.value, "actions": []}
        files = [p for p in self.files_root.rglob("*") if p.is_file()]

        if scenario == LossScenario.NORMAL_DELETE:
            self.recycle.mkdir(parents=True, exist_ok=True)
            for p in files:
                dest = self.recycle / p.name
                shutil.move(str(p), str(dest))
                report["actions"].append({"moved": str(p), "to": str(dest)})

        elif scenario == LossScenario.PERMANENT_DELETE:
            for p in files:
                p.unlink()
                report["actions"].append({"deleted": str(p)})

        elif scenario == LossScenario.QUICK_FORMAT:
            # Remove visible tree but keep a concatenated "slack" dump for carving practice
            dump_parts: List[bytes] = []
            for p in sorted(files, key=lambda x: str(x)):
                try:
                    dump_parts.append(p.read_bytes())
                    dump_parts.append(os.urandom(64))  # slack between clusters
                except OSError:
                    pass
            for p in files:
                try:
                    p.unlink()
                except FileNotFoundError:
                    pass
            for d in sorted({p.parent for p in files}, key=lambda x: len(str(x)), reverse=True):
                try:
                    if d.exists() and d != self.files_root:
                        d.rmdir()
                except OSError:
                    pass
            slack_path = self.root / self.RAW_DUMP
            slack_path.write_bytes(b"".join(dump_parts))
            report["actions"].append({"quick_format": True, "slack_dump": str(slack_path)})

        elif scenario == LossScenario.PARTIAL_OVERWRITE:
            frac = self.config.overwrite_fraction
            for p in files:
                data = bytearray(p.read_bytes())
                n = max(1, int(len(data) * frac))
                for i in range(n):
                    data[i] ^= random.randint(1, 255)
                p.write_bytes(data)
                report["actions"].append({"partial_overwrite": str(p), "bytes": n})

        report["applied_utc"] = datetime.now(timezone.utc).isoformat()
        (self.root / "last_simulation.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        return report

    def build_raw_image_from_workspace(self, out_path: Optional[Path] = None) -> Path:
        """
        Concatenate all regular files under root into a single binary blob
        (simulates imaging unallocated clusters + file slack).
        """
        out = Path(out_path or (self.root / "synthetic_image.bin"))
        chunks: List[bytes] = []
        for p in sorted(self.root.rglob("*")):
            if p.is_file() and p.name not in (self.MANIFEST, "last_simulation.json"):
                try:
                    chunks.append(p.read_bytes())
                    chunks.append(b"\x00" * 512)
                except OSError:
                    pass
        out.write_bytes(b"".join(chunks))
        return out
