(function () {
  var content = document.getElementById("manage-content");
  if (!content) return;
  var progress = document.getElementById("manageProgress");
  var progressBar = progress ? progress.querySelector("span") : null;
  var seq = 0;
  var progressTimer = null;
  var progressValue = 0;

  function startProgress() {
    if (!progress || !progressBar) return;
    clearInterval(progressTimer);
    progressValue = 8;
    progress.classList.add("active");
    progressBar.style.width = "8%";
    progressTimer = setInterval(function () {
      progressValue = Math.min(90, progressValue + 8);
      progressBar.style.width = progressValue + "%";
    }, 120);
  }

  function finishProgress() {
    if (!progress || !progressBar) return;
    clearInterval(progressTimer);
    progressBar.style.width = "100%";
    setTimeout(function () {
      progress.classList.remove("active");
      progressBar.style.width = "0";
    }, 220);
  }

  function updateActiveTab(url) {
    var pathname = new URL(url, window.location.origin).pathname;
    document.querySelectorAll(".manage-tabs .tab").forEach(function (tab) {
      var tabPath = new URL(tab.href, window.location.origin).pathname;
      tab.classList.toggle("active", tabPath === pathname);
    });
  }

  function initWidgets() {
    var accountsRoot = content.querySelector("#accountsApp");
    if (accountsRoot && window.ClassMateAccounts) {
      window.ClassMateAccounts.init(accountsRoot);
    }
    if (window.ClassMateAccountForm) {
      window.ClassMateAccountForm.initAll(content);
    }
  }

  function renderLoadError(url, push) {
    content.textContent = "";
    var section = document.createElement("section");
    section.className = "card forbidden-card";
    var title = document.createElement("h2");
    title.textContent = "加载失败";
    var desc = document.createElement("p");
    desc.className = "muted";
    desc.textContent = "无法加载当前页面，请检查网络或稍后重试。";
    var actions = document.createElement("div");
    actions.className = "form-actions";
    var retry = document.createElement("button");
    retry.type = "button";
    retry.className = "btn btn-primary";
    retry.textContent = "重试";
    retry.addEventListener("click", function () {
      load(url, push);
    });
    actions.appendChild(retry);
    section.appendChild(title);
    section.appendChild(desc);
    section.appendChild(actions);
    content.appendChild(section);
  }

  function load(url, push) {
    var mySeq = (seq += 1);
    startProgress();
    fetch(url, {
      headers: { "X-Partial": "1", Accept: "text/html" },
      credentials: "same-origin",
    })
      .then(function (res) {
        if (res.status === 401) {
          window.location.href = "/login";
          return null;
        }
        return res.text().then(function (html) {
          return { status: res.status, html: html };
        });
      })
      .then(function (result) {
        if (mySeq !== seq || !result) return;
        if (result.status >= 500) {
          finishProgress();
          renderLoadError(url, push);
          return;
        }
        var mainEl = document.querySelector(".main");
        var savedMainScroll = mainEl ? mainEl.scrollTop : 0;
        var savedWindowScroll =
          window.scrollY || document.documentElement.scrollTop || document.body.scrollTop || 0;

        var parsed = new DOMParser().parseFromString(result.html, "text/html");
        var fragment = document.createDocumentFragment();
        Array.prototype.forEach.call(parsed.body.childNodes, function (node) {
          fragment.appendChild(document.importNode(node, true));
        });
        if (typeof content.replaceChildren === "function") {
          content.replaceChildren(fragment);
        } else {
          content.textContent = "";
          content.appendChild(fragment);
        }
        if (push) {
          window.history.pushState({ manage: true }, "", url);
        }
        updateActiveTab(url);
        initWidgets();
        finishProgress();

        function restoreScroll() {
          if (mainEl) mainEl.scrollTop = savedMainScroll;
          window.scrollTo(0, savedWindowScroll);
        }
        restoreScroll();
        window.requestAnimationFrame(function () {
          restoreScroll();
          window.requestAnimationFrame(restoreScroll);
        });
      })
      .catch(function () {
        if (mySeq !== seq) return;
        finishProgress();
        renderLoadError(url, push);
      });
  }

  document.addEventListener("click", function (e) {
    var link = e.target && e.target.closest
      ? e.target.closest(
          ".manage-tabs .tab[data-manage-tab], #manage-content .chips a.chip[href], #manage-content .pager a[href]"
        )
      : null;
    if (!link) return;
    if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0) return;
    e.preventDefault();
    var url = link.getAttribute("href");
    if (url === window.location.pathname + window.location.search) return;
    load(url, true);
  });

  window.addEventListener("popstate", function () {
    load(window.location.pathname + window.location.search, false);
  });
})();
