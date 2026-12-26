import csv
import io
from datetime import datetime

from services.common import today_text
from services.paging import page_meta

STATUSES = ("submitted", "late", "missing", "exempt")
STATUS_FILTERS = ("in_progress", "closed", "missing")
STATUS_LABELS = {
    "submitted": "已交",
    "late": "迟交",
    "missing": "未交",
    "exempt": "无需提交",
}
STATUS_ALIASES = {
    "submitted": "submitted",
    "已交": "submitted",
    "late": "late",
    "迟交": "late",
    "missing": "missing",
    "未交": "missing",
    "exempt": "exempt",
    "无需提交": "exempt",
}
IMPORT_COLUMN_ALIASES = {
    "student_no": {"学号", "学生学号", "编号", "student_no", "studentno", "no"},
    "name": {"姓名", "学生姓名", "名字", "name"},
    "status": {"提交状态", "状态", "作业状态", "status", "submission_status"},
}


def parse_id_list(raw):
    if raw is None:
        return None
    result = []
    for part in str(raw).split(","):
        part = part.strip()
        if not part:
            continue
        try:
            value = int(part)
        except ValueError:
            continue
        if value > 0 and value not in result:
            result.append(value)
    return result


def _clean_ids(ids):
    if ids is None:
        return None
    result = []
    seen = set()
    for value in ids:
        try:
            item = int(value)
        except (TypeError, ValueError):
            continue
        if item <= 0 or item in seen:
            continue
        seen.add(item)
        result.append(item)
    return result


def count_active_students(conn):
    return conn.execute(
        "SELECT COUNT(*) AS cnt FROM students WHERE active = 1"
    ).fetchone()["cnt"]


def count_assignments(conn):
    return conn.execute(
        "SELECT COUNT(*) AS cnt FROM assignments"
    ).fetchone()["cnt"]


def list_active_students_brief(conn):
    rows = conn.execute(
        "SELECT id, student_no, name, group_name FROM students WHERE active = 1 "
        "ORDER BY student_no ASC, id ASC"
    ).fetchall()
    return [dict(row) for row in rows]


def list_assignments_brief(conn):
    rows = conn.execute(
        "SELECT id, title, subject FROM assignments ORDER BY due_date DESC, id DESC"
    ).fetchall()
    return [dict(row) for row in rows]


def resolve_assignment_ids(conn, raw):
    all_ids = [row["id"] for row in conn.execute("SELECT id FROM assignments").fetchall()]
    parsed = parse_id_list(raw)
    if parsed is None:
        return all_ids
    allowed = set(all_ids)
    return [item for item in parsed if item in allowed]


def resolve_student_ids(conn, raw):
    all_ids = [
        row["id"]
        for row in conn.execute(
            "SELECT id FROM students WHERE active = 1 ORDER BY student_no ASC, id ASC"
        ).fetchall()
    ]
    parsed = parse_id_list(raw)
    if parsed is None:
        return all_ids
    allowed = set(all_ids)
    return [item for item in parsed if item in allowed]


def compute_assignment_rows(conn, assignment_ids=None, student_ids=None):
    assignment_filter = _clean_ids(assignment_ids)
    if assignment_filter is not None and not assignment_filter:
        return []
    sql = "SELECT id, title, due_date, description, subject FROM assignments"
    params = []
    if assignment_filter is not None:
        sql += " WHERE id IN (" + ",".join("?" for _ in assignment_filter) + ")"
        params.extend(assignment_filter)
    assignments = conn.execute(sql, params).fetchall()
    if not assignments:
        return []

    active_student_ids = [
        row["id"]
        for row in conn.execute("SELECT id FROM students WHERE active = 1").fetchall()
    ]
    active_set = set(active_student_ids)
    student_filter = _clean_ids(student_ids)
    if student_filter is None:
        selected_student_ids = active_student_ids
    else:
        selected_student_ids = [sid for sid in student_filter if sid in active_set]

    counts = {}
    if selected_student_ids:
        placeholders = ",".join("?" for _ in selected_student_ids)
        for row in conn.execute(
            "SELECT assignment_id, status, COUNT(*) AS cnt FROM submissions "
            "WHERE student_id IN (" + placeholders + ") "
            "GROUP BY assignment_id, status",
            selected_student_ids,
        ).fetchall():
            counts[(row["assignment_id"], row["status"])] = int(row["cnt"])
    total_students = len(selected_student_ids)
    rows = []
    for assignment in assignments:
        submitted = counts.get((assignment["id"], "submitted"), 0)
        late = counts.get((assignment["id"], "late"), 0)
        exempt = counts.get((assignment["id"], "exempt"), 0)
        missing = max(0, total_students - submitted - late - exempt)
        rows.append(
            {
                "id": assignment["id"],
                "title": assignment["title"],
                "due_date": assignment["due_date"],
                "description": assignment["description"],
                "subject": assignment["subject"],
                "submitted": submitted,
                "late": late,
                "exempt": exempt,
                "missing": missing,
            }
        )
    rows.sort(key=lambda item: (item["due_date"], item["id"]), reverse=True)
    return rows


def assignment_filter_counts(rows):
    today = today_text()
    counts = {"all": len(rows), "in_progress": 0, "closed": 0, "missing": 0}
    for item in rows:
        if item["due_date"] >= today:
            counts["in_progress"] += 1
        else:
            counts["closed"] += 1
        if item["missing"] > 0:
            counts["missing"] += 1
    return counts


def filter_assignment_rows(rows, status_keys):
    if status_keys is None:
        return list(rows)
    keys = set(status_keys)
    today = today_text()
    result = []
    for item in rows:
        if "in_progress" in keys and item["due_date"] >= today:
            result.append(item)
            continue
        if "closed" in keys and item["due_date"] < today:
            result.append(item)
            continue
        if "missing" in keys and item["missing"] > 0:
            result.append(item)
    return result


def list_assignments(conn, page, page_size, filter_key="all", assignment_ids=None, student_ids=None):
    rows = compute_assignment_rows(conn, assignment_ids=assignment_ids, student_ids=student_ids)
    if filter_key in ("in_progress", "closed", "missing"):
        rows = filter_assignment_rows(rows, [filter_key])
    meta = page_meta(len(rows), page, page_size)
    items = rows[meta["offset"]:meta["offset"] + page_size]
    return items, meta


def get_assignment_filter_counts(conn, assignment_ids=None, student_ids=None):
    rows = compute_assignment_rows(conn, assignment_ids=assignment_ids, student_ids=student_ids)
    return assignment_filter_counts(rows)


def get_assignment(conn, assignment_id, student_ids=None):
    rows = compute_assignment_rows(
        conn, assignment_ids=[assignment_id], student_ids=student_ids
    )
    return rows[0] if rows else None


def _validate_assignment_fields(title, due_date, description, subject):
    title = (title or "").strip()
    due_date = (due_date or "").strip()
    description = (description or "").strip()
    subject = (subject or "").strip()
    if not title:
        return None, "作业名称不能为空"
    if len(title) > 100:
        return None, "作业名称不能超过 100 个字符"
    if not subject:
        return None, "科目不能为空"
    if len(subject) > 50:
        return None, "科目不能超过 50 个字符"
    if not due_date:
        return None, "截止日期不能为空"
    try:
        datetime.strptime(due_date, "%Y-%m-%d")
    except ValueError:
        return None, "截止日期格式不正确"
    if len(description) > 500:
        return None, "说明不能超过 500 个字符"
    return {
        "title": title,
        "due_date": due_date,
        "description": description,
        "subject": subject,
    }, None


def create_assignment(conn, title, due_date, description, subject):
    data, error = _validate_assignment_fields(title, due_date, description, subject)
    if error:
        return False, error
    conn.execute(
        "INSERT INTO assignments (title, due_date, description, subject) VALUES (?, ?, ?, ?)",
        (data["title"], data["due_date"], data["description"], data["subject"]),
    )
    conn.commit()
    return True, "已添加作业"


def update_assignment(conn, assignment_id, title, due_date, description, subject):
    assignment = conn.execute(
        "SELECT id FROM assignments WHERE id = ?", (assignment_id,)
    ).fetchone()
    if assignment is None:
        return False, "作业不存在"
    data, error = _validate_assignment_fields(title, due_date, description, subject)
    if error:
        return False, error
    conn.execute(
        "UPDATE assignments SET title = ?, due_date = ?, description = ?, subject = ? WHERE id = ?",
        (data["title"], data["due_date"], data["description"], data["subject"], assignment_id),
    )
    conn.commit()
    return True, "作业已保存"


def delete_assignment(conn, assignment_id):
    assignment = conn.execute(
        "SELECT id FROM assignments WHERE id = ?", (assignment_id,)
    ).fetchone()
    if assignment is None:
        return False, "作业不存在"
    conn.execute("DELETE FROM submissions WHERE assignment_id = ?", (assignment_id,))
    conn.execute("DELETE FROM assignments WHERE id = ?", (assignment_id,))
    conn.commit()
    return True, "作业已删除"


def _normalize_statuses(statuses):
    if statuses is None:
        return list(STATUSES)
    if isinstance(statuses, str):
        if statuses == "":
            return list(STATUSES)
        return [statuses] if statuses in STATUSES else list(STATUSES)
    result = []
    for item in statuses:
        if item in STATUSES and item not in result:
            result.append(item)
    return result


def list_assignment_students(conn, assignment_id, page, page_size, statuses=None, student_ids=None):
    active_ids = [
        row["id"]
        for row in conn.execute(
            "SELECT id FROM students WHERE active = 1 ORDER BY student_no ASC, id ASC"
        ).fetchall()
    ]
    student_filter = _clean_ids(student_ids)
    if student_filter is None:
        selected_ids = active_ids
    else:
        active_set = set(active_ids)
        selected_ids = [sid for sid in student_filter if sid in active_set]
    status_list = _normalize_statuses(statuses)
    if not selected_ids or not status_list:
        return [], page_meta(0, page, page_size)
    subs = {}
    for row in conn.execute(
        "SELECT student_id, status FROM submissions WHERE assignment_id = ?",
        (assignment_id,),
    ).fetchall():
        subs[row["student_id"]] = row["status"]
    placeholders = ",".join("?" for _ in selected_ids)
    rows = conn.execute(
        "SELECT id, student_no, name, group_name FROM students "
        "WHERE active = 1 AND id IN (" + placeholders + ") "
        "ORDER BY student_no ASC, id ASC",
        selected_ids,
    ).fetchall()
    status_set = set(status_list)
    filtered = []
    for row in rows:
        status = subs.get(row["id"], "missing")
        if status not in STATUSES:
            status = "missing"
        if status not in status_set:
            continue
        item = dict(row)
        item["status"] = status
        filtered.append(item)
    meta = page_meta(len(filtered), page, page_size)
    items = filtered[meta["offset"]:meta["offset"] + page_size]
    return items, meta


def get_assignment_status_counts(conn, assignment_id, student_ids=None):
    active_ids = [
        row["id"]
        for row in conn.execute("SELECT id FROM students WHERE active = 1").fetchall()
    ]
    student_filter = _clean_ids(student_ids)
    if student_filter is None:
        selected_ids = active_ids
    else:
        active_set = set(active_ids)
        selected_ids = [sid for sid in student_filter if sid in active_set]
    subs = {}
    for row in conn.execute(
        "SELECT student_id, status FROM submissions WHERE assignment_id = ?",
        (assignment_id,),
    ).fetchall():
        subs[row["student_id"]] = row["status"]
    counts = {"all": 0, "submitted": 0, "late": 0, "missing": 0, "exempt": 0}
    for student_id in selected_ids:
        status = subs.get(student_id, "missing")
        if status not in STATUSES:
            status = "missing"
        counts[status] += 1
        counts["all"] += 1
    return counts


def save_submissions(conn, assignment_id, form):
    assignment = conn.execute(
        "SELECT id FROM assignments WHERE id = ?", (assignment_id,)
    ).fetchone()
    if assignment is None:
        return False, "作业不存在"
    pairs = []
    for key in form.keys():
        if not key.startswith("status_"):
            continue
        try:
            student_id = int(key[len("status_"):])
        except ValueError:
            continue
        status = form.get(key)
        if status not in STATUSES:
            return False, "提交状态无效"
        exists = conn.execute(
            "SELECT 1 FROM students WHERE id = ? AND active = 1", (student_id,)
        ).fetchone()
        if exists is None:
            continue
        pairs.append((student_id, status))
    for student_id, status in pairs:
        conn.execute(
            "INSERT INTO submissions (assignment_id, student_id, status) VALUES (?, ?, ?) "
            "ON CONFLICT(assignment_id, student_id) DO UPDATE SET status = excluded.status",
            (assignment_id, student_id, status),
        )
    conn.commit()
    return True, "提交情况已保存"


def missing_streaks(conn, threshold=2, assignment_ids=None, student_ids=None):
    assignment_filter = _clean_ids(assignment_ids)
    if assignment_filter is None:
        assignments = conn.execute(
            "SELECT id FROM assignments ORDER BY due_date DESC, id DESC"
        ).fetchall()
    elif not assignment_filter:
        return []
    else:
        placeholders = ",".join("?" for _ in assignment_filter)
        assignments = conn.execute(
            "SELECT id FROM assignments WHERE id IN (" + placeholders + ") "
            "ORDER BY due_date DESC, id DESC",
            assignment_filter,
        ).fetchall()
    if not assignments:
        return []
    student_filter = _clean_ids(student_ids)
    if student_filter is None:
        students = conn.execute(
            "SELECT id, student_no, name, group_name FROM students WHERE active = 1 "
            "ORDER BY student_no ASC, id ASC"
        ).fetchall()
    elif not student_filter:
        return []
    else:
        placeholders = ",".join("?" for _ in student_filter)
        students = conn.execute(
            "SELECT id, student_no, name, group_name FROM students "
            "WHERE active = 1 AND id IN (" + placeholders + ") "
            "ORDER BY student_no ASC, id ASC",
            student_filter,
        ).fetchall()
    if not students:
        return []
    assignment_id_set = {assignment["id"] for assignment in assignments}
    student_id_set = {student["id"] for student in students}
    subs = {}
    for row in conn.execute(
        "SELECT assignment_id, student_id, status FROM submissions"
    ).fetchall():
        if row["assignment_id"] in assignment_id_set and row["student_id"] in student_id_set:
            subs[(row["assignment_id"], row["student_id"])] = row["status"]

    result = []
    for student in students:
        streak = 0
        for assignment in assignments:
            status = subs.get((assignment["id"], student["id"]), "missing")
            if status == "exempt":
                continue
            if status == "missing":
                streak += 1
            else:
                break
        if streak >= threshold:
            result.append(
                {
                    "id": student["id"],
                    "student_no": student["student_no"],
                    "name": student["name"],
                    "group_name": student["group_name"],
                    "streak": streak,
                }
            )
    result.sort(key=lambda item: (-item["streak"], item["student_no"], item["id"]))
    return result


def list_assignment_export_rows(conn, assignment_id, student_ids=None, statuses=None):
    active_students = conn.execute(
        "SELECT id, student_no, name, group_name FROM students WHERE active = 1 "
        "ORDER BY student_no ASC, id ASC"
    ).fetchall()
    selected_ids = _clean_ids(student_ids)
    if selected_ids is not None:
        allowed = set(selected_ids)
        active_students = [student for student in active_students if student["id"] in allowed]
    status_list = _normalize_statuses(statuses)
    status_set = set(status_list)
    subs = {}
    for row in conn.execute(
        "SELECT student_id, status FROM submissions WHERE assignment_id = ?",
        (assignment_id,),
    ).fetchall():
        subs[row["student_id"]] = row["status"]
    rows = []
    for student in active_students:
        status = subs.get(student["id"], "missing")
        if status not in STATUSES:
            status = "missing"
        if status not in status_set:
            continue
        rows.append(
            {
                "student_id": student["id"],
                "student_no": student["student_no"],
                "name": student["name"],
                "group_name": student["group_name"],
                "status": status,
                "status_label": STATUS_LABELS[status],
            }
        )
    return rows


def matrix_export_data(conn, assignment_ids=None, student_ids=None, statuses=None):
    rows = compute_assignment_rows(
        conn, assignment_ids=assignment_ids, student_ids=student_ids
    )
    if statuses is not None:
        rows = filter_assignment_rows(rows, statuses)
    active_students = list_active_students_brief(conn)
    selected_ids = _clean_ids(student_ids)
    if selected_ids is not None:
        allowed = set(selected_ids)
        active_students = [student for student in active_students if student["id"] in allowed]
    if not rows or not active_students:
        return {"headers": [], "rows": [], "assignment_count": 0, "student_count": 0}
    assignment_id_list = [item["id"] for item in rows]
    student_id_list = [student["id"] for student in active_students]
    subs = {}
    placeholders_a = ",".join("?" for _ in assignment_id_list)
    placeholders_s = ",".join("?" for _ in student_id_list)
    for row in conn.execute(
        "SELECT assignment_id, student_id, status FROM submissions "
        "WHERE assignment_id IN (" + placeholders_a + ") "
        "AND student_id IN (" + placeholders_s + ")",
        assignment_id_list + student_id_list,
    ).fetchall():
        subs[(row["assignment_id"], row["student_id"])] = row["status"]
    title_counts = {}
    for item in rows:
        title_counts[item["title"]] = title_counts.get(item["title"], 0) + 1
    used = set()
    headers = ["学号", "姓名", "分组"]
    for item in rows:
        title = item["title"]
        if title_counts[title] > 1:
            title = "%s（%s）" % (title, item["due_date"] or item["id"])
        unique = title
        suffix = 2
        while unique in used:
            unique = "%s（%d）" % (title, suffix)
            suffix += 1
        used.add(unique)
        headers.append(unique)
    data_rows = []
    for student in active_students:
        row = [student["student_no"], student["name"], student["group_name"]]
        for item in rows:
            status = subs.get((item["id"], student["id"]), "missing")
            if status not in STATUSES:
                status = "missing"
            row.append(STATUS_LABELS[status])
        data_rows.append(row)
    return {
        "headers": headers,
        "rows": data_rows,
        "assignment_count": len(rows),
        "student_count": len(active_students),
    }


def student_homework_export_rows(conn, student_id):
    assignments = conn.execute(
        "SELECT id, title, due_date, subject FROM assignments "
        "ORDER BY due_date DESC, id DESC"
    ).fetchall()
    subs = {}
    for row in conn.execute(
        "SELECT assignment_id, status FROM submissions WHERE student_id = ?",
        (student_id,),
    ).fetchall():
        subs[row["assignment_id"]] = row["status"]
    rows = []
    for assignment in assignments:
        status = subs.get(assignment["id"], "missing")
        if status not in STATUSES:
            status = "missing"
        rows.append(
            {
                "title": assignment["title"],
                "subject": assignment["subject"],
                "due_date": assignment["due_date"],
                "status": status,
                "status_label": STATUS_LABELS[status],
            }
        )
    return rows


def _parse_status_value(raw):
    text = (raw or "").strip()
    if not text:
        return None, None
    status = STATUS_ALIASES.get(text.lower())
    if status is None:
        return None, "提交状态无效（应为：已交、迟交、未交、无需提交）"
    return status, None


def prepare_submission_import(conn, assignment_id, text):
    text = text or ""
    if text.startswith("\ufeff"):
        text = text.lstrip("\ufeff")
    if not text.strip():
        return None, "CSV 文件为空"
    reader = csv.reader(io.StringIO(text))
    rows = []
    for row in reader:
        cells = [("" if cell is None else str(cell)).strip() for cell in row]
        if any(cell != "" for cell in cells):
            rows.append((reader.line_num, cells))
    if not rows:
        return None, "CSV 文件为空"

    _first_line, first_cells = rows[0]
    header_map = {}
    for index, cell in enumerate(first_cells):
        normalized = cell.strip().lower()
        for key, aliases in IMPORT_COLUMN_ALIASES.items():
            if normalized in aliases or normalized == key:
                header_map.setdefault(key, index)
                break
    if "student_no" not in header_map or "status" not in header_map:
        return None, "表头必须包含「学号」和「提交状态」两列"
    data_rows = rows[1:]
    if not data_rows:
        return None, "CSV 中没有提交数据"

    students = {}
    for row in conn.execute(
        "SELECT id, student_no, name, active FROM students ORDER BY id ASC"
    ).fetchall():
        students[row["student_no"]] = dict(row)
    existing = {}
    if assignment_id is not None:
        for row in conn.execute(
            "SELECT student_id, status FROM submissions WHERE assignment_id = ?",
            (assignment_id,),
        ).fetchall():
            existing[row["student_id"]] = row["status"]

    seen_in_file = {}
    entries = []
    for line_no, cells in data_rows:
        def cell(key):
            index = header_map.get(key)
            if index is None or index >= len(cells):
                return ""
            return cells[index]

        student_no = cell("student_no")
        name = cell("name")
        raw_status = cell("status")
        errors = []
        status_value, status_error = _parse_status_value(raw_status)
        if status_error:
            errors.append(status_error)
        student = None
        if not student_no:
            errors.append("学号不能为空")
        else:
            student = students.get(student_no)
            if student is None:
                errors.append("学号不存在")
            elif not student["active"]:
                errors.append("学生已移出，不能导入")
            elif name and name != student["name"]:
                errors.append("姓名与学号不匹配（当前为「%s」）" % student["name"])
        entry = {
            "line_no": line_no,
            "student_id": student["id"] if student is not None else None,
            "student_no": student_no,
            "name": name or (student["name"] if student is not None else ""),
            "status": status_value,
            "status_label": STATUS_LABELS.get(status_value, "") if status_value else "",
            "existing_status": None,
            "existing_label": "",
            "has_record": False,
            "kind": "error",
            "message": "",
            "change_text": "",
        }
        if errors:
            entry["message"] = "；".join(errors)
            entries.append(entry)
            continue
        if student_no in seen_in_file:
            entry["message"] = "文件内学号重复（首次出现在第 %d 行）" % seen_in_file[student_no]
            entries.append(entry)
            continue
        seen_in_file[student_no] = line_no
        existing_status = existing.get(student["id"], "missing")
        if existing_status not in STATUSES:
            existing_status = "missing"
        entry["existing_status"] = existing_status
        entry["existing_label"] = STATUS_LABELS[existing_status]
        entry["has_record"] = student["id"] in existing
        if status_value is None:
            entry["kind"] = "same"
            entry["change_text"] = "保持当前状态（%s）" % entry["existing_label"]
        elif status_value == existing_status:
            entry["kind"] = "same"
            entry["change_text"] = "无变化（%s）" % entry["existing_label"]
        else:
            entry["kind"] = "change"
            entry["change_text"] = "%s → %s" % (
                entry["existing_label"],
                STATUS_LABELS[status_value],
            )
        entries.append(entry)
    result = {
        "entries": entries,
        "total": len(entries),
        "change_count": sum(1 for entry in entries if entry["kind"] == "change"),
        "same_count": sum(1 for entry in entries if entry["kind"] == "same"),
        "error_count": sum(1 for entry in entries if entry["kind"] == "error"),
        "existing_count": sum(
            1 for entry in entries if entry["kind"] != "error" and entry["has_record"]
        ),
    }
    return result, None


def import_submission_statuses(
    conn,
    assignment_id,
    entries,
    existing_action="overwrite",
    error_action="skip",
):
    if existing_action not in ("overwrite", "skip", "cancel"):
        return False, "已有提交状态处理方式无效"
    if error_action not in ("skip", "cancel"):
        return False, "错误行处理方式无效"
    if existing_action == "cancel" or error_action == "cancel":
        return True, "已取消导入，未写入任何提交状态"
    assignment = conn.execute(
        "SELECT id FROM assignments WHERE id = ?", (assignment_id,)
    ).fetchone()
    if assignment is None:
        return False, "作业不存在"
    updated = 0
    skipped_existing = 0
    skipped_same = 0
    skipped_errors = 0
    for entry in entries:
        if entry["kind"] == "error":
            skipped_errors += 1
            continue
        if entry["kind"] == "same" or entry["status"] is None:
            skipped_same += 1
            continue
        if existing_action == "skip" and entry["has_record"]:
            skipped_existing += 1
            continue
        active = conn.execute(
            "SELECT 1 FROM students WHERE id = ? AND active = 1",
            (entry["student_id"],),
        ).fetchone()
        if active is None:
            skipped_errors += 1
            continue
        conn.execute(
            "INSERT INTO submissions (assignment_id, student_id, status) VALUES (?, ?, ?) "
            "ON CONFLICT(assignment_id, student_id) DO UPDATE SET status = excluded.status",
            (assignment_id, entry["student_id"], entry["status"]),
        )
        updated += 1
    conn.commit()
    parts = []
    if updated:
        parts.append("写入 %d 条" % updated)
    if skipped_existing:
        parts.append("跳过已有 %d 条" % skipped_existing)
    if skipped_same:
        parts.append("跳过无变化 %d 条" % skipped_same)
    if skipped_errors:
        parts.append("跳过错误 %d 行" % skipped_errors)
    if not parts:
        return True, "没有导入任何提交状态"
    return True, "导入完成：" + "，".join(parts)


def student_homework_summary(conn, student_id):
    assignments = conn.execute(
        "SELECT id, title, due_date, subject FROM assignments ORDER BY due_date DESC, id DESC"
    ).fetchall()
    subs = {}
    for row in conn.execute(
        "SELECT assignment_id, status FROM submissions WHERE student_id = ?",
        (student_id,),
    ).fetchall():
        subs[row["assignment_id"]] = row["status"]

    submitted = 0
    late = 0
    exempt = 0
    streak = 0
    streak_open = True
    recent = []
    for assignment in assignments:
        status = subs.get(assignment["id"], "missing")
        if status == "submitted":
            submitted += 1
        elif status == "late":
            late += 1
        elif status == "exempt":
            exempt += 1
        if streak_open:
            if status == "exempt":
                pass
            elif status == "missing":
                streak += 1
            else:
                streak_open = False
        recent.append(
            {
                "title": assignment["title"],
                "subject": assignment["subject"],
                "due_date": assignment["due_date"],
                "status": status,
            }
        )
    total = len(assignments)
    return {
        "total": total,
        "submitted": submitted,
        "late": late,
        "exempt": exempt,
        "missing": max(0, total - submitted - late - exempt),
        "streak": streak,
        "recent": recent[:10],
    }