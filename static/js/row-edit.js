(function () {
  function findToggle(row) {
    if (!row || !row.id) return null;
    var toggles = document.querySelectorAll("[data-row-edit-toggle]");
    for (var i = 0; i < toggles.length; i += 1) {
      if (toggles[i].getAttribute("data-row-edit-target") === row.id) {
        return toggles[i];
      }
    }
    return null;
  }

  function setOpen(toggle, row, open) {
    if (!row) return;
    row.hidden = !open;
    if (toggle) {
      var openLabel = toggle.getAttribute("data-label-open") || "编辑";
      var closeLabel = toggle.getAttribute("data-label-close") || "取消编辑";
      toggle.textContent = open ? closeLabel : openLabel;
      toggle.setAttribute("aria-expanded", open ? "true" : "false");
    }
    if (open) {
      var first = row.querySelector(
        "input:not([type=hidden]):not([readonly]), select, textarea"
      );
      if (first && typeof first.focus === "function") {
        first.focus({ preventScroll: true });
      }
    }
  }

  function closeRow(row, reset) {
    if (!row) return;
    if (reset) {
      var form = row.querySelector("form");
      if (form && typeof form.reset === "function") form.reset();
    }
    setOpen(findToggle(row), row, false);
  }

  function closeOpenRows(except) {
    document.querySelectorAll(".row-edit-row:not([hidden])").forEach(function (row) {
      if (row !== except) closeRow(row, true);
    });
  }

  document.addEventListener("click", function (event) {
    if (!event.target || !event.target.closest) return;
    var toggle = event.target.closest("[data-row-edit-toggle]");
    if (toggle) {
      var targetId = toggle.getAttribute("data-row-edit-target");
      var row = targetId ? document.getElementById(targetId) : null;
      if (!row) return;
      event.preventDefault();
      var willOpen = row.hidden;
      closeOpenRows(row);
      setOpen(toggle, row, willOpen);
      return;
    }
    var cancel = event.target.closest("[data-row-edit-cancel]");
    if (cancel) {
      event.preventDefault();
      closeRow(cancel.closest("tr"), true);
    }
  });

  document.addEventListener("keydown", function (event) {
    if (event.key !== "Escape") return;
    var openRows = document.querySelectorAll(".row-edit-row:not([hidden])");
    if (!openRows.length) return;
    openRows.forEach(function (row) {
      var toggle = findToggle(row);
      closeRow(row, true);
      if (toggle && typeof toggle.focus === "function") toggle.focus();
    });
  });
})();
