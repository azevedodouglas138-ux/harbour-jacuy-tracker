/* ═══════════════════════════════════════════════════════════════
   HARBOUR JACUY FIRF — Frontend JS
   ═══════════════════════════════════════════════════════════════ */

const TIPO_ORDER = ["LFT", "CDB", "LF", "LFSC", "LFSN", "DEBENTURE", "FIDC", "FI RF", "OUTROS"];

const TIPO_LABEL = {
  LFT:       "TÍTULOS PÚBLICOS — LFT",
  CDB:       "CDB-DI",
  LF:        "LF-DI (LETRAS FINANCEIRAS)",
  LFSC:      "LFSC (C/ CLÁUSULA SUBORDINAÇÃO)",
  LFSN:      "LFSN (S/ CLÁUSULA SUBORDINAÇÃO)",
  DEBENTURE: "DEBÊNTURES",
  FIDC:      "PORTFÓLIO INVESTIDO (FIDCs / FIs)",
  "FI RF":   "PORTFÓLIO INVESTIDO (FIDCs / FIs)",
  OUTROS:    "OUTROS",
};

const TIPO_BADGE_CLASS = {
  LFT:       "badge-lft",
  CDB:       "badge-cdb",
  LF:        "badge-lf",
  LFSC:      "badge-lfsc",
  LFSN:      "badge-lfsn",
  DEBENTURE: "badge-deb",
  FIDC:      "badge-fidc",
  "FI RF":   "badge-fidc",
  OUTROS:    "",
};

const CHART_COLORS = [
  "#00aacc", "#00cc44", "#ffcc00", "#ff8c00",
  "#cc88ff", "#ff3333", "#66bbff", "#ff6688", "#44ddaa",
];

let chartTipo     = null;
let chartEmissor  = null;
let chartVenc     = null;
let chartHistCota = null;
let chartHistRent = null;

// ─────────────────────────────────────────────────────────────────
// Formatters
// ─────────────────────────────────────────────────────────────────

function fmtBRL(v) {
  if (v == null || isNaN(v)) return "—";
  return new Intl.NumberFormat("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(v);
}

function fmtPct(v, decimals = 4) {
  if (v == null || isNaN(v)) return "—";
  return v.toFixed(decimals) + "%";
}

function fmtDate(iso) {
  if (!iso) return "—";
  const [y, m, d] = iso.split("-");
  return `${d}/${m}/${y}`;
}

function pctClass(v) {
  if (v > 0) return "positive";
  if (v < 0) return "negative";
  return "neutral";
}

// ─────────────────────────────────────────────────────────────────
// Tab navigation
// ─────────────────────────────────────────────────────────────────

function showTab(name) {
  document.querySelectorAll(".tab-content").forEach(el => el.classList.remove("active"));
  document.querySelectorAll(".bbg-fn").forEach(el => el.classList.remove("active"));

  const content = document.getElementById(`content-${name}`);
  const btn     = document.getElementById(`tab-${name}`);
  if (content) content.classList.add("active");
  if (btn)     btn.classList.add("active");

  if (name === "analise") renderAnalise();
  if (name === "historico") renderHistorico();
}

// ─────────────────────────────────────────────────────────────────
// Load & render portfolio
// ─────────────────────────────────────────────────────────────────

async function loadPortfolio() {
  try {
    const res  = await fetch("/api/portfolio");
    const data = await res.json();
    renderTopBar(data.summary || {});
    renderPortfolioTable(data.positions || []);
    window._portfolioData = data;
  } catch (e) {
    console.error("Erro ao carregar carteira:", e);
  }
}

function renderTopBar(s) {
  const setEl = (id, val) => {
    const el = document.getElementById(id);
    if (el) el.textContent = val;
  };
  const setClass = (id, cls) => {
    const el = document.getElementById(id);
    if (el) { el.className = el.className.replace(/positive|negative|neutral/g, "").trim() + " " + cls; }
  };

  // Cota
  const cota = s.cota_liquida || 0;
  setEl("cotaValue", cota ? cota.toFixed(12) : "—");

  const dia = s.rent_dia || 0;
  const cotaChangeEl = document.getElementById("cotaChange");
  if (cotaChangeEl) {
    cotaChangeEl.textContent = dia ? (dia > 0 ? "+" : "") + fmtPct(dia) : "—";
    cotaChangeEl.className = "bbg-cota-change " + (dia > 0 ? "positive" : dia < 0 ? "negative" : "neutral");
  }
  setEl("cotaRef", s.date ? `Posição: ${fmtDate(s.date)}` : "—");

  // Stats bar
  setEl("statPL",      s.patrimonio  ? "R$ " + fmtBRL(s.patrimonio)  : "—");
  setEl("statCotas",   s.num_cotas   ? fmtBRL(s.num_cotas)            : "—");
  setEl("statDuration",s.duration    ? s.duration.toFixed(2) + " dias": "—");
  setEl("statData",    s.date        ? fmtDate(s.date)                : "—");

  const rentFields = [
    ["statDia",  s.rent_dia],
    ["statMes",  s.rent_mes],
    ["statAno",  s.rent_ano],
    ["statAcum", s.rent_acum],
  ];
  rentFields.forEach(([id, v]) => {
    const el = document.getElementById(id);
    if (!el) return;
    el.textContent = v != null ? fmtPct(v) : "—";
    el.className = "bbg-stat-val " + pctClass(v);
  });

  const cdiFields = [
    ["statCdiMes", s.cdi_mes],
    ["statCdiAno", s.cdi_ano],
  ];
  cdiFields.forEach(([id, v]) => {
    const el = document.getElementById(id);
    if (!el) return;
    el.textContent = v != null ? fmtPct(v, 2) + "%" : "—";
    el.className = "bbg-stat-val " + (v >= 100 ? "positive" : v > 0 ? "neutral" : "negative");
  });
}

function renderPortfolioTable(positions) {
  const tbody = document.getElementById("portfolioBody");
  if (!tbody) return;

  if (!positions || positions.length === 0) {
    tbody.innerHTML = `<tr><td colspan="8" class="empty-state">
      NENHUMA POSIÇÃO — Faça upload do PDF do BTG para importar a carteira.
    </td></tr>`;
    return;
  }

  // Group by tipo
  const groups = {};
  TIPO_ORDER.forEach(t => { groups[t] = []; });
  positions.forEach(p => {
    const t = p.tipo || "OUTROS";
    if (!groups[t]) groups[t] = [];
    groups[t].push(p);
  });

  let html = "";
  let totalFinanc = 0;
  let totalGanho  = 0;

  TIPO_ORDER.forEach(tipo => {
    const rows = groups[tipo];
    if (!rows || rows.length === 0) return;

    const subtotal = rows.reduce((a, r) => a + (r.financeiro || 0), 0);
    const subganho = rows.reduce((a, r) => a + (r.ganho_diario || 0), 0);
    totalFinanc += subtotal;
    totalGanho  += subganho;

    // Group header
    const label = TIPO_LABEL[tipo] || tipo;
    html += `<tr class="group-header"><td colspan="8">◆ ${label}</td></tr>`;

    rows.forEach(p => {
      const badgeCls = TIPO_BADGE_CLASS[p.tipo] || "";
      const ganhoClass = (p.ganho_diario || 0) >= 0 ? "positive" : "negative";
      html += `<tr>
        <td><span class="type-badge ${badgeCls}">${p.tipo || "—"}</span></td>
        <td class="issuer-cell">${p.emissor || "—"}</td>
        <td>${p.titulo || "—"}</td>
        <td>${p.vencimento ? fmtDate(p.vencimento) : "—"}</td>
        <td class="num">${p.taxa || "—"}</td>
        <td class="num">${fmtBRL(p.financeiro)}</td>
        <td class="num">${p.pl_pct != null ? fmtPct(p.pl_pct, 2) : "—"}</td>
        <td class="num ${ganhoClass}">${fmtBRL(p.ganho_diario)}</td>
      </tr>`;
    });

    // Subtotal row
    const subGanhoClass = subganho >= 0 ? "positive" : "negative";
    html += `<tr class="group-footer">
      <td colspan="5" style="text-align:right;padding-right:16px;">SUBTOTAL ${label}</td>
      <td class="num">${fmtBRL(subtotal)}</td>
      <td class="num">—</td>
      <td class="num ${subGanhoClass}">${fmtBRL(subganho)}</td>
    </tr>`;
  });

  // Grand total
  const totalGanhoClass = totalGanho >= 0 ? "positive" : "negative";
  html += `<tr style="background:var(--surface3);border-top:2px solid var(--orange);">
    <td colspan="5" style="text-align:right;padding-right:16px;font-weight:700;color:var(--orange);font-size:10px;letter-spacing:1px;">TOTAL CARTEIRA</td>
    <td class="num" style="font-weight:700;color:var(--orange);font-size:12px;">${fmtBRL(totalFinanc)}</td>
    <td class="num">—</td>
    <td class="num ${totalGanhoClass}" style="font-weight:700;">${fmtBRL(totalGanho)}</td>
  </tr>`;

  tbody.innerHTML = html;
}

// ─────────────────────────────────────────────────────────────────
// Análise — Charts
// ─────────────────────────────────────────────────────────────────

function renderAnalise() {
  const data = window._portfolioData;
  if (!data || !data.positions || data.positions.length === 0) return;

  renderChartTipo(data.positions);
  renderChartEmissor(data.positions);
  renderChartVencimento(data.positions);
}

function renderChartTipo(positions) {
  const totals = {};
  positions.forEach(p => {
    const t = p.tipo || "OUTROS";
    totals[t] = (totals[t] || 0) + (p.financeiro || 0);
  });

  const labels = Object.keys(totals);
  const values = labels.map(l => totals[l]);

  const ctx = document.getElementById("chartTipo");
  if (!ctx) return;
  if (chartTipo) chartTipo.destroy();

  chartTipo = new Chart(ctx, {
    type: "doughnut",
    data: {
      labels,
      datasets: [{
        data: values,
        backgroundColor: CHART_COLORS.slice(0, labels.length),
        borderColor: "#000",
        borderWidth: 2,
      }],
    },
    options: {
      responsive: true,
      plugins: {
        legend: { labels: { color: "#888", font: { family: "Courier New", size: 10 } } },
        tooltip: {
          callbacks: {
            label: ctx => {
              const val = ctx.parsed;
              const total = ctx.dataset.data.reduce((a, b) => a + b, 0);
              return ` R$ ${fmtBRL(val)} (${((val / total) * 100).toFixed(1)}%)`;
            },
          },
        },
      },
    },
  });
}

function renderChartEmissor(positions) {
  const totals = {};
  positions.forEach(p => {
    const e = p.emissor || "N/A";
    totals[e] = (totals[e] || 0) + (p.financeiro || 0);
  });

  const sorted = Object.entries(totals)
    .sort((a, b) => b[1] - a[1])
    .slice(0, 10);

  const ctx = document.getElementById("chartEmissor");
  if (!ctx) return;
  if (chartEmissor) chartEmissor.destroy();

  chartEmissor = new Chart(ctx, {
    type: "bar",
    data: {
      labels: sorted.map(e => e[0]),
      datasets: [{
        label: "Financeiro (R$)",
        data: sorted.map(e => e[1]),
        backgroundColor: CHART_COLORS[0],
        borderColor: CHART_COLORS[0],
        borderWidth: 1,
      }],
    },
    options: {
      indexAxis: "y",
      responsive: true,
      plugins: { legend: { display: false } },
      scales: {
        x: {
          ticks: {
            color: "#888", font: { family: "Courier New", size: 9 },
            callback: v => "R$ " + fmtBRL(v),
          },
          grid: { color: "#2a2a2a" },
        },
        y: {
          ticks: { color: "#ccc", font: { family: "Courier New", size: 9 } },
          grid: { color: "#2a2a2a" },
        },
      },
    },
  });
}

function renderChartVencimento(positions) {
  // Group by year of vencimento
  const byYear = {};
  positions.forEach(p => {
    if (!p.vencimento) return;
    const y = p.vencimento.slice(0, 4);
    byYear[y] = (byYear[y] || 0) + (p.financeiro || 0);
  });

  const years  = Object.keys(byYear).sort();
  const values = years.map(y => byYear[y]);

  const ctx = document.getElementById("chartVencimento");
  if (!ctx) return;
  if (chartVenc) chartVenc.destroy();

  chartVenc = new Chart(ctx, {
    type: "bar",
    data: {
      labels: years,
      datasets: [{
        label: "Financeiro (R$)",
        data: values,
        backgroundColor: CHART_COLORS[2],
        borderColor: CHART_COLORS[2],
        borderWidth: 1,
      }],
    },
    options: {
      responsive: true,
      plugins: {
        legend: { display: false },
        tooltip: {
          callbacks: {
            label: ctx => ` R$ ${fmtBRL(ctx.parsed.y)}`,
          },
        },
      },
      scales: {
        x: { ticks: { color: "#888", font: { family: "Courier New", size: 10 } }, grid: { color: "#2a2a2a" } },
        y: {
          ticks: { color: "#888", font: { family: "Courier New", size: 9 }, callback: v => "R$ " + fmtBRL(v) },
          grid: { color: "#2a2a2a" },
        },
      },
    },
  });
}

// ─────────────────────────────────────────────────────────────────
// Histórico
// ─────────────────────────────────────────────────────────────────

async function renderHistorico() {
  try {
    const res  = await fetch("/api/quota-history");
    const hist = await res.json();
    renderHistTable(hist);
    renderHistCharts(hist);
  } catch (e) {
    console.error("Erro ao carregar histórico:", e);
  }
}

function renderHistTable(hist) {
  const tbody = document.getElementById("histBody");
  if (!tbody) return;

  if (!hist || hist.length === 0) {
    tbody.innerHTML = `<tr><td colspan="9" class="empty-state">NENHUM REGISTRO</td></tr>`;
    return;
  }

  const isAdmin = document.getElementById("tab-upload") != null;

  tbody.innerHTML = hist.map(h => {
    const diaClass  = pctClass(h.rent_dia);
    const mesClass  = pctClass(h.rent_mes);
    const anoClass  = pctClass(h.rent_ano);
    const acumClass = pctClass(h.rent_acum);
    return `<tr>
      <td>${fmtDate(h.date)}</td>
      <td class="num" style="color:var(--cyan);font-weight:700;">${h.cota_liquida ? h.cota_liquida.toFixed(12) : "—"}</td>
      <td class="num ${diaClass}">${fmtPct(h.rent_dia)}</td>
      <td class="num">${h.cdi_dia ? fmtPct(h.cdi_dia, 2) + "%" : "—"}</td>
      <td class="num ${mesClass}">${fmtPct(h.rent_mes)}</td>
      <td class="num ${anoClass}">${fmtPct(h.rent_ano)}</td>
      <td class="num ${acumClass}">${fmtPct(h.rent_acum)}</td>
      <td class="num">${h.patrimonio ? "R$ " + fmtBRL(h.patrimonio) : "—"}</td>
      ${isAdmin ? `<td><button class="bbg-btn bbg-btn-danger" style="font-size:9px;padding:2px 6px;" onclick="deleteQuota('${h.date}')">✕</button></td>` : "<td></td>"}
    </tr>`;
  }).join("");
}

function renderHistCharts(hist) {
  const sorted = [...hist].sort((a, b) => a.date.localeCompare(b.date));
  const labels = sorted.map(h => fmtDate(h.date));
  const cotas  = sorted.map(h => h.cota_liquida || null);
  const rents  = sorted.map(h => h.rent_dia || null);

  // Cota chart
  const ctxCota = document.getElementById("chartHistCota");
  if (ctxCota) {
    if (chartHistCota) chartHistCota.destroy();
    chartHistCota = new Chart(ctxCota, {
      type: "line",
      data: {
        labels,
        datasets: [{
          label: "Cota Líquida",
          data: cotas,
          borderColor: "#00aacc",
          backgroundColor: "rgba(0,170,204,0.08)",
          borderWidth: 2,
          pointRadius: cotas.length > 60 ? 0 : 3,
          tension: 0.2,
          fill: true,
        }],
      },
      options: _lineChartOpts("Cota", v => v ? v.toFixed(8) : "—"),
    });
  }

  // Daily return chart
  const ctxRent = document.getElementById("chartHistRent");
  if (ctxRent) {
    if (chartHistRent) chartHistRent.destroy();
    chartHistRent = new Chart(ctxRent, {
      type: "bar",
      data: {
        labels,
        datasets: [{
          label: "Rent. Dia (%)",
          data: rents,
          backgroundColor: rents.map(v => v >= 0 ? "rgba(0,204,68,0.6)" : "rgba(255,51,51,0.6)"),
          borderWidth: 0,
        }],
      },
      options: _lineChartOpts("%", v => fmtPct(v)),
    });
  }
}

function _lineChartOpts(unit, fmtFn) {
  return {
    responsive: true,
    plugins: {
      legend: { labels: { color: "#888", font: { family: "Courier New", size: 9 } } },
      tooltip: {
        callbacks: { label: ctx => ` ${fmtFn(ctx.parsed.y)}` },
      },
    },
    scales: {
      x: {
        ticks: {
          color: "#666", font: { family: "Courier New", size: 8 },
          maxTicksLimit: 12,
        },
        grid: { color: "#1a1a1a" },
      },
      y: {
        ticks: { color: "#888", font: { family: "Courier New", size: 9 }, callback: fmtFn },
        grid: { color: "#2a2a2a" },
      },
    },
  };
}

async function deleteQuota(dateStr) {
  if (!confirm(`Remover registro de ${fmtDate(dateStr)}?`)) return;
  const res = await fetch(`/api/quota-history/${dateStr}`, { method: "DELETE" });
  if (res.ok) renderHistorico();
}

// ─────────────────────────────────────────────────────────────────
// Upload PDF
// ─────────────────────────────────────────────────────────────────

let _parsedData = null;

function initUpload() {
  const dropzone  = document.getElementById("dropzone");
  const fileInput = document.getElementById("fileInput");
  if (!dropzone || !fileInput) return;

  dropzone.addEventListener("dragover", e => {
    e.preventDefault();
    dropzone.classList.add("drag-over");
  });
  dropzone.addEventListener("dragleave", () => dropzone.classList.remove("drag-over"));
  dropzone.addEventListener("drop", e => {
    e.preventDefault();
    dropzone.classList.remove("drag-over");
    const file = e.dataTransfer.files[0];
    if (file) handleFile(file);
  });

  fileInput.addEventListener("change", () => {
    if (fileInput.files[0]) handleFile(fileInput.files[0]);
  });
}

async function handleFile(file) {
  if (!file.name.toLowerCase().endsWith(".pdf")) {
    alert("Apenas arquivos PDF são aceitos.");
    return;
  }

  document.getElementById("dropzoneFile").textContent = `📄 ${file.name} — processando...`;
  document.getElementById("previewSection").style.display = "none";
  hideUploadStatus();

  const form = new FormData();
  form.append("file", file);

  try {
    const res  = await fetch("/api/upload-pdf", { method: "POST", body: form });
    const json = await res.json();
    if (!res.ok || json.error) throw new Error(json.error || "Erro desconhecido");

    _parsedData = json.data;
    showPreview(_parsedData);
    document.getElementById("dropzoneFile").textContent = `✓ ${file.name}`;
  } catch (e) {
    document.getElementById("dropzoneFile").textContent = `✗ Erro: ${e.message}`;
    console.error(e);
  }
}

function showPreview(data) {
  const section = document.getElementById("previewSection");
  section.style.display = "block";

  const s = data.summary || {};

  // Summary grid
  const fields = [
    ["Data Posição",   fmtDate(s.date)],
    ["Patrimônio",     s.patrimonio   ? "R$ " + fmtBRL(s.patrimonio)   : "—"],
    ["Cota Líquida",   s.cota_liquida ? s.cota_liquida.toFixed(12)      : "—"],
    ["Cota Bruta",     s.cota_bruta   ? s.cota_bruta.toFixed(12)        : "—"],
    ["Qtd. Cotas",     s.num_cotas    ? fmtBRL(s.num_cotas)             : "—"],
    ["Duration",       s.duration     ? s.duration.toFixed(2) + " dias" : "—"],
    ["Rent. Dia",      s.rent_dia     ? fmtPct(s.rent_dia)              : "—"],
    ["Rent. Mês",      s.rent_mes     ? fmtPct(s.rent_mes)              : "—"],
    ["Rent. Ano",      s.rent_ano     ? fmtPct(s.rent_ano)              : "—"],
    ["Acumulado",      s.rent_acum    ? fmtPct(s.rent_acum)             : "—"],
    ["%CDI Mês",       s.cdi_mes      ? fmtPct(s.cdi_mes, 2) + "%"      : "—"],
    ["%CDI Ano",       s.cdi_ano      ? fmtPct(s.cdi_ano, 2) + "%"      : "—"],
  ];

  document.getElementById("previewResumo").innerHTML = fields.map(([lbl, val]) =>
    `<div class="preview-field">
      <div class="preview-label">${lbl}</div>
      <div class="preview-value">${val}</div>
    </div>`
  ).join("");

  // Positions table
  const positions = data.positions || [];
  document.getElementById("previewBody").innerHTML = positions.length === 0
    ? `<tr><td colspan="7" class="empty-state">Nenhuma posição extraída</td></tr>`
    : positions.map(p =>
        `<tr>
          <td><span class="type-badge ${TIPO_BADGE_CLASS[p.tipo] || ""}">${p.tipo || "—"}</span></td>
          <td class="issuer-cell">${p.emissor || "—"}</td>
          <td>${p.titulo || "—"}</td>
          <td>${p.vencimento ? fmtDate(p.vencimento) : "—"}</td>
          <td class="num">${p.taxa || "—"}</td>
          <td class="num">${fmtBRL(p.financeiro)}</td>
          <td class="num ${pctClass(p.ganho_diario)}">${fmtBRL(p.ganho_diario)}</td>
        </tr>`
      ).join("");
}

async function confirmarUpload() {
  if (!_parsedData) return;
  hideUploadStatus();

  try {
    const res = await fetch("/api/save-position", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(_parsedData),
    });
    const json = await res.json();
    if (!res.ok || json.error) throw new Error(json.error || "Erro ao salvar");

    showUploadStatus("✓ Posição salva com sucesso!", "ok");
    _parsedData = null;
    await loadPortfolio();
  } catch (e) {
    showUploadStatus("✗ Erro: " + e.message, "err");
  }
}

function cancelarUpload() {
  _parsedData = null;
  document.getElementById("previewSection").style.display = "none";
  document.getElementById("dropzoneFile").textContent = "Formatos aceitos: PDF";
  if (document.getElementById("fileInput"))
    document.getElementById("fileInput").value = "";
}

function showUploadStatus(msg, cls) {
  const el = document.getElementById("uploadStatus");
  if (!el) return;
  el.textContent = msg;
  el.className = `upload-status ${cls}`;
}

function hideUploadStatus() {
  const el = document.getElementById("uploadStatus");
  if (el) el.className = "upload-status hidden";
}

// ─────────────────────────────────────────────────────────────────
// Boot
// ─────────────────────────────────────────────────────────────────

document.addEventListener("DOMContentLoaded", async () => {
  await loadPortfolio();
  initUpload();
  document.getElementById("loadingOverlay")?.classList.add("hidden");

  // Keyboard shortcuts F1–F4
  document.addEventListener("keydown", e => {
    if (e.key === "F1") { e.preventDefault(); showTab("carteira");  }
    if (e.key === "F2") { e.preventDefault(); showTab("analise");   }
    if (e.key === "F3") { e.preventDefault(); showTab("historico"); }
    if (e.key === "F4") { e.preventDefault(); showTab("upload");    }
  });
});
