from datetime import datetime

from services.common import today_text
from services.paging import page_meta

STATUSES = ("submitted", "late", "missing", "exempt")
STATUS_FILTERS = ("in_progress", "closed", "missing")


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