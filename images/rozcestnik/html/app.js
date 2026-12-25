(function () {
  var tabs = Array.prototype.slice.call(document.querySelectorAll("[data-tab]"));
  var panels = {
    rozcestnik: document.getElementById("panel-rozcestnik"),
    architektura: document.getElementById("panel-architektura")
  };

  function currentTab() {
    var hash = (location.hash || "#rozcestnik").replace("#", "");
    return panels[hash] ? hash : "rozcestnik";
  }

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
