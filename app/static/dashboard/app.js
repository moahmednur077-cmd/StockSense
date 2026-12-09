"use strict";

const state = { products: [], warehouses: [], stock: [] };
const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

// Build DOM nodes without innerHTML so API data is never interpreted as HTML.
function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === "class") node.className = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else node.setAttribute(k, v);
  }
  for (const c of children.flat()) node.append(c instanceof Node ? c : String(c ?? ""));
  return node;
}
const icon = name => {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("class", "icon");
  const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
  use.setAttribute("href", `#i-${name}`);
  svg.append(use);
  return svg;
};

// ---- messages --------------------------------------------------------------
function notify(kind, text, ms = kind === "error" ? 10000 : 5000) {
  const box = el("div", { class: `msg ${kind}`, role: kind === "error" ? "alert" : "status" },
    el("div", { class: "msg-body" },
      el("span", { class: "msg-title" }, kind === "error" ? "That didn’t work" : "Done"),
      el("span", {}, text)),
    el("button", { type: "button", "aria-label": "Dismiss", onclick: () => box.remove() }, "×"));
  $("#messages").append(box);
  setTimeout(() => box.remove(), ms);
}

function describeError(status, body) {
  if (body && Array.isArray(body.detail)) {  // FastAPI validation errors
    return body.detail.map(d => {
      const field = (d.loc || []).filter(p => p !== "body").join(".");
      const msg = String(d.msg).replace(/^Value error, /, "");
      return field ? `${field}: ${msg}` : msg;
    }).join("; ");
  }
  if (body && body.detail) return String(body.detail);
  return `Request failed (HTTP ${status})`;
}

async function api(method, path, body, headers = {}) {
  const opts = { method, headers: { ...headers } };
  if (body !== undefined) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  let res;
  try {
    res = await fetch(path, opts);
  } catch (e) {
    throw new Error("Cannot reach the server. Is it running?");
  }
  let data = null;
  try { data = await res.json(); } catch (_) { /* empty body */ }
  if (!res.ok) throw new Error(describeError(res.status, data));
  return { data, status: res.status, headers: res.headers };
}

// Run an action, show success/error, disable the submit button meanwhile.
async function act(form, fn, successText) {
  const btns = form ? $$("button[type=submit]", form) : [];
  btns.forEach(b => (b.disabled = true));
  try {
    const result = await fn();
    notify("ok", typeof successText === "function" ? successText(result) : successText);
    return result;
  } catch (e) {
    notify("error", e.message);
    return null;
  } finally {
    btns.forEach(b => (b.disabled = false));
  }
}

// ---- helpers ---------------------------------------------------------------
const productLabel = id => {
  const p = state.products.find(x => x.id === id);
  return p ? p.name : `Product #${id}`;
};
const productSku = id => (state.products.find(x => x.id === id) || {}).sku || `#${id}`;
const whName = id => {
  const w = state.warehouses.find(x => x.id === id);
  return w ? w.name : `Warehouse #${id}`;
};
const fmtTime = iso => new Date(iso).toLocaleString([], { dateStyle: "medium", timeStyle: "short" });
const formData = form => Object.fromEntries(new FormData(form).entries());
const optionalText = v => (v && v.trim() ? v.trim() : null);
const fmtNum = n => Number(n).toLocaleString();

const MOVEMENT_LABEL = {
  incoming: "Stock in", outgoing: "Stock out", adjustment: "Correction",
  transfer_in: "Transfer in", transfer_out: "Transfer out", reservation_fulfilled: "Order shipped",
};
const movementKind = t => (t === "incoming" || t === "transfer_in" ? "in"
  : t === "adjustment" ? "adj" : "out");
const movementIcon = t => ({ in: "down", out: "up", adj: "edit" })[movementKind(t)];

function fillTable(table, rows, cols, emptyText) {
  const tbody = $("tbody", table);
  tbody.replaceChildren();
  if (!rows.length) {
    tbody.append(el("tr", {}, el("td", { class: "empty", colspan: cols }, emptyText)));
    return null;
  }
  return tbody;
}

function fillSelect(select, items, label, { allOption } = {}) {
  const prev = select.value;
  select.replaceChildren();
  if (allOption) select.append(el("option", { value: "" }, allOption));
  for (const it of items) select.append(el("option", { value: it.id }, label(it)));
  if ($$("option", select).some(o => o.value === prev)) select.value = prev;
}
const productOpt = p => `${p.name} (${p.sku})`;
const warehouseOpt = w => w.name;

// ---- navigation: one task at a time -----------------------------------------
const VIEWS = ["overview", "stock", "reserve", "transfer", "movements", "new"];

function currentView() {
  const v = (location.hash.match(/^#\/(\w+)/) || [])[1];
  return VIEWS.includes(v) ? v : "overview";
}

function showView() {
  const view = currentView();
  $$(".view").forEach(s => (s.hidden = s.dataset.view !== view));
  $$("#nav a").forEach(a => a.classList.toggle("active", a.dataset.view === view));
  window.scrollTo(0, 0);
  refreshData();  // always show fresh numbers when switching pages
}

// ---- rendering -------------------------------------------------------------
function renderSelects() {
  $$("select[data-products]").forEach(s => fillSelect(s, state.products, productOpt));
  $$("select[data-warehouses]").forEach(s => fillSelect(s, state.warehouses, warehouseOpt));
  fillSelect($("#filter-warehouse"), state.warehouses, warehouseOpt, { allOption: "All warehouses" });
  $$("#res-items select").forEach(s => fillSelect(s, state.products, productOpt));
  const to = $("#form-transfer select[name=to_warehouse_id]"), from = $("#form-transfer select[name=from_warehouse_id]");
  if (to.value === from.value && state.warehouses.length > 1) to.value = String(state.warehouses[1].id);
  updateTransferHint();
}

function renderStats(alerts) {
  $("#stat-products").textContent = fmtNum(state.products.length);
  $("#stat-warehouses").textContent = fmtNum(state.warehouses.length);
  $("#stat-units").textContent = fmtNum(state.stock.reduce((n, s) => n + s.on_hand, 0));
  $("#stat-low").textContent = fmtNum(alerts.length);
  $("#stat-low-card").classList.toggle("warn", alerts.length > 0);
}

// Bar is full at 3x the product's warning level, so low items always look short.
const meterPct = s => Math.max(3, Math.min(100, Math.round(s.available / Math.max(1, s.low_stock_threshold * 3) * 100)));

function renderStockTable() {
  const q = $("#stock-search").value.trim().toLowerCase();
  const wh = $("#filter-warehouse").value;
  const rows = state.stock.filter(s =>
    (!wh || String(s.warehouse_id) === wh) &&
    (!q || `${productLabel(s.product_id)} ${s.sku}`.toLowerCase().includes(q)));
  const tbody = fillTable($("#stock-table"), rows, 6,
    state.stock.length ? "Nothing matches your search." : "No stock yet. Use “Movements” to record your first delivery.");
  if (!tbody) return;
  for (const s of rows) {
    const level = s.available <= 0 ? "out" : s.low_stock ? "low" : "ok";
    const label = { out: "Out of stock", low: "Running low", ok: "In stock" }[level];
    tbody.append(el("tr", {},
      el("td", {}, productLabel(s.product_id), el("span", { class: "sub" }, s.sku)),
      el("td", {}, s.warehouse_code),
      el("td", { class: "num" }, fmtNum(s.on_hand)),
      el("td", { class: "num" }, fmtNum(s.reserved)),
      el("td", { class: "num avail" }, fmtNum(s.available)),
      el("td", {},
        el("span", { class: `badge ${level}` }, label),
        el("div", { class: `meter ${level}` },
          el("i", { style: `width:${meterPct(s)}%` })))));
  }
}

function renderAlerts(alerts) {
  const box = $("#alerts-body");
  box.replaceChildren();
  if (!alerts.length) {
    box.append(el("div", { class: "all-clear" }, "✓ Everything is well stocked."));
    return;
  }
  for (const a of alerts.slice(0, 6)) {
    box.append(el("div", { class: "low-item" },
      el("div", {}, el("b", {}, a.product_name), el("span", {}, `${a.warehouse_code} · warn at ${a.threshold}`)),
      el("span", { class: "badge" }, `${a.available} left`)));
  }
  if (alerts.length > 6) box.append(el("p", { class: "hint" }, `…and ${alerts.length - 6} more. See the Stock page.`));
}

function renderActivity(moves) {
  const ul = $("#activity");
  ul.replaceChildren();
  if (!moves.length) {
    ul.append(el("li", { class: "empty-note" }, "No activity yet."));
    return;
  }
  for (const m of moves.slice(0, 5)) {
    const sign = m.quantity_delta > 0 ? "+" : "";
    ul.append(el("li", {},
      el("span", { class: `act-icon ${movementKind(m.type)}` }, icon(movementIcon(m.type))),
      el("div", { class: "act-text" },
        `${MOVEMENT_LABEL[m.type] || m.type}: ${sign}${m.quantity_delta} × ${productLabel(m.product_id)}`,
        el("span", {}, `${whName(m.warehouse_id)} · ${fmtTime(m.created_at)}`))));
  }
}

function renderMovements(moves) {
  const tbody = fillTable($("#movements-table"), moves, 7, "No movements yet.");
  if (!tbody) return;
  for (const m of moves) {
    tbody.append(el("tr", {},
      el("td", { class: "nowrap" }, fmtTime(m.created_at)),
      el("td", { class: "nowrap" }, MOVEMENT_LABEL[m.type] || m.type),
      el("td", {}, productLabel(m.product_id)),
      el("td", {}, whName(m.warehouse_id)),
      el("td", { class: `num ${m.quantity_delta < 0 ? "neg" : "pos"}` }, (m.quantity_delta > 0 ? "+" : "") + m.quantity_delta),
      el("td", { class: "num" }, fmtNum(m.quantity_after)),
      el("td", {}, [m.reason, m.reference].filter(Boolean).join(" · "))));
  }
}

function renderReservations(rows) {
  const tbody = fillTable($("#reservations-table"), rows, 6, "No reservations yet.");
  if (!tbody) return;
  for (const r of rows) {
    const cancel = r.status === "active"
      ? el("button", { type: "button", class: "btn danger", onclick: () => cancelReservation(r) }, "Cancel")
      : "";
    tbody.append(el("tr", {},
      el("td", {}, r.id),
      el("td", {}, r.order_ref),
      el("td", {}, whName(r.warehouse_id)),
      el("td", {}, r.items.map(i => `${i.quantity} × ${productLabel(i.product_id)}`).join(", ")),
      el("td", {}, el("span", { class: `badge ${r.status}` }, r.status)),
      el("td", {}, cancel)));
  }
}

// ---- data loading ----------------------------------------------------------
async function loadCatalog() {
  const [p, w] = await Promise.all([api("GET", "/products?limit=500"), api("GET", "/warehouses")]);
  state.products = p.data;
  state.warehouses = w.data;
  renderSelects();
}

async function refreshData() {
  try {
    const [stock, alerts, moves, resv] = await Promise.all([
      api("GET", "/stock"), api("GET", "/alerts/low-stock"),
      api("GET", "/movements?limit=50"), api("GET", "/reservations?limit=30"),
    ]);
    state.stock = stock.data;
    renderStats(alerts.data);
    renderStockTable();
    renderAlerts(alerts.data);
    renderActivity(moves.data);
    renderMovements(moves.data);
    renderReservations(resv.data);
    updateTransferHint();
  } catch (e) {
    notify("error", e.message);
  }
}

async function init() {
  try {
    await loadCatalog();
  } catch (e) {
    notify("error", e.message);
  }
  showView();
}

// ---- actions ---------------------------------------------------------------
async function cancelReservation(r) {
  if (!confirm(`Cancel reservation #${r.id} (${r.order_ref}) and put its stock back?`)) return;
  const res = await act(null, () => api("POST", `/reservations/${r.id}/cancel`),
    `Reservation #${r.id} was cancelled and its stock is available again.`);
  if (res) refreshData();
}

function addItemRow() {
  const row = el("div", { class: "item-row" },
    el("label", {}, "Product", el("select", { name: "product_id", required: "" })),
    el("label", {}, "How many?", el("input", { name: "quantity", type: "number", min: "1", step: "1", required: "" })),
    el("button", { type: "button", class: "btn ghost", title: "Remove this item",
      onclick: () => { if ($$("#res-items .item-row").length > 1) row.remove(); } }, "Remove"));
  $("#res-items").append(row);
  fillSelect($("select", row), state.products, productOpt);
}

function updateTransferHint() {
  const f = $("#form-transfer");
  const p = Number(f.elements.product_id.value), w = Number(f.elements.from_warehouse_id.value);
  const hint = $("#transfer-hint");
  if (!p || !w) { hint.textContent = ""; return; }
  const row = state.stock.find(s => s.product_id === p && s.warehouse_id === w);
  hint.textContent = `You can move up to ${row ? row.available : 0} from this warehouse.`;
}

function syncMovementType() {
  const type = $("#form-movement input[name=type]:checked").value;
  const qty = $("#form-movement input[name=quantity]"), reason = $("#form-movement input[name=reason]");
  const cfg = {
    incoming: ["How many arrived?", "1", "Reason (optional)", false, "e.g. Supplier delivery", ""],
    outgoing: ["How many are leaving?", "1", "Reason (optional)", false, "e.g. Shipped to customer", ""],
    adjustment: ["Change in quantity", "", "Reason (required)", true, "e.g. Damaged in storage",
      "Use a minus sign to remove stock, e.g. -3."],
  }[type];
  $("#qty-label").textContent = cfg[0];
  qty.min = cfg[1];
  $("#reason-label").textContent = cfg[2];
  reason.required = cfg[3];
  reason.placeholder = cfg[4];
  $("#qty-hint").textContent = cfg[5];
}

function setupForms() {
  // Add New: Product / Warehouse tabs
  $$(".tab").forEach(t => t.addEventListener("click", () => {
    $$(".tab").forEach(x => x.classList.toggle("active", x === t));
    $$("[data-tabpanel]").forEach(p => (p.hidden = p.dataset.tabpanel !== t.dataset.tab));
  }));

  $("#form-product").addEventListener("submit", async ev => {
    ev.preventDefault();
    const f = ev.target, d = formData(f);
    const body = { sku: d.sku.trim(), name: d.name.trim(), description: optionalText(d.description),
      low_stock_threshold: Number(d.low_stock_threshold) };
    const res = await act(f, () => api("POST", "/products", body),
      r => `“${r.data.name}” was added. Record its first delivery under Movements.`);
    if (res) { f.reset(); await loadCatalog(); refreshData(); }
  });

  $("#form-warehouse").addEventListener("submit", async ev => {
    ev.preventDefault();
    const f = ev.target, d = formData(f);
    const body = { code: d.code.trim(), name: d.name.trim(), location: optionalText(d.location) };
    const res = await act(f, () => api("POST", "/warehouses", body), r => `Warehouse “${r.data.name}” was added.`);
    if (res) { f.reset(); await loadCatalog(); refreshData(); }
  });

  $$("#form-movement input[name=type]").forEach(r => r.addEventListener("change", syncMovementType));
  syncMovementType();
  $$("[data-preset]").forEach(a => a.addEventListener("click", () => {
    const r = $(`#form-movement input[name=type][value=${a.dataset.preset}]`);
    r.checked = true; syncMovementType();
  }));

  $("#form-movement").addEventListener("submit", async ev => {
    ev.preventDefault();
    const f = ev.target, d = formData(f);
    const body = { type: d.type, product_id: Number(d.product_id), warehouse_id: Number(d.warehouse_id),
      quantity: Number(d.quantity), reason: optionalText(d.reason), reference: null };
    const res = await act(f, () => api("POST", "/movements", body),
      r => `${MOVEMENT_LABEL[r.data.type]} saved. ${productLabel(r.data.product_id)} went from ${r.data.quantity_before} to ${r.data.quantity_after} in stock.`);
    if (res) { f.elements.quantity.value = ""; f.elements.reason.value = ""; refreshData(); }
  });

  $("#add-item").addEventListener("click", addItemRow);
  $("#form-reservation").addEventListener("submit", async ev => {
    ev.preventDefault();
    const f = ev.target, d = formData(f);
    const items = $$("#res-items .item-row").map(r => ({
      product_id: Number($("select", r).value), quantity: Number($("input", r).value) }));
    const body = { order_ref: d.order_ref.trim(), warehouse_id: Number(d.warehouse_id), items };
    const key = optionalText(d.idempotency_key);
    const res = await act(f, () => api("POST", "/reservations", body, key ? { "Idempotency-Key": key } : {}),
      r => r.headers.get("Idempotent-Replayed") === "true"
        ? `That request was already processed: showing existing reservation #${r.data.id}. Nothing new was reserved.`
        : `Reserved stock for ${r.data.order_ref} (reservation #${r.data.id}).`);
    if (res) {
      f.elements.order_ref.value = ""; f.elements.idempotency_key.value = "";
      $$("#res-items input").forEach(i => (i.value = ""));
      refreshData();
    }
  });

  const f = $("#form-transfer");
  ["product_id", "from_warehouse_id"].forEach(n => f.elements[n].addEventListener("change", updateTransferHint));
  f.addEventListener("submit", async ev => {
    ev.preventDefault();
    const d = formData(f);
    const body = { product_id: Number(d.product_id), from_warehouse_id: Number(d.from_warehouse_id),
      to_warehouse_id: Number(d.to_warehouse_id), quantity: Number(d.quantity), note: optionalText(d.note) };
    if (body.from_warehouse_id === body.to_warehouse_id) {
      notify("error", "Please choose two different warehouses.");
      return;
    }
    const res = await act(f, () => api("POST", "/transfers", body),
      r => `Moved ${r.data.quantity} × ${productLabel(r.data.product_id)} from ${whName(r.data.from_warehouse_id)} to ${whName(r.data.to_warehouse_id)}.`);
    if (res) { f.elements.quantity.value = ""; f.elements.note.value = ""; refreshData(); }
  });

  $("#stock-search").addEventListener("input", renderStockTable);
  $("#filter-warehouse").addEventListener("change", renderStockTable);
}

setupForms();
window.addEventListener("hashchange", showView);
init().then(addItemRow);
