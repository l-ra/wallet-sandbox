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

  show(currentTab());
})();
