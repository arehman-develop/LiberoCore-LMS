// LiberoCore LMS — Peak-Level Interactive Frontend Application

const state = {
  view: "dashboard",
  portalMode: "staff",
  circTab: "desk",
  opacTab: "search",
  opacPatronId: 1,
  branches: [],
  patronRules: {},
  authorities: [],
  catalogFilters: { q: "", material_type: "", branch_id: "", scheme: "", available_only: false, sort: "newest" },
  catSearch: "",
  loanFilter: { q: "", status: "" },
  patronFilter: { q: "", category: "", status: "" },
};

const VIEW_META = {
  dashboard: ["Executive Dashboard", "Live holdings, circulation velocity, branch utilization, and quick barcode desk"],
  opac: ["OPAC Discovery & Patron Self-Service", "Public-facing search portal, branch holdings, holds, and online self-service"],
  cataloging: ["Cataloging & Inventory (MARC21)", "Bibliographic records, Dewey/LC schemes, authority control, and RFID/barcode labels"],
  circulation: ["Circulation, Holds & Fines", "Live patron check-out, barcode check-in, holds fulfillment, fines & notices"],
  patrons: ["Patrons & Member Directory", "Member profiles, borrowing quotas, digital library cards, and account controls"],
  acquisitions: ["Acquisitions & Fund Accounting", "Budgets, fund top-ups, vendors, purchase orders, and auto-cataloging"],
  serials: ["Serials & Periodicals Management", "Subscriptions, issue check-in, vendor claims, routing slips, and binding"],
  reports: ["Reports & Analytics", "Circulation intelligence, category usage, overdue aging, and CSV exports"],
  schema: ["Database Design & ERD", "Interactive 14-table SQLite ERD, live table row browser, and SQL DDL"],
};

const CHART_COLORS = ["#0f766e", "#b46928", "#2563eb", "#7c3aed", "#dc2626", "#059669"];

async function api(url, options = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  const text = await res.text();
  let data = {};
  try {
    data = text ? JSON.parse(text) : {};
  } catch {
    data = { raw: text };
  }
  if (!res.ok) throw new Error(data.error || `Request failed (${res.status})`);
  return data;
}

function esc(val) {
  return String(val ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function money(n) {
  return `$${Number(n || 0).toFixed(2)}`;
}

function initials(name) {
  return String(name || "?")
    .split(/\s+/)
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase() || "")
    .join("");
}

function badge(status) {
  const s = String(status || "");
  if (["Available", "Active", "Paid", "Checked In", "Bound", "Received & Cataloged", "Fulfilled", "Ready for Pickup"].includes(s)) {
    return `<span class="badge badge-success">${esc(s)}</span>`;
  }
  if (["Checked Out", "Ordered", "Waiting", "Expected", "At Bindery"].includes(s)) {
    return `<span class="badge badge-primary">${esc(s)}</span>`;
  }
  if (["On Hold", "Pending Approval", "In Processing", "Waived", "Paused"].includes(s)) {
    return `<span class="badge badge-warning">${esc(s)}</span>`;
  }
  if (["Overdue", "Unpaid", "Suspended", "Late / Claimed", "Lost", "Damaged", "Cancelled", "Expired"].includes(s)) {
    return `<span class="badge badge-danger">${esc(s)}</span>`;
  }
  return `<span class="badge badge-neutral">${esc(s)}</span>`;
}

function renderBarcodeSvg(code) {
  const chars = String(code || "LIB-00000");
  let x = 8;
  const bars = [];
  for (let i = 0; i < chars.length; i++) {
    const c = chars.charCodeAt(i);
    const widths = [(c % 3) + 1, ((c >> 2) % 2) + 1, ((c >> 4) % 3) + 1, 1];
    widths.forEach((w, idx) => {
      if (idx % 2 === 0) {
        bars.push(`<rect x="${x}" y="4" width="${w * 1.6}" height="46" fill="#0f172a"/>`);
      }
      x += w * 2.1;
    });
    x += 2;
  }
  return `<svg viewBox="0 0 ${Math.max(180, x + 8)} 66" width="240" height="66" xmlns="http://www.w3.org/2000/svg">
    <rect width="100%" height="100%" fill="#ffffff"/>
    ${bars.join("")}
    <text x="50%" y="62" text-anchor="middle" font-family="monospace" font-size="11" fill="#0f172a">${esc(chars)}</text>
  </svg>`;
}

function renderDonutSvg(items) {
  const total = Math.max(1, items.reduce((a, b) => a + b.count, 0));
  const r = 46;
  const c = 2 * Math.PI * r;
  let offset = 0;
  const arcs = items
    .map((item, idx) => {
      const len = (item.count / total) * c;
      const color = CHART_COLORS[idx % CHART_COLORS.length];
      const seg = `<circle cx="64" cy="64" r="${r}" fill="transparent" stroke="${color}" stroke-width="18"
        stroke-dasharray="${len} ${c - len}" stroke-dashoffset="${-offset}" transform="rotate(-90 64 64)"/>`;
      offset += len;
      return seg;
    })
    .join("");
  return `
    <div class="donut-wrap">
      <svg viewBox="0 0 128 128" width="136" height="136" aria-label="Format Distribution">
        <circle cx="64" cy="64" r="${r}" fill="transparent" stroke="var(--border)" stroke-width="18"/>
        ${arcs}
        <text x="64" y="61" text-anchor="middle" font-size="18" font-weight="700" fill="var(--text)">${total}</text>
        <text x="64" y="76" text-anchor="middle" font-size="10" fill="var(--text-muted)">COPIES</text>
      </svg>
      <div class="donut-legend">
        ${items
          .map(
            (m, i) => `
          <div class="legend-row">
            <span><span class="legend-swatch" style="background:${CHART_COLORS[i % CHART_COLORS.length]}"></span>${esc(m.label)}</span>
            <strong>${m.count} (${Math.round((m.count / total) * 100)}%)</strong>
          </div>`
          )
          .join("")}
      </div>
    </div>`;
}

function toast(msg, type = "success") {
  const container = document.getElementById("toast-container");
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  el.textContent = msg;
  container.appendChild(el);
  setTimeout(() => el.remove(), 4200);
}

function openModal(title, html) {
  document.getElementById("modal-title").textContent = title;
  document.getElementById("modal-body").innerHTML = html;
  document.getElementById("modal-backdrop").classList.remove("hidden");
}

function closeModal() {
  document.getElementById("modal-backdrop").classList.add("hidden");
}

function updateOverdueBadge(count) {
  const pill = document.getElementById("nav-overdue-pill");
  if (!pill) return;
  if (count > 0) {
    pill.textContent = count;
    pill.classList.remove("hidden");
  } else {
    pill.classList.add("hidden");
  }
}

function setView(view) {
  state.view = view;
  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.view === view);
  });
  const [title, sub] = VIEW_META[view] || ["LiberoCore LMS", ""];
  document.getElementById("view-title").textContent = title;
  document.getElementById("view-subtitle").textContent = sub;
  document.getElementById("sidebar").classList.remove("open");
  renderCurrentView();
}

function setPortalMode(mode) {
  state.portalMode = mode;
  document.getElementById("app-shell").classList.toggle("opac-only", mode === "opac");
  document.getElementById("mode-staff-btn").classList.toggle("active", mode === "staff");
  document.getElementById("mode-opac-btn").classList.toggle("active", mode === "opac");
  setView(mode === "opac" ? "opac" : "dashboard");
}

async function renderCurrentView() {
  const main = document.getElementById("main-content");
  main.innerHTML = `<div class="panel"><span class="panel-sub">Loading ${esc(state.view)} module...</span></div>`;
  try {
    if (state.view === "dashboard") await renderDashboard(main);
    else if (state.view === "opac") await renderOpac(main);
    else if (state.view === "cataloging") await renderCataloging(main);
    else if (state.view === "circulation") await renderCirculation(main);
    else if (state.view === "patrons") await renderPatrons(main);
    else if (state.view === "acquisitions") await renderAcquisitions(main);
    else if (state.view === "serials") await renderSerials(main);
    else if (state.view === "reports") await renderReports(main);
    else if (state.view === "schema") await renderSchema(main);
  } catch (err) {
    main.innerHTML = `<div class="panel"><strong>Error:</strong> ${esc(err.message)}</div>`;
    toast(err.message, "error");
  }
}

/* ==================== COMMAND PALETTE (CTRL+K) ==================== */
function openCmdPalette() {
  document.getElementById("cmd-backdrop").classList.remove("hidden");
  const input = document.getElementById("cmd-input");
  input.value = "";
  input.focus();
  runGlobalSearch("");
}
function closeCmdPalette() {
  document.getElementById("cmd-backdrop").classList.add("hidden");
}

async function runGlobalSearch(q) {
  const box = document.getElementById("cmd-results");
  if (!q.trim()) {
    box.innerHTML = `
      <div class="panel-sub" style="padding:4px 8px;">Jump to Module</div>
      ${Object.entries(VIEW_META)
        .map(
          ([v, [title]]) =>
            `<button class="cmd-item" onclick="closeCmdPalette();setView('${v}')"><span>${esc(title)}</span><span class="code-pill">${v}</span></button>`
        )
        .join("")}
    `;
    return;
  }
  const res = await api(`/api/search/global?q=${encodeURIComponent(q)}`);
  const rows = [];
  res.books.forEach((b) =>
    rows.push(
      `<button class="cmd-item" onclick="closeCmdPalette();showRecordModal(${b.id})"><span><strong>${esc(b.title)}</strong> — ${esc(b.author)}</span><span class="badge badge-primary">${esc(b.material_type)}</span></button>`
    )
  );
  res.copies.forEach((c) =>
    rows.push(
      `<button class="cmd-item" onclick="closeCmdPalette();showRecordModal(${c.catalog_id})"><span>Copy <strong>${esc(c.barcode)}</strong> (${esc(c.title)})</span>${badge(c.status)}</button>`
    )
  );
  res.patrons.forEach((p) =>
    rows.push(
      `<button class="cmd-item" onclick="closeCmdPalette();openPatronPortalDirect(${p.id})"><span>Patron <strong>${esc(p.full_name)}</strong> (${esc(p.card_number)})</span>${badge(p.status)}</button>`
    )
  );
  box.innerHTML = rows.length ? rows.join("") : `<div class="panel-sub" style="padding:12px;">No matching titles, barcodes, or patrons.</div>`;
}

window.closeCmdPalette = closeCmdPalette;

/* ==================== 1. EXECUTIVE DASHBOARD ==================== */
async function renderDashboard(root) {
  const [data, patronsRes] = await Promise.all([api("/api/dashboard"), api("/api/patrons")]);
  const k = data.kpis;
  updateOverdueBadge(k.overdue_loans);

  root.innerHTML = `
    <div class="hero-banner">
      <div>
        <h2 class="hero-title">LiberoCore Integrated Library Command Center</h2>
        <p class="hero-sub">MARC21 Cataloging • Multi-Branch Circulation • OPAC Discovery • Acquisitions • Serials • SQLite ERD</p>
      </div>
      <div style="display:flex;gap:8px;flex-wrap:wrap;z-index:1;">
        <button class="btn btn-sm" style="background:rgba(255,255,255,0.14);color:#fff;border-color:rgba(255,255,255,0.25);" onclick="openSelfCheckKiosk()">Self-Check Kiosk</button>
        <button class="btn btn-sm" style="background:rgba(255,255,255,0.14);color:#fff;border-color:rgba(255,255,255,0.25);" onclick="setView('opac')">Open OPAC</button>
        <button class="btn btn-sm" style="background:#fff;color:#0f172a;border-color:#fff;" onclick="setView('schema')">Inspect DB Schema</button>
      </div>
    </div>

    <div class="kpi-grid">
      <div class="kpi-card">
        <div class="kpi-label">Catalog &amp; Inventory</div>
        <div class="kpi-value">${k.total_titles} <span style="font-size:14px;font-weight:500;color:var(--text-muted)">titles</span></div>
        <div class="kpi-meta">${k.available_copies} of ${k.total_copies} copies available</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Active Circulation</div>
        <div class="kpi-value">${k.active_loans}</div>
        <div class="kpi-meta">${k.overdue_loans > 0 ? `<span style="color:var(--danger);font-weight:600">${k.overdue_loans} overdue items</span>` : "All loans on schedule"}</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Holds &amp; Reservations</div>
        <div class="kpi-value">${k.ready_holds + k.waiting_holds}</div>
        <div class="kpi-meta">${k.ready_holds} ready for pickup • ${k.waiting_holds} waiting</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Unpaid Fines</div>
        <div class="kpi-value">${money(k.unpaid_fines)}</div>
        <div class="kpi-meta">${k.total_patrons} active/registered patrons</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Serials Attention</div>
        <div class="kpi-value">${k.late_serials}</div>
        <div class="kpi-meta">Late / claimed periodical issues</div>
      </div>
    </div>

    <div class="grid-2">
      <div class="panel">
        <div class="panel-header">
          <div>
            <h3 class="panel-title">Quick Circulation Terminal</h3>
            <div class="panel-sub">Live patron eligibility check + barcode / RFID scan</div>
          </div>
          <button class="btn btn-sm" onclick="setView('circulation')">Full Desk →</button>
        </div>
        <div class="form-grid">
          <div class="form-field">
            <label>Patron Card Number</label>
            <input id="dash-card" list="dash-patron-list" value="PAT-2026-001" placeholder="PAT-2026-001" />
            <datalist id="dash-patron-list">${patronsRes.patrons.map((p) => `<option value="${esc(p.card_number)}">${esc(p.full_name)}</option>`).join("")}</datalist>
          </div>
          <div class="form-field">
            <label>Item Barcode / RFID</label>
            <input id="dash-barcode" placeholder="e.g. LIB-10002 or RFID-A002" />
          </div>
        </div>
        <div id="dash-patron-preview"></div>
        <div style="display:flex;gap:10px;margin-top:12px;">
          <button class="btn btn-primary" id="dash-checkout-btn">Check Out Item</button>
          <button class="btn btn-success" id="dash-checkin-btn">Check In (Return)</button>
        </div>
      </div>

      <div class="panel">
        <div class="panel-header">
          <div>
            <h3 class="panel-title">Collection Format Distribution</h3>
            <div class="panel-sub">Real-time copy breakdown across physical &amp; digital media</div>
          </div>
        </div>
        ${renderDonutSvg(data.by_material)}
      </div>
    </div>

    <div class="grid-2">
      <div class="panel">
        <div class="panel-header"><h3 class="panel-title">Multi-Branch Holdings &amp; Utilization</h3></div>
        <div class="table-wrap">
          <table>
            <thead><tr><th>Branch</th><th>Code</th><th>Total</th><th>Available</th><th>Checked Out</th></tr></thead>
            <tbody>
              ${data.by_branch
                .map(
                  (b) => `<tr>
                    <td><strong>${esc(b.branch)}</strong></td>
                    <td><span class="code-pill">${esc(b.code)}</span></td>
                    <td>${b.total_copies}</td>
                    <td><span class="badge badge-success">${b.available_copies}</span></td>
                    <td>${b.checked_out}</td>
                  </tr>`
                )
                .join("")}
            </tbody>
          </table>
        </div>
      </div>

      <div class="panel">
        <div class="panel-header"><h3 class="panel-title">Recent Circulation Activity</h3></div>
        <div class="table-wrap">
          <table>
            <thead><tr><th>Title &amp; Barcode</th><th>Patron</th><th>Due</th><th>Status</th></tr></thead>
            <tbody>
              ${data.recent_loans
                .map(
                  (l) => `<tr>
                    <td><strong>${esc(l.title)}</strong><div class="panel-sub"><span class="code-pill">${esc(l.barcode)}</span></div></td>
                    <td>${esc(l.patron_name)}</td>
                    <td>${esc(l.due_date)}</td>
                    <td>${badge(l.status)}</td>
                  </tr>`
                )
                .join("")}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  `;

  const updateDashPreview = () => {
    const code = document.getElementById("dash-card").value.trim().toUpperCase();
    const p = patronsRes.patrons.find((x) => x.card_number.toUpperCase() === code);
    const box = document.getElementById("dash-patron-preview");
    if (!p) {
      box.innerHTML = `<div class="panel-sub" style="margin-top:8px;">Enter a valid patron card number to preview eligibility.</div>`;
      return;
    }
    box.innerHTML = `
      <div class="patron-preview-box">
        <div style="display:flex;align-items:center;gap:10px;">
          <div class="avatar-circle">${esc(initials(p.full_name))}</div>
          <div>
            <strong>${esc(p.full_name)}</strong> ${badge(p.status)}
            <div class="panel-sub">${esc(p.category)} • Loans: ${p.active_loans}/${p.borrow_limit} • Fines: ${money(p.outstanding_fines)}</div>
          </div>
        </div>
        <button class="btn btn-sm" onclick="openPatronPortalDirect(${p.id})">Account →</button>
      </div>`;
  };
  updateDashPreview();
  document.getElementById("dash-card").addEventListener("input", updateDashPreview);

  document.getElementById("dash-checkout-btn").onclick = async () => {
    try {
      const res = await api("/api/circulation/checkout", {
        method: "POST",
        body: JSON.stringify({
          card_number: document.getElementById("dash-card").value.trim(),
          barcode: document.getElementById("dash-barcode").value.trim(),
        }),
      });
      toast(res.message);
      renderCurrentView();
    } catch (e) {
      toast(e.message, "error");
    }
  };

  document.getElementById("dash-checkin-btn").onclick = async () => {
    try {
      const res = await api("/api/circulation/checkin", {
        method: "POST",
        body: JSON.stringify({ barcode: document.getElementById("dash-barcode").value.trim() }),
      });
      toast(res.message);
      renderCurrentView();
    } catch (e) {
      toast(e.message, "error");
    }
  };
}

/* ==================== SELF-CHECK KIOSK MODAL ==================== */
window.openSelfCheckKiosk = () => {
  openModal(
    "Self-Service Check-Out / Return Kiosk",
    `
    <p class="panel-sub">Guided patron kiosk for fast barcode or RFID self-checkout and instant book drop returns.</p>
    <div class="form-grid" style="margin-top:12px;">
      <div class="form-field"><label>Step 1: Scan Library Card</label><input id="kiosk-card" value="PAT-2026-001" placeholder="PAT-2026-001" /></div>
      <div class="form-field"><label>Step 2: Scan Item Barcode / RFID</label><input id="kiosk-barcode" placeholder="LIB-10002" /></div>
    </div>
    <div style="display:flex;gap:10px;margin-top:14px;">
      <button class="btn btn-primary" onclick="kioskAction('checkout')">Borrow Item</button>
      <button class="btn btn-success" onclick="kioskAction('checkin')">Return Item</button>
    </div>
    <div id="kiosk-receipt" style="margin-top:14px;"></div>
  `
  );
};

window.kioskAction = async (mode) => {
  const card = document.getElementById("kiosk-card").value.trim();
  const barcode = document.getElementById("kiosk-barcode").value.trim();
  const box = document.getElementById("kiosk-receipt");
  try {
    const res =
      mode === "checkout"
        ? await api("/api/circulation/checkout", { method: "POST", body: JSON.stringify({ card_number: card, barcode }) })
        : await api("/api/circulation/checkin", { method: "POST", body: JSON.stringify({ barcode }) });
    box.innerHTML = `<div class="patron-preview-box"><div><strong>Receipt Confirmed</strong><div class="panel-sub">${esc(res.message)}</div></div>${badge("Active")}</div>`;
    toast(res.message);
    renderCurrentView();
  } catch (err) {
    box.innerHTML = `<div class="patron-preview-box" style="border-color:var(--danger);"><div><strong style="color:var(--danger);">Action Blocked</strong><div class="panel-sub">${esc(err.message)}</div></div></div>`;
    toast(err.message, "error");
  }
};

/* ==================== 2. OPAC & SELF-SERVICE ==================== */
async function renderOpac(root) {
  const patronsRes = await api("/api/patrons");
  const patrons = patronsRes.patrons;
  if (!patrons.some((p) => p.id === state.opacPatronId) && patrons.length) {
    state.opacPatronId = patrons[0].id;
  }

  root.innerHTML = `
    <div class="panel" style="padding:12px 20px;">
      <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:12px;">
        <div class="subtabs" style="margin:0;border:none;">
          <button class="subtab ${state.opacTab === "search" ? "active" : ""}" id="opac-tab-search">Discovery Search (OPAC)</button>
          <button class="subtab ${state.opacTab === "account" ? "active" : ""}" id="opac-tab-account">Patron Self-Service Account</button>
        </div>
        <div style="display:flex;align-items:center;gap:8px;">
          <span class="panel-sub">Active Patron:</span>
          <select id="opac-patron-select" style="width:auto;">
            ${patrons
              .map(
                (p) =>
                  `<option value="${p.id}" ${p.id === state.opacPatronId ? "selected" : ""}>${esc(p.full_name)} (${esc(p.card_number)})</option>`
              )
              .join("")}
          </select>
        </div>
      </div>
    </div>
    <div id="opac-body"></div>
  `;

  document.getElementById("opac-tab-search").onclick = () => {
    state.opacTab = "search";
    renderOpac(root);
  };
  document.getElementById("opac-tab-account").onclick = () => {
    state.opacTab = "account";
    renderOpac(root);
  };
  document.getElementById("opac-patron-select").onchange = (e) => {
    state.opacPatronId = Number(e.target.value);
    if (state.opacTab === "account") renderOpac(root);
  };

  const body = document.getElementById("opac-body");
  if (state.opacTab === "search") await renderOpacSearch(body);
  else await renderOpacAccount(body);
}

async function renderOpacSearch(container) {
  const f = state.catalogFilters;
  const qs = new URLSearchParams({
    q: f.q,
    material_type: f.material_type,
    branch_id: f.branch_id,
    scheme: f.scheme,
    available_only: f.available_only ? "true" : "false",
  });
  let { items } = await api(`/api/catalog?${qs.toString()}`);
  if (f.sort === "title") items.sort((a, b) => a.title.localeCompare(b.title));
  else if (f.sort === "available") items.sort((a, b) => b.available_copies - a.available_copies);

  container.innerHTML = `
    <div class="panel">
      <div class="toolbar">
        <input class="search-input" id="opac-q" placeholder="Search title, author, ISBN, subject, call number, or barcode..." value="${esc(f.q)}" />
        <select id="opac-type">
          <option value="">All Formats</option>
          ${["Book", "E-Book", "Audiobook", "DVD", "Journal", "Digital Media"]
            .map((t) => `<option value="${t}" ${f.material_type === t ? "selected" : ""}>${t}</option>`)
            .join("")}
        </select>
        <select id="opac-branch">
          <option value="">All Branches</option>
          ${state.branches
            .map((b) => `<option value="${b.id}" ${String(f.branch_id) === String(b.id) ? "selected" : ""}>${esc(b.name)}</option>`)
            .join("")}
        </select>
        <select id="opac-sort">
          <option value="newest" ${f.sort === "newest" ? "selected" : ""}>Sort: Newest</option>
          <option value="title" ${f.sort === "title" ? "selected" : ""}>Sort: Title A-Z</option>
          <option value="available" ${f.sort === "available" ? "selected" : ""}>Sort: Most Available</option>
        </select>
        <label style="display:flex;align-items:center;gap:6px;white-space:nowrap;font-size:13px;">
          <input type="checkbox" id="opac-avail" style="width:auto;" ${f.available_only ? "checked" : ""} /> Available Now
        </label>
        <button class="btn btn-primary" id="opac-search-btn">Search</button>
      </div>
      <div class="panel-sub">Showing ${items.length} bibliographic record(s) across ${state.branches.length} branches</div>
    </div>

    <div class="opac-grid">
      ${items
        .map(
          (item) => `
        <article class="book-card">
          <div class="book-spine" style="background:${esc(item.cover_accent || "#0f766e")}"></div>
          <div class="book-card-body">
            <div style="display:flex;justify-content:space-between;align-items:start;gap:8px;">
              <span class="badge badge-neutral">${esc(item.material_type)}</span>
              ${
                item.available_copies > 0
                  ? `<span class="badge badge-success">${item.available_copies} of ${item.total_copies} Available</span>`
                  : `<span class="badge badge-warning">Waitlist (${item.active_holds} hold)</span>`
              }
            </div>
            <h3 class="book-title">${esc(item.title)}</h3>
            <div class="book-author">${esc(item.author)} • ${esc(item.pub_year || "")}</div>
            <div><span class="code-pill">${esc(item.call_number)}</span> <span class="panel-sub">ISBN: ${esc(item.isbn_issn)}</span></div>
            <p class="book-desc">${esc(item.description)}</p>
            <div class="panel-sub"><strong>Branches:</strong> ${[...new Set(item.copies.map((c) => c.branch_code))].join(", ") || "—"}</div>
            <div class="book-actions">
              <button class="btn btn-primary btn-sm" onclick="openPlaceHoldModal(${item.id}, '${esc(item.title)}')">Place Hold / Reserve</button>
              <button class="btn btn-sm" onclick="showRecordModal(${item.id})">Copies &amp; MARC21</button>
            </div>
          </div>
        </article>`
        )
        .join("")}
    </div>
  `;

  const applyFilters = () => {
    state.catalogFilters = {
      ...state.catalogFilters,
      q: document.getElementById("opac-q").value,
      material_type: document.getElementById("opac-type").value,
      branch_id: document.getElementById("opac-branch").value,
      sort: document.getElementById("opac-sort").value,
      available_only: document.getElementById("opac-avail").checked,
    };
    renderOpacSearch(container);
  };
  document.getElementById("opac-search-btn").onclick = applyFilters;
  document.getElementById("opac-type").onchange = applyFilters;
  document.getElementById("opac-branch").onchange = applyFilters;
  document.getElementById("opac-sort").onchange = applyFilters;
  document.getElementById("opac-avail").onchange = applyFilters;
  document.getElementById("opac-q").onkeydown = (e) => {
    if (e.key === "Enter") applyFilters();
  };
}

window.openPlaceHoldModal = (catalogId, title) => {
  openModal(
    `Reserve / Place Hold — ${title}`,
    `
    <form id="place-hold-form" class="form-grid">
      <div class="form-field full">
        <label>Select Pickup Branch</label>
        <select name="pickup_branch_id">
          ${state.branches.map((b) => `<option value="${b.id}">${esc(b.name)} (${esc(b.code)})</option>`).join("")}
        </select>
      </div>
      <div class="form-field full">
        <button class="btn btn-primary" type="submit">Confirm Hold Reservation</button>
      </div>
    </form>
  `
  );
  document.getElementById("place-hold-form").onsubmit = async (e) => {
    e.preventDefault();
    const pickup_branch_id = Number(new FormData(e.target).get("pickup_branch_id"));
    try {
      const res = await api("/api/holds", {
        method: "POST",
        body: JSON.stringify({ catalog_id: catalogId, patron_id: state.opacPatronId, pickup_branch_id }),
      });
      closeModal();
      toast(res.message);
      renderCurrentView();
    } catch (err) {
      toast(err.message, "error");
    }
  };
};

window.showRecordModal = async (catalogId) => {
  const { items } = await api("/api/catalog");
  const item = items.find((i) => i.id === catalogId);
  if (!item) return;
  const marcRows = Object.entries(item.marc21 || {})
    .map(([tag, val]) => `<tr><td><span class="code-pill">${esc(tag)}</span></td><td>${esc(val)}</td></tr>`)
    .join("");
  const copyRows = item.copies
    .map(
      (c) => `<tr>
      <td><span class="code-pill">${esc(c.barcode)}</span></td>
      <td>${esc(c.branch_name)}</td>
      <td>${esc(c.shelf_location)}</td>
      <td>${badge(c.status)}</td>
      <td><button class="btn btn-sm" onclick="showBarcodeLabel('${esc(c.barcode)}', '${esc(item.title)}', '${esc(item.call_number)}', '${esc(c.branch_name)}')">Label</button></td>
    </tr>`
    )
    .join("");

  openModal(
    item.title,
    `
    <p><strong>Author:</strong> ${esc(item.author)} • <strong>Scheme:</strong> ${esc(item.classification_scheme)} (<span class="code-pill">${esc(item.call_number)}</span>)</p>
    <p>${esc(item.description)}</p>
    <h4>Real-Time Branch Holdings</h4>
    <table><thead><tr><th>Barcode</th><th>Branch</th><th>Shelf Location</th><th>Status</th><th>Label</th></tr></thead><tbody>${copyRows}</tbody></table>
    <div style="display:flex;justify-content:space-between;align-items:center;margin-top:16px;">
      <h4 style="margin:0;">MARC21 Bibliographic Record</h4>
      <button class="btn btn-sm" onclick="navigator.clipboard?.writeText(JSON.stringify(${esc(JSON.stringify(item.marc21))}, null, 2));toast('MARC21 JSON copied')">Copy MARC21 JSON</button>
    </div>
    <table style="margin-top:8px;"><thead><tr><th>Tag</th><th>Field Data</th></tr></thead><tbody>${marcRows}</tbody></table>
  `
  );
};

window.showBarcodeLabel = (barcode, title, callNo, branch) => {
  openModal(
    "Printable Asset Barcode & Spine Label",
    `
    <div class="barcode-label-card">
      <div style="font-size:11px;font-weight:700;text-transform:uppercase;color:#475569;">${esc(branch)}</div>
      <div style="font-weight:700;font-size:14px;margin:4px 0 8px;">${esc(title)}</div>
      ${renderBarcodeSvg(barcode)}
      <div style="margin-top:6px;font-family:monospace;font-weight:700;font-size:13px;">CALL #: ${esc(callNo)}</div>
    </div>
    <div style="text-align:center;">
      <button class="btn btn-primary" onclick="window.print()">Print Barcode Label</button>
    </div>
  `
  );
};

async function renderOpacAccount(container) {
  const portal = await api(`/api/patrons/${state.opacPatronId}/portal`);
  const p = portal.patron;
  const activeLoans = portal.loans.filter((l) => l.status !== "Returned");
  const historyLoans = portal.loans.filter((l) => l.status === "Returned");
  const unpaidFines = portal.fines.filter((f) => f.status === "Unpaid");

  container.innerHTML = `
    <div class="kpi-grid">
      <div class="kpi-card">
        <div class="kpi-label">Patron Account</div>
        <div class="kpi-value" style="font-size:20px;">${esc(p.full_name)}</div>
        <div class="kpi-meta">${esc(p.card_number)} • ${esc(p.category)} ${badge(p.status)}</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Current Loans</div>
        <div class="kpi-value">${activeLoans.length} / ${p.borrow_limit}</div>
        <div class="kpi-meta">${p.loan_days}-day loan policy</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Active Holds</div>
        <div class="kpi-value">${portal.holds.filter((h) => ["Waiting", "Ready for Pickup"].includes(h.status)).length}</div>
        <div class="kpi-meta">Home branch: ${esc(p.branch_name)}</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Outstanding Fines</div>
        <div class="kpi-value">${money(p.outstanding_fines)}</div>
        <div class="kpi-meta">Rate: ${money(p.daily_fine)}/day</div>
      </div>
    </div>

    <div class="panel">
      <div class="panel-header"><h3 class="panel-title">My Checked-Out Items (Online Renewals)</h3></div>
      <div class="table-wrap">
        <table>
          <thead><tr><th>Title</th><th>Barcode</th><th>Due Date</th><th>Renewals</th><th>Status</th><th>Action</th></tr></thead>
          <tbody>
            ${
              activeLoans.length
                ? activeLoans
                    .map(
                      (l) => `<tr>
                  <td><strong>${esc(l.title)}</strong><div class="panel-sub">${esc(l.author)}</div></td>
                  <td><span class="code-pill">${esc(l.barcode)}</span></td>
                  <td>${esc(l.due_date)}</td>
                  <td>${l.renewal_count}</td>
                  <td>${badge(l.status)}</td>
                  <td><button class="btn btn-sm btn-primary" onclick="renewLoanAction(${l.id})">Renew Online</button></td>
                </tr>`
                    )
                    .join("")
                : `<tr><td colspan="6" class="panel-sub">No active loans.</td></tr>`
            }
          </tbody>
        </table>
      </div>
    </div>

    <div class="grid-2">
      <div class="panel">
        <div class="panel-header"><h3 class="panel-title">My Holds &amp; Reservations</h3></div>
        <table>
          <thead><tr><th>Title</th><th>Pickup Branch</th><th>Status</th><th>Action</th></tr></thead>
          <tbody>
            ${
              portal.holds.length
                ? portal.holds
                    .map(
                      (h) => `<tr>
                  <td><strong>${esc(h.title)}</strong></td>
                  <td>${esc(h.pickup_branch_name)}</td>
                  <td>${badge(h.status)}</td>
                  <td>${
                    ["Waiting", "Ready for Pickup"].includes(h.status)
                      ? `<button class="btn btn-sm btn-danger" onclick="cancelHoldAction(${h.id})">Cancel</button>`
                      : "—"
                  }</td>
                </tr>`
                    )
                    .join("")
                : `<tr><td colspan="4" class="panel-sub">No holds placed.</td></tr>`
            }
          </tbody>
        </table>
      </div>

      <div class="panel">
        <div class="panel-header"><h3 class="panel-title">Unpaid Fines (Online Settlement)</h3></div>
        <table>
          <thead><tr><th>Reason</th><th>Balance</th><th>Action</th></tr></thead>
          <tbody>
            ${
              unpaidFines.length
                ? unpaidFines
                    .map(
                      (f) => `<tr>
                  <td>${esc(f.reason)}</td>
                  <td><strong>${money(f.amount - f.paid_amount)}</strong></td>
                  <td><button class="btn btn-sm btn-success" onclick="resolveFine(${f.id}, 'pay')">Pay Now</button></td>
                </tr>`
                    )
                    .join("")
                : `<tr><td colspan="3" class="panel-sub">No unpaid fines!</td></tr>`
            }
          </tbody>
        </table>
      </div>
    </div>

    <div class="grid-2">
      <div class="panel">
        <div class="panel-header"><h3 class="panel-title">Borrowing History</h3></div>
        <table>
          <thead><tr><th>Title</th><th>Checked Out</th><th>Returned</th></tr></thead>
          <tbody>
            ${
              historyLoans.length
                ? historyLoans
                    .map((l) => `<tr><td><strong>${esc(l.title)}</strong></td><td>${esc(l.checkout_date)}</td><td>${esc(l.return_date)}</td></tr>`)
                    .join("")
                : `<tr><td colspan="3" class="panel-sub">No past loans recorded.</td></tr>`
            }
          </tbody>
        </table>
      </div>

      <div class="panel">
        <div class="panel-header"><h3 class="panel-title">My Notifications Inbox</h3></div>
        <table>
          <thead><tr><th>Channel</th><th>Subject</th><th>Sent</th></tr></thead>
          <tbody>
            ${
              portal.notices.length
                ? portal.notices
                    .map((n) => `<tr><td><span class="badge badge-neutral">${esc(n.channel)}</span></td><td><strong>${esc(n.subject)}</strong><div class="panel-sub">${esc(n.message)}</div></td><td>${esc(n.sent_at)}</td></tr>`)
                    .join("")
                : `<tr><td colspan="3" class="panel-sub">No messages yet.</td></tr>`
            }
          </tbody>
        </table>
      </div>
    </div>
  `;
}

window.renewLoanAction = async (loanId) => {
  try {
    const res = await api("/api/circulation/renew", { method: "POST", body: JSON.stringify({ loan_id: loanId }) });
    toast(res.message);
    renderCurrentView();
  } catch (e) {
    toast(e.message, "error");
  }
};

window.cancelHoldAction = async (holdId) => {
  try {
    const res = await api(`/api/holds/${holdId}/cancel`, { method: "POST", body: "{}" });
    toast(res.message);
    renderCurrentView();
  } catch (e) {
    toast(e.message, "error");
  }
};

/* ==================== 3. CATALOGING & MARC21 ==================== */
async function renderCataloging(root) {
  const [{ items }, { authorities }] = await Promise.all([
    api(`/api/catalog?q=${encodeURIComponent(state.catSearch)}`),
    api("/api/authorities"),
  ]);

  root.innerHTML = `
    <div class="panel">
      <div class="panel-header">
        <div>
          <h3 class="panel-title">Bibliographic Database &amp; Item Copies</h3>
          <div class="panel-sub">Full CRUD for MARC21 records, Dewey/LC classification, authority control, and RFID/barcodes</div>
        </div>
        <div style="display:flex;gap:8px;flex-wrap:wrap;">
          <button class="btn" id="open-authority-btn">Authority Control (${authorities.length})</button>
          <button class="btn btn-primary" id="new-catalog-btn">+ New MARC21 Record</button>
        </div>
      </div>
      <div class="toolbar">
        <input class="search-input" id="cat-search-input" placeholder="Filter by title, author, ISBN, call number, or barcode..." value="${esc(state.catSearch)}" />
        <button class="btn" id="cat-search-btn">Filter</button>
      </div>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Title &amp; Author</th>
              <th>Format</th>
              <th>Classification / Call #</th>
              <th>ISBN / ISSN</th>
              <th>Copies (Avail / Total)</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            ${items
              .map(
                (item) => `
              <tr>
                <td>
                  <strong>${esc(item.title)}</strong>
                  <div class="panel-sub">${esc(item.author)} • ${esc(item.publisher)} (${esc(item.pub_year || "")})</div>
                </td>
                <td><span class="badge badge-neutral">${esc(item.material_type)}</span></td>
                <td>
                  <span class="code-pill">${esc(item.call_number)}</span>
                  <div class="panel-sub">${esc(item.classification_scheme)}</div>
                </td>
                <td><span class="code-pill">${esc(item.isbn_issn || "—")}</span></td>
                <td>
                  <strong>${item.available_copies} / ${item.total_copies}</strong>
                  <div class="panel-sub">${item.copies.map((c) => esc(c.barcode)).slice(0, 3).join(", ")}${item.copies.length > 3 ? "…" : ""}</div>
                </td>
                <td>
                  <div style="display:flex;gap:6px;flex-wrap:wrap;">
                    <button class="btn btn-sm btn-primary" onclick="openEditCatalogModal(${item.id})">Edit</button>
                    <button class="btn btn-sm" onclick="openCopiesModal(${item.id})">Copies / RFID</button>
                    <button class="btn btn-sm" onclick="showRecordModal(${item.id})">MARC21</button>
                    <button class="btn btn-sm btn-danger" onclick="deleteCatalogItem(${item.id})">Delete</button>
                  </div>
                </td>
              </tr>`
              )
              .join("")}
          </tbody>
        </table>
      </div>
    </div>
  `;

  document.getElementById("cat-search-btn").onclick = () => {
    state.catSearch = document.getElementById("cat-search-input").value;
    renderCurrentView();
  };
  document.getElementById("cat-search-input").onkeydown = (e) => {
    if (e.key === "Enter") {
      state.catSearch = e.target.value;
      renderCurrentView();
    }
  };
  document.getElementById("new-catalog-btn").onclick = () => openCatalogFormModal(null, authorities);
  document.getElementById("open-authority-btn").onclick = () => openAuthorityModal(authorities);
}

window.openEditCatalogModal = async (id) => {
  const [{ items }, { authorities }] = await Promise.all([api("/api/catalog"), api("/api/authorities")]);
  const item = items.find((i) => i.id === id);
  if (item) openCatalogFormModal(item, authorities);
};

function openCatalogFormModal(existing, authorities) {
  const isEdit = Boolean(existing);
  const authorOpts = authorities.filter((a) => a.term_type === "Author").map((a) => `<option value="${esc(a.preferred_term)}">`).join("");
  openModal(
    isEdit ? `Edit Bibliographic Record — ${existing.title}` : "Create Bibliographic Record (MARC21)",
    `
    <form id="cat-form" class="form-grid">
      <div class="form-field full"><label>245 $a Title *</label><input name="title" value="${esc(existing?.title || "")}" required /></div>
      <div class="form-field full"><label>245 $b Subtitle</label><input name="subtitle" value="${esc(existing?.subtitle || "")}" /></div>
      <div class="form-field"><label>100 $a Author (Authority Controlled) *</label><input name="author" list="auth-authors" value="${esc(existing?.author || "")}" required /><datalist id="auth-authors">${authorOpts}</datalist></div>
      <div class="form-field"><label>020 $a ISBN / ISSN</label><input name="isbn_issn" value="${esc(existing?.isbn_issn || "")}" placeholder="978-..." /></div>
      <div class="form-field"><label>Material Format</label>
        <select name="material_type">
          ${["Book", "E-Book", "Audiobook", "DVD", "Journal", "Digital Media"]
            .map((t) => `<option ${existing?.material_type === t ? "selected" : ""}>${t}</option>`)
            .join("")}
        </select>
      </div>
      <div class="form-field"><label>Classification Scheme</label>
        <select name="classification_scheme">
          ${["Dewey Decimal", "Library of Congress"].map((s) => `<option ${existing?.classification_scheme === s ? "selected" : ""}>${s}</option>`).join("")}
        </select>
      </div>
      <div class="form-field"><label>082 $a Call Number *</label><input name="call_number" value="${esc(existing?.call_number || "")}" placeholder="005.133" required /></div>
      <div class="form-field"><label>650 $a Subject Headings</label><input name="subjects" value="${esc(existing?.subjects || "")}" placeholder="Software Architecture; AI" /></div>
      <div class="form-field"><label>260 $b Publisher</label><input name="publisher" value="${esc(existing?.publisher || "")}" /></div>
      <div class="form-field"><label>260 $c Year</label><input name="pub_year" type="number" value="${esc(existing?.pub_year || 2026)}" /></div>
      ${
        !isEdit
          ? `<div class="form-field"><label>Initial Copy Branch</label>
              <select name="branch_id">${state.branches.map((b) => `<option value="${b.id}">${esc(b.name)}</option>`).join("")}</select>
            </div>
            <div class="form-field"><label>Shelf Location</label><input name="shelf_location" value="Main Stacks • A1" /></div>`
          : ""
      }
      <div class="form-field full"><label>520 Summary / Description</label><textarea name="description" rows="2">${esc(existing?.description || "")}</textarea></div>
      <div class="form-field full"><button class="btn btn-primary" type="submit">${isEdit ? "Save MARC21 Changes" : "Save Record & Generate Barcode"}</button></div>
    </form>
  `
  );

  document.getElementById("cat-form").onsubmit = async (e) => {
    e.preventDefault();
    const payload = Object.fromEntries(new FormData(e.target).entries());
    try {
      const res = isEdit
        ? await api(`/api/catalog/${existing.id}`, { method: "PUT", body: JSON.stringify(payload) })
        : await api("/api/catalog", { method: "POST", body: JSON.stringify({ ...payload, add_initial_copy: true }) });
      closeModal();
      toast(res.message);
      renderCurrentView();
    } catch (err) {
      toast(err.message, "error");
    }
  };
}

function openAuthorityModal(authorities) {
  openModal(
    "Authority Control Registry",
    `
    <p class="panel-sub">Standardized preferred headings for Authors, Subjects, and Series across the catalog.</p>
    <form id="auth-add-form" style="display:flex;gap:8px;margin-bottom:14px;">
      <select name="term_type" style="width:130px;"><option>Subject</option><option>Author</option><option>Series</option></select>
      <input name="preferred_term" placeholder="Preferred heading..." required />
      <input name="see_also" placeholder="See also..." />
      <button class="btn btn-primary" type="submit">Add</button>
    </form>
    <table>
      <thead><tr><th>Type</th><th>Preferred Term</th><th>See Also</th><th>Action</th></tr></thead>
      <tbody>
        ${authorities
          .map(
            (a) => `<tr><td><span class="badge badge-primary">${esc(a.term_type)}</span></td><td><strong>${esc(a.preferred_term)}</strong></td><td>${esc(a.see_also || "—")}</td><td><button class="btn btn-sm btn-danger" onclick="deleteAuthorityTerm(${a.id})">Remove</button></td></tr>`
          )
          .join("")}
      </tbody>
    </table>
  `
  );
  document.getElementById("auth-add-form").onsubmit = async (e) => {
    e.preventDefault();
    try {
      const res = await api("/api/authorities", { method: "POST", body: JSON.stringify(Object.fromEntries(new FormData(e.target).entries())) });
      closeModal();
      toast(res.message);
      renderCurrentView();
    } catch (err) {
      toast(err.message, "error");
    }
  };
}

window.deleteAuthorityTerm = async (id) => {
  try {
    const res = await api(`/api/authorities/${id}`, { method: "DELETE" });
    toast(res.message);
    const { authorities } = await api("/api/authorities");
    openAuthorityModal(authorities);
  } catch (err) {
    toast(err.message, "error");
  }
};

window.openCopiesModal = async (catalogId) => {
  const { items } = await api("/api/catalog");
  const item = items.find((i) => i.id === catalogId);
  if (!item) return;

  openModal(
    `Copies, Branch Transfer & RFID — ${item.title}`,
    `
    <form id="add-copy-form" class="form-grid" style="margin-bottom:16px;padding-bottom:14px;border-bottom:1px solid var(--border);">
      <div class="form-field"><label>Branch</label>
        <select name="branch_id">${state.branches.map((b) => `<option value="${b.id}">${esc(b.name)}</option>`).join("")}</select>
      </div>
      <div class="form-field"><label>Shelf Location</label><input name="shelf_location" value="Main Stacks • S1" required /></div>
      <div class="form-field"><label>Barcode (auto if blank)</label><input name="barcode" placeholder="Auto-generated LIB-..." /></div>
      <div class="form-field"><label>RFID Tag (auto if blank)</label><input name="rfid_tag" placeholder="Auto-generated RFID-..." /></div>
      <div class="form-field full"><button class="btn btn-primary" type="submit">+ Add Copy &amp; Assign Barcode/RFID</button></div>
    </form>
    <table>
      <thead><tr><th>Barcode &amp; RFID</th><th>Branch Transfer</th><th>Status &amp; Audit</th><th>Label</th></tr></thead>
      <tbody>
        ${item.copies
          .map(
            (c) => `<tr>
          <td><span class="code-pill">${esc(c.barcode)}</span><div class="panel-sub">${esc(c.rfid_tag)} • Audited ${esc(c.last_audited_at || "—")}</div></td>
          <td>
            <select onchange="updateCopyField(${c.id}, {branch_id: Number(this.value)}, ${catalogId})" style="width:auto;">
              ${state.branches.map((b) => `<option value="${b.id}" ${b.id === c.branch_id ? "selected" : ""}>${esc(b.name)}</option>`).join("")}
            </select>
            <div class="panel-sub">${esc(c.shelf_location)}</div>
          </td>
          <td>
            ${
              c.status !== "Checked Out"
                ? `<select onchange="updateCopyField(${c.id}, {status: this.value}, ${catalogId})" style="width:auto;">
                    ${["Available", "In Processing", "Lost", "Damaged"].map((st) => `<option ${c.status === st ? "selected" : ""}>${st}</option>`).join("")}
                  </select>`
                : badge("Checked Out")
            }
          </td>
          <td><button class="btn btn-sm" onclick="showBarcodeLabel('${esc(c.barcode)}', '${esc(item.title)}', '${esc(item.call_number)}', '${esc(c.branch_name)}')">Print</button></td>
        </tr>`
          )
          .join("")}
      </tbody>
    </table>
  `
  );

  document.getElementById("add-copy-form").onsubmit = async (e) => {
    e.preventDefault();
    const payload = Object.fromEntries(new FormData(e.target).entries());
    payload.catalog_id = catalogId;
    try {
      const res = await api("/api/copies", { method: "POST", body: JSON.stringify(payload) });
      toast(res.message);
      openCopiesModal(catalogId);
      renderCurrentView();
    } catch (err) {
      toast(err.message, "error");
    }
  };
};

window.updateCopyField = async (copyId, patchObj, catalogId) => {
  try {
    const res = await api(`/api/copies/${copyId}`, { method: "PATCH", body: JSON.stringify(patchObj) });
    toast(res.message);
    openCopiesModal(catalogId);
    renderCurrentView();
  } catch (err) {
    toast(err.message, "error");
  }
};

window.deleteCatalogItem = async (id) => {
  if (!confirm("Delete this bibliographic record and its available copies?")) return;
  try {
    const res = await api(`/api/catalog/${id}`, { method: "DELETE" });
    toast(res.message);
    renderCurrentView();
  } catch (err) {
    toast(err.message, "error");
  }
};

/* ==================== 4. CIRCULATION, HOLDS & FINES ==================== */
async function renderCirculation(root) {
  const [circ, patronsRes, catRes] = await Promise.all([
    api("/api/circulation"),
    api("/api/patrons"),
    api("/api/catalog"),
  ]);
  updateOverdueBadge(circ.loans.filter((l) => l.status === "Overdue").length);
  const availableCopies = catRes.items.flatMap((i) =>
    i.copies.filter((c) => c.status === "Available" || c.status === "On Hold").map((c) => ({ ...c, title: i.title }))
  );

  root.innerHTML = `
    <div class="subtabs">
      <button class="subtab ${state.circTab === "desk" ? "active" : ""}" onclick="switchCircTab('desk')">Check-Out / Loans (${circ.loans.filter((l) => l.status !== "Returned").length})</button>
      <button class="subtab ${state.circTab === "holds" ? "active" : ""}" onclick="switchCircTab('holds')">Holds Queue (${circ.holds.filter((h) => ["Waiting", "Ready for Pickup"].includes(h.status)).length})</button>
      <button class="subtab ${state.circTab === "fines" ? "active" : ""}" onclick="switchCircTab('fines')">Fines Ledger (${circ.fines.filter((f) => f.status === "Unpaid").length} Unpaid)</button>
      <button class="subtab ${state.circTab === "notices" ? "active" : ""}" onclick="switchCircTab('notices')">Automated Notices (${circ.notices.length})</button>
    </div>
    <div id="circ-tab-content"></div>
  `;

  const body = document.getElementById("circ-tab-content");
  if (state.circTab === "desk") {
    const lf = state.loanFilter;
    const filteredLoans = circ.loans.filter((l) => {
      if (lf.status && l.status !== lf.status) return false;
      if (lf.q) {
        const hay = `${l.title} ${l.barcode} ${l.patron_name} ${l.card_number}`.toLowerCase();
        if (!hay.includes(lf.q.toLowerCase())) return false;
      }
      return true;
    });

    body.innerHTML = `
      <div class="grid-2">
        <div class="panel">
          <h3 class="panel-title">Check-Out Terminal</h3>
          <p class="panel-sub">Enforces patron category rules, borrowing quota, and holds</p>
          <div class="form-grid" style="margin-top:12px;">
            <div class="form-field">
              <label>Select Patron</label>
              <select id="co-patron">
                ${patronsRes.patrons
                  .map((p) => `<option value="${p.id}">${esc(p.full_name)} (${esc(p.card_number)} • ${p.active_loans}/${p.borrow_limit})</option>`)
                  .join("")}
              </select>
            </div>
            <div class="form-field">
              <label>Select Available / Held Copy</label>
              <select id="co-copy">
                ${availableCopies.map((c) => `<option value="${c.id}">${esc(c.barcode)} — ${esc(c.title)} (${esc(c.status)})</option>`).join("")}
              </select>
            </div>
          </div>
          <div id="co-patron-card"></div>
          <button class="btn btn-primary" style="margin-top:12px;" id="circ-do-checkout">Process Check-Out</button>
        </div>

        <div class="panel">
          <h3 class="panel-title">Fast Barcode / RFID Check-In</h3>
          <p class="panel-sub">Auto-computes overdue fines and promotes waiting holds</p>
          <div class="form-field" style="margin-top:12px;">
            <label>Scan or Enter Barcode / RFID Tag</label>
            <input id="ci-barcode" placeholder="e.g. LIB-10001 or RFID-A001" />
          </div>
          <div style="display:flex;gap:10px;margin-top:12px;">
            <button class="btn btn-success" id="circ-do-checkin">Check In Item</button>
            <button class="btn" onclick="openSelfCheckKiosk()">Launch Kiosk Mode</button>
          </div>
        </div>
      </div>

      <div class="panel">
        <div class="panel-header"><h3 class="panel-title">Active &amp; Historical Loans</h3></div>
        <div class="toolbar">
          <input class="search-input" id="loan-q" placeholder="Filter loans by title, barcode, or patron..." value="${esc(lf.q)}" />
          <select id="loan-st">
            <option value="">All Statuses</option>
            ${["Overdue", "Active", "Returned"].map((s) => `<option ${lf.status === s ? "selected" : ""}>${s}</option>`).join("")}
          </select>
        </div>
        <div class="table-wrap">
          <table>
            <thead><tr><th>Item &amp; Barcode</th><th>Patron</th><th>Checkout</th><th>Due Date</th><th>Renewals</th><th>Fine</th><th>Status</th><th>Actions</th></tr></thead>
            <tbody>
              ${filteredLoans
                .map(
                  (l) => `<tr>
                <td><strong>${esc(l.title)}</strong><div class="panel-sub"><span class="code-pill">${esc(l.barcode)}</span></div></td>
                <td>${esc(l.patron_name)}<div class="panel-sub">${esc(l.card_number)}</div></td>
                <td>${esc(l.checkout_date)}</td>
                <td>${esc(l.due_date)}</td>
                <td>${l.renewal_count}</td>
                <td>${money(l.fine_accrued)}</td>
                <td>${badge(l.status)}</td>
                <td>
                  ${
                    l.status !== "Returned"
                      ? `<div style="display:flex;gap:6px;">
                          <button class="btn btn-sm btn-success" onclick="checkinLoan(${l.id})">Return</button>
                          <button class="btn btn-sm" onclick="renewLoanAction(${l.id})">Renew</button>
                        </div>`
                      : `<span class="panel-sub">Returned ${esc(l.return_date)}</span>`
                  }
                </td>
              </tr>`
                )
                .join("")}
            </tbody>
          </table>
        </div>
      </div>
    `;

    const renderCoPreview = () => {
      const pid = Number(document.getElementById("co-patron").value);
      const p = patronsRes.patrons.find((x) => x.id === pid);
      if (!p) return;
      document.getElementById("co-patron-card").innerHTML = `
        <div class="patron-preview-box">
          <div style="display:flex;align-items:center;gap:10px;">
            <div class="avatar-circle">${esc(initials(p.full_name))}</div>
            <div>
              <strong>${esc(p.full_name)}</strong> ${badge(p.status)}
              <div class="panel-sub">${esc(p.category)} (${p.loan_days}d loan) • Quota: ${p.active_loans}/${p.borrow_limit} • Fines: ${money(p.outstanding_fines)}</div>
            </div>
          </div>
        </div>`;
    };
    renderCoPreview();
    document.getElementById("co-patron").onchange = renderCoPreview;
    document.getElementById("loan-st").onchange = (e) => {
      state.loanFilter.status = e.target.value;
      renderCurrentView();
    };
    document.getElementById("loan-q").onkeydown = (e) => {
      if (e.key === "Enter") {
        state.loanFilter.q = e.target.value;
        renderCurrentView();
      }
    };

    document.getElementById("circ-do-checkout").onclick = async () => {
      try {
        const res = await api("/api/circulation/checkout", {
          method: "POST",
          body: JSON.stringify({
            patron_id: Number(document.getElementById("co-patron").value),
            copy_id: Number(document.getElementById("co-copy").value),
          }),
        });
        toast(res.message);
        renderCurrentView();
      } catch (e) {
        toast(e.message, "error");
      }
    };
    document.getElementById("circ-do-checkin").onclick = async () => {
      try {
        const res = await api("/api/circulation/checkin", {
          method: "POST",
          body: JSON.stringify({ barcode: document.getElementById("ci-barcode").value.trim() }),
        });
        toast(res.message);
        renderCurrentView();
      } catch (e) {
        toast(e.message, "error");
      }
    };
  } else if (state.circTab === "holds") {
    body.innerHTML = `
      <div class="panel">
        <div class="panel-header"><h3 class="panel-title">Holds &amp; Reservations Queue</h3></div>
        <div class="table-wrap">
          <table>
            <thead><tr><th>Title</th><th>Patron</th><th>Pickup Branch</th><th>Assigned Copy</th><th>Requested</th><th>Expires</th><th>Status</th><th>Actions</th></tr></thead>
            <tbody>
              ${circ.holds
                .map(
                  (h) => `<tr>
                <td><strong>${esc(h.title)}</strong></td>
                <td>${esc(h.patron_name)} (${esc(h.card_number)})</td>
                <td>${esc(h.pickup_branch_name)}</td>
                <td>${h.assigned_barcode ? `<span class="code-pill">${esc(h.assigned_barcode)}</span>` : "—"}</td>
                <td>${esc(h.request_date)}</td>
                <td>${esc(h.expiry_date || "—")}</td>
                <td>${badge(h.status)}</td>
                <td>
                  <div style="display:flex;gap:6px;flex-wrap:wrap;">
                    ${
                      h.status === "Ready for Pickup" && h.copy_id
                        ? `<button class="btn btn-sm btn-primary" onclick="fulfillHoldCheckout(${h.patron_id}, ${h.copy_id})">Fulfill Check-Out</button>`
                        : ""
                    }
                    ${
                      ["Waiting", "Ready for Pickup"].includes(h.status)
                        ? `<button class="btn btn-sm btn-danger" onclick="cancelHoldAction(${h.id})">Cancel</button>`
                        : "—"
                    }
                  </div>
                </td>
              </tr>`
                )
                .join("")}
            </tbody>
          </table>
        </div>
      </div>
    `;
  } else if (state.circTab === "fines") {
    body.innerHTML = `
      <div class="panel">
        <div class="panel-header">
          <div>
            <h3 class="panel-title">Fines &amp; Fees Financial Ledger</h3>
            <div class="panel-sub">Overdue fees, lost/damaged charges, partial payments, and automatic account reactivation</div>
          </div>
          <button class="btn btn-primary" id="assess-fine-btn">+ Assess Manual Charge</button>
        </div>
        <div class="table-wrap">
          <table>
            <thead><tr><th>Patron</th><th>Reason</th><th>Amount</th><th>Paid</th><th>Remaining</th><th>Status</th><th>Actions</th></tr></thead>
            <tbody>
              ${circ.fines
                .map((f) => {
                  const rem = Math.max(0, f.amount - f.paid_amount);
                  return `<tr>
                  <td><strong>${esc(f.patron_name)}</strong><div class="panel-sub">${esc(f.card_number)}</div></td>
                  <td>${esc(f.reason)}</td>
                  <td>${money(f.amount)}</td>
                  <td>${money(f.paid_amount)}</td>
                  <td><strong>${money(rem)}</strong></td>
                  <td>${badge(f.status)}</td>
                  <td>
                    ${
                      f.status === "Unpaid"
                        ? `<div style="display:flex;gap:6px;flex-wrap:wrap;">
                            <button class="btn btn-sm btn-success" onclick="resolveFine(${f.id}, 'pay')">Pay Full</button>
                            <button class="btn btn-sm" onclick="partialPayModal(${f.id}, ${rem})">Partial</button>
                            <button class="btn btn-sm btn-warning" onclick="resolveFine(${f.id}, 'waive')">Waive</button>
                          </div>`
                        : `<span class="panel-sub">${esc(f.resolved_at || "")}</span>`
                    }
                  </td>
                </tr>`;
                })
                .join("")}
            </tbody>
          </table>
        </div>
      </div>
    `;

    document.getElementById("assess-fine-btn").onclick = () => {
      openModal(
        "Assess Manual Fine / Replacement Fee",
        `
        <form id="manual-fine-form" class="form-grid">
          <div class="form-field full"><label>Patron</label>
            <select name="patron_id">${patronsRes.patrons.map((p) => `<option value="${p.id}">${esc(p.full_name)} (${esc(p.card_number)})</option>`).join("")}</select>
          </div>
          <div class="form-field"><label>Reason *</label><input name="reason" placeholder="Damaged cover / Lost item fee" required /></div>
          <div class="form-field"><label>Amount ($) *</label><input name="amount" type="number" step="0.01" min="0.50" value="15.00" required /></div>
          <div class="form-field full"><button class="btn btn-primary" type="submit">Record Charge</button></div>
        </form>
      `
      );
      document.getElementById("manual-fine-form").onsubmit = async (e) => {
        e.preventDefault();
        try {
          const res = await api("/api/fines", { method: "POST", body: JSON.stringify(Object.fromEntries(new FormData(e.target).entries())) });
          closeModal();
          toast(res.message);
          renderCurrentView();
        } catch (err) {
          toast(err.message, "error");
        }
      };
    };
  } else {
    body.innerHTML = `
      <div class="panel">
        <div class="panel-header">
          <div>
            <h3 class="panel-title">Automated Overdue &amp; Hold Notifications</h3>
            <div class="panel-sub">Email &amp; SMS dispatch log triggered by circulation rules</div>
          </div>
          <div style="display:flex;gap:8px;">
            <button class="btn btn-primary btn-sm" onclick="dispatchOverdue('Email')">Dispatch Email Reminders</button>
            <button class="btn btn-sm" onclick="dispatchOverdue('SMS')">Dispatch SMS Reminders</button>
          </div>
        </div>
        <table>
          <thead><tr><th>Sent At</th><th>Channel</th><th>Type</th><th>Patron</th><th>Subject &amp; Message</th></tr></thead>
          <tbody>
            ${circ.notices
              .map(
                (n) => `<tr>
              <td><span class="panel-sub">${esc(n.sent_at)}</span></td>
              <td><span class="badge badge-neutral">${esc(n.channel)}</span></td>
              <td>${esc(n.notice_type)}</td>
              <td><strong>${esc(n.patron_name)}</strong></td>
              <td><strong>${esc(n.subject)}</strong><div class="panel-sub">${esc(n.message)}</div></td>
            </tr>`
              )
              .join("")}
          </tbody>
        </table>
      </div>
    `;
  }
}

window.switchCircTab = (tab) => {
  state.circTab = tab;
  renderCurrentView();
};
window.fulfillHoldCheckout = async (patronId, copyId) => {
  try {
    const res = await api("/api/circulation/checkout", { method: "POST", body: JSON.stringify({ patron_id: patronId, copy_id: copyId }) });
    toast(res.message);
    renderCurrentView();
  } catch (e) {
    toast(e.message, "error");
  }
};
window.partialPayModal = (fineId, remaining) => {
  openModal(
    "Record Partial Fine Payment",
    `
    <form id="partial-pay-form" class="form-grid">
      <div class="form-field full"><label>Remaining Balance: ${money(remaining)}</label><input name="amount" type="number" step="0.01" min="0.01" max="${remaining}" value="${(remaining / 2).toFixed(2)}" required /></div>
      <div class="form-field full"><button class="btn btn-success" type="submit">Apply Payment</button></div>
    </form>
  `
  );
  document.getElementById("partial-pay-form").onsubmit = async (e) => {
    e.preventDefault();
    try {
      const amount = Number(new FormData(e.target).get("amount"));
      const res = await api(`/api/fines/${fineId}/partial`, { method: "POST", body: JSON.stringify({ amount }) });
      closeModal();
      toast(res.message);
      renderCurrentView();
    } catch (err) {
      toast(err.message, "error");
    }
  };
};
window.checkinLoan = async (loanId) => {
  try {
    const res = await api("/api/circulation/checkin", { method: "POST", body: JSON.stringify({ loan_id: loanId }) });
    toast(res.message);
    renderCurrentView();
  } catch (e) {
    toast(e.message, "error");
  }
};
window.resolveFine = async (fineId, action) => {
  try {
    const res = await api(`/api/fines/${fineId}/${action}`, { method: "POST", body: "{}" });
    toast(res.message);
    renderCurrentView();
  } catch (e) {
    toast(e.message, "error");
  }
};
window.dispatchOverdue = async (channel) => {
  try {
    const res = await api("/api/notices/send-overdue", { method: "POST", body: JSON.stringify({ channel }) });
    toast(res.message);
    renderCurrentView();
  } catch (e) {
    toast(e.message, "error");
  }
};

/* ==================== 5. PATRONS & MEMBERS ==================== */
async function renderPatrons(root) {
  const { patrons } = await api("/api/patrons");
  const pf = state.patronFilter;
  const filtered = patrons.filter((p) => {
    if (pf.category && p.category !== pf.category) return false;
    if (pf.status && p.status !== pf.status) return false;
    if (pf.q && !`${p.full_name} ${p.card_number} ${p.email}`.toLowerCase().includes(pf.q.toLowerCase())) return false;
    return true;
  });

  root.innerHTML = `
    <div class="panel">
      <div class="panel-header">
        <div>
          <h3 class="panel-title">Member &amp; Patron Directory</h3>
          <div class="panel-sub">Borrowing limits, category rules, edit profiles, and digital library cards</div>
        </div>
        <button class="btn btn-primary" id="add-patron-btn">+ Register New Patron</button>
      </div>
      <div class="toolbar">
        <input class="search-input" id="pat-q" placeholder="Search name, card number, or email..." value="${esc(pf.q)}" />
        <select id="pat-cat">
          <option value="">All Categories</option>
          ${Object.keys(state.patronRules).map((k) => `<option ${pf.category === k ? "selected" : ""}>${k}</option>`).join("")}
        </select>
        <select id="pat-st">
          <option value="">All Statuses</option>
          ${["Active", "Suspended", "Expired"].map((s) => `<option ${pf.status === s ? "selected" : ""}>${s}</option>`).join("")}
        </select>
      </div>
      <div class="table-wrap">
        <table>
          <thead><tr><th>Card #</th><th>Patron</th><th>Category</th><th>Home Branch</th><th>Quota</th><th>Fines</th><th>Status</th><th>Actions</th></tr></thead>
          <tbody>
            ${filtered
              .map(
                (p) => `<tr>
              <td><span class="code-pill">${esc(p.card_number)}</span></td>
              <td>
                <div style="display:flex;align-items:center;gap:9px;">
                  <div class="avatar-circle" style="width:32px;height:32px;font-size:12px;">${esc(initials(p.full_name))}</div>
                  <div><strong>${esc(p.full_name)}</strong><div class="panel-sub">${esc(p.email)}</div></div>
                </div>
              </td>
              <td><span class="badge badge-neutral">${esc(p.category)}</span></td>
              <td>${esc(p.branch_name)}</td>
              <td><strong>${p.active_loans} / ${p.borrow_limit}</strong><div class="panel-sub">${p.loan_days}d rule</div></td>
              <td>${p.outstanding_fines > 0 ? `<strong style="color:var(--danger)">${money(p.outstanding_fines)}</strong>` : "$0.00"}</td>
              <td>${badge(p.status)}</td>
              <td>
                <div style="display:flex;gap:6px;flex-wrap:wrap;">
                  <button class="btn btn-sm btn-primary" onclick="openEditPatronModal(${p.id})">Edit</button>
                  <button class="btn btn-sm" onclick="showLibraryCardModal(${p.id})">Card</button>
                  <button class="btn btn-sm" onclick="openPatronPortalDirect(${p.id})">Portal</button>
                </div>
              </td>
            </tr>`
              )
              .join("")}
          </tbody>
        </table>
      </div>
    </div>
  `;

  window.__patronsCache = patrons;
  document.getElementById("pat-cat").onchange = (e) => {
    state.patronFilter.category = e.target.value;
    renderCurrentView();
  };
  document.getElementById("pat-st").onchange = (e) => {
    state.patronFilter.status = e.target.value;
    renderCurrentView();
  };
  document.getElementById("pat-q").onkeydown = (e) => {
    if (e.key === "Enter") {
      state.patronFilter.q = e.target.value;
      renderCurrentView();
    }
  };
  document.getElementById("add-patron-btn").onclick = () => openPatronFormModal(null);
}

window.openEditPatronModal = (id) => {
  const p = (window.__patronsCache || []).find((x) => x.id === id);
  if (p) openPatronFormModal(p);
};

function openPatronFormModal(existing) {
  const isEdit = Boolean(existing);
  openModal(
    isEdit ? `Edit Patron — ${existing.full_name}` : "Register Library Patron",
    `
    <form id="patron-form" class="form-grid">
      <div class="form-field"><label>Full Name *</label><input name="full_name" value="${esc(existing?.full_name || "")}" required /></div>
      <div class="form-field"><label>Email *</label><input name="email" type="email" value="${esc(existing?.email || "")}" required /></div>
      <div class="form-field"><label>Phone</label><input name="phone" value="${esc(existing?.phone || "")}" /></div>
      <div class="form-field"><label>Category</label>
        <select name="category">
          ${Object.entries(state.patronRules)
            .map(([k, r]) => `<option value="${k}" ${existing?.category === k ? "selected" : ""}>${k} (${r.borrow_limit} items / ${r.loan_days}d)</option>`)
            .join("")}
        </select>
      </div>
      <div class="form-field"><label>Home Branch</label>
        <select name="branch_id">${state.branches.map((b) => `<option value="${b.id}" ${existing?.branch_id === b.id ? "selected" : ""}>${esc(b.name)}</option>`).join("")}</select>
      </div>
      <div class="form-field"><label>Account Status</label>
        <select name="status">${["Active", "Suspended", "Expired"].map((s) => `<option ${existing?.status === s ? "selected" : ""}>${s}</option>`).join("")}</select>
      </div>
      <div class="form-field full"><label>Notes</label><input name="notes" value="${esc(existing?.notes || "")}" /></div>
      <div class="form-field full"><button class="btn btn-primary" type="submit">${isEdit ? "Update Patron Profile" : "Register Patron"}</button></div>
    </form>
  `
  );
  document.getElementById("patron-form").onsubmit = async (e) => {
    e.preventDefault();
    const payload = Object.fromEntries(new FormData(e.target).entries());
    try {
      const res = isEdit
        ? await api(`/api/patrons/${existing.id}`, { method: "PUT", body: JSON.stringify(payload) })
        : await api("/api/patrons", { method: "POST", body: JSON.stringify(payload) });
      closeModal();
      toast(res.message);
      renderCurrentView();
    } catch (err) {
      toast(err.message, "error");
    }
  };
}

window.showLibraryCardModal = (id) => {
  const p = (window.__patronsCache || []).find((x) => x.id === id);
  if (!p) return;
  openModal(
    "Digital Patron Library Card",
    `
    <div class="library-id-card">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:14px;">
        <strong>LIBEROCORE PUBLIC &amp; ACADEMIC</strong>
        <span class="badge" style="background:rgba(255,255,255,0.2);color:#fff;">${esc(p.category)}</span>
      </div>
      <div style="font-size:20px;font-weight:700;margin-bottom:4px;">${esc(p.full_name)}</div>
      <div style="font-size:12.5px;opacity:0.85;margin-bottom:14px;">Home Branch: ${esc(p.branch_name)} • Limit: ${p.borrow_limit} items</div>
      <div style="background:#fff;border-radius:8px;padding:8px;text-align:center;">
        ${renderBarcodeSvg(p.card_number)}
      </div>
    </div>
    <div style="text-align:center;"><button class="btn btn-primary" onclick="window.print()">Print Member Card</button></div>
  `
  );
};

window.openPatronPortalDirect = (id) => {
  state.opacPatronId = id;
  state.opacTab = "account";
  setView("opac");
};

/* ==================== 6. ACQUISITIONS & BUDGETS ==================== */
async function renderAcquisitions(root) {
  const { vendors, budgets, orders } = await api("/api/acquisitions");

  root.innerHTML = `
    <div class="panel">
      <div class="panel-header">
        <div>
          <h3 class="panel-title">Institutional Funds &amp; Budgets</h3>
          <div class="panel-sub">Encumbrance accounting &amp; fiscal year fund allocation</div>
        </div>
        <button class="btn btn-sm btn-primary" id="new-budget-btn">+ New Budget Fund</button>
      </div>
      <div class="grid-2" style="margin-bottom:0;">
        ${budgets
          .map((b) => {
            const usedPct = Math.min(100, Math.round(((b.expended + b.encumbered) / b.allocated) * 100));
            const remaining = b.allocated - b.encumbered - b.expended;
            return `
            <div style="padding:14px;border:1px solid var(--border);border-radius:var(--radius-sm);background:var(--surface-alt);">
              <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
                <div><span class="code-pill">${esc(b.fund_code)}</span> <strong style="margin-left:6px;">${esc(b.name)}</strong></div>
                <button class="btn btn-sm" onclick="topupBudgetModal(${b.id}, '${esc(b.fund_code)}')">+ Top Up</button>
              </div>
              <div style="display:flex;gap:14px;margin:10px 0 8px;font-size:12.5px;flex-wrap:wrap;">
                <span>Allocated: <strong>${money(b.allocated)}</strong></span>
                <span>Expended: <strong>${money(b.expended)}</strong></span>
                <span>Encumbered: <strong>${money(b.encumbered)}</strong></span>
                <span style="color:var(--success)">Avail: <strong>${money(remaining)}</strong></span>
              </div>
              <div class="progress-track"><div class="progress-fill" style="width:${usedPct}%"></div></div>
            </div>`;
          })
          .join("")}
      </div>
    </div>

    <div class="panel">
      <div class="panel-header">
        <div>
          <h3 class="panel-title">Purchase Orders &amp; Vendor MARC Receiving</h3>
          <div class="panel-sub">Receiving a PO settles fund expenditure and auto-catalogs copies into inventory</div>
        </div>
        <div style="display:flex;gap:8px;flex-wrap:wrap;">
          <button class="btn" id="view-vendors-btn">Manage Vendors (${vendors.length})</button>
          <button class="btn btn-primary" id="new-po-btn">+ Create Purchase Order</button>
        </div>
      </div>
      <div class="table-wrap">
        <table>
          <thead><tr><th>PO #</th><th>Title &amp; Author</th><th>Vendor / Template</th><th>Budget Fund</th><th>Qty &times; Price</th><th>Total</th><th>Status</th><th>Workflow Action</th></tr></thead>
          <tbody>
            ${orders
              .map(
                (o) => `<tr>
              <td><span class="code-pill">${esc(o.po_number)}</span></td>
              <td><strong>${esc(o.title)}</strong><div class="panel-sub">${esc(o.author)} • ${esc(o.material_type)}</div></td>
              <td>${esc(o.vendor_name)}<div class="panel-sub">${esc(o.order_template)}</div></td>
              <td><span class="code-pill">${esc(o.fund_code)}</span></td>
              <td>${o.quantity} &times; ${money(o.unit_price)}</td>
              <td><strong>${money(o.total_amount)}</strong></td>
              <td>${badge(o.status)}</td>
              <td>
                <div style="display:flex;gap:6px;flex-wrap:wrap;">
                  ${o.status === "Pending Approval" ? `<button class="btn btn-sm btn-primary" onclick="poAction(${o.id}, 'Ordered')">Approve &amp; Order</button>` : ""}
                  ${o.status === "Ordered" ? `<button class="btn btn-sm btn-success" onclick="poAction(${o.id}, 'Received & Cataloged')">Receive &amp; Auto-Catalog</button>` : ""}
                  ${["Pending Approval", "Ordered"].includes(o.status) ? `<button class="btn btn-sm btn-danger" onclick="poAction(${o.id}, 'Cancelled')">Cancel</button>` : ""}
                </div>
              </td>
            </tr>`
              )
              .join("")}
          </tbody>
        </table>
      </div>
    </div>
  `;

  document.getElementById("new-budget-btn").onclick = () => {
    openModal(
      "Create Institutional Budget Fund",
      `
      <form id="budget-form" class="form-grid">
        <div class="form-field"><label>Fund Code *</label><input name="fund_code" placeholder="ARTS-2026" required /></div>
        <div class="form-field"><label>Fund Name *</label><input name="name" placeholder="Arts & Humanities" required /></div>
        <div class="form-field"><label>Fiscal Year</label><input name="fiscal_year" value="FY 2026" /></div>
        <div class="form-field"><label>Initial Allocation ($)</label><input name="allocated" type="number" min="100" value="25000" required /></div>
        <div class="form-field full"><button class="btn btn-primary" type="submit">Create Budget Fund</button></div>
      </form>
    `
    );
    document.getElementById("budget-form").onsubmit = async (e) => {
      e.preventDefault();
      try {
        const res = await api("/api/acquisitions/budgets", { method: "POST", body: JSON.stringify(Object.fromEntries(new FormData(e.target).entries())) });
        closeModal();
        toast(res.message);
        renderCurrentView();
      } catch (err) {
        toast(err.message, "error");
      }
    };
  };

  document.getElementById("new-po-btn").onclick = () => {
    openModal(
      "Create Purchase Order (Acquisitions)",
      `
      <form id="po-form" class="form-grid">
        <div class="form-field full"><label>Title *</label><input name="title" required /></div>
        <div class="form-field"><label>Author *</label><input name="author" required /></div>
        <div class="form-field"><label>ISBN / ISSN</label><input name="isbn_issn" /></div>
        <div class="form-field"><label>Vendor</label><select name="vendor_id">${vendors.map((v) => `<option value="${v.id}">${esc(v.name)}</option>`).join("")}</select></div>
        <div class="form-field"><label>Budget Fund</label><select name="budget_id">${budgets.map((b) => `<option value="${b.id}">${esc(b.fund_code)} — ${esc(b.name)}</option>`).join("")}</select></div>
        <div class="form-field"><label>Receiving Branch</label><select name="branch_id">${state.branches.map((b) => `<option value="${b.id}">${esc(b.name)}</option>`).join("")}</select></div>
        <div class="form-field"><label>Format</label><select name="material_type"><option>Book</option><option>E-Book</option><option>Audiobook</option><option>DVD</option></select></div>
        <div class="form-field"><label>Quantity</label><input name="quantity" type="number" min="1" value="2" required /></div>
        <div class="form-field"><label>Unit Price ($)</label><input name="unit_price" type="number" step="0.01" min="1" value="32.50" required /></div>
        <div class="form-field"><label>Order Template</label><select name="order_template"><option>Standard Firm Order</option><option>Academic Approval Plan</option><option>Popular Standing Order</option></select></div>
        <div class="form-field"><label>Call Number</label><input name="call_number" value="005.1 NEW" /></div>
        <div class="form-field full"><button class="btn btn-primary" type="submit">Submit PO &amp; Encumber Funds</button></div>
      </form>
    `
    );
    document.getElementById("po-form").onsubmit = async (e) => {
      e.preventDefault();
      try {
        const res = await api("/api/acquisitions/orders", { method: "POST", body: JSON.stringify(Object.fromEntries(new FormData(e.target).entries())) });
        closeModal();
        toast(res.message);
        renderCurrentView();
      } catch (err) {
        toast(err.message, "error");
      }
    };
  };

  document.getElementById("view-vendors-btn").onclick = () => {
    openModal(
      "Library Vendors & Suppliers",
      `
      <form id="vendor-form" class="form-grid" style="margin-bottom:14px;padding-bottom:14px;border-bottom:1px solid var(--border);">
        <div class="form-field"><label>Vendor Name *</label><input name="name" required /></div>
        <div class="form-field"><label>Contact Person</label><input name="contact_person" /></div>
        <div class="form-field"><label>Email</label><input name="email" type="email" /></div>
        <div class="form-field"><label>Lead Time (days) / Discount %</label><div style="display:flex;gap:8px;"><input name="lead_time_days" type="number" value="7" /><input name="discount_pct" type="number" value="15" /></div></div>
        <div class="form-field full"><button class="btn btn-primary" type="submit">+ Add Approved Vendor</button></div>
      </form>
      <table><thead><tr><th>Vendor</th><th>Contact</th><th>Lead Time</th><th>Discount</th></tr></thead><tbody>
        ${vendors.map((v) => `<tr><td><strong>${esc(v.name)}</strong><div class="panel-sub">${esc(v.email)}</div></td><td>${esc(v.contact_person)}</td><td>${v.lead_time_days}d</td><td>${v.discount_pct}%</td></tr>`).join("")}
      </tbody></table>`
    );
    document.getElementById("vendor-form").onsubmit = async (e) => {
      e.preventDefault();
      try {
        const res = await api("/api/acquisitions/vendors", { method: "POST", body: JSON.stringify(Object.fromEntries(new FormData(e.target).entries())) });
        closeModal();
        toast(res.message);
        renderCurrentView();
      } catch (err) {
        toast(err.message, "error");
      }
    };
  };
}

window.topupBudgetModal = (budgetId, code) => {
  openModal(
    `Top Up Budget Fund — ${code}`,
    `
    <form id="topup-form" class="form-grid">
      <div class="form-field full"><label>Additional Allocation ($)</label><input name="amount" type="number" step="100" min="100" value="5000" required /></div>
      <div class="form-field full"><button class="btn btn-primary" type="submit">Apply Fund Top-Up</button></div>
    </form>
  `
  );
  document.getElementById("topup-form").onsubmit = async (e) => {
    e.preventDefault();
    try {
      const res = await api(`/api/acquisitions/budgets/${budgetId}/topup`, {
        method: "POST",
        body: JSON.stringify({ amount: Number(new FormData(e.target).get("amount")) }),
      });
      closeModal();
      toast(res.message);
      renderCurrentView();
    } catch (err) {
      toast(err.message, "error");
    }
  };
};

window.poAction = async (poId, status) => {
  try {
    const res = await api(`/api/acquisitions/orders/${poId}/status`, { method: "POST", body: JSON.stringify({ status }) });
    toast(res.message);
    renderCurrentView();
  } catch (err) {
    toast(err.message, "error");
  }
};

/* ==================== 7. SERIALS MANAGEMENT ==================== */
async function renderSerials(root) {
  const { subscriptions } = await api("/api/serials");

  root.innerHTML = `
    <div class="panel">
      <div class="panel-header">
        <div>
          <h3 class="panel-title">Serials &amp; Periodical Subscriptions</h3>
          <div class="panel-sub">Issue check-in, vendor claims, internal routing slips, and bindery preparation</div>
        </div>
        <button class="btn btn-primary" id="new-serial-btn">+ Add Subscription</button>
      </div>
    </div>

    ${subscriptions
      .map(
        (sub) => `
      <div class="panel">
        <div class="panel-header">
          <div>
            <h3 class="panel-title">${esc(sub.title)} <span class="code-pill">ISSN ${esc(sub.issn)}</span></h3>
            <div class="panel-sub">${esc(sub.publisher)} • ${esc(sub.frequency)} • ${esc(sub.branch_name)} • Annual: ${money(sub.annual_cost)}</div>
            <div class="panel-sub"><strong>Routing List:</strong> ${esc(sub.routing_list)}</div>
          </div>
          <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
            ${badge(sub.status)}
            <button class="btn btn-sm" onclick="toggleSerialStatus(${sub.id}, '${sub.status === "Active" ? "Paused" : "Active"}')">${sub.status === "Active" ? "Pause" : "Resume"}</button>
            <button class="btn btn-sm" onclick="printRoutingSlip('${esc(sub.title)}', '${esc(sub.issn)}', '${esc(sub.routing_list)}')">Routing Slip</button>
            <button class="btn btn-sm btn-primary" onclick="openAddIssueModal(${sub.id}, '${esc(sub.title)}')">+ Schedule Issue</button>
          </div>
        </div>
        <div class="table-wrap">
          <table>
            <thead><tr><th>Volume</th><th>Issue #</th><th>Expected</th><th>Received</th><th>Claims</th><th>Status</th><th>Actions</th></tr></thead>
            <tbody>
              ${sub.issues
                .map(
                  (iss) => `<tr>
                <td><strong>${esc(iss.volume)}</strong></td>
                <td>${esc(iss.issue_number)}</td>
                <td>${esc(iss.expected_date)}</td>
                <td>${esc(iss.received_date || "—")}</td>
                <td>${iss.claim_count}</td>
                <td>${badge(iss.status)}</td>
                <td>
                  <div style="display:flex;gap:6px;flex-wrap:wrap;">
                    ${["Expected", "Late / Claimed"].includes(iss.status) ? `<button class="btn btn-sm btn-success" onclick="serialAction(${iss.id}, 'checkin')">Check In</button>` : ""}
                    ${["Expected", "Late / Claimed"].includes(iss.status) ? `<button class="btn btn-sm btn-danger" onclick="serialAction(${iss.id}, 'claim')">Claim Missing</button>` : ""}
                    ${iss.status === "Checked In" ? `<button class="btn btn-sm btn-warning" onclick="serialAction(${iss.id}, 'bindery')">Send to Bindery</button>` : ""}
                    ${iss.status === "At Bindery" ? `<button class="btn btn-sm btn-primary" onclick="serialAction(${iss.id}, 'bound')">Mark Bound</button>` : ""}
                  </div>
                </td>
              </tr>`
                )
                .join("")}
            </tbody>
          </table>
        </div>
      </div>`
      )
      .join("")}
  `;

  document.getElementById("new-serial-btn").onclick = () => {
    openModal(
      "Add Periodical Subscription",
      `
      <form id="sub-form" class="form-grid">
        <div class="form-field"><label>Periodical Title *</label><input name="title" required /></div>
        <div class="form-field"><label>ISSN *</label><input name="issn" placeholder="1234-5678" required /></div>
        <div class="form-field"><label>Publisher</label><input name="publisher" /></div>
        <div class="form-field"><label>Frequency</label><select name="frequency"><option>Weekly</option><option>Monthly</option><option>Quarterly</option><option>Bi-Annual</option></select></div>
        <div class="form-field"><label>Branch</label><select name="branch_id">${state.branches.map((b) => `<option value="${b.id}">${esc(b.name)}</option>`).join("")}</select></div>
        <div class="form-field"><label>Annual Cost ($)</label><input name="annual_cost" type="number" value="350" /></div>
        <div class="form-field full"><label>Internal Routing List</label><input name="routing_list" value="Serials Desk -> Reference Reading Room" /></div>
        <div class="form-field full"><button class="btn btn-primary" type="submit">Save Subscription</button></div>
      </form>
    `
    );
    document.getElementById("sub-form").onsubmit = async (e) => {
      e.preventDefault();
      try {
        const res = await api("/api/serials/subscriptions", { method: "POST", body: JSON.stringify(Object.fromEntries(new FormData(e.target).entries())) });
        closeModal();
        toast(res.message);
        renderCurrentView();
      } catch (err) {
        toast(err.message, "error");
      }
    };
  };
}

window.toggleSerialStatus = async (subId, status) => {
  try {
    const res = await api(`/api/serials/subscriptions/${subId}`, { method: "PATCH", body: JSON.stringify({ status }) });
    toast(res.message);
    renderCurrentView();
  } catch (err) {
    toast(err.message, "error");
  }
};

window.printRoutingSlip = (title, issn, routing) => {
  const stops = routing.split("->").map((s, i) => `<li><strong>Stop ${i + 1}:</strong> ${esc(s.trim())}</li>`).join("");
  openModal(
    "Internal Periodical Routing Slip",
    `
    <div class="barcode-label-card" style="text-align:left;max-width:440px;">
      <div style="font-size:11px;font-weight:700;color:#475569;">LIBEROCORE SERIALS ROUTING</div>
      <h3 style="margin:4px 0;">${esc(title)}</h3>
      <div style="font-size:12px;margin-bottom:10px;">ISSN: ${esc(issn)} • Please initial &amp; forward promptly</div>
      <ol style="margin:0;padding-left:18px;font-size:13px;">${stops}</ol>
    </div>
    <div style="text-align:center;"><button class="btn btn-primary" onclick="window.print()">Print Routing Slip</button></div>
  `
  );
};

window.openAddIssueModal = (subId, title) => {
  openModal(
    `Schedule Expected Issue — ${title}`,
    `
    <form id="issue-form" class="form-grid">
      <div class="form-field"><label>Volume *</label><input name="volume" value="Vol. 1" required /></div>
      <div class="form-field"><label>Issue Number *</label><input name="issue_number" value="Issue 1" required /></div>
      <div class="form-field full"><label>Expected Date</label><input name="expected_date" type="date" value="${new Date().toISOString().slice(0, 10)}" /></div>
      <div class="form-field full"><button class="btn btn-primary" type="submit">Add Expected Issue</button></div>
    </form>
  `
  );
  document.getElementById("issue-form").onsubmit = async (e) => {
    e.preventDefault();
    const payload = Object.fromEntries(new FormData(e.target).entries());
    payload.subscription_id = subId;
    try {
      const res = await api("/api/serials/issues", { method: "POST", body: JSON.stringify(payload) });
      closeModal();
      toast(res.message);
      renderCurrentView();
    } catch (err) {
      toast(err.message, "error");
    }
  };
};

window.serialAction = async (issueId, action) => {
  try {
    const res = await api(`/api/serials/issues/${issueId}/action`, { method: "POST", body: JSON.stringify({ action }) });
    toast(res.message);
    renderCurrentView();
  } catch (err) {
    toast(err.message, "error");
  }
};

/* ==================== 8. REPORTS & ANALYTICS ==================== */
async function renderReports(root) {
  const rep = await api("/api/reports");
  const maxLoans = Math.max(1, ...rep.top_titles.map((t) => t.total_loans));

  root.innerHTML = `
    <div class="panel">
      <div class="panel-header">
        <div>
          <h3 class="panel-title">Library Intelligence &amp; CSV Exports</h3>
          <div class="panel-sub">Operational reporting for collection performance, delinquency, and budgeting</div>
        </div>
        <div style="display:flex;gap:8px;flex-wrap:wrap;">
          <a class="btn btn-sm" href="/api/reports/export?type=overdue">⬇ Export Overdue CSV</a>
          <a class="btn btn-sm" href="/api/reports/export?type=top_titles">⬇ Export Top Titles CSV</a>
          <a class="btn btn-sm" href="/api/reports/export?type=budgets">⬇ Export Budgets CSV</a>
        </div>
      </div>
    </div>

    <div class="grid-2">
      <div class="panel">
        <div class="panel-header"><h3 class="panel-title">Top Circulating Titles (Velocity)</h3></div>
        <div style="display:flex;flex-direction:column;gap:10px;">
          ${rep.top_titles
            .slice(0, 7)
            .map(
              (t) => `
            <div>
              <div style="display:flex;justify-content:space-between;font-size:12.5px;margin-bottom:4px;">
                <span><strong>${esc(t.title)}</strong> <span class="panel-sub">(${esc(t.material_type)})</span></span>
                <strong>${t.total_loans} loan(s)</strong>
              </div>
              <div class="progress-track"><div class="progress-fill" style="width:${Math.max(6, Math.round((t.total_loans / maxLoans) * 100))}%"></div></div>
            </div>`
            )
            .join("")}
        </div>
      </div>

      <div class="panel">
        <div class="panel-header"><h3 class="panel-title">Circulation by Patron Category</h3></div>
        <table>
          <thead><tr><th>Category</th><th>Members</th><th>Total Loans</th><th>Unpaid Fines</th></tr></thead>
          <tbody>
            ${rep.patron_categories
              .map(
                (c) => `<tr>
              <td><strong>${esc(c.category)}</strong></td>
              <td>${c.members}</td>
              <td>${c.total_loans}</td>
              <td>${money(c.unpaid_fines)}</td>
            </tr>`
              )
              .join("")}
          </tbody>
        </table>
      </div>
    </div>

    <div class="panel">
      <div class="panel-header"><h3 class="panel-title">Overdue Delinquency Report</h3></div>
      <table>
        <thead><tr><th>Patron</th><th>Title &amp; Barcode</th><th>Due Date</th><th>Days Late</th><th>Accrued Fine</th></tr></thead>
        <tbody>
          ${
            rep.overdue_report.length
              ? rep.overdue_report
                  .map(
                    (o) => `<tr>
                <td><strong>${esc(o.full_name)}</strong> (${esc(o.card_number)})</td>
                <td>${esc(o.title)} <span class="code-pill">${esc(o.barcode)}</span></td>
                <td>${esc(o.due_date)}</td>
                <td><span class="badge badge-danger">${o.days_overdue} days</span></td>
                <td><strong>${money(o.fine_accrued)}</strong></td>
              </tr>`
                  )
                  .join("")
              : `<tr><td colspan="5" class="panel-sub">Zero overdue items.</td></tr>`
          }
        </tbody>
      </table>
    </div>
  `;
}

/* ==================== 9. DATABASE DESIGN & ERD ==================== */
async function renderSchema(root) {
  const schema = await api("/api/schema");

  root.innerHTML = `
    <div class="panel">
      <div class="panel-header">
        <div>
          <h3 class="panel-title">Relational Database Architecture (${schema.tables.length} Tables • ${schema.relationships.length} Foreign Keys)</h3>
          <div class="panel-sub">Normalized SQLite schema with live row inspector, foreign key map, and downloadable DDL</div>
        </div>
        <a class="btn btn-primary btn-sm" href="/api/schema/download">⬇ Download schema.sql</a>
      </div>
      <div class="erd-box">
        <svg viewBox="0 0 920 240" width="100%" style="min-width:720px;display:block;">
          <defs>
            <marker id="arrow" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">
              <path d="M0,0 L8,4 L0,8 z" fill="var(--primary)" />
            </marker>
          </defs>
          <!-- Relationship lines -->
          <path d="M170 42 L260 42" stroke="var(--primary)" stroke-width="1.8" marker-end="url(#arrow)" />
          <path d="M420 42 L510 42" stroke="var(--primary)" stroke-width="1.8" marker-end="url(#arrow)" />
          <path d="M510 120 L420 120" stroke="var(--accent-gold)" stroke-width="1.8" marker-end="url(#arrow)" />
          <path d="M170 120 L260 120" stroke="var(--accent-gold)" stroke-width="1.8" marker-end="url(#arrow)" />
          <path d="M670 42 L750 42" stroke="var(--primary)" stroke-width="1.8" marker-end="url(#arrow)" />
          <path d="M670 190 L750 190" stroke="var(--primary)" stroke-width="1.8" marker-end="url(#arrow)" />
          <path d="M340 148 L340 175" stroke="var(--primary)" stroke-width="1.8" marker-end="url(#arrow)" />

          ${[
            [20, 18, "branches", "Multi-branch nodes"],
            [260, 18, "catalog_items", "MARC21 Biblio"],
            [510, 18, "item_copies", "Barcode & RFID"],
            [750, 18, "loans", "Circulation"],
            [20, 96, "patrons", "Members & Quotas"],
            [260, 96, "holds", "Reservation Queue"],
            [510, 96, "fines", "Fees Ledger"],
            [750, 96, "notices_log", "Email/SMS Log"],
            [20, 174, "vendors", "Suppliers"],
            [260, 174, "purchase_orders", "PO & Auto-Catalog"],
            [510, 174, "serial_subscriptions", "Periodicals"],
            [750, 174, "serial_issues", "Check-In & Claims"],
          ]
            .map(
              ([x, y, name, sub]) => `
            <g style="cursor:pointer;" onclick="browseTableModal('${name}')">
              <rect x="${x}" y="${y}" width="150" height="50" rx="8" fill="var(--surface)" stroke="var(--border)" stroke-width="1.5"/>
              <rect x="${x}" y="${y}" width="150" height="20" rx="8" fill="var(--sidebar-bg)"/>
              <text x="${x + 10}" y="${y + 14}" font-family="monospace" font-size="11" font-weight="700" fill="#ffffff">${name}</text>
              <text x="${x + 10}" y="${y + 38}" font-size="11" fill="var(--text-muted)">${sub}</text>
            </g>`
            )
            .join("")}
        </svg>
      </div>
    </div>

    <div class="schema-grid">
      ${schema.tables
        .map((tbl) => {
          const fkCols = new Set(tbl.foreign_keys.map((f) => f.from));
          return `
          <div class="schema-table-card">
            <div class="schema-table-head">
              <strong>${esc(tbl.name)}</strong>
              <span class="badge badge-primary">${tbl.row_count} rows</span>
            </div>
            <div>
              ${tbl.columns
                .map(
                  (col) => `
                <div class="schema-col-row">
                  <div>
                    <strong>${esc(col.name)}</strong>
                    ${col.pk ? `<span class="badge badge-warning" style="margin-left:4px;">PK</span>` : ""}
                    ${fkCols.has(col.name) ? `<span class="badge badge-primary" style="margin-left:4px;">FK</span>` : ""}
                  </div>
                  <span class="code-pill">${esc(col.type || "TEXT")}</span>
                </div>`
                )
                .join("")}
            </div>
            <div style="padding:10px 14px;background:var(--surface-alt);display:flex;justify-content:space-between;align-items:center;gap:8px;">
              <span class="panel-sub">${tbl.indexes.length} index(es)</span>
              <div style="display:flex;gap:6px;">
                <button class="btn btn-sm btn-primary" onclick="browseTableModal('${esc(tbl.name)}')">Browse Rows</button>
                <button class="btn btn-sm" onclick="showDdlModal('${esc(tbl.name)}')">SQL DDL</button>
              </div>
            </div>
          </div>`;
        })
        .join("")}
    </div>
  `;

  window.__schemaCache = schema.tables;
}

window.showDdlModal = (tableName) => {
  const tbl = (window.__schemaCache || []).find((t) => t.name === tableName);
  if (!tbl) return;
  openModal(`SQL DDL — ${tbl.name}`, `<pre class="ddl-box">${esc(tbl.sql)}</pre>`);
};

window.browseTableModal = async (tableName) => {
  try {
    const data = await api(`/api/schema/table/${encodeURIComponent(tableName)}`);
    openModal(
      `Live Table Data — ${data.table} (${data.rows.length} row(s))`,
      `
      <div class="table-wrap">
        <table>
          <thead><tr>${data.columns.map((c) => `<th>${esc(c)}</th>`).join("")}</tr></thead>
          <tbody>
            ${data.rows
              .map(
                (r) =>
                  `<tr>${data.columns
                    .map((c) => `<td style="max-width:220px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${esc(r[c])}</td>`)
                    .join("")}</tr>`
              )
              .join("")}
          </tbody>
        </table>
      </div>
    `
    );
  } catch (err) {
    toast(err.message, "error");
  }
};

/* ==================== BOOTSTRAP ==================== */
function applyTheme(theme) {
  const valid = ["archival", "midnight", "civic"].includes(theme) ? theme : "archival";
  document.documentElement.setAttribute("data-theme", valid);
  localStorage.setItem("liberocore_theme", valid);
  const sel = document.getElementById("theme-select");
  if (sel) sel.value = valid;
}

async function boot() {
  applyTheme(localStorage.getItem("liberocore_theme") || "archival");
  document.getElementById("theme-select").addEventListener("change", (e) => {
    applyTheme(e.target.value);
    toast(`Switched theme to ${e.target.options[e.target.selectedIndex].text}`);
  });

  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.addEventListener("click", () => setView(btn.dataset.view));
  });
  document.getElementById("mode-staff-btn").onclick = () => setPortalMode("staff");
  document.getElementById("mode-opac-btn").onclick = () => setPortalMode("opac");
  document.getElementById("quick-checkout-top-btn").onclick = () => {
    state.circTab = "desk";
    setView("circulation");
  };
  document.getElementById("modal-close-btn").onclick = closeModal;
  document.getElementById("modal-backdrop").onclick = (e) => {
    if (e.target.id === "modal-backdrop") closeModal();
  };
  document.getElementById("mobile-menu-btn").onclick = () => {
    document.getElementById("sidebar").classList.toggle("open");
  };

  // Command palette bindings
  document.getElementById("cmd-palette-btn").onclick = openCmdPalette;
  document.getElementById("cmd-close-btn").onclick = closeCmdPalette;
  document.getElementById("cmd-backdrop").onclick = (e) => {
    if (e.target.id === "cmd-backdrop") closeCmdPalette();
  };
  document.getElementById("cmd-input").addEventListener("input", (e) => runGlobalSearch(e.target.value));
  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
      e.preventDefault();
      openCmdPalette();
    } else if (e.key === "Escape") {
      closeCmdPalette();
      closeModal();
    }
  });

  try {
    const bootData = await api("/api/bootstrap");
    state.branches = bootData.branches;
    state.patronRules = bootData.patron_rules;
    state.authorities = bootData.authorities;
    updateOverdueBadge(bootData.dashboard.kpis.overdue_loans);
    await renderCurrentView();
  } catch (err) {
    toast("Failed to initialize LiberoCore LMS: " + err.message, "error");
  }
}

boot();
