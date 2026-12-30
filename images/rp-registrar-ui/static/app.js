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
  for (const id of ["mine", "hub-token", "wizard", "certs"]) $(id).hidden = !authenticated;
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

// --- Záložky ---
document.querySelectorAll("[data-tab]").forEach((b) =>
  b.addEventListener("click", () => {
    document.querySelectorAll("[data-tab]").forEach((x) =>
      x.classList.toggle("active", x === b));
    const db = b.dataset.tab === "database";
    document.body.classList.toggle("wide", db);
    $("tab-main").hidden = db;
    $("dashboard").hidden = !db;
    if (db && !dash && !$("auth-logout").hidden) $("load-dashboard").click();
  }));

// --- Databáze: read-only prohlížečka registrační databáze ---
let dash = null, dashType = "wallet_rp", dashPath = [];
const ENTITY_LABELS = {
  wallet_rp: "Registrace (wallet RP)", intended_use: "Intended uses",
  provider: "Provideři", legal_entity: "Legal entities",
  credential: "Credentials", provided_attestation: "Provided attestations",
  policy: "Policies", legal_person: "Legal persons",
  natural_person: "Natural persons", identifier: "Identifiers",
  law: "Laws", supervisory_authority: "Supervisory authorities",
};
const FIELD_LABELS = {
  trade_name: "Obchodní název", tradeName: "Obchodní název",
  legalName: "Právní název", name: "Název", country: "Země",
  supportURI: "Support URI", registryURI: "Registry URI",
  intendedUses: "Intended uses", entitlements: "Entitlements",
  intendedUseIdentifier: "Identifier", purpose: "Účel",
  createdAt: "Vytvořeno", revokedAt: "Zrušeno", format: "Formát",
  meta: "Typ dokladu", claims: "Atributy", identifier: "Identifikátor",
  value: "Hodnota", type: "Typ", email: "E-mail", phone: "Telefon",
  postalAddress: "Poštovní adresa", uri: "URI", lang: "Jazyk",
  content: "Text", description: "Popis", srvDescription: "Popis služby",
  accessCertificates: "Přístupové certifikáty",
  registrationCertificates: "Registrační certifikáty",
};
const esc = (v) => String(v ?? "").replace(/[&<>"']/g,
  (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const asList = (v) => Array.isArray(v) ? v : (v == null ? [] : [v]);
const shortEnt = (v) => String(v).split("/").pop();
const idOf = (item, type) => item?.[`${type}_id`] ?? item?.wrp_id ?? item?.id;
const findEntity = (type, id) =>
  (dash?.entities[type] || []).find((x) => idOf(x, type) === id);
const labelOf = (item, type) => item?.trade_name || item?.tradeName ||
  item?.intendedUseIdentifier || item?.name || item?.legalName ||
  item?.identifier || item?.value ||
  (item?.given_name ? `${item.given_name} ${item.family_name || ""}`.trim() : null) ||
  `#${idOf(item, type) ?? "?"}`;
const refBtn = (type, id) => {
  const target = findEntity(type, id);
  const text = target ? `${ENTITY_LABELS[type] || type}: ${labelOf(target, type)}`
    : `${ENTITY_LABELS[type] || type} #${id}`;
  return `<button type="button" class="linklike" data-jump="${esc(type)}:${id}">${esc(text)}</button>`;
};
const textOf = (v) => {
  if (v == null) return "";
  if (Array.isArray(v)) return v.map(textOf).filter(Boolean).join(", ");
  if (typeof v === "object") {
    if (v.content) return v.content;
    if (v.doctype_value) return v.doctype_value;
    if (v.vct_values) return asList(v.vct_values).join(", ");
    if (v.path) return asList(v.path).join(".");
    if (v.identifier) return v.identifier;
    return Object.values(v).map(textOf).filter(Boolean).join(" · ");
  }
  return String(v);
};

// Lidské sloupce seznamu pro každý typ entity: [nadpis, hodnota]
const COLUMNS = {
  wallet_rp: [["Obchodní název", (r) => labelOf(r)], ["Support URI", (r) => textOf(r.supportURI)],
    ["Intended uses", (r) => asList(r.intendedUses).map((u) => u.identifier || u.id).join(", ")],
    ["Entitlements", (r) => asList(r.entitlements).map(shortEnt).join(", ")]],
  intended_use: [["Identifier", (r) => r.intendedUseIdentifier || r.identifier],
    ["Účel", (r) => textOf(r.purpose)], ["Vytvořeno", (r) => r.createdAt],
    ["Registrace", (r) => r.wrp_id != null ? labelOf(findEntity("wallet_rp", r.wrp_id) || {}, "wallet_rp") : ""]],
  provider: [["Název", (r) => labelOf(r)], ["Legal entity", (r) => r.legal_entity_id],
    ["Kontakt", (r) => r.email || r.phone || ""]],
  legal_entity: [["Právní název", (r) => r.legalName || labelOf(r)], ["Země", (r) => r.country],
    ["Identifikátor", (r) => textOf(r.identifier || r.identifiers)]],
  credential: [["Formát", (r) => r.format], ["Typ dokladu", (r) => textOf(r.meta)],
    ["Atributy", (r) => asList(r.claims).map(textOf).join(", ")]],
  provided_attestation: [["Formát", (r) => r.format], ["Typ dokladu", (r) => textOf(r.meta)],
    ["Atributy", (r) => asList(r.claims).map(textOf).join(", ")]],
  policy: [["Typ", (r) => shortEnt(r.type || "")], ["URI", (r) => r.uri || r.policyURI || ""]],
  legal_person: [["Právní název", (r) => r.legalName || labelOf(r)], ["Země", (r) => r.country]],
  natural_person: [["Jméno", (r) => labelOf(r)], ["Země", (r) => r.country]],
  identifier: [["Hodnota", (r) => r.identifier || r.value], ["Typ", (r) => shortEnt(r.type || "")],
    ["Země", (r) => r.country]],
  law: [["Název", (r) => labelOf(r)], ["URI", (r) => r.uri || ""]],
  supervisory_authority: [["Název", (r) => labelOf(r)], ["Země", (r) => r.country],
    ["Kontakt", (r) => r.email || r.uri || ""]],
};

function valueHtml(key, v) {
  if (v == null || v === "") return "—";
  const refType = key.endsWith("_id") ? key.slice(0, -3) : null;
  if (refType && dash?.entities[refType] && typeof v === "number")
    return refBtn(refType, v);
  if (key === "intendedUses")
    return asList(v).map((u) => refBtn("intended_use", u.id)).join("<br>") || "—";
  if (key === "entitlements")
    return asList(v).map((e) => esc(shortEnt(e))).join(", ");
  if (Array.isArray(v)) {
    if (!v.length) return "—";
    return "<ul class='plain'>" + v.map((x) =>
      `<li>${valueHtml("", x)}</li>`).join("") + "</ul>";
  }
  if (typeof v === "object") {
    if (v.content) return esc(v.content) + (v.lang ? ` <small>(${esc(v.lang)})</small>` : "");
    if (v.path) return esc(asList(v.path).join("."));
    if (v.doctype_value) return esc(v.doctype_value);
    if (v.vct_values) return esc(asList(v.vct_values).join(", "));
    return "<dl class='kv nested'>" + Object.entries(v).map(([k, x]) =>
      `<dt>${esc(FIELD_LABELS[k] || k)}</dt><dd>${valueHtml(k, x)}</dd>`).join("") + "</dl>";
  }
  const s = String(v);
  if (/^https?:\/\//.test(s))
    return `<a href="${esc(s)}" target="_blank" rel="noopener">${esc(s)}</a>`;
  return esc(s);
}

function detailHtml(type, item) {
  let html = `<h3>${esc(ENTITY_LABELS[type] || type)}: ${esc(labelOf(item, type))}</h3>`;
  html += "<dl class='kv'>" + Object.entries(item).map(([k, v]) =>
    `<dt>${esc(FIELD_LABELS[k] || k)}</dt><dd>${valueHtml(k, v)}</dd>`).join("") + "</dl>";
  if (type === "wallet_rp") {
    const pub = asList(dash.public).find(
      (x) => (x.tradeName || x.trade_name) === labelOf(item, type));
    if (pub) html += "<h4>Veřejný záznam /wrp</h4><dl class='kv'>" +
      Object.entries(pub).map(([k, v]) =>
        `<dt>${esc(FIELD_LABELS[k] || k)}</dt><dd>${valueHtml(k, v)}</dd>`).join("") + "</dl>";
    const ius = asList(item.intendedUses).map((u) => findEntity("intended_use", u.id)).filter(Boolean);
    for (const u of ius)
      html += `<h4>Intended use ${esc(labelOf(u, "intended_use"))}</h4>` +
        "<dl class='kv'>" + Object.entries(u).map(([k, v]) =>
          `<dt>${esc(FIELD_LABELS[k] || k)}</dt><dd>${valueHtml(k, v)}</dd>`).join("") + "</dl>";
  }
  return html;
}

function renderCrumb() {
  $("dash-crumb").innerHTML = dashPath.map((step, i) =>
    `<button type="button" class="linklike" data-crumb="${i}">${esc(step.label)}</button>`
  ).join(" › ");
}
function openEntity(type, id, push = true) {
  const item = findEntity(type, id);
  if (!item) { $("dash-detail").innerHTML = "<p>Entita nenalezena.</p>"; return; }
  if (push) dashPath.push({ type, id, label: `${ENTITY_LABELS[type] || type}: ${labelOf(item, type)}` });
  dashType = type;
  renderDashboard();
  $("dash-detail").innerHTML = detailHtml(type, item);
  renderCrumb();
}
function dashFilter(items) {
  const q = $("dash-search").value.trim().toLowerCase();
  return q ? items.filter((i) => textOf(i).toLowerCase().includes(q) ||
    JSON.stringify(i).toLowerCase().includes(q)) : items;
}
function renderDashboard() {
  if (!dash) return;
  $("dash-cards").innerHTML = Object.entries(dash.entities).map(([t, items]) =>
    `<button type="button" class="card${t === dashType ? " active" : ""}" data-type="${esc(t)}"><b>${items.length}</b>${esc(ENTITY_LABELS[t] || t)}</button>`).join("");
  const cols = COLUMNS[dashType] || [["Název", (r) => labelOf(r, dashType)]];
  const items = dashFilter(dash.entities[dashType] || []);
  const active = dashPath[dashPath.length - 1];
  $("dash-entities").innerHTML =
    "<tr>" + cols.map(([h]) => `<th>${esc(h)}</th>`).join("") + "</tr>" +
    items.map((i) => `<tr class="clickable${active && active.type === dashType && active.id === idOf(i, dashType) ? " active" : ""}" data-entity="${idOf(i, dashType)}">` +
      cols.map(([, f]) => `<td>${esc(f(i) ?? "")}</td>`).join("") + "</tr>").join("");
  renderCrumb();
}
$("load-dashboard").addEventListener("click", async () => {
  $("dash-state").textContent = "Načítám…";
  try {
    dash = await api("/api/dashboard", { method: "POST", body: "{}" });
    dashPath = [];
    $("dash-state").textContent = "Načteno, jen pro čtení.";
    renderDashboard();
    const first = (dash.entities[dashType] || [])[0];
    if (first) openEntity(dashType, idOf(first, dashType));
  } catch (error) { $("dash-state").textContent = `Chyba: ${error.message}`; }
});
$("dash-search").addEventListener("input", renderDashboard);
$("dashboard").addEventListener("click", (event) => {
  const jump = event.target.closest("[data-jump]");
  if (jump) { const [t, id] = jump.dataset.jump.split(":"); return openEntity(t, Number(id)); }
  const crumb = event.target.closest("[data-crumb]");
  if (crumb) {
    dashPath = dashPath.slice(0, Number(crumb.dataset.crumb) + 1);
    const step = dashPath[dashPath.length - 1];
    return openEntity(step.type, step.id, false);
  }
  const typeBtn = event.target.closest("[data-type]");
  if (typeBtn) { dashType = typeBtn.dataset.type; dashPath = []; renderDashboard();
    const first = (dash.entities[dashType] || [])[0];
    if (first) openEntity(dashType, idOf(first, dashType)); return; }
  const ent = event.target.closest("[data-entity]");
  if (ent) { dashPath = []; return openEntity(dashType, Number(ent.dataset.entity)); }
});
// Posunovatelné dělení seznamu a detailu.
$("dash-drag").addEventListener("pointerdown", (event) => {
  event.preventDefault();
  const split = $("dash-split");
  const move = (e) => {
    const r = split.getBoundingClientRect();
    const pct = Math.min(80, Math.max(15, (e.clientX - r.left) / r.width * 100));
    split.style.setProperty("--left", pct + "%");
  };
  const up = () => { removeEventListener("pointermove", move); removeEventListener("pointerup", up); };
  addEventListener("pointermove", move);
  addEventListener("pointerup", up);
});
