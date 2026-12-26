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
    const data = await api("/api/secret/status");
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
  } catch (error) { show("wizard-out", `Chyba: ${error.message}`); }
});

document.querySelector('[name="template"]').addEventListener("change", (event) => {
  const pid = event.target.value === "pid-issuer";
  document.querySelector('[name="tradeName"]').value =
    pid ? "PID Issuer sandbox" : "EUDIPLO sandbox";
  document.querySelector('[name="purpose"]').value = pid
    ? "Vydávání PID v sandboxu"
    : "Ověření jména a příjmení z PID v sandboxu";
  document.querySelector('[name="jwt_key"]').value =
    pid ? "registration-issuer.jwt" : "registration.jwt";
});

$("cert-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = new FormData(event.target);
  const body = {
    wrp_id: Number(form.get("wrp_id")),
    intended_use_id: Number(form.get("intended_use_id")),
    jwt_key: form.get("jwt_key"),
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
