(function () {
  function readData(id) {
    var el = document.getElementById(id);
    if (!el) return null;
    try {
      return JSON.parse(el.textContent || "{}");
    } catch (e) {
      return null;
    }
  }

  function pageSize() {
    if (window.ClassMatePersonalize && window.ClassMatePersonalize.getPageSize) {
      return window.ClassMatePersonalize.getPageSize();
    }
    return 10;
  }

  function sameSet(left, right) {
    if (left.length !== right.length) return false;
    var set = {};
    right.forEach(function (id) {
      set[String(id)] = true;
    });
    return left.every(function (id) {
      return !!set[String(id)];
    });
  }

  function rememberScroll(force) {
    if (window.ClassMateScrollMemory) {
      window.ClassMateScrollMemory.remember(force);
    }
  }

  function navigate(updates, options) {
    var url = new URL(window.location.href);
    Object.keys(updates).forEach(function (key) {
      var value = updates[key];
      if (value === null || value === undefined) url.searchParams.delete(key);
      else url.searchParams.set(key, String(value));
    });
    if (!options || options.resetPage !== false) url.searchParams.delete("page");
    var targetSearch = url.searchParams.toString();
    var currentSearch = new URLSearchParams(window.location.search).toString();
    if (url.pathname === window.location.pathname && targetSearch === currentSearch) {
      return;
    }
    rememberScroll(false);
    window.location.href = url.pathname + (url.search || "");
  }

  function updateListParam(key, selectedIds, allIds) {
    var updates = {};
    if (sameSet(selectedIds, allIds)) updates[key] = null;
    else updates[key] = selectedIds.join(",");
    navigate(updates);
  }

  function examItems(data) {
    return (data.exams || []).map(function (exam) {
      var subject = exam.subject || "未分科";
      var tabs = Array.isArray(exam.tabs) && exam.tabs.length ? exam.tabs : null;
      return {
        id: exam.id,
        label: exam.label || exam.name || String(exam.id),
        sub: exam.sub || exam.label || subject,
        tabs: tabs,
        tabKey: subject,
        tabLabel: subject,
      };
    });
  }

  function taskItems(data) {
    return (data.tasks || []).map(function (task) {
      var subject = task.tabLabel || "未分科";
      return {
        id: task.id,
        label: task.label || task.name || String(task.id),
        sub: task.sub || "",
        tabKey: task.tabKey || subject,
        tabLabel: subject,
      };
    });
  }

  function assignmentItems(data) {
    return (data.assignments || []).map(function (assignment) {
      var subject = assignment.subject || "未分科";
      return {
        id: assignment.id,
        label: assignment.title,
        sub: assignment.due_date ? "截止 " + assignment.due_date : subject,
        tabKey: subject,
        tabLabel: subject,
      };
    });
  }

  function studentItems(data) {
    return (data.students || []).map(function (student) {
      var group = student.group_name || "未分组";
      return {
        id: student.id,
        label: student.name,
        sub: student.student_no,
        tabKey: group,
        tabLabel: group,
      };
    });
  }

  function bindOpenButton(selector, handler) {
    var btn = document.querySelector(selector);
    if (btn) btn.addEventListener("click", handler);
  }

  function initGradesList() {
    var data = readData("gradesFilterData");
    var bar = document.getElementById("gradesFilterBar");
    if (!data || !bar) return;
    var students = studentItems(data);
    var allStudentIds = (data.students || []).map(function (item) {
      return String(item.id);
    });

    if (data.tasks) {
      var tasks = taskItems(data);
      var allTaskIds = (data.tasks || []).map(function (item) {
        return String(item.id);
      });
      bindOpenButton("#gradesFilterBar [data-filter-open='tasks']", function () {
        var selected = (data.selected_task_ids || []).map(String);
        window.ClassMateMultiSelect.open({
          title: "选择任务",
          items: tasks,
          selected: selected,
          pageSize: pageSize(),
          tabSelectLabel: "选中当前分组全部",
          onApply: function (ids) {
            updateListParam("tasks", ids.map(String), allTaskIds);
          },
        });
      });
    }

    if (data.exams) {
      var exams = examItems(data);
      var allExamIds = (data.exams || []).map(function (item) {
        return String(item.id);
      });
      bindOpenButton("#gradesFilterBar [data-filter-open='exams']", function () {
        var selected = (data.selected_exam_ids || []).map(String);
        window.ClassMateMultiSelect.open({
          title: "选择大考",
          items: exams,
          selected: selected,
          pageSize: pageSize(),
          tabSelectLabel: "选中当前科目页签全部",
          onApply: function (ids) {
            updateListParam("exams", ids.map(String), allExamIds);
          },
        });
      });
    }

    bindOpenButton("#gradesFilterBar [data-filter-open='students']", function () {
      var selected = (data.selected_student_ids || []).map(String);
      window.ClassMateMultiSelect.open({
        title: "选择学生",
        items: students,
        selected: selected,
        pageSize: pageSize(),
        searchable: true,
        tabSelectLabel: "选中本组全部",
        onApply: function (ids) {
          updateListParam(
            "students",
            ids.map(String),
            allStudentIds
          );
        },
      });
    });

    var modeSelect = document.getElementById("gradeMode");
    if (modeSelect) {
      modeSelect.addEventListener("change", function () {
        navigate({ mode: modeSelect.value });
      });
    }
    var bonusCheck = document.getElementById("gradeIncludeBonus");
    if (bonusCheck) {
      bonusCheck.addEventListener("change", function () {
        navigate({ bonus: bonusCheck.checked ? "1" : "0" });
      });
    }
  }

  function initGradesTaskEdit() {
    var data = readData("gradesTaskFilterData");
    var bar = document.getElementById("gradesTaskFilterBar");
    if (!data || !bar) return;
    var students = studentItems(data);
    var allStudentIds = (data.students || []).map(function (item) {
      return String(item.id);
    });
    bindOpenButton("#gradesTaskFilterBar [data-filter-open='students']", function () {
      var selected = (data.selected_student_ids || []).map(String);
      window.ClassMateMultiSelect.open({
        title: "选择学生",
        items: students,
        selected: selected,
        pageSize: pageSize(),
        searchable: true,
        tabSelectLabel: "选中本组全部",
        onApply: function (ids) {
          updateListParam("students", ids.map(String), allStudentIds);
        },
      });
    });
  }

  function initGradesEdit() {
    var data = readData("gradesEditFilterData");
    var bar = document.getElementById("gradesEditFilterBar");
    if (!data || !bar) return;
    var exams = examItems(data);
    var students = studentItems(data);
    var allExamIds = (data.exams || []).map(function (item) {
      return String(item.id);
    });
    var allStudentIds = (data.students || []).map(function (item) {
      return String(item.id);
    });

    bindOpenButton("#gradesEditFilterBar [data-filter-open='exams']", function () {
      var selected = (data.selected_exam_ids || []).map(String);
      window.ClassMateMultiSelect.open({
        title: "选择考试",
        items: exams,
        selected: selected,
        pageSize: pageSize(),
        tabSelectLabel: "选中本科目全部",
        onApply: function (ids) {
          updateListParam(
            "exams",
            ids.map(String),
            allExamIds
          );
        },
      });
    });
    bindOpenButton("#gradesEditFilterBar [data-filter-open='students']", function () {
      var selected = (data.selected_student_ids || []).map(String);
      window.ClassMateMultiSelect.open({
        title: "选择学生",
        items: students,
        selected: selected,
        pageSize: pageSize(),
        searchable: true,
        tabSelectLabel: "选中本组全部",
        onApply: function (ids) {
          updateListParam(
            "students",
            ids.map(String),
            allStudentIds
          );
        },
      });
    });
  }

  function bindStatusChips(bar, allStatuses) {
    var chips = Array.prototype.slice.call(
      bar.querySelectorAll("[data-status-toggle]")
    );
    if (!chips.length) return;
    var current = (bar.dataset.statuses || "")
      .split(",")
      .map(function (item) {
        return item.trim();
      })
      .filter(Boolean);
    chips.forEach(function (chip) {
      var key = chip.dataset.statusToggle;
      chip.classList.toggle("active", current.indexOf(key) !== -1);
      chip.addEventListener("click", function () {
        var set = {};
        current.forEach(function (item) {
          set[item] = true;
        });
        if (set[key]) delete set[key];
        else set[key] = true;
        var next = allStatuses.filter(function (item) {
          return !!set[item];
        });
        current = next;
        chips.forEach(function (item) {
          item.classList.toggle(
            "active",
            next.indexOf(item.dataset.statusToggle) !== -1
          );
        });
        var updates = { filter: null };
        if (next.length === allStatuses.length) updates.statuses = null;
        else updates.statuses = next.join(",");
        navigate(updates);
      });
    });
  }

  function initHomeworkList() {
    var data = readData("homeworkFilterData");
    var bar = document.getElementById("homeworkFilterBar");
    if (!data || !bar) return;
    var assignments = assignmentItems(data);
    var students = studentItems(data);
    var allAssignmentIds = (data.assignments || []).map(function (item) {
      return String(item.id);
    });
    var allStudentIds = (data.students || []).map(function (item) {
      return String(item.id);
    });

    bindOpenButton("#homeworkFilterBar [data-filter-open='assignments']", function () {
      var selected = (data.selected_assignment_ids || []).map(String);
      window.ClassMateMultiSelect.open({
        title: "选择作业",
        items: assignments,
        selected: selected,
        pageSize: pageSize(),
        tabSelectLabel: "选中本科目全部",
        onApply: function (ids) {
          updateListParam(
            "assignments",
            ids.map(String),
            allAssignmentIds
          );
        },
      });
    });
    bindOpenButton("#homeworkFilterBar [data-filter-open='students']", function () {
      var selected = (data.selected_student_ids || []).map(String);
      window.ClassMateMultiSelect.open({
        title: "选择学生",
        items: students,
        selected: selected,
        pageSize: pageSize(),
        searchable: true,
        tabSelectLabel: "选中本组全部",
        onApply: function (ids) {
          updateListParam(
            "students",
            ids.map(String),
            allStudentIds
          );
        },
      });
    });
    bindStatusChips(bar, ["in_progress", "closed", "missing"]);
  }

  function initHomeworkDetail() {
    var data = readData("homeworkDetailFilterData");
    var bar = document.getElementById("homeworkDetailFilterBar");
    if (!data || !bar) return;
    var students = studentItems(data);
    var allStudentIds = (data.students || []).map(function (item) {
      return String(item.id);
    });
    bindOpenButton("#homeworkDetailFilterBar [data-filter-open='students']", function () {
      var selected = (data.selected_student_ids || []).map(String);
      window.ClassMateMultiSelect.open({
        title: "选择学生",
        items: students,
        selected: selected,
        pageSize: pageSize(),
        searchable: true,
        tabSelectLabel: "选中本组全部",
        onApply: function (ids) {
          updateListParam(
            "students",
            ids.map(String),
            allStudentIds
          );
        },
      });
    });
    bindStatusChips(bar, ["submitted", "late", "missing", "exempt"]);

    var switcher = document.getElementById("homeworkAssignmentSwitch");
    if (switcher) {
      switcher.addEventListener("change", function () {
        var url = new URL(window.location.href);
        var search = url.searchParams.toString();
        rememberScroll(true);
        window.location.href =
          "/homework/" + encodeURIComponent(switcher.value) + (search ? "?" + search : "");
      });
    }
  }

  document.addEventListener("DOMContentLoaded", function () {
    initGradesList();
    initGradesEdit();
    initGradesTaskEdit();
    initHomeworkList();
    initHomeworkDetail();
  });
})();
