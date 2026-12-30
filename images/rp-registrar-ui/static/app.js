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
