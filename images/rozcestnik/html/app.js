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
