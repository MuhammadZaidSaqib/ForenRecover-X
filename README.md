# Universal Data Recovery & Forensic Analysis System

Professional-grade **simulation**, **signature-based carving**, **forensic logging**, and **external tool detection** with a **web dashboard** and **CLI**.

## Architecture

| Layer | Location |
|--------|-----------|
| Web UI | `frontend/` (HTML, CSS, JavaScript, Chart.js) |
| API | `backend/main.py` (FastAPI) |
| Recovery engine | `recovery_engine/` (carver, signatures, virtual volume simulator) |
| Forensics | `forensics/` (metadata, integrity chain log) |
| Utilities | `utils/` (drives, external tools, reports, analytics) |

## Prerequisites

- **Python 3.10+** (3.11 recommended)
- **Windows** (paths and Recuva detection target Windows; core carving is cross-platform)
- Optional: [TestDisk / PhotoRec](https://www.cgsecurity.org/wiki/TestDisk_Download) installed under Program Files for hybrid/external probes
- Optional: [Recuva](https://www.ccleaner.com/recuva) — GUI-oriented; the system detects it and documents usage

## Setup

```powershell
cd universal-data-recovery
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Run the web dashboard

**Easiest on Windows (no PowerShell script policy):** double-click **`run_server.bat`** or from cmd:

```bat
cd universal-data-recovery
run_server.bat
```

If **`run_server.ps1` is blocked** (“running scripts is disabled”), use the batch file above, or:

```powershell
powershell -ExecutionPolicy Bypass -File .\run_server.ps1
```

**Manual start:**

```powershell
cd universal-data-recovery
.\.venv\Scripts\Activate.ps1
python -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

**Port already in use (e.g. error 10048):** stop the other server, or use another port:

```powershell
$env:UDR_PORT = "8001"
powershell -ExecutionPolicy Bypass -File .\run_server.ps1
```

`run_server.bat` automatically retries on **8001** if **8000** is busy.

Open **http://127.0.0.1:8000/** (or **:8001** if you switched ports).

- Set the scan target with the **drive dropdown**, **Browse folder…** / **Browse file…** (native Windows dialog via the API), or by typing a path.
- Enter a **file** (raw image, `.bin`, or any blob) or a **folder** (the backend builds a read-only aggregate image for carving).
- Choose **Internal**, **External** (PhotoRec probe), or **Hybrid**.
- Enable **Forensic mode** for SHA-256/MD5 of carved files and an append-only `integrity.jsonl` chain under the job output directory.

Outputs default to `data/recovered/<job_id>/` with subfolders `documents`, `media`, `archives`, `code`, `other`.

## CLI

```powershell
cd universal-data-recovery
python -m backend.cli drives
python -m backend.cli tools
python -m backend.cli simulate --flavor NTFS --scenario quick_format
python -m backend.cli recover --path data\sample_test_data\sample_image.bin --verbose --report --forensic
```

## Sample test data

```powershell
python scripts\generate_sample_data.py
```

This creates `data/sample_test_data/sample_image.bin` plus a small virtual volume tree.

## Data loss simulation (virtual FAT32 / NTFS)

The simulator models **FAT32** and **NTFS** layouts as **directory trees** plus manifests (real volume creation would require administrator tooling). Supported scenarios:

- Normal delete (moved to recycle-style folder)
- Permanent delete
- Quick format (listing removed, optional `slack_and_unallocated.bin`)
- Partial overwrite (XOR fraction of each file)

Use **Create simulated volume** in the UI, then point recovery at **`synthetic_image.bin`** or **`slack_and_unallocated.bin`** after **quick_format**.

## External tools

- **PhotoRec / TestDisk**: auto-detected under `Program Files\TestDisk`. Hybrid mode runs a non-destructive capability probe (`/version`) and records results in the job payload.
- **Recuva**: detection only + README guidance; full recovery remains GUI-driven on Windows.

## Reporting

After a job completes, **Generate report** writes:

- `data/recovered/<job_id>/reports/recovery_report.txt`
- `recovery_report.pdf` if `fpdf2` is installed

### “Not Found” when generating a report (or any API action)

The UI must call the **same FastAPI process** that holds in-memory jobs.

1. **Preferred:** open the dashboard at **`http://127.0.0.1:8001/`** (or whatever port uvicorn uses)—**not** Live Server / another port with a copied `index.html`.
2. Or add **`?api=http://127.0.0.1:8001`** once to the page URL (stored in `sessionStorage` as `udr_api_base`).
3. Or set `<meta name="udr-api-base" content="http://127.0.0.1:8001" />` in `frontend/index.html`.

The bundled script also **auto-probes** `127.0.0.1:8001` and `:8000` if same-origin `/api/health` fails.

## Security & ethics

Use only on **media you own** or are **authorized** to analyze. The tool performs **read-only** reads on the source path; carved output is written to the selected output directory.

## Limitations

- Carving is **heuristic** (headers/footers, ZIP bounds). It does not replace dedicated commercial forensic suites for fragmented or encrypted volumes.
- **RAR** samples are not generated by default (format licensing); ZIP is used for archives.
- **Directory scans** concatenate file bytes into a temporary image — useful for demos, not a substitute for sector imaging.
