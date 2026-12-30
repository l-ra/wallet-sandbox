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
let dash = null, dashType = "wallet_rp", dashPath = [], dashDetailTab = "detail";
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


const ATTR_NAMES = {
  family_name: "Příjmení", given_name: "Jméno", birth_date: "Datum narození",
  issuing_authority: "Vydávající autorita", issuing_country: "Země vydání",
  document_number: "Číslo dokladu", expiry_date: "Platnost do",
  issue_date: "Datum vydání", portrait: "Fotografie", sex: "Pohlaví",
  nationality: "Státní příslušnost", resident_address: "Adresa bydliště",
  resident_city: "Město bydliště", resident_postal_code: "PSČ bydliště",
  resident_country: "Země bydliště", age_over_18: "Starší 18 let",
  driving_privileges: "Řidičská oprávnění", birth_place: "Místo narození",
  personal_administrative_number: "Osobní identifikační číslo",
};
const ATTR_TYPES = {
  birth_date: "datum", expiry_date: "datum", issue_date: "datum",
  portrait: "obrázek (bajty)", age_over_18: "boolean",
  driving_privileges: "seznam oprávnění",
};
const claimInfo = (claim) => {
  const path = asList(claim?.path ?? claim).map(String);
  const id = path[path.length - 1] || "";
  return { path, identifier: path.join("."), id,
    name: claim?.name || ATTR_NAMES[id] || id.replaceAll("_", " "),
    type: claim?.type || claim?.data_type || ATTR_TYPES[id] || "text" };
};
const chipsHtml = (claims) => {
  const list = asList(claims).filter(Boolean);
  if (!list.length) return "—";
  return list.map((c) => { const a = claimInfo(c);
    return `<span class="chip" tabindex="0" data-tip="${esc(`Identifikátor: ${a.identifier}\nTyp: ${a.type}`)}">${esc(a.name)}</span>`;
  }).join(" ");
};
const metaKey = (item) => `${item?.format}|${textOf(item?.meta)}`;
const claimsOf = (type, item) => {
  if (asList(item?.claims).length) return item.claims;
  const creds = [];
  for (const key of ["credential_ids", "credentials", "credential_id"])
    for (const v of asList(item?.[key]))
      creds.push(typeof v === "object" ? v : findEntity("credential", v));
  if (creds.filter(Boolean).length)
    return creds.filter(Boolean).flatMap((c) => asList(c.claims));
  if (type === "provided_attestation") {
    const match = (dash?.entities.credential || []).find((c) => metaKey(c) === metaKey(item));
    if (match) return match.claims;
  }
  return [];
};
const entityName = (type, id) => {
  const t = findEntity(type, id);
  return t ? labelOf(t, type) : `#${id}`;
};
const htmlCell = (html) => ({ html });

// Lidské sloupce seznamu pro každý typ entity: [nadpis, hodnota]
const COLUMNS = {
  wallet_rp: [["Obchodní název", (r) => labelOf(r)], ["Support URI", (r) => textOf(r.supportURI)],
    ["Intended uses", (r) => asList(r.intendedUses).map((u) => u.identifier || u.id).join(", ")],
    ["Entitlements", (r) => asList(r.entitlements).map(shortEnt).join(", ")]],
  intended_use: [["Identifier", (r) => r.intendedUseIdentifier || r.identifier],
    ["Účel", (r) => textOf(r.purpose)], ["Vytvořeno", (r) => r.createdAt],
    ["Registrace", (r) => r.wrp_id != null ? labelOf(findEntity("wallet_rp", r.wrp_id) || {}, "wallet_rp") : ""]],
  provider: [["Typ poskytovatele", (r) => r.providerType || r.provider_type || labelOf(r)],
    ["Legal entity", (r) => htmlCell(refBtn("legal_entity",
      r.legal_entity_id ?? r.legalEntityId ?? r.legal_entity?.id))],
    ["Kontakt", (r) => r.email || r.phone || ""]],
  legal_entity: [["Právní název", (r) => r.legalName || labelOf(r)], ["Země", (r) => r.country],
    ["Identifikátor", (r) => textOf(r.identifier || r.identifiers)]],
  credential: [["Formát", (r) => r.format], ["Typ dokladu", (r) => textOf(r.meta)],
    ["Atributy", (r) => htmlCell(chipsHtml(claimsOf("credential", r)))]],
  provided_attestation: [["Formát", (r) => r.format], ["Typ dokladu", (r) => textOf(r.meta)],
    ["Atributy", (r) => htmlCell(chipsHtml(claimsOf("provided_attestation", r)))]],
  policy: [["Typ", (r) => shortEnt(r.type || "")], ["URI", (r) => r.uri || r.policyURI || ""]],
  legal_person: [["Právní název", (r) => r.legalName || labelOf(r)], ["Země", (r) => r.country]],
  natural_person: [["Jméno", (r) => labelOf(r)], ["Země", (r) => r.country]],
  identifier: [["Hodnota", (r) => r.identifier || r.value], ["Typ", (r) => shortEnt(r.type || "")],
    ["Země", (r) => r.country]],
  law: [["Název", (r) => labelOf(r)], ["URI", (r) => r.uri || ""]],
  supervisory_authority: [["Název", (r) => labelOf(r)], ["Země", (r) => r.country],
    ["Kontakt", (r) => r.email || r.uri || ""]],
};

const COL_WIDTHS = { credential: [1, 3, 5], intended_use: [1, 4, 1, 2] };
function valueHtml(key, v) {
  if (v == null || v === "") return "—";
  if (key === "claims") return chipsHtml(v);
  const refType = key.endsWith("_id") ? key.slice(0, -3)
    : key === "legalEntityId" ? "legal_entity" : null;
  if (refType && dash?.entities[refType] && typeof v === "number")
    return refBtn(refType, v);
  if ((key === "credential_ids" || key === "credentials") && Array.isArray(v))
    return v.map((x) => typeof x === "object" ? chipsHtml(x.claims)
      : refBtn("credential", x)).join("<br>") || "—";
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

const kvHtml = (entries) => "<dl class='kv'>" + entries.map(([k, v]) =>
  `<dt>${esc(FIELD_LABELS[k] || k)}</dt><dd>${valueHtml(k, v)}</dd>`).join("") + "</dl>";
const attrsTable = (claims) => {
  const list = asList(claims).filter(Boolean);
  if (!list.length) return "<p>Žádné atributy.</p>";
  return "<table class='attrs'><tr><th>Atribut</th><th>Datový typ</th><th>Identifikátor</th></tr>" +
    list.map((c) => { const a = claimInfo(c);
      return `<tr><td>${esc(a.name)}</td><td>${esc(a.type)}</td><td><code>${esc(a.identifier)}</code></td></tr>`;
    }).join("") + "</table>";
};
function jsonHtml(v, key) {
  const k = key === undefined ? "" :
    `<span class="json-key">${esc(JSON.stringify(key))}</span>: `;
  if (v === null) return k + `<span class="json-null">null</span>`;
  if (typeof v === "string") return k + `<span class="json-string">${esc(JSON.stringify(v))}</span>`;
  if (typeof v === "number") return k + `<span class="json-number">${v}</span>`;
  if (typeof v === "boolean") return k + `<span class="json-bool">${v}</span>`;
  const entries = Array.isArray(v) ? v.map((x, i) => [i, x]) : Object.entries(v);
  const [open, close] = Array.isArray(v) ? ["[", "]"] : ["{", "}"];
  if (!entries.length) return k + open + close;
  return `<details open class="json-node"><summary>${k}${open} <small>${entries.length} ${Array.isArray(v) ? "položek" : "klíčů"}</small></summary>` +
    entries.map(([ek, x]) => `<div class="json-line">${jsonHtml(x, Array.isArray(v) ? undefined : ek)}</div>`).join("") +
    `<div>${close}</div></details>`;
}
function detailBodyHtml(type, item) {
  const rest = (skip) => Object.entries(item).filter(([k]) => !skip.includes(k));
  if (type === "credential")
    return "<h4>Metadata</h4>" + kvHtml(rest(["claims"])) +
      "<h4>Atributy</h4>" + attrsTable(claimsOf(type, item));
  if (type === "intended_use")
    return kvHtml([["purpose", item.purpose],
      ["intendedUseIdentifier", item.intendedUseIdentifier || item.identifier]]) +
      "<h4>Atributy</h4><p>" + chipsHtml(claimsOf(type, item)) + "</p>" +
      kvHtml(rest(["purpose", "intendedUseIdentifier", "identifier", "claims"]));
  if (type === "provided_attestation")
    return kvHtml([["format", item.format], ["meta", item.meta]]) +
      "<h4>Atributy</h4><p>" + chipsHtml(claimsOf(type, item)) + "</p>" +
      kvHtml(rest(["format", "meta", "claims"]));
  let html = kvHtml(Object.entries(item));
  if (type === "wallet_rp") {
    const pub = asList(dash.public).find(
      (x) => (x.tradeName || x.trade_name) === labelOf(item, type));
    if (pub) html += "<h4>Veřejný záznam /wrp</h4>" + kvHtml(Object.entries(pub));
    for (const u of asList(item.intendedUses)
        .map((x) => findEntity("intended_use", x.id)).filter(Boolean))
      html += `<h4>Intended use ${esc(labelOf(u, "intended_use"))}</h4>` +
        detailBodyHtml("intended_use", u);
  }
  return html;
}
function detailHtml(type, item) {
  const tabs = `<nav class="detail-tabs">` +
    [["detail", "Detail"], ["json", "JSON"]].map(([t, label]) =>
      `<button type="button" data-detail-tab="${t}" class="${dashDetailTab === t ? "active" : ""}">${label}</button>`).join("") +
    "</nav>";
  return `<h3>${esc(ENTITY_LABELS[type] || type)}: ${esc(labelOf(item, type))}</h3>` + tabs +
    (dashDetailTab === "json"
      ? `<div class="json-view">${jsonHtml(item)}</div>`
      : detailBodyHtml(type, item));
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
  const widths = COL_WIDTHS[dashType];
  const total = widths ? widths.reduce((a, b) => a + b, 0) : 0;
  $("dash-entities").className = widths ? "fixed-cols" : "";
  $("dash-entities").innerHTML =
    (widths ? "<colgroup>" + widths.map((w) =>
      `<col style="width:${w / total * 100}%">`).join("") + "</colgroup>" : "") +
    "<tr>" + cols.map(([h]) => `<th>${esc(h)}</th>`).join("") + "</tr>" +
    items.map((i) => `<tr class="clickable${active && active.type === dashType && active.id === idOf(i, dashType) ? " active" : ""}" data-entity="${idOf(i, dashType)}">` +
      cols.map(([, f]) => { const v = f(i); return `<td>${v && typeof v === "object" ? v.html : esc(v ?? "")}</td>`; }).join("") + "</tr>").join("");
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
  const dtab = event.target.closest("[data-detail-tab]");
  if (dtab) { dashDetailTab = dtab.dataset.detailTab;
    const step = dashPath[dashPath.length - 1];
    if (step) $("dash-detail").innerHTML =
      detailHtml(step.type, findEntity(step.type, step.id)); return; }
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
