(function () {
  var root = document.getElementById("rollcallApp");
  if (!root) return;
  var btn = document.getElementById("rollcallBtn");
  var errorBox = document.getElementById("rollcallError");
  var chosenCard = document.getElementById("chosenCard");
  var poolBody = document.getElementById("poolBody");
  var rankingList = document.getElementById("rankingList");
  var historyList = document.getElementById("historyList");
  var statsLine = document.getElementById("rollcallStats");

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

  function clearError() {
    if (!errorBox) return;
    errorBox.hidden = true;
    errorBox.textContent = "";
  }

  function showError(message) {
    if (!errorBox) return;
    errorBox.hidden = false;
    errorBox.textContent = message;
  }

  function formatGap(value) {
    var num = Number(value);
    return (num >= 0 ? "+" : "") + num.toFixed(2);
  }

  function formatProb(value) {
    return (Number(value) * 100).toFixed(1) + "%";
  }

  function renderStats(data) {
    if (!statsLine) return;
    statsLine.textContent = "";
    statsLine.appendChild(makeEl("span", "", "候选池 " + data.pool.length + " 人"));
    statsLine.appendChild(makeEl("span", "", "平均被点 " + Number(data.average).toFixed(2)));
    statsLine.appendChild(makeEl("span", "", "累计点名 " + data.total_calls + " 次"));
  }

  function renderChosen(chosen) {
    chosenCard.textContent = "";
    chosenCard.appendChild(makeEl("div", "chosen-name", chosen.name));
    var meta = makeEl("div", "chosen-meta");
    [
      chosen.student_no,
      chosen.group_name || "未分组",
      "已点 " + chosen.called + " 次",
      "欠点度 " + formatGap(chosen.gap),
      "权重 " + Number(chosen.weight).toFixed(2),
      "下次概率 " + formatProb(chosen.prob),
    ].forEach(function (text) {
      meta.appendChild(makeEl("span", "", text));
    });
    chosenCard.appendChild(meta);
    chosenCard.classList.remove("highlight");
    void chosenCard.offsetWidth;
    chosenCard.classList.add("highlight");
  }

  function renderPool(pool) {
    poolBody.textContent = "";
    if (!pool.length) {
      var tr = document.createElement("tr");
      var td = document.createElement("td");
      td.colSpan = 7;
      td.appendChild(makeEl("div", "empty", "暂无可抽取的学生"));
      tr.appendChild(td);
      poolBody.appendChild(tr);
      return;
    }
    var maxWeight = pool.reduce(function (max, item) {
      return Math.max(max, Number(item.weight));
    }, 0);
    pool.forEach(function (item) {
      var tr = document.createElement("tr");
      tr.appendChild(makeEl("td", "", item.name));
      tr.appendChild(makeEl("td", "", item.student_no));
      tr.appendChild(makeEl("td", "", item.group_name || "—"));
      tr.appendChild(makeEl("td", "", String(item.called)));
      tr.appendChild(makeEl("td", "", formatGap(item.gap)));

      var weightTd = document.createElement("td");
      var cell = makeEl("div", "weight-cell");
      var track = makeEl("div", "bar-track");
      var fill = makeEl("div", "bar-fill");
      fill.style.width = (maxWeight > 0 ? (Number(item.weight) / maxWeight) * 100 : 0) + "%";
      track.appendChild(fill);
      cell.appendChild(track);
      cell.appendChild(makeEl("span", "", Number(item.weight).toFixed(2)));
      weightTd.appendChild(cell);
      tr.appendChild(weightTd);

      tr.appendChild(makeEl("td", "", formatProb(item.prob)));
      poolBody.appendChild(tr);
    });
  }

  function renderRanking(ranking) {
    rankingList.textContent = "";
    if (!ranking || !ranking.length) {
      var emptyLi = document.createElement("li");
      emptyLi.appendChild(makeEl("div", "empty", "还没有学生"));
      rankingList.appendChild(emptyLi);
      return;
    }
    ranking.forEach(function (item) {
      var li = document.createElement("li");
      var main = makeEl("div", "list-main");
      main.appendChild(makeEl("div", "list-name", item.name));
      var sub = makeEl("div", "list-sub");
      sub.appendChild(makeEl("span", "", item.student_no));
      if (item.group_name) sub.appendChild(makeEl("span", "", item.group_name));
      main.appendChild(sub);
      li.appendChild(main);
      li.appendChild(makeEl("span", "tag", item.called + " 次"));
      rankingList.appendChild(li);
    });
  }

  function renderHistory(history) {
    historyList.textContent = "";
    if (!history || !history.length) {
      var emptyLi = document.createElement("li");
      emptyLi.appendChild(makeEl("div", "empty", "暂无点名记录"));
      historyList.appendChild(emptyLi);
      return;
    }
    history.forEach(function (item) {
      var li = document.createElement("li");
      var main = makeEl("div", "list-main");
      main.appendChild(makeEl("div", "list-name", item.name));
      var sub = makeEl("div", "list-sub");
      sub.appendChild(makeEl("span", "", item.student_no));
      if (item.group_name) sub.appendChild(makeEl("span", "", item.group_name));
      main.appendChild(sub);
      li.appendChild(main);
      li.appendChild(makeEl("span", "muted list-time", item.called_at));
      historyList.appendChild(li);
    });
  }

  function renderResult(data) {
    renderChosen(data.chosen);
    renderPool(data.pool);
    if (data.ranking) renderRanking(data.ranking);
    if (data.history) renderHistory(data.history);
    renderStats(data);
  }

  if (btn) {
    btn.addEventListener("click", function () {
      if (btn.disabled) return;
      clearError();
      btn.disabled = true;
      var original = btn.textContent;
      btn.textContent = "点名中...";
      fetch("/api/rollcall", {
        method: "POST",
        headers: {
          Accept: "application/json",
          "X-CSRF-Token": csrfToken(),
        },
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
          if (!result.res.ok || !result.body.ok) {
            var message =
              (result.body && result.body.error && result.body.error.message) ||
              "点名失败";
            showError(message);
            return;
          }
          renderResult(result.body.data);
        })
        .catch(function (err) {
          if (err && err.message === "unauthorized") return;
          showError("请求失败，请稍后重试");
        })
        .then(function () {
          btn.disabled = false;
          btn.textContent = original;
        });
    });
  }
})();
