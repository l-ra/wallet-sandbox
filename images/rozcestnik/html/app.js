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
    ["wallet", "wallet-provider", "inicializace instance, WIA a KA"],
    ["wallet", "pid-issuer", "vydání PID (OpenID4VCI)"],
    ["wallet", "keycloak", "přihlášení osoby při vydání PID"],
    ["wallet", "eudiplo", "prezentace PID a vydání EAA"],
    ["wallet", "verifier", "prezentace PID pro přihlášení do registrátoru"],
    ["wallet", "trust", "stažení LoTE seznamů"],
    ["wallet", "status-list", "kontrola stavu dokladů a atestací"],
    ["pid-issuer", "keycloak", "autorizační server realmu pid-issuer-realm"],
    ["pid-issuer", "trust-validator", "ověření atestace peněženky"],
    ["pid-issuer", "status-list", "zápis stavu PID (země CZ)"],
    ["keycloak", "trust-validator", "ABCA ověření atestace peněženky"],
    ["wallet-provider", "status-list", "zápis stavu instance a klíčů (země WS)"],
    ["eudiplo", "eaa-provider", "claims webhook: jméno z ověřeného PID"],
    ["eudiplo", "registrar-ui", "hub shim: přístupový a registrační certifikát"],
    ["eudiplo", "trust", "LoTE pro ověření vydavatelů (trusted_authorities)"],
    ["eudiplo", "status-list", "kontrola stavu dokladů (strict)"],
    ["eudiplo-mcp", "eudiplo", "management API tenantu sandbox"],
    ["registrar-ui", "registrar", "registrační API, přihlášení hash_pid"],
    ["registrar-ui", "access-ca", "hub shim: vydání přístupového certifikátu EUDIPLO"],
    ["registrar-ui", "eudiplo", "read-only čtení konfigurace dokladu (claims)"],
    ["registrar", "verifier", "žádost o prezentaci PID při přihlášení"],
    ["registrar", "access-ca", "vydání přístupového certifikátu registrace"],
    ["registrar", "status-list", "stav WRPRC (země RC)"],
    ["registrar", "rc-signer", "podpis registračního certifikátu WRPRC"],
    ["verifier", "trust-validator", "ověření důvěry prezentovaného PID"],
    ["trust-validator", "trust", "stažení LoTE seznamů všech kontextů"],
    ["rc-signer", "tsa", "časové razítko podpisu"],
    ["rozcestnik", "trust", "proxy /trust-lists/ pro záložku LoTE"]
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
      svg += '<path class="arch-edge" data-from="' + edge[0] + '" data-to="' + edge[1] +
        '" d="' + edgePath(byId[edge[0]], byId[edge[1]], i) +
        '" marker-end="url(#arch-arrow)"><title>' +
        esc(byId[edge[0]].name + " → " + byId[edge[1]].name + ": " + edge[2]) + "</title></path>";
    });
    ARCH_NODES.forEach(function (n) {
      svg += '<g class="arch-node" data-node="' + n.id + '" tabindex="0" role="button" aria-label="' +
        esc(n.name) + '">' +
        '<rect x="' + n.x + '" y="' + n.y + '" width="' + W + '" height="' + H + '" rx="10"/>' +
        '<text class="arch-node-name" x="' + (n.x + W / 2) + '" y="' + (n.y + 25) + '">' + esc(n.name) + "</text>" +
        '<text class="arch-node-sub" x="' + (n.x + W / 2) + '" y="' + (n.y + 44) + '">' + esc(n.sub) + "</text></g>";
    });
    host.innerHTML = svg + "</svg>";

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
        detail.innerHTML = "<p class=\"meta\">Klikněte na komponentu: první klik zvýrazní odchozí komunikaci, druhý příchozí, třetí zvýraznění zruší.</p>";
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
          lines.push("<li><strong>" + esc(byId[edge[0]].name) + " → " + esc(byId[edge[1]].name) +
            "</strong>: " + esc(edge[2]) + "</li>");
        }
        if (mode === 2 && edge[1] === selected) {
          lines.push("<li><strong>" + esc(byId[edge[0]].name) + " → " + esc(byId[edge[1]].name) +
            "</strong>: " + esc(edge[2]) + "</li>");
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
