(function () {
  try {
    var mode = "system";
    var saved = localStorage.getItem("classmate-theme");
    if (saved === "light" || saved === "dark" || saved === "system") {
      mode = saved;
    }
    var resolved = mode;
    if (mode === "system") {
      var prefersDark =
        typeof window.matchMedia === "function" &&
        window.matchMedia("(prefers-color-scheme: dark)").matches;
      resolved = prefersDark ? "dark" : "light";
    }
    if (resolved !== "dark") resolved = "light";
    document.documentElement.setAttribute("data-theme", resolved);
  } catch (e) {}
})();
