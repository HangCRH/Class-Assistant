(function () {
  function numericValue(input) {
    var raw = (input.value || "").trim();
    if (raw === "") return null;
    var value = Number(raw);
    return Number.isFinite(value) ? value : null;
  }

  function syncSum(row) {
    var sumCell = row.querySelector(".task-sum-cell");
    if (!sumCell) return;
    var select = row.querySelector(".task-status-select");
    if (select && select.value !== "normal") {
      sumCell.textContent = "—";
      return;
    }
    var inputs = row.querySelectorAll('input[name^="sub_"]');
    var total = 0;
    for (var i = 0; i < inputs.length; i += 1) {
      var value = numericValue(inputs[i]);
      if (value === null) {
        sumCell.textContent = "—";
        return;
      }
      total += value;
    }
    sumCell.textContent = inputs.length ? "%g".replace("%g", String(Math.round(total * 100) / 100)) : "—";
  }

  function syncRow(row, select) {
    var editable = select && !select.disabled;
    var status = select ? select.value : "normal";
    var active = editable && status === "normal";
    var placeholder = status === "absent" ? "缺考" : status === "not_applicable" ? "不适用" : status === "unset" ? "未录入" : "未录入";
    row.querySelectorAll("input.score-input, input.bonus-input").forEach(function (input) {
      input.disabled = !active;
      if (input.classList.contains("score-input")) {
        input.placeholder = placeholder;
      }
    });
    syncSum(row);
  }

  function initTaskGrid() {
    document.querySelectorAll(".task-status-select").forEach(function (select) {
      var row = select.closest("tr");
      if (!row) return;
      syncRow(row, select);
      select.addEventListener("change", function () {
        syncRow(row, select);
      });
    });
    document.querySelectorAll('.score-row input[name^="sub_"]').forEach(function (input) {
      input.addEventListener("input", function () {
        var row = input.closest("tr");
        if (row) syncSum(row);
      });
    });
  }

  document.addEventListener("DOMContentLoaded", initTaskGrid);
})();