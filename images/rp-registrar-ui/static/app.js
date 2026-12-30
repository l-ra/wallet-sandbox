"use strict";
let csrf = "";
let pollTimer = null;

const $ = (id) => document.getElementById(id);
const show = (id, value) => {
  $(id).textContent = typeof value === "string"
    ? value : JSON.stringify(value, null, 2);
};

async function api(path, options = {}) {
  const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
  if (options.method === "POST") headers["X-CSRF-Token"] = csrf;
  const response = await fetch(path, { ...options, headers });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
  return data;
}

function setAuthenticated(authenticated, lastRegistration) {
  $("session-state").textContent = authenticated
    ? "Přihlášeno PID. Session platí 30 minut."
    : "Nepřihlášeno.";
  $("auth-logout").hidden = !authenticated;
  for (const id of ["mine", "dashboard", "hub-token", "wizard", "certs"]) $(id).hidden = !authenticated;
  if (authenticated && lastRegistration) {
    document.querySelector('[name="wrp_id"]').value = lastRegistration.wrp_id;
    document.querySelector('[name="intended_use_id"]').value =
      lastRegistration.intended_use_id;
    document.querySelector('[name="intended_use_identifier"]').value =
      lastRegistration.intended_use_identifier || "";
    if (lastRegistration.secret_name)
      document.querySelector('[name="secret_name"]').value =
        lastRegistration.secret_name;
  }
  if (authenticated) loadSecretState();
}

async function loadSession() {
  const data = await api("/api/session");
  csrf = data.csrf;
  setAuthenticated(data.authenticated, data.last_registration);
  $("secret-state").textContent =
    `Cíl zápisu: Secret ${data.secret_name} v namespace ${data.namespace}` +
    (data.secret_write_enabled ? "." : " (zápis je vypnutý).");
}

async function loadSecretState() {
  try {
    const name = document.querySelector('[name="secret_name"]').value;
    const data = await api(`/api/secret/status?name=${encodeURIComponent(name)}`);
    $("secret-state").textContent += data.exists
      ? ` Secret existuje, klíče: ${data.keys.join(", ") || "žádné"}.`
      : " Secret zatím neexistuje.";
  } catch (error) {
    $("secret-state").textContent += ` Stav Secretu se nepodařilo zjistit: ${error.message}`;
  }
}

$("load-public").addEventListener("click", async () => {
  show("public-out", "Načítám…");
  try { show("public-out", (await api("/api/public/wrp")).registrations); }
  catch (error) { show("public-out", `Chyba: ${error.message}`); }
});

async function pollAuth() {
  try {
    const data = await api("/api/auth/status");
    if (data.authenticated) {
      clearInterval(pollTimer);
      $("auth-state").textContent = "Přihlášení proběhlo.";
      $("qr-box").innerHTML = "";
      $("deep-link").hidden = true;
      await loadSession();
    } else if (data.expired) {
      clearInterval(pollTimer);
      $("auth-state").textContent = "Výzva vypršela, spusť přihlášení znovu.";
    } else {
      $("auth-state").textContent = "Čekám na předložení PID v peněžence…";
    }
  } catch (error) {
    $("auth-state").textContent = `Chyba: ${error.message}`;
  }
}

$("auth-start").addEventListener("click", async () => {
  try {
    const data = await api("/api/auth/start", { method: "POST", body: "{}" });
    $("qr-box").innerHTML = data.qr_svg || "";
    const link = $("deep-link");
    link.href = data.qr_url;
    link.hidden = !data.qr_url;
    $("auth-state").textContent = "Naskenuj QR nebo otevři odkaz v peněžence.";
    clearInterval(pollTimer);
    pollTimer = setInterval(pollAuth, 3000);
  } catch (error) {
    $("auth-state").textContent = `Chyba: ${error.message}`;
  }
});

$("auth-logout").addEventListener("click", async () => {
  await api("/api/auth/logout", { method: "POST", body: "{}" });
  setAuthenticated(false, null);
});

$("load-full").addEventListener("click", async () => {
  show("mine-out", "Načítám…");
  try {
    show("mine-out", await api("/api/registrar/full-info",
      { method: "POST", body: "{}" }));
  } catch (error) { show("mine-out", `Chyba: ${error.message}`); }
});

$("load-entity").addEventListener("click", async () => {
  show("mine-out", "Načítám…");
  try {
    show("mine-out", await api(`/api/registrar/${$("entity").value}/list`,
      { method: "POST", body: "{}" }));
  } catch (error) { show("mine-out", `Chyba: ${error.message}`); }
});

$("wizard-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = new FormData(event.target);
  const fields = Object.fromEntries(form.entries());
  const template = fields.template;
  delete fields.template;
  show("wizard-out", "Registrace běží, jednotlivé kroky mohou chvíli trvat…");
  try {
    const data = await api("/api/wizard/run", {
      method: "POST", body: JSON.stringify({ template, fields }),
    });
    show("wizard-out", data);
    document.querySelector('[name="wrp_id"]').value = data.wrp_id;
    document.querySelector('[name="intended_use_id"]').value = data.intended_use_id;
    document.querySelector('[name="intended_use_identifier"]').value =
      data.intended_use_identifier || "";
    if (data.secret_name)
      document.querySelector('[name="secret_name"]').value = data.secret_name;
    loadSecretState();
  } catch (error) { show("wizard-out", `Chyba: ${error.message}`); }
});

const templateDefaults = {
  "eudiplo": ["EUDIPLO sandbox", "Ověření jména a příjmení z PID v sandboxu",
    "registration.jwt", "https://rozcestnik.sandbox.walletmap.eu/", "eudiplo-1",
    "eudiplo-rp-registration"],
  "pid-issuer": ["PID Issuer sandbox", "Vydávání PID v sandboxu",
    "registration.jwt", "https://pid.sandbox.walletmap.eu/", "pid-issuer-1",
    "pid-issuer-registration"],
  "rp-verifier": ["RP Verifier sandbox",
    "Přihlášení operátora do registrátoru RP", "registration.jwt",
    "https://rp-verifier.sandbox.walletmap.eu/", "rp-verifier-1",
    "rp-verifier-registration"],
};
document.querySelector('[name="template"]').addEventListener("change", (event) => {
  const d = templateDefaults[event.target.value];
  if (!d) return;
  document.querySelector('[name="tradeName"]').value = d[0];
  document.querySelector('[name="purpose"]').value = d[1];
  document.querySelector('[name="jwt_key"]').value = d[2];
  document.querySelector('[name="supportURI"]').value = d[3];
  document.querySelector('[name="intendedUseIdentifier"]').value = d[4];
  document.querySelector('[name="secret_name"]').value = d[5];
  // ID certifikátů patří předchozí registraci; bez nového běhu
  // průvodce nesmí jít generovat do Secretu jiné šablony.
  document.querySelector('[name="wrp_id"]').value = "";
  document.querySelector('[name="intended_use_id"]').value = "";
  document.querySelector('[name="intended_use_identifier"]').value = "";
  loadSecretState();
});
document.querySelector('[name="secret_name"]').addEventListener(
  "change", () => loadSecretState());

$("cert-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = new FormData(event.target);
  const body = {
    wrp_id: Number(form.get("wrp_id")),
    intended_use_id: Number(form.get("intended_use_id")),
    jwt_key: form.get("jwt_key"),
    secret_name: form.get("secret_name"),
    intended_use_identifier: form.get("intended_use_identifier") || undefined,
    password: form.get("password") || "",
  };
  if (!confirm("Vygenerovat certifikáty a přepsat klíče v Secretu?")) return;
  show("cert-out", "Generuji certifikáty a zapisuji Secret…");
  try {
    show("cert-out", await api("/api/certificates",
      { method: "POST", body: JSON.stringify(body) }));
    event.target.reset();
    await loadSecretState();
  } catch (error) { show("cert-out", `Chyba: ${error.message}`); }
});

loadSession().catch((error) => {
  $("session-state").textContent = `Chyba: ${error.message}`;
});
$("load-public").click();

$("load-hub-token").addEventListener("click", async () => {
  try {
    const data = await api("/api/hub/token", { method: "POST", body: "{}" });
    show("hub-token-out", data.token);
  } catch (error) { show("hub-token-out", `Chyba: ${error.message}`); }
});

// --- Databáze: read-only prohlížečka registrační databáze ---
let dash = null;
let dashType = "wallet_rp";
const ENTITY_LABELS = {
  wallet_rp: "Registrace (wallet RP)", intended_use: "Intended uses",
  provider: "Provideři", legal_entity: "Legal entities",
  credential: "Credentials", provided_attestation: "Provided attestations",
  policy: "Policies", legal_person: "Legal persons",
  natural_person: "Natural persons", identifier: "Identifiers",
  law: "Laws", supervisory_authority: "Supervisory authorities",
};
const esc = (v) => String(v ?? "").replace(/[&<>"']/g,
  (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const idOf = (item, type) => item?.[`${type}_id`] ?? item?.wrp_id ?? item?.id;
const labelOf = (item, type) => item?.trade_name || item?.tradeName ||
  item?.intendedUseIdentifier || item?.name || item?.legalName ||
  item?.identifier || item?.value || `#${idOf(item, type) ?? "?"}`;
const asList = (v) => Array.isArray(v) ? v : (v ? [v] : []);
const shortEnt = (v) => String(v).split("/").pop();

function kvHtml(obj, type) {
  if (!obj || typeof obj !== "object") return esc(obj);
  const rows = Object.entries(obj).map(([k, v]) => {
    let val;
    const refType = k.endsWith("_id") ? k.slice(0, -3) : null;
    if (refType && dash?.entities[refType] && typeof v === "number") {
      val = `<button type="button" class="linklike" data-jump="${esc(refType)}:${v}">${esc(refType)} #${v}</button>`;
    } else if (Array.isArray(v) || (v && typeof v === "object")) {
      val = `<pre class="out">${esc(JSON.stringify(v, null, 2))}</pre>`;
    } else val = esc(v);
    return `<dt>${esc(k)}</dt><dd>${val}</dd>`;
  }).join("");
  return `<dl class="kv">${rows}</dl>`;
}

function dashFilter(items) {
  const q = $("dash-search").value.trim().toLowerCase();
  if (!q) return items;
  return items.filter((i) => JSON.stringify(i).toLowerCase().includes(q));
}

function renderDashboard() {
  if (!dash) return;
  $("dash-cards").innerHTML = Object.entries(dash.entities).map(([t, items]) =>
    `<button type="button" class="card" data-type="${esc(t)}"><b>${items.length}</b>${esc(ENTITY_LABELS[t] || t)}</button>`).join("");
  const regs = dashFilter(dash.entities.wallet_rp || []);
  $("dash-regs").innerHTML = "<tr><th>Trade name</th><th>Support URI</th>" +
    "<th>Intended uses</th><th>Entitlements</th></tr>" + regs.map((r) =>
    `<tr class="clickable" data-reg="${idOf(r, "wallet_rp")}"><td>${esc(labelOf(r, "wallet_rp"))}</td>` +
    `<td>${esc(asList(r.supportURI).join(", "))}</td>` +
    `<td>${esc(asList(r.intendedUses).map((u) => u.identifier || u.id).join(", "))}</td>` +
    `<td>${esc(asList(r.entitlements).map(shortEnt).join(", "))}</td></tr>`).join("");
  $("dash-types").innerHTML = Object.entries(dash.entities).map(([t, items]) =>
    `<button type="button" data-type="${esc(t)}" class="${t === dashType ? "active" : ""}">${esc(ENTITY_LABELS[t] || t)} (${items.length})</button>`).join("");
  const items = dashFilter(dash.entities[dashType] || []);
  $("dash-entities").innerHTML = "<tr><th>ID</th><th>Název</th></tr>" +
    items.map((i) => `<tr class="clickable" data-entity="${idOf(i, dashType)}">` +
      `<td>${esc(idOf(i, dashType) ?? "")}</td><td>${esc(labelOf(i, dashType))}</td></tr>`).join("");
}

function showRegistration(wrpId) {
  const r = (dash.entities.wallet_rp || []).find(
    (x) => idOf(x, "wallet_rp") === wrpId);
  if (!r) return;
  const iuIds = new Set(asList(r.intendedUses).map((u) => u.id));
  const ius = (dash.entities.intended_use || []).filter(
    (u) => iuIds.has(idOf(u, "intended_use")) || u.wrp_id === wrpId);
  const pub = asList(dash.public).find(
    (x) => (x.tradeName || x.trade_name) === labelOf(r, "wallet_rp"));
  $("dash-detail").innerHTML = `<h3>Detail: ${esc(labelOf(r, "wallet_rp"))}</h3>` +
    kvHtml(r, "wallet_rp") +
    ius.map((u) => `<h4>Intended use ${esc(labelOf(u, "intended_use"))}</h4>` +
      kvHtml(u, "intended_use")).join("") +
    (pub ? `<h4>Veřejný záznam /wrp (certifikáty)</h4>${kvHtml(pub)}` : "");
  $("dash-detail").scrollIntoView({ behavior: "smooth" });
}

function showEntity(type, id) {
  dashType = type;
  renderDashboard();
  const item = (dash.entities[type] || []).find((x) => idOf(x, type) === id);
  $("dash-entity-detail").innerHTML = item
    ? `<h4>${esc(ENTITY_LABELS[type] || type)}: ${esc(labelOf(item, type))}</h4>` +
      kvHtml(item, type)
    : "<p>Entita nenalezena.</p>";
}

$("load-dashboard").addEventListener("click", async () => {
  $("dash-state").textContent = "Načítám…";
  try {
    dash = await api("/api/dashboard", { method: "POST", body: "{}" });
    $("dash-state").textContent = "Načteno, jen pro čtení.";
    renderDashboard();
  } catch (error) { $("dash-state").textContent = `Chyba: ${error.message}`; }
});
$("dash-search").addEventListener("input", renderDashboard);
$("dashboard").addEventListener("click", (event) => {
  const jump = event.target.closest("[data-jump]");
  if (jump) {
    const [type, id] = jump.dataset.jump.split(":");
    return showEntity(type, Number(id));
  }
  const typeBtn = event.target.closest("[data-type]");
  if (typeBtn) { dashType = typeBtn.dataset.type; return renderDashboard(); }
  const reg = event.target.closest("[data-reg]");
  if (reg) return showRegistration(Number(reg.dataset.reg));
  const ent = event.target.closest("[data-entity]");
  if (ent) return showEntity(dashType, Number(ent.dataset.entity));
});
