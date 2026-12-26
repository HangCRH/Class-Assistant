(function () {
  var dialog = null;
  var els = {};
  var state = {
    options: null,
    items: [],
    tabs: [],
    selected: {},
    activeTab: "",
    page: 1,
    pageSize: 10,
    search: "",
  };

  function makeEl(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function itemKey(item) {
    return String(item.id);
  }

  function createDialog() {
    if (dialog) return;
    dialog = document.createElement("dialog");
    dialog.className = "selector-dialog";

    var head = makeEl("div", "selector-head");
    els.title = makeEl("h3", "", "");
    var closeBtn = makeEl("button", "selector-close", "×");
    closeBtn.type = "button";
    closeBtn.setAttribute("aria-label", "关闭");
    closeBtn.addEventListener("click", function () {
      dialog.close();
    });
    head.appendChild(els.title);
    head.appendChild(closeBtn);

    var toolbar = makeEl("div", "selector-toolbar");
    els.tabs = makeEl("div", "selector-tabs");
    els.tabs.setAttribute("role", "tablist");
    els.search = document.createElement("input");
    els.search.type = "search";
    els.search.className = "selector-search";
    els.search.placeholder = "搜索";
    els.search.setAttribute("aria-label", "搜索选项");
    els.search.addEventListener("input", function () {
      state.search = els.search.value.trim().toLowerCase();
      state.page = 1;
      renderBody();
    });
    toolbar.appendChild(els.tabs);
    toolbar.appendChild(els.search);

    var actions = makeEl("div", "selector-tab-actions");
    els.tabAllLabel = makeEl("label", "selector-tab-all");
    els.tabAll = document.createElement("input");
    els.tabAll.type = "checkbox";
    els.tabAll.addEventListener("change", function () {
      var items = activeTabItems();
      items.forEach(function (item) {
        var key = itemKey(item);
        if (els.tabAll.checked) state.selected[key] = true;
        else delete state.selected[key];
      });
      updateSummary();
      renderList();
    });
    els.tabAllLabel.appendChild(els.tabAll);
    els.tabAllText = makeEl("span", "", "");
    els.tabAllLabel.appendChild(els.tabAllText);

    els.selectPage = makeEl("button", "btn btn-small", "全选当前页");
    els.selectPage.type = "button";
    els.selectPage.addEventListener("click", function () {
      currentPageItems().forEach(function (item) {
        state.selected[itemKey(item)] = true;
      });
      updateSummary();
      renderList();
    });

    els.count = makeEl("span", "selector-count", "");

    actions.appendChild(els.tabAllLabel);
    actions.appendChild(els.selectPage);
    actions.appendChild(els.count);

    els.list = makeEl("div", "selector-list");
    els.pager = makeEl("div", "selector-pager");

    var foot = makeEl("div", "selector-foot");
    els.clear = makeEl("button", "btn", "清空已选");
    els.clear.type = "button";
    els.clear.addEventListener("click", function () {
      state.selected = {};
      updateSummary();
      renderList();
    });
    var footActions = makeEl("div", "selector-foot-actions");
    var cancel = makeEl("button", "btn", "取消");
    cancel.type = "button";
    cancel.addEventListener("click", function () {
      dialog.close();
    });
    els.apply = makeEl("button", "btn btn-primary", "应用");
    els.apply.type = "button";
    els.apply.addEventListener("click", applySelection);
    footActions.appendChild(cancel);
    footActions.appendChild(els.apply);
    foot.appendChild(els.clear);
    foot.appendChild(footActions);

    dialog.appendChild(head);
    dialog.appendChild(toolbar);
    dialog.appendChild(actions);
    dialog.appendChild(els.list);
    dialog.appendChild(els.pager);
    dialog.appendChild(foot);
    document.body.appendChild(dialog);
  }

  function buildTabs() {
    var map = {};
    var groups = [];
    state.items.forEach(function (item) {
      var tabDefs =
        item.tabs && item.tabs.length
          ? item.tabs
          : [
              {
                key: String(item.tabKey || ""),
                label: item.tabLabel || item.tabKey || "未分组",
              },
            ];
      var seenKeys = {};
      tabDefs.forEach(function (def) {
        var key = String(def.key || "");
        if (seenKeys[key]) return;
        seenKeys[key] = true;
        if (!map[key]) {
          map[key] = {
            key: key,
            label: def.label || key || "未分组",
            items: [],
          };
          groups.push(map[key]);
        }
        map[key].items.push(item);
      });
    });
    state.tabs = [
      { key: "__all__", label: "全部", items: state.items.slice(), isAll: true },
    ].concat(groups);
  }

  function activeTab() {
    return (
      state.tabs.find(function (tab) {
        return tab.key === state.activeTab;
      }) || state.tabs[0] || null
    );
  }

  function activeTabItems() {
    var tab = activeTab();
    return tab ? tab.items : [];
  }

  function filteredItems() {
    var items = activeTabItems();
    if (!state.search) return items;
    return items.filter(function (item) {
      var haystack = (
        String(item.label || "") +
        " " +
        String(item.sub || "")
      ).toLowerCase();
      return haystack.indexOf(state.search) !== -1;
    });
  }

  function currentPageItems() {
    var items = filteredItems();
    var start = (state.page - 1) * state.pageSize;
    return items.slice(start, start + state.pageSize);
  }

  function selectedInItems(items) {
    return items.filter(function (item) {
      return !!state.selected[itemKey(item)];
    }).length;
  }

  function totalSelected() {
    return Object.keys(state.selected).length;
  }

  function renderTabs() {
    els.tabs.textContent = "";
    state.tabs.forEach(function (tab) {
      var btn = makeEl("button", "selector-tab");
      btn.type = "button";
      btn.setAttribute("role", "tab");
      btn.dataset.tabKey = tab.key;
      if (tab.key === state.activeTab) {
        btn.classList.add("active");
        btn.setAttribute("aria-selected", "true");
      } else {
        btn.setAttribute("aria-selected", "false");
      }
      btn.appendChild(makeEl("span", "selector-tab-label", tab.label));
      var badge = makeEl("span", "tab-badge", "");
      btn.appendChild(badge);
      btn.addEventListener("click", function () {
        state.activeTab = tab.key;
        state.page = 1;
        state.search = "";
        els.search.value = "";
        renderAll();
      });
      els.tabs.appendChild(btn);
    });
    updateTabBadges();
  }

  function updateTabBadges() {
    state.tabs.forEach(function (tab) {
      var btn = Array.prototype.find.call(els.tabs.children, function (node) {
        return node.dataset.tabKey === tab.key;
      });
      if (!btn) return;
      var count = selectedInItems(tab.items);
      var badge = btn.querySelector(".tab-badge");
      if (badge) {
        badge.textContent = count > 0 ? String(count) : "";
        badge.hidden = count === 0;
      }
    });
  }

  function renderList() {
    els.list.textContent = "";
    var items = currentPageItems();
    if (!items.length) {
      els.list.appendChild(makeEl("div", "empty", "没有可选项"));
      return;
    }
    items.forEach(function (item) {
      var key = itemKey(item);
      var row = makeEl("label", "selector-item");
      var checkbox = document.createElement("input");
      checkbox.type = "checkbox";
      checkbox.checked = !!state.selected[key];
      checkbox.addEventListener("change", function () {
        if (checkbox.checked) state.selected[key] = true;
        else delete state.selected[key];
        updateSummary();
      });
      row.appendChild(checkbox);
      var main = makeEl("span", "selector-item-main");
      main.appendChild(makeEl("span", "selector-item-label", item.label || ""));
      if (item.sub) {
        main.appendChild(makeEl("span", "selector-item-sub", item.sub));
      }
      row.appendChild(main);
      els.list.appendChild(row);
    });
  }

  function renderPager() {
    els.pager.textContent = "";
    var items = filteredItems();
    var pages = Math.max(1, Math.ceil(items.length / state.pageSize));
    if (state.page > pages) state.page = pages;
    if (pages <= 1) return;
    var pager = makeEl("div", "pager");
    var prev = makeEl("button", "page-btn", "上一页");
    prev.type = "button";
    prev.disabled = state.page <= 1;
    prev.addEventListener("click", function () {
      if (state.page > 1) {
        state.page -= 1;
        renderList();
        renderPager();
      }
    });
    pager.appendChild(prev);
    var nums = visiblePages(state.page, pages);
    var last = 0;
    nums.forEach(function (num) {
      if (last && num > last + 1) {
        pager.appendChild(makeEl("span", "page-gap", "..."));
      }
      var btn = makeEl(
        "button",
        "page-num" + (num === state.page ? " active" : ""),
        String(num)
      );
      btn.type = "button";
      if (num === state.page) btn.setAttribute("aria-current", "page");
      btn.addEventListener("click", function () {
        if (num === state.page) return;
        state.page = num;
        renderList();
        renderPager();
      });
      pager.appendChild(btn);
      last = num;
    });
    var next = makeEl("button", "page-btn", "下一页");
    next.type = "button";
    next.disabled = state.page >= pages;
    next.addEventListener("click", function () {
      if (state.page < pages) {
        state.page += 1;
        renderList();
        renderPager();
      }
    });
    pager.appendChild(next);
    els.pager.appendChild(pager);
  }

  function visiblePages(current, totalPages) {
    if (totalPages <= 7) {
      var all = [];
      for (var i = 1; i <= totalPages; i += 1) all.push(i);
      return all;
    }
    var set = {};
    [1, totalPages, current - 1, current, current + 1].forEach(function (n) {
      if (n >= 1 && n <= totalPages) set[n] = true;
    });
    return Object.keys(set)
      .map(function (n) {
        return parseInt(n, 10);
      })
      .sort(function (a, b) {
        return a - b;
      });
  }

  function updateSummary() {
    var tabItems = activeTabItems();
    var selectedInTab = selectedInItems(tabItems);
    if (els.tabAll) {
      els.tabAll.checked = tabItems.length > 0 && selectedInTab === tabItems.length;
      els.tabAll.indeterminate =
        selectedInTab > 0 && selectedInTab < tabItems.length;
      els.tabAll.disabled = tabItems.length === 0;
    }
    els.count.textContent =
      "已选 " + totalSelected() + " 项 / 共 " + state.items.length + " 项";
    updateTabBadges();
  }

  function renderBody() {
    renderList();
    renderPager();
    updateSummary();
  }

  function syncTabAllLabel() {
    var tab = activeTab();
    if (tab && tab.isAll) {
      els.tabAllText.textContent = "选中全部";
    } else {
      els.tabAllText.textContent =
        state.options.tabSelectLabel || "选中当前分组全部";
    }
  }

  function renderAll() {
    renderTabs();
    syncTabAllLabel();
    renderBody();
  }

  function applySelection() {
    var ids = state.items
      .filter(function (item) {
        return !!state.selected[itemKey(item)];
      })
      .map(function (item) {
        return item.id;
      });
    var callback = state.options && state.options.onApply;
    dialog.close();
    if (typeof callback === "function") callback(ids);
  }

  function open(options) {
    createDialog();
    state.options = options || {};
    state.items = (state.options.items || []).map(function (item) {
      return {
        id: item.id,
        label: item.label || String(item.id),
        sub: item.sub || "",
        tabKey: item.tabKey || "",
        tabLabel: item.tabLabel || item.tabKey || "未分组",
        tabs: Array.isArray(item.tabs)
          ? item.tabs.map(function (tab) {
              return {
                key: String(tab.key || ""),
                label: tab.label || tab.key || "未分组",
              };
            })
          : null,
      };
    });
    state.selected = {};
    (state.options.selected || []).forEach(function (id) {
      state.selected[String(id)] = true;
    });
    state.pageSize = options.pageSize || 10;
    state.page = 1;
    state.search = "";
    els.search.value = "";
    buildTabs();
    state.activeTab = state.tabs.length ? state.tabs[0].key : "";
    els.title.textContent = state.options.title || "选择";
    els.search.hidden = state.options.searchable === false;
    els.tabAllLabel.hidden = state.options.showTabAll === false;
    renderAll();
    if (typeof dialog.showModal === "function") dialog.showModal();
    else dialog.setAttribute("open", "");
  }

  window.ClassMateMultiSelect = { open: open };
})();
