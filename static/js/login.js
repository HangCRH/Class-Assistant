(function () {
  function init() {
    var select = document.getElementById("session_duration");
    var fields = document.getElementById("sessionCustomFields");
    var valueInput = document.getElementById("duration_value");
    if (!select) return;

    function sync() {
      var custom = select.value === "custom";
      if (fields) fields.hidden = !custom;
      if (valueInput) valueInput.required = custom;
    }

    select.addEventListener("change", sync);
    sync();
  }

  document.addEventListener("DOMContentLoaded", init);
})();
