(function () {
  document.addEventListener("change", function (e) {
    var checkbox = e.target;
    if (!checkbox || !checkbox.matches) return;
    if (!checkbox.matches('input[type="checkbox"][data-perm]')) return;
    var form = checkbox.closest("form");
    if (!form) return;
    var key = checkbox.dataset.perm;
    var requires = (checkbox.dataset.requires || "").split(/\s+/).filter(Boolean);

    if (checkbox.checked) {
      requires.forEach(function (requiredKey) {
        var target = form.querySelector('input[data-perm="' + requiredKey + '"]');
        if (target && !target.disabled) target.checked = true;
      });
    } else {
      form.querySelectorAll("input[data-perm]").forEach(function (other) {
        if (other.disabled || other === checkbox) return;
        var otherRequires = (other.dataset.requires || "").split(/\s+/).filter(Boolean);
        if (otherRequires.indexOf(key) !== -1) {
          other.checked = false;
        }
      });
    }
  });
})();
