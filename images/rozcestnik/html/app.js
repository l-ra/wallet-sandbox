(function () {
  var tabs = Array.prototype.slice.call(document.querySelectorAll("[data-tab]"));
  var panels = {
    rozcestnik: document.getElementById("panel-rozcestnik"),
    architektura: document.getElementById("panel-architektura"),
    certifikaty: document.getElementById("panel-certifikaty"),
    lote: document.getElementById("panel-lote"),
    strom: document.getElementById("panel-strom"),
    "wallet-lifecycle": document.getElementById("panel-wallet-lifecycle")
  };

  function currentTab() {
    var hash = (location.hash || "#rozcestnik").replace("#", "");
    if (hash.indexOf("cert-") === 0) return "certifikaty";
    return panels[hash] ? hash : "rozcestnik";
  }

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  var pkiData = null;

  function certCard(c) {
    var rows = "";
    if (c.published) {
      rows += "<p>Vydavatel: " + esc(c.issuerCn) + "<br>Platnost: " + esc(c.notBefore) + " – " + esc(c.notAfter) +
        "<br>Sériové číslo: <code>" + esc(c.serial) + "</code>";
      if (c.san) rows += "<br>SAN: " + esc(c.san);
      if (c.eku) rows += "<br>EKU: " + esc(c.eku);
      rows += "<br>SHA-256 otisk: <code>" + esc(c.fingerprint.slice(0, 32)) + "…</code>" +
        "<br>Zdroj: " + esc(c.sources.join(", ")) + "</p>";
    } else {
      rows = "<p>Certifikát není veřejně stažitelný; uveden je jen jeho význam v systému.</p>";
    }
    return '<article class="card" id="cert-' + esc(c.id) + '"><span class="chip">' +
      (c.isCa ? "certifikační autorita" : "listový certifikát") + "</span><h2>" + esc(c.cn) +
      "</h2><p>" + esc(c.description) + "</p>" + rows + "</article>";
  }

  function renderTree() {
    if (!pkiData) return;
    var byCn = {};
    pkiData.certificates.forEach(function (c) { byCn[c.cn] = c; c.children = []; });
    var roots = [];
    pkiData.certificates.forEach(function (c) {
      var parent = c.parentCn && byCn[c.parentCn];
      if (parent && parent !== c) parent.children.push(c); else roots.push(c);
    });
    function nodeHtml(c) {
      var kind = c.cn === "Wallet Sandbox Root CA" ? "kořenová autorita"
        : c.isCa ? "mezilehlá autorita" : "listový certifikát";
      var html = '<li><button type="button" class="node' + (c.isCa ? " ca" : "") +
        '" data-cert="' + esc(c.id) + '"><span class="kind">' + kind + "</span>" + esc(c.cn) + "</button>";
      if (c.children.length) {
        html += "<ul>" + c.children.map(nodeHtml).join("") + "</ul>";
      }
      return html + "</li>";
    }
    roots.sort(function (a, b) {
      return (a.cn === "Wallet Sandbox Root CA" ? -1 : 0) - (b.cn === "Wallet Sandbox Root CA" ? -1 : 0);
    });
    document.getElementById("pki-tree").innerHTML = "<ul>" + roots.map(nodeHtml).join("") + "</ul>";
    var detail = document.getElementById("pki-tree-detail");
    function select(id) {
      var c = null;
      pkiData.certificates.forEach(function (x) { if (x.id === id) c = x; });
      if (!c) return;
      Array.prototype.forEach.call(document.querySelectorAll("#pki-tree button.node"), function (b) {
        b.classList.toggle("selected", b.getAttribute("data-cert") === id);
      });
      detail.innerHTML = certCard(c) +
        '<p><a href="#cert-' + esc(c.id) + '">otevřít v záložce Certifikáty</a></p>';
    }
    Array.prototype.forEach.call(document.querySelectorAll("#pki-tree button.node"), function (b) {
      b.addEventListener("click", function () {
        select(b.getAttribute("data-cert"));
        if (window.innerWidth <= 760) detail.scrollIntoView({ behavior: "smooth" });
      });
    });
    select("wallet-sandbox-root-ca");
  }

  function renderCerts() {
    if (!pkiData) return;
    document.getElementById("pki-generated").textContent = pkiData.generatedAt;
    document.getElementById("cert-list").innerHTML = pkiData.certificates.map(certCard).join("");
    renderTree();
    var hash = (location.hash || "").replace("#", "");
    if (hash.indexOf("cert-") === 0) {
      var el = document.getElementById(hash);
      if (el) el.scrollIntoView();
    }
  }

  function b64urlJson(part) {
    var s = part.replace(/-/g, "+").replace(/_/g, "/");
    while (s.length % 4) s += "=";
    return JSON.parse(decodeURIComponent(escape(atob(s))));
  }

  function sha256Hex(b64der) {
    var bin = atob(b64der);
    var bytes = new Uint8Array(bin.length);
    for (var i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    return crypto.subtle.digest("SHA-256", bytes).then(function (buf) {
      return Array.prototype.map.call(new Uint8Array(buf), function (b) {
        return ("0" + b.toString(16)).slice(-2);
      }).join("");
    });
  }

  function certRef(fingerprint) {
    var c = null;
    if (pkiData) {
      pkiData.certificates.forEach(function (x) { if (x.fingerprint === fingerprint) c = x; });
    }
    if (!c) return "certifikát mimo snímek PKI, otisk <code>" + esc(fingerprint.slice(0, 32)) + "…</code>";
    return '<a href="#cert-' + esc(c.id) + '">' + esc(c.cn) + "</a> (" +
      (c.isCa ? "CA" : "listový") + ", vydavatel " + esc(c.issuerCn) + ", platnost do " +
      esc(c.notAfter) + ", otisk <code>" + esc(fingerprint.slice(0, 16)) + "…</code>)";
  }

  var LIST_DESCRIPTIONS = {
    PIDProviders: "Důvěra pro vydavatele PID: kotvy pro podepisování PID dokladů a jejich stavových seznamů.",
    WRPACProviders: "Důvěra pro přístupové certifikáty relying parties (WRPAC) a jejich stavové seznamy.",
    WRPRCProviders: "Důvěra pro registrační certifikáty (WRPRC), které vymezují, o jaká data smí relying party žádat.",
    WalletProviders: "Důvěra pro Wallet Providera: atestace instance peněženky a stavové seznamy peněženky.",
    PubEAAProviders: "Důvěra pro vydavatele veřejných EAA (Pub-EAA) a jejich stavové seznamy."
  };

  function renderList(name) {
    return fetch("/trust-lists/" + name + ".jwt").then(function (r) {
      if (!r.ok) throw new Error(r.status);
      return r.text();
    }).then(function (jwt) {
      var lote = b64urlJson(jwt.trim().split(".")[1]).LoTE;
      var info = lote.ListAndSchemeInformation || {};
      var jobs = [];
      var entitiesHtml = (lote.TrustedEntitiesList || []).map(function (entity) {
        var te = entity.TrustedEntityInformation || {};
        var teName = ((te.TEName || [])[0] || {}).value || "";
        var services = (entity.TrustedEntityServices || []).map(function (svc) {
          var si = svc.ServiceInformation || {};
          var svcName = ((si.ServiceName || [])[0] || {}).value || "";
          var certs = ((si.ServiceDigitalIdentity || {}).X509Certificates || []).map(function (cert) {
            var der = typeof cert === "string" ? cert : cert.val;
            var slot = { html: "…" };
            jobs.push(sha256Hex(der).then(function (fp) { slot.html = certRef(fp); }));
            return slot;
          });
          return { name: svcName, type: si.ServiceTypeIdentifier || "", status: si.ServiceStatus || "", certs: certs };
        });
        return { name: teName, services: services };
      });
      return Promise.all(jobs).then(function () {
        var html = '<article class="card" style="margin-bottom:1rem"><span class="chip">LoTE</span><h2>' +
          esc(name) + "</h2><p>" + esc(LIST_DESCRIPTIONS[name] || "") + "</p><p>Pořadové číslo " +
          esc(info.LoTESequenceNumber) + ", vydáno " + esc(info.ListIssueDateTime) +
          ", příští aktualizace " + esc(info.NextUpdate) + '. <a href="https://trust.sandbox.walletmap.eu/' +
          name + '.jwt">podepsaný seznam (JWT)</a></p>';
        entitiesHtml.forEach(function (entity) {
          html += "<h3>" + esc(entity.name) + "</h3>";
          entity.services.forEach(function (svc) {
            html += "<p><strong>" + esc(svc.name) + "</strong><br>Typ služby: <code>" + esc(svc.type) + "</code>";
            if (svc.status) html += "<br>Stav: <code>" + esc(svc.status) + "</code>";
            svc.certs.forEach(function (slot) { html += "<br>Certifikát: " + slot.html; });
            html += "</p>";
          });
        });
        return html + "</article>";
      });
    }).catch(function (e) {
      return '<article class="card" style="margin-bottom:1rem"><h2>' + esc(name) +
        "</h2><p>Seznam se nepodařilo načíst (" + esc(e.message) + ").</p></article>";
    });
  }

  function loadPki() {
    return fetch("/pki.json").then(function (r) { return r.json(); }).then(function (data) {
      pkiData = data;
      renderCerts();
    }).catch(function () {
      document.getElementById("cert-list").innerHTML = "<p>Snímek PKI se nepodařilo načíst.</p>";
    });
  }

  loadPki().then(function () {
    return Promise.all(Object.keys(LIST_DESCRIPTIONS).map(renderList));
  }).then(function (parts) {
    document.getElementById("lote-list").innerHTML = parts.join("");
  });

  // Interaktivní diagram komunikace v záložce Architektura.
  // Hrany odpovídají konfiguraci v repu (Helm values, env, seed EUDIPLO,
  // konfigurace peněženky); šipka vede od volajícího k volanému.
  var ARCH_NODES = [
    { id: "wallet", name: "Peněženka (APK)", sub: "sandbox varianta", x: 20, y: 320 },
    { id: "wallet-provider", name: "Wallet Provider", sub: "WIA a KA", x: 280, y: 30 },
    { id: "pid-issuer", name: "PID Issuer", sub: "mdoc a SD-JWT PID", x: 280, y: 135 },
    { id: "keycloak", name: "Keycloak", sub: "osoby, ABCA", x: 280, y: 240 },
    { id: "eudiplo", name: "EUDIPLO", sub: "prezentace a EAA", x: 280, y: 345 },
    { id: "verifier", name: "RP Verifier", sub: "OpenID4VP", x: 280, y: 450 },
    { id: "registrar-ui", name: "UI registrátoru + hub shim", sub: "registrator host", x: 280, y: 555 },
    { id: "status-list", name: "Status List", sub: "země CZ, WS, RC", x: 545, y: 30 },
    { id: "trust-validator", name: "Trust Validator", sub: "POST /trust", x: 545, y: 145 },
    { id: "trust", name: "LoTE / trust", sub: "podepsané seznamy", x: 545, y: 255 },
    { id: "eaa-provider", name: "eaa-provider", sub: "attribute provider", x: 545, y: 365 },
    { id: "registrar", name: "Registrátor RP", sub: "registrace a WRPRC", x: 545, y: 470 },
    { id: "access-ca", name: "Access CA", sub: "WRPAC a CRL", x: 545, y: 575 },
    { id: "rozcestnik", name: "Rozcestník", sub: "tato stránka", x: 810, y: 145 },
    { id: "eudiplo-mcp", name: "EUDIPLO MCP", sub: "180 nástrojů", x: 810, y: 300 },
    { id: "rc-signer", name: "RC signer", sub: "podpis WRPRC", x: 810, y: 470 },
    { id: "tsa", name: "Sandbox TSA", sub: "RFC 3161", x: 810, y: 575 }
  ];
  var ARCH_EDGES = [
    ["wallet", "wallet-provider", "inicializace instance, WIA a KA", "Challenge a platformní atestace klíče; odpovědí je WIA pro instanci peněženky a KA pro dávku klíčů dokladů.", "Při inicializaci peněženky, obnově WIA a před vydáním dokladu, když je potřeba nová dávka klíčů.", "Issuer si ověří, že mluví s pravou instancí peněženky a jejími klíči, bez uživatelského účtu u Wallet Provideru."],
    ["wallet", "pid-issuer", "vydání PID (OpenID4VCI)", "OpenID4VCI: metadata issueru, PAR a token, credential request s proof of possession klíče dokladu; zpět podepsaný PID (mdoc i SD-JWT), případně mDL a learning credential.", "Když uživatel v peněžence spustí vydání dokladu.", "Doklad se vydá přímo do peněženky a naváže na její klíč."],
    ["wallet", "keycloak", "přihlášení osoby při vydání PID", "OIDC přihlášení osoby (účet sandbox-operator) v prohlížeči peněženky, včetně ABCA vazby na instanci.", "Na začátku vydání PID, po přesměrování z issueru.", "PID se vydává konkrétní ověřené osobě, ne anonymnímu žadateli."],
    ["wallet", "eudiplo", "prezentace PID a vydání EAA", "OpenID4VP prezentace PID a OpenID4VCI vydání EAA membership; při issuance autorizované PID prezentace předchází vydání.", "Při ověření identity v EUDIPLO a při skenování credential offeru pro membership.", "EUDIPLO ověří PID a z něj odvozené jméno vloží do vydávaného EAA."],
    ["wallet", "verifier", "prezentace PID pro přihlášení do registrátoru", "OpenID4VP odpověď s mdoc PID a atributy family_name, given_name, birth_date, issuing_authority a issuing_country.", "Při přihlášení operátora do registrátoru přes QR kód nebo deep link.", "Registrátor z atributů odvodí hash_pid, kterým se operátor dál autorizuje."],
    ["wallet", "trust", "stažení LoTE seznamů", "Stažení podepsaných LoTE seznamů (PID, WRPAC, WRPRC, PubEAA a Wallet) z trust hostu.", "Při ověřování vydavatele nebo relying party; peněženka si seznamy cachuje 24 hodin.", "Důvěra se rozhoduje podle podepsaných seznamů podle ETSI TS 119 602, ne podle samotného certifikátu."],
    ["wallet", "status-list", "kontrola stavu dokladů a atestací", "Stažení podepsaného status listu a kontrola bitu konkrétního dokladu či WRPRC.", "Při ověřování platnosti dokladu nebo registračního certifikátu.", "Zjistí se revokace, aniž by se vydavatel dozvěděl, který doklad se právě ověřuje."],
    ["pid-issuer", "keycloak", "autorizační server realmu pid-issuer-realm", "OIDC discovery a JWKS realmu pid-issuer-realm; ověření přístupových tokenů z přihlášení osoby.", "Při každém vydání PID.", "Autentizace osoby je oddělená od issueru; issuer jen ověří token Keycloaku."],
    ["pid-issuer", "trust-validator", "ověření atestace peněženky", "POST /trust s WIA a KA peněženky; odpovědí je verdikt důvěry pro daný kontext.", "Před vydáním dokladu, po přijetí credential requestu.", "Doklad se vydá jen instanci a klíčům, kterým sandbox podle LoTE WalletProviders důvěřuje."],
    ["pid-issuer", "status-list", "zápis stavu PID (země CZ)", "Alokace indexu ve status listu země CZ a zápis stavu vydaného dokladu.", "Při vydání PID, mDL a learning credentialu.", "Každý doklad má odvolatelný status, který si ověřovatelé mohou zkontrolovat."],
    ["keycloak", "trust-validator", "ABCA ověření atestace peněženky", "ABCA dotaz na Trust Validator s atestací instance peněženky (WalletProviderAttestation).", "Při přihlášení klienta eudiw-abca během vydání PID.", "Keycloak pustí dál jen důvěryhodnou instanci peněženky."],
    ["wallet-provider", "status-list", "zápis stavu instance a klíčů (země WS)", "Alokace statusu WIA a KA ve status listu země WS.", "Při vydání každé atestace instance nebo klíčů.", "Atestace jdou jednotlivě revokovat, když instance nebo klíč přestane být důvěryhodný."],
    ["eudiplo", "eaa-provider", "claims webhook: jméno z ověřeného PID", "Claims webhook s ověřenými atributy prezentace PID; eaa-provider vrátí given_name a family_name pro EAA.", "Při issuance membership, hned po úspěšné prezentaci PID.", "Jméno do EAA pochází z ověřeného PID, ne z ručního zadání."],
    ["eudiplo", "registrar-ui", "hub shim: přístupový a registrační certifikát", "Hub Organization API německého EUDI Hubu: CSR pro přístupový certifikát, credential request nebo issuance a stažení registračního certifikátu WRPRC; tokenem je hash_pid operátora.", "Když operátor v EUDIPLO klikne Request Access Certificate nebo registraci certifikátu.", "EUDIPLO se registruje přímo bez forku; shim překládá hub API na náš registrátor."],
    ["eudiplo", "trust", "LoTE pro ověření vydavatelů (trusted_authorities)", "Stažení LoTE seznamů odkazovaných z trusted_authorities v presentation konfiguraci.", "Při ověřování prezentace dokladu.", "EUDIPLO přijme jen doklady od vydavatelů z důvěryhodného seznamu."],
    ["eudiplo", "status-list", "kontrola stavu dokladů (strict)", "Kontrola statusu prezentovaného dokladu v režimu strict.", "Při každé verifikaci prezentace.", "Revokovaný doklad se odmítne, i když má platný podpis."],
    ["eudiplo-mcp", "eudiplo", "management API tenantu sandbox", "Management API tenantu sandbox přes OAuth2 client credentials; všech 180 operací EUDIPLO jako MCP nástroje.", "Když model nebo operátor zavolá MCP nástroj.", "Konfigurace EUDIPLO jde spravovat programově bez klikání v UI."],
    ["registrar-ui", "registrar", "registrační API, přihlášení hash_pid", "Registrační REST API: entity průvodce, intended use a generování certifikátů; hash_pid vkládá backend UI ze session a do prohlížeče se nedostane. Výsledné certifikáty UI zapisuje do Kubernetes Secretů.", "Když přihlášený operátor v UI registruje komponentu nebo generuje certifikáty.", "UI je backend-for-frontend: bearer hash_pid zůstává na serveru a zápis do Secretů je řízený."],
    ["registrar-ui", "access-ca", "hub shim: vydání přístupového certifikátu EUDIPLO", "POST /v1/certificates s CSR z EUDIPLO a DN doplněným z registrace (organizationIdentifier, SAN pro webový i API host).", "Když hub shim vydává přístupový certifikát pro EUDIPLO.", "CSR z EUDIPLO nese jen CN; shim musí doplnit identitu registrace, jinak EUDIPLO WRPRC nespáruje."],
    ["registrar-ui", "eudiplo", "read-only čtení konfigurace dokladu (claims)", "Read-only management API klientem registrar-shim-readonly (jen role issuance:read): konfigurace dokladu podle vct a její fields.", "Při hub registraci issuance, když EUDIPLO pošle prázdné claims.", "WRPRC kryje skutečné claims z konfigurace v EUDIPLO místo zástupného claimu."],
    ["registrar", "verifier", "žádost o prezentaci PID při přihlášení", "Vytvoření žádosti o prezentaci PID a dotazování na její výsledek.", "Při přihlášení operátora do registrátoru.", "Registrátor sám prezentace neověřuje; verifier mu vrátí atributy pro hash_pid."],
    ["registrar", "access-ca", "vydání přístupového certifikátu registrace", "Vydání přístupového certifikátu z CSR registrátoru pod Wallet Sandbox Access CA, včetně organizationIdentifier a SAN.", "Při generování certifikátů registrace v UI.", "WRPAC musí být od CA uvedené v LoTE WRPACProviders, aby mu peněženka důvěřovala."],
    ["registrar", "status-list", "stav WRPRC (země RC)", "Odebrání indexu ve status listu WRPRC země RC podepsaném pod WRPRC Status CA.", "Při vydání každého registračního certifikátu.", "WRPRC jde revokovat a peněženka jeho status ověří proti LoTE."],
    ["registrar", "rc-signer", "podpis registračního certifikátu WRPRC", "Žádost o podpis sestaveného WRPRC JWT klíčem signeru pod WRPRC CA.", "Po sestavení intended use a před uložením registračního certifikátu.", "Podpisový klíč WRPRC je oddělený od registrátoru a jeho CA je v LoTE WRPRCProviders."],
    ["verifier", "trust-validator", "ověření důvěry prezentovaného PID", "Ověření vydavatele prezentovaného PID proti LoTE kontextu PID.", "Po přijetí prezentace při přihlášení do registrátoru.", "Přijme se jen PID od důvěryhodného vydavatele, ne libovolně podepsaný doklad."],
    ["trust-validator", "trust", "stažení LoTE seznamů všech kontextů", "Stažení LoTE seznamů všech kontextů (PID, WRPAC, WRPRC, PubEAA, Wallet a jejich statusy).", "Při startu a obnově cache Trust Validatoru.", "Verdikty důvěry vycházejí z aktuálních kotev, ne z natvrdo zapsaných certifikátů."],
    ["rc-signer", "tsa", "časové razítko podpisu", "RFC 3161 žádost o časové razítko k podpisu WRPRC.", "Při podpisu registračního certifikátu.", "Razítko dokazuje čas podpisu nezávisle na hodinách signeru."],
    ["rozcestnik", "trust", "proxy /trust-lists/ pro záložku LoTE", "Nginx proxy /trust-lists/ na podepsané LoTE seznamy pro záložku LoTE.", "Když návštěvník otevře záložku LoTE v rozcestníku.", "Trust host neposílá CORS hlavičky, prohlížeč by seznamy napřímo nenačetl."]
  ];

  function renderArchDiagram() {
    var host = document.getElementById("arch-diagram");
    var detail = document.getElementById("arch-diagram-detail");
    if (!host || !detail) return;
    var W = 205, H = 58;
    var byId = {};
    ARCH_NODES.forEach(function (n) { byId[n.id] = n; });

    function center(n) { return { x: n.x + W / 2, y: n.y + H / 2 }; }
    function edgePath(a, b, i) {
      var p = center(a), q = center(b);
      // Ořez konců na hranu uzlu, ať šipka nekončí pod obdélníkem.
      function trim(from, to) {
        var dx = to.x - from.x, dy = to.y - from.y;
        var sx = dx === 0 ? Infinity : (W / 2 + 4) / Math.abs(dx);
        var sy = dy === 0 ? Infinity : (H / 2 + 4) / Math.abs(dy);
        var s = Math.min(sx, sy, 0.45);
        return { x: from.x + dx * s, y: from.y + dy * s };
      }
      var s = trim(p, q), e = trim(q, p);
      var mx = (s.x + e.x) / 2, my = (s.y + e.y) / 2;
      var dx = e.x - s.x, dy = e.y - s.y;
      var len = Math.sqrt(dx * dx + dy * dy) || 1;
      // Střídavé prohnutí oddělí protisměrné a souběžné hrany.
      var bend = (i % 2 === 0 ? 1 : -1) * Math.min(46, len * 0.14);
      var cx = mx - (dy / len) * bend, cy = my + (dx / len) * bend;
      return "M" + s.x.toFixed(1) + " " + s.y.toFixed(1) +
        " Q" + cx.toFixed(1) + " " + cy.toFixed(1) +
        " " + e.x.toFixed(1) + " " + e.y.toFixed(1);
    }

    var svg = '<svg viewBox="0 0 1035 665" role="group" aria-label="Diagram komunikace komponent sandboxu">' +
      "<defs>" +
      '<marker id="arch-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">' +
      '<path d="M0 0L10 5L0 10z" class="arch-arrowhead"/></marker>' +
      '<marker id="arch-arrow-hl" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">' +
      '<path d="M0 0L10 5L0 10z" class="arch-arrowhead-hl"/></marker>' +
      "</defs>";
    ARCH_EDGES.forEach(function (edge, i) {
      var d = edgePath(byId[edge[0]], byId[edge[1]], i);
      var label = byId[edge[0]].name + " → " + byId[edge[1]].name + ": " + edge[2];
      svg += '<path class="arch-edge" data-from="' + edge[0] + '" data-to="' + edge[1] +
        '" d="' + d + '" marker-end="url(#arch-arrow)"><title>' + esc(label) + "</title></path>" +
        '<path class="arch-edge-hit" data-edge="' + i + '" d="' + d +
        '" tabindex="0" role="button" aria-label="' + esc(label + ". Zobrazit podstatu komunikace.") +
        '"><title>' + esc(label) + "</title></path>";
    });
    ARCH_NODES.forEach(function (n) {
      svg += '<g class="arch-node" data-node="' + n.id + '" tabindex="0" role="button" aria-label="' +
        esc(n.name) + '">' +
        '<rect x="' + n.x + '" y="' + n.y + '" width="' + W + '" height="' + H + '" rx="10"/>' +
        '<text class="arch-node-name" x="' + (n.x + W / 2) + '" y="' + (n.y + 25) + '">' + esc(n.name) + "</text>" +
        '<text class="arch-node-sub" x="' + (n.x + W / 2) + '" y="' + (n.y + 44) + '">' + esc(n.sub) + "</text></g>";
    });
    host.innerHTML = svg + "</svg>";
    var popup = document.createElement("div");
    popup.className = "arch-popup-backdrop";
    popup.hidden = true;
    popup.innerHTML = '<div class="arch-popup" role="dialog" aria-modal="true" aria-labelledby="arch-popup-title">' +
      '<button type="button" class="arch-popup-close" aria-label="Zavřít">×</button>' +
      '<h3 id="arch-popup-title"></h3><p class="meta arch-popup-label"></p>' +
      "<dl>" +
      "<dt>Co se komunikuje</dt><dd class=\"arch-popup-co\"></dd>" +
      "<dt>Kdy</dt><dd class=\"arch-popup-kdy\"></dd>" +
      "<dt>Proč</dt><dd class=\"arch-popup-proc\"></dd>" +
      "</dl></div>";
    document.body.appendChild(popup);
    var lastFocus = null;
    function closePopup() {
      popup.hidden = true;
      if (lastFocus && lastFocus.focus) lastFocus.focus();
    }
    function openPopup(i) {
      var edge = ARCH_EDGES[i];
      lastFocus = document.activeElement;
      popup.querySelector("#arch-popup-title").textContent =
        byId[edge[0]].name + " → " + byId[edge[1]].name;
      popup.querySelector(".arch-popup-label").textContent = edge[2];
      popup.querySelector(".arch-popup-co").textContent = edge[3];
      popup.querySelector(".arch-popup-kdy").textContent = edge[4];
      popup.querySelector(".arch-popup-proc").textContent = edge[5];
      popup.hidden = false;
      popup.querySelector(".arch-popup-close").focus();
    }
    popup.querySelector(".arch-popup-close").addEventListener("click", closePopup);
    popup.addEventListener("click", function (ev) { if (ev.target === popup) closePopup(); });
    document.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape" && !popup.hidden) closePopup();
    });
    Array.prototype.forEach.call(host.querySelectorAll(".arch-edge-hit"), function (path) {
      var i = Number(path.getAttribute("data-edge"));
      path.addEventListener("click", function () { openPopup(i); });
      path.addEventListener("keydown", function (ev) {
        if (ev.key === "Enter" || ev.key === " ") {
          ev.preventDefault();
          openPopup(i);
        }
      });
    });

    var selected = null, mode = 0; // 1 = odchozí, 2 = příchozí
    function apply() {
      var nodes = host.querySelectorAll(".arch-node");
      var edges = host.querySelectorAll(".arch-edge");
      if (!selected) {
        host.classList.remove("arch-filtered");
        Array.prototype.forEach.call(nodes, function (g) { g.classList.remove("arch-selected", "arch-related"); });
        Array.prototype.forEach.call(edges, function (p) {
          p.classList.remove("arch-hl");
          p.setAttribute("marker-end", "url(#arch-arrow)");
        });
        detail.innerHTML = "<p class=\"meta\">Klikněte na komponentu: první klik zvýrazní odchozí komunikaci, druhý příchozí, třetí zvýraznění zruší. Klik na hranu komunikace zobrazí její podstatu.</p>";
        return;
      }
      host.classList.add("arch-filtered");
      var related = {};
      var lines = [];
      Array.prototype.forEach.call(edges, function (p) {
        var from = p.getAttribute("data-from"), to = p.getAttribute("data-to");
        var hit = mode === 1 ? from === selected : to === selected;
        p.classList.toggle("arch-hl", hit);
        p.setAttribute("marker-end", hit ? "url(#arch-arrow-hl)" : "url(#arch-arrow)");
        if (hit) related[mode === 1 ? to : from] = true;
      });
      ARCH_EDGES.forEach(function (edge) {
        if (mode === 1 && edge[0] === selected) {
          lines.push('<li><button type="button" class="arch-edge-link" data-edge="' +
            ARCH_EDGES.indexOf(edge) + '"><strong>' + esc(byId[edge[0]].name) + " → " +
            esc(byId[edge[1]].name) + "</strong>: " + esc(edge[2]) + "</button></li>");
        }
        if (mode === 2 && edge[1] === selected) {
          lines.push('<li><button type="button" class="arch-edge-link" data-edge="' +
            ARCH_EDGES.indexOf(edge) + '"><strong>' + esc(byId[edge[0]].name) + " → " +
            esc(byId[edge[1]].name) + "</strong>: " + esc(edge[2]) + "</button></li>");
        }
      });
      Array.prototype.forEach.call(nodes, function (g) {
        var id = g.getAttribute("data-node");
        g.classList.toggle("arch-selected", id === selected);
        g.classList.toggle("arch-related", !!related[id]);
      });
      detail.innerHTML = "<p><strong>" + esc(byId[selected].name) + "</strong> – " +
        (mode === 1 ? "odchozí komunikace" : "příchozí komunikace") + ":</p>" +
        (lines.length ? "<ul class=\"arch-list\">" + lines.join("") + "</ul>"
          : "<p class=\"meta\">Žádná " + (mode === 1 ? "odchozí" : "příchozí") +
            " komunikace s jinou komponentou diagramu.</p>");
      Array.prototype.forEach.call(detail.querySelectorAll(".arch-edge-link"), function (btn) {
        btn.addEventListener("click", function () {
          openPopup(Number(btn.getAttribute("data-edge")));
        });
      });
    }
    function click(id) {
      if (selected !== id) { selected = id; mode = 1; }
      else if (mode === 1) { mode = 2; }
      else { selected = null; mode = 0; }
      apply();
    }
    Array.prototype.forEach.call(host.querySelectorAll(".arch-node"), function (g) {
      g.addEventListener("click", function () { click(g.getAttribute("data-node")); });
      g.addEventListener("keydown", function (ev) {
        if (ev.key === "Enter" || ev.key === " ") {
          ev.preventDefault();
          click(g.getAttribute("data-node"));
        }
      });
    });
    apply();
  }
  renderArchDiagram();

  function formatPublicUrl(text) {
    var match = text.match(/^(https:\/\/)?([A-Za-z0-9.-]+\.sandbox\.walletmap\.eu)(\/.*)?$/);
    if (!match) return null;
    var html = '<span class="url-host">' + (match[1] || "") + match[2] + "</span>";
    var path = match[3] || "";
    if (!path) return html;
    if (path === "/") return html + "/";
    path.split("/").forEach(function (part) {
      if (!part) return;
      html += '/<wbr><span class="url-seg">' + part + "</span>";
    });
    if (path.endsWith("/")) html += "/";
    return html;
  }

  function decoratePublicUrls(root) {
    Array.prototype.forEach.call(root.querySelectorAll("a"), function (link) {
      var formatted = formatPublicUrl(link.textContent.trim());
      if (formatted) link.innerHTML = formatted;
    });
  }

  function show(name) {
    tabs.forEach(function (tab) {
      var selected = tab.getAttribute("data-tab") === name;
      tab.setAttribute("aria-selected", selected ? "true" : "false");
    });
    Object.keys(panels).forEach(function (key) {
      panels[key].hidden = key !== name;
    });
  }

  tabs.forEach(function (tab) {
    tab.addEventListener("click", function () {
      var name = tab.getAttribute("data-tab");
      show(name);
      if (location.hash !== "#" + name) {
        location.hash = name;
      }
    });
  });

  window.addEventListener("hashchange", function () {
    show(currentTab());
  });

  decoratePublicUrls(document);
  show(currentTab());
})();
