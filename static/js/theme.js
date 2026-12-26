(function () {
  var themeSelect = document.getElementById("themeSelect");
  if (!themeSelect) return;
  var themeTrigger = document.getElementById("themeTrigger");
  var themeMenu = document.getElementById("themeMenu");
  var themeValue = document.getElementById("themeValue");
  var themeOptions = Array.prototype.slice.call(
    themeMenu.querySelectorAll(".theme-option")
  );
  var root = document.documentElement;
  var darkMedia = window.matchMedia("(prefers-color-scheme: dark)");
  var themeMode = "system";

  try {
    var saved = localStorage.getItem("classmate-theme");
    if (saved === "light" || saved === "dark" || saved === "system") {
      themeMode = saved;
    }
  } catch (e) {}

  function applyTheme(mode) {
    var resolved = mode === "system" ? (darkMedia.matches ? "dark" : "light") : mode;
    root.setAttribute("data-theme", resolved === "dark" ? "dark" : "light");
  }

  function syncThemeUI() {
    var current = themeOptions.find(function (opt) {
      return opt.dataset.value === themeMode;
    });
    if (current) themeValue.textContent = current.textContent;
    themeOptions.forEach(function (opt) {
      opt.setAttribute(
        "aria-selected",
        opt.dataset.value === themeMode ? "true" : "false"
      );
    });
  }

  function setThemeMenuOpen(open) {
    themeSelect.classList.toggle("open", open);
    themeTrigger.setAttribute("aria-expanded", open ? "true" : "false");
    if (open) {
      var active = themeOptions.find(function (opt) {
        return opt.dataset.value === themeMode;
      }) || themeOptions[0];
      if (active) active.focus();
    }
  }

  function chooseTheme(mode) {
    themeMode = mode;
    applyTheme(themeMode);
    syncThemeUI();
    setThemeMenuOpen(false);
    themeTrigger.focus();
    try {
      localStorage.setItem("classmate-theme", themeMode);
    } catch (e) {}
  }

  applyTheme(themeMode);
  syncThemeUI();

  themeOptions.forEach(function (opt) {
    opt.tabIndex = -1;
    opt.addEventListener("click", function () {
      chooseTheme(opt.dataset.value);
    });
  });

  themeTrigger.addEventListener("click", function (e) {
    e.stopPropagation();
    setThemeMenuOpen(!themeSelect.classList.contains("open"));
  });

  document.addEventListener("click", function (e) {
    if (!themeSelect.contains(e.target)) setThemeMenuOpen(false);
  });

  themeSelect.addEventListener("keydown", function (e) {
    var isOpen = themeSelect.classList.contains("open");
    if (e.key === "Escape") {
      setThemeMenuOpen(false);
      themeTrigger.focus();
      return;
    }
    if (!isOpen) {
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        setThemeMenuOpen(true);
      }
      return;
    }
    var currentIndex = themeOptions.indexOf(document.activeElement);
    if (e.key === "ArrowDown") {
      e.preventDefault();
      themeOptions[(currentIndex + 1) % themeOptions.length].focus();
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      themeOptions[(currentIndex - 1 + themeOptions.length) % themeOptions.length].focus();
    } else if (e.key === "Enter" || e.key === " ") {
      if (currentIndex >= 0) {
        e.preventDefault();
        chooseTheme(themeOptions[currentIndex].dataset.value);
      }
    }
  });

  function onSystemThemeChange() {
    if (themeMode === "system") applyTheme("system");
  }

  if (darkMedia.addEventListener) {
    darkMedia.addEventListener("change", onSystemThemeChange);
  } else if (darkMedia.addListener) {
    darkMedia.addListener(onSystemThemeChange);
  }
})();
