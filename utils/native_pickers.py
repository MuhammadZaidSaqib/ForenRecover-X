"""
Open native OS folder/file pickers on the machine running the API (localhost use).
Windows: WinForms via PowerShell -Sta. Other OS: tkinter if available.
"""

from __future__ import annotations

import subprocess
import sys
from typing import Any, Dict, Optional, Tuple


def _pick_folder_win_powershell() -> Tuple[bool, Optional[str]]:
    # Single-quoted here-string style inside -Command; STA required for WinForms
    cmd = r"""
Add-Type -AssemblyName System.Windows.Forms
$f = New-Object System.Windows.Forms.FolderBrowserDialog
$f.Description = 'Select folder to scan'
$f.UseDescriptionForTitle = $true
$f.ShowNewFolderButton = $false
if ($f.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) {
  [Console]::Out.Write($f.SelectedPath)
}
"""
    try:
        proc = subprocess.run(
            ["powershell.exe", "-NoProfile", "-Sta", "-Command", cmd],
            capture_output=True,
            text=True,
            timeout=900,
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, str(e)
    path = (proc.stdout or "").strip().lstrip("\ufeff")
    if not path:
        return True, None  # cancelled
    return True, path


def _pick_file_win_powershell() -> Tuple[bool, Optional[str]]:
    cmd = r"""
Add-Type -AssemblyName System.Windows.Forms
$d = New-Object System.Windows.Forms.OpenFileDialog
$d.Title = 'Select disk image or file to carve'
$d.Filter = 'Disk images (*.bin;*.dd;*.img;*.raw)|*.bin;*.dd;*.img;*.raw|All files (*.*)|*.*'
$d.CheckFileExists = $true
if ($d.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) {
  [Console]::Out.Write($d.FileName)
}
"""
    try:
        proc = subprocess.run(
            ["powershell.exe", "-NoProfile", "-Sta", "-Command", cmd],
            capture_output=True,
            text=True,
            timeout=900,
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, str(e)
    path = (proc.stdout or "").strip().lstrip("\ufeff")
    if not path:
        return True, None
    return True, path


def _pick_folder_tkinter() -> Tuple[bool, Optional[str]]:
    code = (
        "import tkinter as tk\n"
        "from tkinter import filedialog\n"
        "r=tk.Tk()\n"
        "r.withdraw()\n"
        "r.attributes('-topmost',True)\n"
        "p=filedialog.askdirectory(title='Select folder to scan')\n"
        "print(p or '', end='')\n"
    )
    try:
        proc = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
            timeout=900,
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, str(e)
    path = (proc.stdout or "").strip()
    if not path:
        return True, None
    return True, path


def _pick_file_tkinter() -> Tuple[bool, Optional[str]]:
    code = (
        "import tkinter as tk\n"
        "from tkinter import filedialog\n"
        "r=tk.Tk()\n"
        "r.withdraw()\n"
        "r.attributes('-topmost',True)\n"
        "p=filedialog.askopenfilename(title='Select file to carve')\n"
        "print(p or '', end='')\n"
    )
    try:
        proc = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
            timeout=900,
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, str(e)
    path = (proc.stdout or "").strip().lstrip("\ufeff")
    if not path:
        return True, None
    return True, path


def pick_folder() -> Dict[str, Any]:
    """Show folder dialog; returns {ok, path, cancelled, error}."""
    if sys.platform == "win32":
        ok, res = _pick_folder_win_powershell()
    else:
        ok, res = _pick_folder_tkinter()
    if not ok:
        return {"ok": False, "path": None, "cancelled": False, "error": res or "picker failed"}
    if res is None:
        return {"ok": True, "path": None, "cancelled": True, "error": None}
    return {"ok": True, "path": res, "cancelled": False, "error": None}


def pick_file() -> Dict[str, Any]:
    """Show open-file dialog for raw images / arbitrary files."""
    if sys.platform == "win32":
        ok, res = _pick_file_win_powershell()
    else:
        ok, res = _pick_file_tkinter()
    if not ok:
        return {"ok": False, "path": None, "cancelled": False, "error": res or "picker failed"}
    if res is None:
        return {"ok": True, "path": None, "cancelled": True, "error": None}
    return {"ok": True, "path": res, "cancelled": False, "error": None}
