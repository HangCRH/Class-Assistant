(function () {
  function makeEl(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function makeSummaryItem(prefix, number, suffix) {
    var span = document.createElement("span");
    span.appendChild(document.createTextNode(prefix));
    var bold = document.createElement("b");
    bold.textContent = number;
    span.appendChild(bold);
    if (suffix) span.appendChild(document.createTextNode(suffix));
    return span;
  }

  function visiblePages(current, totalPages) {
    var nums = [];
    if (totalPages <= 7) {
      for (var n = 1; n <= totalPages; n += 1) nums.push(n);
    } else {
      var set = {};
      [1, totalPages, current - 1, current, current + 1].forEach(function (n) {
        if (n >= 1 && n <= totalPages) set[n] = true;
      });
      Object.keys(set)
        .map(function (n) { return parseInt(n, 10); })
        .sort(function (a, b) { return a - b; })
        .forEach(function (n) { nums.push(n); });
    }
    return nums;
  }

  function render(container, meta, onPage, options) {
    if (!container) return;
    container.textContent = "";
    var unit = (options && options.unit) || "条";
    var foot = makeEl("div", "roster-foot");
    var summary = makeEl("span", "muted roster-summary");
    summary.appendChild(makeSummaryItem("共 ", meta.total, " " + unit));
    summary.appendChild(makeSummaryItem("第 ", meta.page, " 页"));
    summary.appendChild(makeSummaryItem("共 ", meta.pages, " 页"));
    foot.appendChild(summary);

    if (meta.pages > 1) {
      var pager = makeEl("div", "pager");
      var prev = makeEl("button", "page-btn", "上一页");
      prev.type = "button";
      prev.disabled = meta.page <= 1;
      prev.addEventListener("click", function () {
        if (meta.page > 1) onPage(meta.page - 1);
      });
      pager.appendChild(prev);

      var nums = visiblePages(meta.page, meta.pages);
      var last = 0;
      nums.forEach(function (num) {
        if (last && num > last + 1) {
          pager.appendChild(makeEl("span", "page-gap", "..."));
        }
        var btn = makeEl("button", "page-num" + (num === meta.page ? " active" : ""), String(num));
        btn.type = "button";
        if (num === meta.page) btn.setAttribute("aria-current", "page");
        btn.addEventListener("click", function () {
          if (num !== meta.page) onPage(num);
        });
        pager.appendChild(btn);
        last = num;
      });

      var next = makeEl("button", "page-btn", "下一页");
      next.type = "button";
      next.disabled = meta.page >= meta.pages;
      next.addEventListener("click", function () {
        if (meta.page < meta.pages) onPage(meta.page + 1);
      });
      pager.appendChild(next);
      foot.appendChild(pager);
    }

    container.appendChild(foot);
  }

  window.ClassMatePager = { render: render };
})();
