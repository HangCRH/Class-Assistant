(function () {
  function init(root) {
    if (!root || root.dataset.accountFormReady === "1") return;
    var typeSelect = root.querySelector("#type");
    var roleSelect = root.querySelector("#role_id");
    var studentRow = root.querySelector("#studentLinkRow");
    var studentSelect = root.querySelector("#student_id");
    var subjectRow = root.querySelector("#subjectRow");
    if (!typeSelect) return;
    root.dataset.accountFormReady = "1";

    function applyType() {
      var isStudent = typeSelect.value === "student";
      if (studentRow) studentRow.hidden = !isStudent;
      if (subjectRow) subjectRow.hidden = isStudent;
      if (studentSelect) {
        studentSelect.required = isStudent;
        if (!isStudent) studentSelect.value = "";
      }
      if (roleSelect) {
        var options = Array.prototype.slice.call(roleSelect.querySelectorAll("option"));
        var userOption = null;
        var firstAllowed = null;
        options.forEach(function (option) {
          var code = option.getAttribute("data-role-code") || "";
          var allowed = !isStudent || code === "user";
          option.hidden = !allowed;
          option.disabled = !allowed;
          if (allowed) {
            if (!firstAllowed) firstAllowed = option;
            if (code === "user") userOption = option;
          }
        });
        if (isStudent) {
          if (userOption) roleSelect.value = userOption.value;
        } else if (
          roleSelect.selectedOptions &&
          roleSelect.selectedOptions[0] &&
          roleSelect.selectedOptions[0].disabled &&
          firstAllowed
        ) {
          roleSelect.value = firstAllowed.value;
        }
      }
    }

    typeSelect.addEventListener("change", applyType);
    applyType();
  }

  function initAll(root) {
    (root || document).querySelectorAll("[data-account-form]").forEach(init);
  }

  document.addEventListener("DOMContentLoaded", function () {
    initAll(document);
  });

  window.ClassMateAccountForm = { init: init, initAll: initAll };
})();
