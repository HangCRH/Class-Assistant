(function () {
  var root = document.getElementById("studentsApp");
  if (!root) return;
  var grid = document.getElementById("studentGrid");
  var pagerEl = document.getElementById("studentPager");
  var searchInput = document.getElementById("studentSearch");
  var exportLink = document.getElementById("studentExportLink");
  var chipWrap = document.getElementById("studentGroupChips");
  var chips = Array.prototype.slice.call(chipWrap.querySelectorAll(".chip"));
  var state = { page: 1, q: "", group: "" };
  var seq = 0;
  var timer = null;

  function makeEl(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function renderError(message) {
    grid.textContent = "";
    var box = makeEl("div", "empty");
    box.appendChild(makeEl("div", "", message));
    var retry = makeEl("button", "btn empty-retry", "重试");
    retry.type = "button";
    retry.addEventListener("click", load);
    box.appendChild(retry);
    grid.appendChild(box);
  }

  function renderStudents(items) {
    grid.textContent = "";
    if (!items.length) {
      var empty = makeEl("div", "empty");
      empty.textContent = state.q || state.group ? "没有找到匹配的学生" : "还没有学生";
      grid.appendChild(empty);
      return;
    }
    items.forEach(function (student) {
      var card = document.createElement("a");
      card.className = "student-card";
      card.href = "/students/" + student.id;

      var info = makeEl("div", "student-info");
      info.appendChild(makeEl("div", "student-name", student.name));
      var meta = makeEl("div", "student-meta");
      meta.appendChild(makeEl("span", "", student.student_no));
      if (student.group_name) meta.appendChild(makeEl("span", "", student.group_name));
      info.appendChild(meta);

      card.appendChild(info);
      card.appendChild(makeEl("span", "call-pill", "被点 " + student.call_times + " 次"));
      grid.appendChild(card);
    });
  }

  function syncExportLink() {
    if (!exportLink) return;
    var params = new URLSearchParams();
    params.set("columns", "student_no,name,group_name");
    if (state.q) params.set("q", state.q);
    if (state.group) params.set("group", state.group);
    exportLink.href = "/students/export.csv?" + params.toString();
  }

  function load() {
    if (!root.isConnected) return;
    syncExportLink();
    var mySeq = (seq += 1);
    var params = new URLSearchParams();
    params.set("page", String(state.page));
    if (state.q) params.set("q", state.q);
    if (state.group) params.set("group", state.group);
    var pageSize =
      window.ClassMatePersonalize && window.ClassMatePersonalize.getPageSize
        ? window.ClassMatePersonalize.getPageSize()
        : 10;
    params.set("page_size", String(pageSize));

    fetch("/api/students?" + params.toString(), {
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
        renderStudents(result.body.data.items);
        window.ClassMatePager.render(
          pagerEl,
          result.body.data,
          function (page) {
            state.page = page;
            load();
          },
          { unit: "人" }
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
      chips.forEach(function (item) {
        item.classList.remove("active");
      });
      chip.classList.add("active");
      state.group = chip.dataset.group || "";
      state.page = 1;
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

  load();
})();
