"use strict";

const state = { products: [], warehouses: [] };
const $ = (sel, root = document) => root.querySelector(sel);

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

// ---- messages --------------------------------------------------------------
function notify(kind, text, ms = kind === "error" ? 9000 : 4500) {
  const box = el("div", { class: `msg ${kind}`, role: kind === "error" ? "alert" : "status" },
    el("span", {}, text),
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
  const btns = form ? form.querySelectorAll("button[type=submit]") : [];
  btns.forEach(b => (b.disabled = true));
  try {
    const result = await fn();
    const text = typeof successText === "function" ? successText(result) : successText;
    notify("ok", text);
    return result;
  } catch (e) {
    notify("error", e.message);
    return null;
  } finally {
    btns.forEach(b => (b.disabled = false));
  }
}

// ---- helpers ---------------------------------------------------------------
const productName = id => {
  const p = state.products.find(x => x.id === id);
  return p ? `${p.sku} · ${p.name}` : `#${id}`;
};
const whName = id => {
  const w = state.warehouses.find(x => x.id === id);
  return w ? w.code : `#${id}`;
};
const fmtTime = iso => new Date(iso).toLocaleString();
const formData = form => Object.fromEntries(new FormData(form).entries());
const optionalText = v => (v && v.trim() ? v.trim() : null);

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
  if ([...select.options].some(o => o.value === prev)) select.value = prev;
}

// ---- rendering -------------------------------------------------------------
function renderSelects() {
  document.querySelectorAll("select[data-products]").forEach(s =>
    fillSelect(s, state.products, p => `${p.sku} · ${p.name}`));
  document.querySelectorAll("select[data-warehouses]").forEach(s =>
    fillSelect(s, state.warehouses, w => `${w.code} · ${w.name}`));
  fillSelect($("#filter-product"), state.products, p => `${p.sku} · ${p.name}`, { allOption: "All products" });
  fillSelect($("#filter-warehouse"), state.warehouses, w => `${w.code} · ${w.name}`, { allOption: "All warehouses" });
  document.querySelectorAll("#res-items select").forEach(s =>
    fillSelect(s, state.products, p => `${p.sku} · ${p.name}`));
}

async function loadStock() {
  const q = new URLSearchParams();
  if ($("#filter-product").value) q.set("product_id", $("#filter-product").value);
  if ($("#filter-warehouse").value) q.set("warehouse_id", $("#filter-warehouse").value);
  const { data } = await api("GET", `/stock?${q}`);
  const tbody = fillTable($("#stock-table"), data, 6, "No stock recorded yet. Add an incoming movement below.");
  if (!tbody) return;
  for (const s of data) {
    tbody.append(el("tr", {},
      el("td", {}, productName(s.product_id)),
      el("td", {}, s.warehouse_code),
      el("td", { class: "num" }, s.on_hand),
      el("td", { class: "num" }, s.reserved),
      el("td", { class: "num" }, s.available),
      el("td", {}, el("span", { class: `badge ${s.low_stock ? "low" : "ok"}` }, s.low_stock ? "Low" : "OK"))));
  }
}

async function loadAlerts() {
  const { data } = await api("GET", "/alerts/low-stock");
  const box = $("#alerts-body");
  box.replaceChildren();
  if (!data.length) {
    box.append(el("div", { class: "all-clear" }, "No low-stock alerts."));
    return;
  }
  for (const a of data) {
    box.append(el("div", { class: "alert-item" },
      `${a.sku} (${a.product_name}) in ${a.warehouse_code}: ${a.available} available, threshold ${a.threshold}`));
  }
}

async function loadMovements() {
  const { data } = await api("GET", "/movements?limit=15");
  const tbody = fillTable($("#movements-table"), data, 7, "No movements yet.");
  if (!tbody) return;
  for (const m of data) {
    tbody.append(el("tr", {},
      el("td", {}, fmtTime(m.created_at)),
      el("td", {}, m.type.replaceAll("_", " ")),
      el("td", {}, productName(m.product_id)),
      el("td", {}, whName(m.warehouse_id)),
      el("td", { class: `num ${m.quantity_delta < 0 ? "neg" : "pos"}` },
        (m.quantity_delta > 0 ? "+" : "") + m.quantity_delta),
      el("td", { class: "num" }, m.quantity_after),
      el("td", {}, [m.reason, m.reference].filter(Boolean).join(" / "))));
  }
}

async function loadReservations() {
  const { data } = await api("GET", "/reservations?limit=20");
  const tbody = fillTable($("#reservations-table"), data, 6, "No reservations yet.");
  if (!tbody) return;
  for (const r of data) {
    const cancel = r.status === "active"
      ? el("button", { type: "button", class: "danger", onclick: () => cancelReservation(r) }, "Cancel")
      : "";
    tbody.append(el("tr", {},
      el("td", {}, r.id),
      el("td", {}, r.order_ref),
      el("td", {}, whName(r.warehouse_id)),
      el("td", {}, r.items.map(i => `${i.quantity} × ${productName(i.product_id).split(" · ")[0]}`).join(", ")),
      el("td", {}, el("span", { class: `badge ${r.status}` }, r.status)),
      el("td", {}, cancel)));
  }
}

async function loadCatalog() {
  const [p, w] = await Promise.all([
    api("GET", "/products?limit=500"), api("GET", "/warehouses"),
  ]);
  state.products = p.data;
  state.warehouses = w.data;
  renderSelects();
}

async function refreshAll() {
  try {
    await loadCatalog();
    await Promise.all([loadStock(), loadAlerts(), loadMovements(), loadReservations()]);
  } catch (e) {
    notify("error", e.message);
  }
}

// Reload only what a stock change can affect.
const refreshData = () => Promise.all([loadStock(), loadAlerts(), loadMovements(), loadReservations()])
  .catch(e => notify("error", e.message));

// ---- actions ---------------------------------------------------------------
async function cancelReservation(r) {
  if (!confirm(`Cancel reservation #${r.id} (${r.order_ref}) and release its stock?`)) return;
  const res = await act(null, () => api("POST", `/reservations/${r.id}/cancel`),
    `Reservation #${r.id} cancelled. Stock released.`);
  if (res) refreshData();
}

function addItemRow() {
  const row = el("div", { class: "item-row" },
    el("label", {}, "Product", el("select", { name: "product_id", required: "" })),
    el("label", {}, "Quantity", el("input", { name: "quantity", type: "number", min: "1", step: "1", required: "" })),
    el("button", { type: "button", class: "secondary", title: "Remove item",
      onclick: () => { if (document.querySelectorAll("#res-items .item-row").length > 1) row.remove(); } }, "Remove"));
  $("#res-items").append(row);
  fillSelect($("select", row), state.products, p => `${p.sku} · ${p.name}`);
}

function setupForms() {
  $("#form-product").addEventListener("submit", async ev => {
    ev.preventDefault();
    const f = ev.target, d = formData(f);
    const body = { sku: d.sku.trim(), name: d.name.trim(), description: optionalText(d.description),
      low_stock_threshold: Number(d.low_stock_threshold) };
    const res = await act(f, () => api("POST", "/products", body), r => `Product ${r.data.sku} created.`);
    if (res) { f.reset(); await loadCatalog(); refreshData(); }
  });

  $("#form-warehouse").addEventListener("submit", async ev => {
    ev.preventDefault();
    const f = ev.target, d = formData(f);
    const body = { code: d.code.trim(), name: d.name.trim(), location: optionalText(d.location) };
    const res = await act(f, () => api("POST", "/warehouses", body), r => `Warehouse ${r.data.code} created.`);
    if (res) { f.reset(); await loadCatalog(); refreshData(); }
  });

  const typeSel = $("#form-movement select[name=type]"), qty = $("#form-movement input[name=quantity]");
  const syncType = () => {
    const adj = typeSel.value === "adjustment";
    qty.min = adj ? "" : "1";
    $("#qty-hint").textContent = adj ? "Signed: use a negative number to remove stock. Reason required." : "Positive number.";
  };
  typeSel.addEventListener("change", syncType);
  syncType();

  $("#form-movement").addEventListener("submit", async ev => {
    ev.preventDefault();
    const f = ev.target, d = formData(f);
    const body = { type: d.type, product_id: Number(d.product_id), warehouse_id: Number(d.warehouse_id),
      quantity: Number(d.quantity), reason: optionalText(d.reason), reference: optionalText(d.reference) };
    const res = await act(f, () => api("POST", "/movements", body),
      r => `Recorded ${r.data.type}: ${r.data.quantity_before} → ${r.data.quantity_after} on hand.`);
    if (res) { f.elements.quantity.value = ""; refreshData(); }
  });

  $("#add-item").addEventListener("click", addItemRow);
  $("#form-reservation").addEventListener("submit", async ev => {
    ev.preventDefault();
    const f = ev.target, d = formData(f);
    const items = [...document.querySelectorAll("#res-items .item-row")].map(r => ({
      product_id: Number($("select", r).value), quantity: Number($("input", r).value) }));
    const body = { order_ref: d.order_ref.trim(), warehouse_id: Number(d.warehouse_id), items };
    const key = optionalText(d.idempotency_key);
    const res = await act(f, () => api("POST", "/reservations", body, key ? { "Idempotency-Key": key } : {}),
      r => r.headers.get("Idempotent-Replayed") === "true"
        ? `Idempotency key already used: returned existing reservation #${r.data.id}. No new stock reserved.`
        : `Reservation #${r.data.id} created for ${r.data.order_ref}.`);
    if (res) {
      f.elements.order_ref.value = ""; f.elements.idempotency_key.value = "";
      document.querySelectorAll("#res-items input").forEach(i => (i.value = ""));
      refreshData();
    }
  });

  $("#form-transfer").addEventListener("submit", async ev => {
    ev.preventDefault();
    const f = ev.target, d = formData(f);
    const body = { product_id: Number(d.product_id), from_warehouse_id: Number(d.from_warehouse_id),
      to_warehouse_id: Number(d.to_warehouse_id), quantity: Number(d.quantity), note: optionalText(d.note) };
    if (body.from_warehouse_id === body.to_warehouse_id) {
      notify("error", "Source and destination warehouses must differ.");
      return;
    }
    const res = await act(f, () => api("POST", "/transfers", body),
      r => `Transfer #${r.data.id}: moved ${r.data.quantity} from ${whName(r.data.from_warehouse_id)} to ${whName(r.data.to_warehouse_id)}.`);
    if (res) { f.elements.quantity.value = ""; f.elements.note.value = ""; refreshData(); }
  });

  $("#filter-product").addEventListener("change", () => loadStock().catch(e => notify("error", e.message)));
  $("#filter-warehouse").addEventListener("change", () => loadStock().catch(e => notify("error", e.message)));
  document.querySelectorAll("[data-refresh]").forEach(b => b.addEventListener("click", refreshAll));
}

setupForms();
refreshAll().then(addItemRow);
