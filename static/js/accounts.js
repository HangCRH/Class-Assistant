(function () {
  function makeEl(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function csrfToken() {
    var meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute("content") : "";
  }

  function init(root) {
    if (!root || root.dataset.accountsReady === "1") return;
    root.dataset.accountsReady = "1";

    var tbody = root.querySelector("#accountRows");
    var pagerEl = root.querySelector("#accountPager");
    var searchInput = root.querySelector("#accountSearch");
    var chips = Array.prototype.slice.call(root.querySelectorAll("#accountChips .chip"));
    var canEdit = root.dataset.canEdit === "1";
    var actorId = parseInt(root.dataset.actorId || "0", 10);
    var state = {
      page: 1,
      q: "",
      type: root.dataset.initialType || "",
      active: "",
    };
    var seq = 0;
    var timer = null;

    function syncChips() {
      chips.forEach(function (chip) {
        var filter = chip.dataset.filter || "all";
        var activeFlag = false;
        if (filter === "all") activeFlag = !state.type && !state.active;
        else if (filter === "type:teacher") activeFlag = state.type === "teacher";
        else if (filter === "type:student") activeFlag = state.type === "student";
        else if (filter === "active:1") activeFlag = state.active === "1";
        else if (filter === "active:0") activeFlag = state.active === "0";
        chip.classList.toggle("active", activeFlag);
      });
    }

    function currentNextUrl() {
      var params = new URLSearchParams();
      if (state.type) params.set("type", state.type);
      var query = params.toString();
      return "/manage/accounts" + (query ? "?" + query : "");
    }

    function renderError(message) {
      tbody.textContent = "";
      var tr = document.createElement("tr");
      var td = document.createElement("td");
      td.colSpan = 6;
      var box = makeEl("div", "empty");
      box.appendChild(makeEl("div", "", message));
      var retry = makeEl("button", "btn empty-retry", "重试");
      retry.type = "button";
      retry.addEventListener("click", load);
      box.appendChild(retry);
      td.appendChild(box);
      tr.appendChild(td);
      tbody.appendChild(tr);
    }

    function buildActionCell(account) {
      var td = document.createElement("td");
      td.className = "actions-cell";

      if (canEdit) {
        var reset = makeEl("a", "link", "重置密码");
        reset.href = "/manage/accounts/" + account.id + "#reset-password";
        td.appendChild(reset);
      }

      if (canEdit && !account.is_self && account.id !== actorId) {
        var form = document.createElement("form");
        form.method = "post";
        form.action = "/manage/accounts/" + account.id + "/toggle";
        form.className = "inline-action";
        form.setAttribute(
          "data-confirm",
          "确定" + (account.active ? "停用" : "启用") + "该账号吗？"
        );
        var next = makeEl("input");
        next.type = "hidden";
        next.name = "next";
        next.value = currentNextUrl();
        form.appendChild(next);
        var tokenInput = makeEl("input");
        tokenInput.type = "hidden";
        tokenInput.name = "csrf_token";
        tokenInput.value = csrfToken();
        form.appendChild(tokenInput);
        var button = makeEl("button", "btn btn-small", account.active ? "停用" : "启用");
        button.type = "submit";
        form.appendChild(button);
        td.appendChild(form);
      }
      if (!td.childNodes.length) {
        td.appendChild(makeEl("span", "muted", "—"));
      }
      return td;
    }

    function renderRows(items) {
      tbody.textContent = "";
      if (!items.length) {
        var tr = document.createElement("tr");
        var td = document.createElement("td");
        td.colSpan = 6;
        var empty = makeEl("div", "empty");
        empty.textContent =
          state.q || state.type || state.active
            ? "没有找到匹配的账号"
            : "暂无账号";
        td.appendChild(empty);
        tr.appendChild(td);
        tbody.appendChild(tr);
        return;
      }
      items.forEach(function (account) {
        var tr = document.createElement("tr");

        var userTd = document.createElement("td");
        var link = makeEl("a", "link-plain", account.username);
        link.href = "/manage/accounts/" + account.id;
        userTd.appendChild(link);
        tr.appendChild(userTd);

        var nameText =
          account.display_name ||
          (account.type === "student" ? account.shown_name || "" : "") ||
          "—";
        tr.appendChild(makeEl("td", "", nameText));

        tr.appendChild(makeEl("td", "", account.type === "teacher" ? "老师" : "学生"));
        tr.appendChild(makeEl("td", "", account.role_name));

        var statusTd = document.createElement("td");
        statusTd.appendChild(
          makeEl("span", account.active ? "tag success" : "tag muted", account.active ? "启用" : "停用")
        );
        tr.appendChild(statusTd);

        tr.appendChild(buildActionCell(account));
        tbody.appendChild(tr);
      });
    }

    function updateCounts(counts) {
      if (!counts) return;
      root.querySelectorAll("[data-count]").forEach(function (span) {
        var key = span.dataset.count;
        if (Object.prototype.hasOwnProperty.call(counts, key)) {
          span.textContent = String(counts[key]);
        }
      });
    }

    function load() {
      if (!root.isConnected) return;
      var mySeq = (seq += 1);
      var params = new URLSearchParams();
      params.set("page", String(state.page));
      if (state.q) params.set("q", state.q);
      var pageSize =
        window.ClassMatePersonalize && window.ClassMatePersonalize.getPageSize
          ? window.ClassMatePersonalize.getPageSize()
          : 10;
      params.set("page_size", String(pageSize));
      if (state.type) params.set("type", state.type);
      if (state.active) params.set("active", state.active);

      fetch("/api/accounts?" + params.toString(), {
        headers: { Accept: "application/json" },
        credentials: "same-origin",
      })
        .then(function (res) {
          if (res.status === 401) {
            window.location.href = "/login";
            throw new Error("unauthorized");
          }
          return res.json().then(function (body) {
            return { res: res, body: body };
          });
        })
        .then(function (result) {
          if (mySeq !== seq) return;
          if (!result.res.ok || !result.body.ok) {
            var message =
              (result.body && result.body.error && result.body.error.message) ||
              "加载失败";
            renderError(message);
            return;
          }
          state.page = result.body.data.page;
          updateCounts(result.body.data.counts);
          renderRows(result.body.data.items);
          window.ClassMatePager.render(
            pagerEl,
            result.body.data,
            function (page) {
              state.page = page;
              load();
            },
            { unit: "条" }
          );
        })
        .catch(function (err) {
          if (mySeq !== seq) return;
          if (err && err.message === "unauthorized") return;
          renderError("加载失败");
        });
    }

    chips.forEach(function (chip) {
      chip.addEventListener("click", function () {
        var filter = chip.dataset.filter || "all";
        if (filter === "all") {
          state.type = "";
          state.active = "";
        } else if (filter.indexOf("type:") === 0) {
          state.type = filter.slice(5);
          state.active = "";
        } else if (filter.indexOf("active:") === 0) {
          state.active = filter.slice(7);
          state.type = "";
        }
        state.page = 1;
        syncChips();
        load();
      });
    });

    if (searchInput) {
      searchInput.addEventListener("input", function () {
        clearTimeout(timer);
        timer = setTimeout(function () {
          state.q = searchInput.value.trim();
          state.page = 1;
          load();
        }, 300);
      });
    }

    syncChips();
    load();
  }

  document.addEventListener("DOMContentLoaded", function () {
    var root = document.getElementById("accountsApp");
    if (root) init(root);
  });

  window.ClassMateAccounts = { init: init };
})();
