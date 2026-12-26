(function () {
  var appEl = document.getElementById("app");
  var menuToggle = document.getElementById("menuToggle");
  var menuOverlay = document.getElementById("menuOverlay");

  function setMobileMenuOpen(open) {
    if (!appEl || !menuToggle) return;
    appEl.classList.toggle("menu-open", open);
    menuToggle.setAttribute("aria-expanded", open ? "true" : "false");
    menuToggle.setAttribute("aria-label", open ? "关闭菜单" : "打开菜单");
  }

  if (appEl && menuToggle) {
    menuToggle.addEventListener("click", function () {
      setMobileMenuOpen(!appEl.classList.contains("menu-open"));
    });
  }

  if (menuOverlay) {
    menuOverlay.addEventListener("click", function () {
      setMobileMenuOpen(false);
    });
  }

  document.querySelectorAll(".sidebar .nav-item").forEach(function (item) {
    item.addEventListener("click", function () {
      setMobileMenuOpen(false);
    });
  });

  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && appEl && appEl.classList.contains("menu-open")) {
      setMobileMenuOpen(false);
      if (menuToggle) menuToggle.focus();
    }
  });

  window.addEventListener("resize", function () {
    if (window.innerWidth > 820 && appEl && appEl.classList.contains("menu-open")) {
      setMobileMenuOpen(false);
    }
  });

  document.addEventListener("submit", function (e) {
    var form = e.target;
    if (!form || !form.getAttribute) return;
    var message = form.getAttribute("data-confirm");
    if (message && !window.confirm(message)) {
      e.preventDefault();
    }
  });

  document.addEventListener("click", function (e) {
    var target = e.target;
    if (target && target.closest) {
      var cancelBtn = target.closest("[data-details-cancel]");
      if (cancelBtn) {
        var details = cancelBtn.closest("details");
        if (details) {
          var form = cancelBtn.closest("form");
          if (form) form.reset();
          details.removeAttribute("open");
          var summary = details.querySelector("summary");
          if (summary) summary.focus();
        }
        e.preventDefault();
        return;
      }
      var backBtn = target.closest("[data-back]");
      if (backBtn) {
        window.history.back();
        return;
      }
    }
    document.querySelectorAll("details.card-details[open]").forEach(function (details) {
      if (!details.contains(e.target)) details.removeAttribute("open");
    });
  });

  function placeFlashNearAnchor() {
    var flashes = document.querySelector(".flashes");
    if (!flashes || !window.location.hash || window.location.hash.length < 2) {
      return;
    }
    var target = document.getElementById(window.location.hash.slice(1));
    if (!target) return;
    if (target.tagName === "SECTION") {
      target.insertBefore(flashes, target.firstChild);
    } else {
      target.parentNode.insertBefore(flashes, target);
    }
  }

  placeFlashNearAnchor();
})();
