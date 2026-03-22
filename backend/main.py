
from __future__ import annotations

import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

# Project root on path
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fastapi import BackgroundTasks, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from forensics.integrity import IntegrityLog
from forensics.metadata import extract_file_metadata
from recovery_engine.carver import FileCarver
from recovery_engine.simulator import (
    FsFlavor,
    LossScenario,
    SimulationConfig,
    VirtualStorageSimulator,
)
from utils.analytics import flag_suspect_files, summarize_recovery
from utils.drives import list_storage_devices
from utils.external_tools import ExternalToolRunner
from utils.logging_setup import setup_logging
from utils.native_pickers import pick_file, pick_folder
from utils.reports import ReportBuilder

LOG_DIR = ROOT / "data" / "logs"
DATA_DIR = ROOT / "data"
OUTPUT_DIR = ROOT / "data" / "recovered"
SIM_DIR = ROOT / "data" / "simulated_volumes"

logger = setup_logging(LOG_DIR, "udr")
app = FastAPI(title="Universal Data Recovery & Forensic Analysis System", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

_jobs_lock = threading.Lock()
_jobs: Dict[str, Dict[str, Any]] = {}


class SimulateRequest(BaseModel):
    flavor: str = Field("NTFS", description="FAT32 or NTFS")
    scenario: Optional[str] = None
    with_samples: bool = True


class RecoverRequest(BaseModel):
    path: str = Field(..., description="File or directory to scan (file = raw image or blob)")
    forensic: bool = False
    method: str = Field("internal", description="internal | external | hybrid")
    output_subdir: Optional[str] = None


def _job_update(jid: str, **kwargs: Any) -> None:
    with _jobs_lock:
        if jid in _jobs:
            _jobs[jid].update(kwargs)


def _run_carve_job(jid: str, source: Path, forensic: bool, method: str, out_base: Path) -> None:
    started = time.perf_counter()
    integ_path = out_base / "integrity.jsonl"
    integ = IntegrityLog(integ_path) if forensic else None

    _job_update(jid, status="running", progress=0.05, message="Starting internal carve")

    def progress(done: int, total: int) -> None:
        p = 0.05 + 0.85 * (done / max(total, 1))
        _job_update(jid, progress=min(p, 0.95), message=f"Scanned {done}/{total} bytes")

    external_info: Dict[str, Any] = {}
    if method in ("external", "hybrid"):
        runner = ExternalToolRunner()
        external_info["detection"] = {k: v.__dict__ for k, v in runner.detect_all().items()}
        if method == "hybrid" or method == "external":
            external_info["photorec_probe"] = runner.run_photorec_brief(out_base)
        if integ:
            integ.append("external_tool_probe", external_info)

    carver = FileCarver(out_base, progress_cb=progress, forensic_mode=forensic)
    if integ:
        integ.append("carve_start", {"source": str(source.resolve()), "forensic": forensic})

    try:
        result = carver.carve_path(source, read_only=True)
    except OSError as e:
        _job_update(
            jid,
            status="failed",
            progress=1.0,
            message=str(e),
            errors=[str(e)],
        )
        logger.exception("Carve failed")
        return

    elapsed = time.perf_counter() - started
    carved_ser = [
        {
            "path": c.path,
            "ext": c.ext,
            "size": c.size,
            "offset_start": c.offset_start,
            "md5": c.md5,
            "sha256": c.sha256,
            "status": c.status,
            "mime_hint": c.mime_hint,
            "notes": c.notes,
        }
        for c in result.carved
    ]
    analytics = summarize_recovery(carved_ser, result.bytes_scanned, elapsed)
    analytics["suspect_files"] = flag_suspect_files(carved_ser)

    if integ:
        for c in result.carved:
            integ.append(
                "file_recovered",
                {"path": c.path, "sha256": c.sha256, "offset": c.offset_start},
            )
        integ.append("carve_complete", {"count": len(result.carved), "bytes": result.bytes_scanned})

    _job_update(
        jid,
        status="completed",
        progress=1.0,
        message="Done",
        result={
            "carved": carved_ser,
            "errors": result.errors + result.forensic_log,
            "analytics": analytics,
            "external": external_info,
            "started_at": result.started_at,
            "finished_at": result.finished_at,
            "output_dir": str(out_base.resolve()),
        },
    )
    logger.info("Job %s completed: %d files", jid, len(result.carved))


@app.get("/api/health")
def health() -> Dict[str, str]:
    return {"status": "ok", "service": "udr-forensics"}


@app.get("/api/drives")
def api_drives() -> List[Dict[str, Any]]:
    try:
        return list_storage_devices()
    except Exception as e:
        logger.warning("Drive list failed: %s", e)
        raise HTTPException(500, detail=str(e))


@app.post("/api/browse/folder")
def api_browse_folder() -> Dict[str, Any]:
    """
    Opens a native folder dialog on the host running the API.
    Use with localhost so the dialog appears on your PC.
    """
    return pick_folder()


@app.post("/api/browse/file")
def api_browse_file() -> Dict[str, Any]:
    """Native file picker for disk images or any file to carve."""
    return pick_file()


@app.get("/api/tools")
def api_tools() -> Dict[str, Any]:
    runner = ExternalToolRunner()
    det = {k: v.__dict__ for k, v in runner.detect_all().items()}
    return {"tools": det, "recuva_notes": runner.suggest_recuva_cli()}


@app.post("/api/simulate")
def api_simulate(body: SimulateRequest) -> Dict[str, Any]:
    flavor = FsFlavor.FAT32 if body.flavor.upper() == "FAT32" else FsFlavor.NTFS
    vol_id = uuid.uuid4().hex[:10]
    root = SIM_DIR / f"vol_{vol_id}"
    cfg = SimulationConfig(root=root, flavor=flavor)
    sim = VirtualStorageSimulator(cfg)
    manifest = sim.create_volume(with_samples=body.with_samples)
    scenario_report = None
    if body.scenario:
        try:
            scen = LossScenario(body.scenario)
        except ValueError:
            raise HTTPException(400, detail=f"Unknown scenario: {body.scenario}")
        scenario_report = sim.apply_scenario(scen)
    raw_img = sim.build_raw_image_from_workspace()
    return {
        "volume_path": str(root.resolve()),
        "manifest": manifest,
        "scenario_report": scenario_report,
        "synthetic_image": str(raw_img.resolve()),
    }


@app.post("/api/recover")
def api_recover(body: RecoverRequest, background_tasks: BackgroundTasks) -> Dict[str, Any]:
    source = Path(body.path)
    if not source.exists():
        raise HTTPException(400, detail=f"Path does not exist: {body.path}")

    # If directory: concatenate a temporary image for demo carving (read-only aggregate)
    if source.is_dir():
        tmp_img = DATA_DIR / f"scan_{uuid.uuid4().hex[:8]}.bin"
        cfg = SimulationConfig(root=source, flavor=FsFlavor.NTFS)
        sim = VirtualStorageSimulator(cfg)
        sim.build_raw_image_from_workspace(out_path=tmp_img)
        source = tmp_img

    jid = uuid.uuid4().hex
    sub = body.output_subdir or jid
    out_base = OUTPUT_DIR / sub
    out_base.mkdir(parents=True, exist_ok=True)

    with _jobs_lock:
        _jobs[jid] = {
            "id": jid,
            "status": "queued",
            "progress": 0.0,
            "message": "Queued",
            "result": None,
            "errors": [],
        }

    t = threading.Thread(
        target=_run_carve_job,
        args=(jid, source, body.forensic, body.method, out_base),
        daemon=True,
    )
    t.start()
    return {"job_id": jid, "output_dir": str(out_base.resolve())}


@app.get("/api/jobs/{job_id}")
def api_job(job_id: str) -> Dict[str, Any]:
    with _jobs_lock:
        j = _jobs.get(job_id)
    if not j:
        raise HTTPException(404, detail="Job not found")
    return j


class ReportRequest(BaseModel):
    job_id: str


@app.post("/api/report")
@app.post("/api/report/")
def api_report(body: ReportRequest) -> Dict[str, str]:
    try:
        with _jobs_lock:
            j = _jobs.get(body.job_id)
        if not j or not j.get("result"):
            raise HTTPException(404, detail="Job not ready or not found")
        result = j["result"]
        out_base = result.get("output_dir")
        if out_base:
            rep_dir = Path(out_base) / "reports"
        else:
            rep_dir = OUTPUT_DIR / body.job_id / "reports"
        builder = ReportBuilder(rep_dir)
        payload = {
            "job": {k: v for k, v in j.items() if k != "result"},
            "result": result,
        }
        try:
            txt_path = builder.build_txt(payload)
        except OSError as e:
            logger.exception("TXT report failed")
            raise HTTPException(500, detail=f"Could not write TXT report: {e}") from e

        pdf_path: Optional[Path] = None
        try:
            pdf_path = builder.build_pdf(payload)
        except Exception as e:
            logger.warning("PDF report skipped after error: %s", e)

        return {
            "txt": str(txt_path.resolve()),
            "pdf": str(pdf_path.resolve()) if pdf_path else "",
            "pdf_note": "" if pdf_path else "PDF skipped (see logs or install fpdf2)",
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Report API failed")
        raise HTTPException(500, detail=f"Report failed: {e}") from e


@app.get("/api/forensics/metadata")
def api_metadata(path: str) -> Dict[str, Any]:
    p = Path(path)
    if not p.is_file():
        raise HTTPException(400, detail="File required")
    return extract_file_metadata(p)


# Static frontend
FRONTEND_DIR = ROOT / "frontend"
if FRONTEND_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


@app.get("/")
def index() -> FileResponse:
    index_path = FRONTEND_DIR / "index.html"
    if not index_path.is_file():
        return FileResponse(str(ROOT / "README.md"))
    return FileResponse(str(index_path))
