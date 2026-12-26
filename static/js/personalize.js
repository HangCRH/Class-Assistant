(function () {
  var form = document.getElementById("personalizeForm");
  if (!form) return;
  var api = window.ClassMatePersonalize;
  if (!api) return;
  var siteTitleInput = document.getElementById("personalizeSiteTitle");
  var pageSizeInput = document.getElementById("personalizePageSize");
  var resetButton = document.getElementById("personalizeReset");
  var statusEl = document.getElementById("personalizeStatus");

  function setStatus(message, kind) {
    if (!statusEl) return;
    statusEl.textContent = message;
    statusEl.className = "form-row-wide";
    if (message) statusEl.classList.add("notice");
    if (kind === "error") statusEl.classList.add("warning");
  }

  function loadValues() {
    siteTitleInput.value = api.getSiteTitle();
    siteTitleInput.placeholder = api.defaultSiteTitle();
    pageSizeInput.value = String(api.getPageSize());
  }

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    var rawSize = pageSizeInput.value.trim();
    var size = Number(rawSize);
    if (!/^\d+$/.test(rawSize) || size < api.PAGE_SIZE_MIN || size > api.PAGE_SIZE_MAX) {
      setStatus("每页显示条数必须是 1 到 100 之间的整数", "error");
      pageSizeInput.focus();
      return;
    }
    api.setSiteTitle(siteTitleInput.value);
    api.setPageSize(size);
    setStatus("个性化设置已保存", "success");
  });

  if (resetButton) {
    resetButton.addEventListener("click", function () {
      api.resetSiteTitle();
      api.resetPageSize();
      loadValues();
      setStatus("已恢复默认设置", "success");
    });
  }

  loadValues();
})();
