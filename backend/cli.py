"""
CLI for simulation, internal recovery, drive listing, and tool detection.
Usage:
  python -m backend.cli drives
  python -m backend.cli tools
  python -m backend.cli simulate --flavor NTFS --scenario quick_format
  python -m backend.cli recover --path data/simulated_volumes/vol_xxx/synthetic_image.bin --forensic
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from recovery_engine.carver import FileCarver
from recovery_engine.simulator import FsFlavor, LossScenario, SimulationConfig, VirtualStorageSimulator
from utils.analytics import summarize_recovery
from utils.drives import list_storage_devices
from utils.external_tools import ExternalToolRunner
from utils.logging_setup import setup_logging
from utils.reports import ReportBuilder


def cmd_drives(_: argparse.Namespace) -> int:
    print(json.dumps(list_storage_devices(), indent=2))
    return 0


def cmd_tools(_: argparse.Namespace) -> int:
    r = ExternalToolRunner()
    print(json.dumps({k: v.__dict__ for k, v in r.detect_all().items()}, indent=2))
    print(json.dumps(r.suggest_recuva_cli(), indent=2))
    return 0


def cmd_simulate(args: argparse.Namespace) -> int:
    flavor = FsFlavor.FAT32 if args.flavor.upper() == "FAT32" else FsFlavor.NTFS
    root = (
        Path(args.out)
        if args.out
        else ROOT / "data" / "simulated_volumes" / f"vol_cli_{uuid.uuid4().hex[:8]}"
    )
    root.mkdir(parents=True, exist_ok=True)
    cfg = SimulationConfig(root=root, flavor=flavor)
    sim = VirtualStorageSimulator(cfg)
    m = sim.create_volume(with_samples=not args.no_samples)
    if args.scenario:
        sim.apply_scenario(LossScenario(args.scenario))
    img = sim.build_raw_image_from_workspace()
    print(json.dumps({"volume": str(root), "manifest_paths": len(m.get("paths", [])), "image": str(img)}, indent=2))
    return 0


def cmd_recover(args: argparse.Namespace) -> int:
    log = setup_logging(ROOT / "data" / "logs", "udr-cli")
    src = Path(args.path)
    if not src.exists():
        log.error("Missing path: %s", src)
        return 1
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    if src.is_dir():
        cfg = SimulationConfig(root=src, flavor=FsFlavor.NTFS)
        sim = VirtualStorageSimulator(cfg)
        tmp = ROOT / "data" / "cli_scan_image.bin"
        src = sim.build_raw_image_from_workspace(out_path=tmp)
        log.info("Built directory aggregate image: %s", src)

    started = time.perf_counter()

    def prog(a: int, b: int) -> None:
        if args.verbose and b:
            print(f"\r{a}/{b} bytes", end="", flush=True)

    carver = FileCarver(out, progress_cb=prog if args.verbose else None, forensic_mode=args.forensic)
    res = carver.carve_path(src, read_only=True)
    elapsed = time.perf_counter() - started
    if args.verbose:
        print()
    ser = [
        {
            "path": c.path,
            "ext": c.ext,
            "size": c.size,
            "status": c.status,
            "md5": c.md5,
            "sha256": c.sha256,
        }
        for c in res.carved
    ]
    summary = summarize_recovery(ser, res.bytes_scanned, elapsed)
    print(json.dumps({"carved": ser, "analytics": summary, "errors": res.errors}, indent=2))
    if args.report:
        rb = ReportBuilder(out / "reports")
        rb.build_txt({"carved": ser, "analytics": summary, "source": str(src)})
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description="Universal Data Recovery CLI")
    sub = p.add_subparsers(dest="cmd", required=True)

    p_d = sub.add_parser("drives", help="List volumes")
    p_d.set_defaults(func=cmd_drives)

    p_t = sub.add_parser("tools", help="Detect external tools")
    p_t.set_defaults(func=cmd_tools)

    p_s = sub.add_parser("simulate", help="Create virtual volume")
    p_s.add_argument("--flavor", default="NTFS", choices=["NTFS", "FAT32"])
    p_s.add_argument("--scenario", default=None, choices=[e.value for e in LossScenario])
    p_s.add_argument("--out", default=None)
    p_s.add_argument("--no-samples", action="store_true")
    p_s.set_defaults(func=cmd_simulate)

    p_r = sub.add_parser("recover", help="Run internal carver")
    p_r.add_argument("--path", required=True)
    p_r.add_argument("--output", default=str(ROOT / "data" / "recovered" / "cli"))
    p_r.add_argument("--forensic", action="store_true")
    p_r.add_argument("--verbose", action="store_true")
    p_r.add_argument("--report", action="store_true")
    p_r.set_defaults(func=cmd_recover)

    args = p.parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
