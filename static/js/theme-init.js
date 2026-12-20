(function () {
  try {
    var mode = localStorage.getItem("classmate-theme") || "light";
    var resolved = mode;
    if (mode === "system") {
      resolved = window.matchMedia("(prefers-color-scheme: dark)").matches
        ? "dark"
        : "light";
    }
    if (resolved !== "dark") resolved = "light";
    document.documentElement.setAttribute("data-theme", resolved);
  } catch (e) {}
})();
