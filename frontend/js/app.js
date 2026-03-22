const $ = (id) => document.getElementById(id);

let chartInstance = null;
let currentJobId = null;
let pollTimer = null;

/** Resolved backend origin (cached). */
let _resolvedApiBase = null;
let _resolveApiBasePromise = null;

/**
 * Discover FastAPI base URL: sessionStorage / meta tag, else same-origin /api/health,
 * else probe 127.0.0.1:8001 and :8000 (fixes "Not Found" when UI is on Live Server / another port).
 */
async function resolveApiBase() {
  if (_resolvedApiBase) return _resolvedApiBase;
  if (_resolveApiBasePromise) return _resolveApiBasePromise;

  _resolveApiBasePromise = (async () => {
    try {
      const fromStorage = sessionStorage.getItem("udr_api_base");
      if (fromStorage && fromStorage.trim()) {
        _resolvedApiBase = fromStorage.trim().replace(/\/$/, "");
        return _resolvedApiBase;
      }
    } catch (e) {
      /* ignore */
    }
    const meta = document.querySelector('meta[name="udr-api-base"]');
    const mc = meta && meta.getAttribute("content");
    if (mc && mc.trim()) {
      _resolvedApiBase = mc.trim().replace(/\/$/, "");
      return _resolvedApiBase;
    }

    const origin = window.location.origin;
    const canTrySameOrigin = origin && !origin.startsWith("file") && origin !== "null";

    if (canTrySameOrigin) {
      try {
        const r = await fetch(`${origin}/api/health`);
        if (r.ok) {
          _resolvedApiBase = origin;
          return _resolvedApiBase;
        }
      } catch (e) {
        /* ignore */
      }
    }

    const candidates = [
      "http://127.0.0.1:8001",
      "http://127.0.0.1:8000",
      "http://localhost:8001",
      "http://localhost:8000",
    ];
    for (const base of candidates) {
      if (base === origin) continue;
      try {
        const r = await fetch(`${base}/api/health`);
        if (r.ok) {
          _resolvedApiBase = base;
          try {
            sessionStorage.setItem("udr_api_base", base);
          } catch (e) {
            /* ignore */
          }
          return _resolvedApiBase;
        }
      } catch (e) {
        /* ignore */
      }
    }

    _resolvedApiBase = canTrySameOrigin ? origin : "http://127.0.0.1:8001";
    return _resolvedApiBase;
  })();

  return _resolveApiBasePromise;
}

async function buildApiUrl(path) {
  if (path.startsWith("http://") || path.startsWith("https://")) return path;
  const base = await resolveApiBase();
  const p = path.startsWith("/") ? path : `/${path}`;
  return `${base}${p}`;
}

async function api(path, opts = {}) {
  const url = await buildApiUrl(path);
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(opts.headers || {}) },
    ...opts,
  });
  if (!res.ok) {
    const t = await res.text();
    let msg = t || res.statusText;
    try {
      const j = JSON.parse(t);
      if (typeof j.detail === "string") msg = j.detail;
      else if (j.detail != null) msg = JSON.stringify(j.detail);
    } catch {
      /* plain text / HTML error page */
    }
    if (res.status === 404 && (msg === "Not Found" || msg === '{"detail":"Not Found"}')) {
      msg =
        `Not Found — the page is talking to the wrong server.\n\n` +
        `Open the dashboard from the same URL as uvicorn (e.g. http://127.0.0.1:8001/ ), ` +
        `or open this page with ?api=http://127.0.0.1:8001\n\n` +
        `Request was: ${url}`;
    }
    throw new Error(msg);
  }
  return res.json();
}

function setHealth(ok) {
  const b = $("healthBadge");
  b.textContent = ok ? "API online" : "API offline";
  b.classList.toggle("ok", ok);
}

function renderDrives(list) {
  const ul = $("driveList");
  const sel = $("driveQuickPick");
  ul.innerHTML = "";
  if (sel) {
    sel.innerHTML = '<option value="">— Quick: pick drive / volume —</option>';
  }
  list.forEach((d) => {
    const mp = d.mountpoint || d.device || "";
    const li = document.createElement("li");
    const free = d.free_bytes != null ? `${(d.free_bytes / 1e9).toFixed(2)} GB free` : "";
    const total = d.total_bytes ? ` / ${(d.total_bytes / 1e9).toFixed(2)} GB` : "";
    li.textContent = `${mp} — ${d.fstype} ${free}${total}`;
    li.style.cursor = "pointer";
    li.addEventListener("click", () => {
      $("scanPath").value = mp;
    });
    ul.appendChild(li);

    if (mp && sel) {
      const opt = document.createElement("option");
      opt.value = mp;
      opt.textContent = `${mp}  (${d.fstype || "vol"})`;
      sel.appendChild(opt);
    }
  });
}

$("driveQuickPick").addEventListener("change", () => {
  const sel = $("driveQuickPick");
  if (sel.value) {
    $("scanPath").value = sel.value;
  }
  sel.selectedIndex = 0;
});

async function browseNative(kind) {
  const url = kind === "file" ? "/api/browse/file" : "/api/browse/folder";
  $("jobStatus").textContent = "Waiting for system dialog…";
  try {
    const r = await api(url, { method: "POST" });
    if (!r.ok) {
      alert(r.error || "Could not open folder picker.");
      return;
    }
    if (r.cancelled) {
      $("jobStatus").textContent = "Selection cancelled.";
      return;
    }
    if (r.path) {
      $("scanPath").value = r.path;
      $("jobStatus").textContent = "Path set from dialog.";
    }
  } catch (e) {
    $("jobStatus").textContent = "Browse failed.";
    alert(e.message || String(e));
  }
}

$("btnBrowseFolder").addEventListener("click", () => browseNative("folder"));
$("btnBrowseFile").addEventListener("click", () => browseNative("file"));

function renderFiles(carved) {
  const tb = $("fileTable");
  tb.innerHTML = "";
  (carved || []).forEach((c) => {
    const tr = document.createElement("tr");
    tr.innerHTML = `<td>${c.ext}</td><td>${c.status}</td><td>${c.size}</td><td class="path">${c.path}</td>`;
    tb.appendChild(tr);
  });
}

function renderStats(analytics) {
  const ul = $("statsList");
  ul.innerHTML = "";
  if (!analytics) return;
  const items = [
    `Recovered files: ${analytics.total_recovered}`,
    `Recovery rate: ${analytics.recovery_rate_percent}%`,
    `Bytes scanned: ${analytics.bytes_scanned}`,
    `Sectors (approx): ${analytics.sectors_approx}`,
    `Time: ${analytics.elapsed_sec}s`,
    `Success probability (estimate): ${analytics.success_probability_estimate}%`,
    `Fragmentation signal: ${analytics.fragmentation_signal}%`,
  ];
  items.forEach((t) => {
    const li = document.createElement("li");
    li.textContent = t;
    ul.appendChild(li);
  });

  const byExt = analytics.by_extension || {};
  const labels = Object.keys(byExt);
  const data = labels.map((k) => byExt[k]);
  const ctx = $("chartTypes").getContext("2d");
  if (chartInstance) chartInstance.destroy();
  if (!labels.length) {
    chartInstance = null;
    return;
  }
  chartInstance = new Chart(ctx, {
    type: "doughnut",
    data: {
      labels,
      datasets: [
        {
          data,
          backgroundColor: ["#3d8bfd", "#5ce1e6", "#f7b955", "#a8e6a3", "#f07178", "#b388ff", "#888"],
        },
      ],
    },
    options: {
      plugins: { legend: { labels: { color: "#c8d2e0" } } },
    },
  });
}

function setProgress(p, msg) {
  $("progressBar").style.width = `${Math.round(p * 100)}%`;
  $("jobStatus").textContent = msg || "";
}

async function pollJob() {
  if (!currentJobId) return;
  try {
    const j = await api(`/api/jobs/${currentJobId}`);
    setProgress(j.progress || 0, j.message || j.status);
    if (j.status === "completed" && j.result) {
      clearInterval(pollTimer);
      pollTimer = null;
      renderFiles(j.result.carved);
      renderStats(j.result.analytics);
      $("btnReport").disabled = false;
    }
    if (j.status === "failed") {
      clearInterval(pollTimer);
      pollTimer = null;
      $("jobStatus").textContent = j.message || "Failed";
    }
  } catch (e) {
    clearInterval(pollTimer);
    pollTimer = null;
    $("jobStatus").textContent = e.message;
  }
}

async function init() {
  try {
    await api("/api/health");
    setHealth(true);
  } catch {
    setHealth(false);
  }
  try {
    const drives = await api("/api/drives");
    renderDrives(drives);
  } catch {
    $("driveList").innerHTML = "<li>Could not list drives</li>";
  }
}

$("btnDrives").addEventListener("click", async () => {
  const drives = await api("/api/drives");
  renderDrives(drives);
});

$("btnTools").addEventListener("click", async () => {
  const t = await api("/api/tools");
  alert(JSON.stringify(t, null, 2));
});

$("btnSimulate").addEventListener("click", async () => {
  const body = {
    flavor: $("simFlavor").value,
    scenario: $("simScenario").value || null,
    with_samples: true,
  };
  const res = await api("/api/simulate", { method: "POST", body: JSON.stringify(body) });
  $("simLog").textContent = JSON.stringify(res, null, 2);
  $("scanPath").value = res.synthetic_image || res.volume_path;
});

$("btnRecover").addEventListener("click", async () => {
  const path = $("scanPath").value.trim();
  if (!path) {
    alert("Enter a path");
    return;
  }
  $("btnReport").disabled = true;
  setProgress(0, "Submitting…");
  const body = {
    path,
    forensic: $("forensic").checked,
    method: $("method").value,
  };
  const res = await api("/api/recover", { method: "POST", body: JSON.stringify(body) });
  currentJobId = res.job_id;
  if (pollTimer) clearInterval(pollTimer);
  pollTimer = setInterval(pollJob, 600);
  pollJob();
});

$("btnReport").addEventListener("click", async () => {
  if (!currentJobId) {
    alert("Run a recovery job first (no job id).");
    return;
  }
  const statusEl = $("jobStatus");
  statusEl.textContent = "Generating report…";
  try {
    const res = await api("/api/report", {
      method: "POST",
      body: JSON.stringify({ job_id: currentJobId }),
    });
    const pdfLine = res.pdf
      ? `PDF: ${res.pdf}`
      : `PDF: (not created — ${res.pdf_note || "install fpdf2 or check server log"})`;
    statusEl.textContent = "Report saved.";
    alert(`Report written:\n\nTXT:\n${res.txt}\n\n${pdfLine}`);
  } catch (e) {
    statusEl.textContent = "Report failed.";
    let msg = e.message || String(e);
    try {
      const parsed = JSON.parse(msg);
      if (parsed.detail) msg = typeof parsed.detail === "string" ? parsed.detail : JSON.stringify(parsed.detail);
    } catch {
      /* plain text error body */
    }
    alert(`Report failed:\n\n${msg}`);
  }
});

init();
