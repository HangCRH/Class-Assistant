(function () {
  function syncCell(cell, absentCheck) {
    var absent = !!absentCheck.checked;
    cell.querySelectorAll(".score-input").forEach(function (input) {
      input.disabled = absent;
      input.placeholder = absent ? "缺考" : "未录入";
      if (absent) input.value = "";
    });
    cell.querySelectorAll(".bonus-input").forEach(function (input) {
      input.disabled = absent;
      if (absent) input.value = "";
    });
  }

  function initScoreGrid() {
    var inputs = document.querySelectorAll('input[type="checkbox"][name^="absent_"]');
    inputs.forEach(function (check) {
      var cell = check.closest(".score-cell");
      if (!cell) return;
      syncCell(cell, check);
      check.addEventListener("change", function () {
        syncCell(cell, check);
      });
    });
  }

  document.addEventListener("DOMContentLoaded", initScoreGrid);
})();
