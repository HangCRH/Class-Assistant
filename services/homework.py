from datetime import datetime

from services.common import today_text
from services.paging import page_meta

_ASSIGNMENT_STATS_SQL = """
SELECT a.id, a.title, a.due_date, a.description, a.subject,
  (SELECT COUNT(*) FROM submissions s JOIN students st ON st.id = s.student_id AND st.active = 1
    WHERE s.assignment_id = a.id AND s.status = 'submitted') AS submitted,
  (SELECT COUNT(*) FROM submissions s JOIN students st ON st.id = s.student_id AND st.active = 1
    WHERE s.assignment_id = a.id AND s.status = 'late') AS late
FROM assignments a
"""


def count_active_students(conn):
    return conn.execute(
        "SELECT COUNT(*) AS cnt FROM students WHERE active = 1"
    ).fetchone()["cnt"]


def count_assignments(conn):
    return conn.execute(
        "SELECT COUNT(*) AS cnt FROM assignments"
    ).fetchone()["cnt"]


def _assignment_wrapper():
    return (
        "SELECT t.id, t.title, t.due_date, t.description, t.subject, t.submitted, t.late, "
        "(? - t.submitted - t.late) AS missing FROM (" + _ASSIGNMENT_STATS_SQL + ") t"
    )


def _normalize_assignment(item):
    item["submitted"] = int(item["submitted"])
    item["late"] = int(item["late"])
    item["missing"] = max(0, int(item["missing"]))
    return item


def list_assignments(conn, page, page_size, filter_key="all"):
    active_total = count_active_students(conn)
    today = today_text()
    base = _assignment_wrapper()
    where = []
    filter_params = []
    if filter_key == "in_progress":
        where.append("x.due_date >= ?")
        filter_params.append(today)
    elif filter_key == "closed":
        where.append("x.due_date < ?")
        filter_params.append(today)
    elif filter_key == "missing":
        where.append("x.missing > 0")
    where_sql = (" WHERE " + " AND ".join(where)) if where else ""

    count_params = [active_total] + filter_params
    total = conn.execute(
        "SELECT COUNT(*) AS cnt FROM (" + base + ") x" + where_sql, count_params
    ).fetchone()["cnt"]
    meta = page_meta(total, page, page_size)
    rows = conn.execute(
        "SELECT * FROM (" + base + ") x" + where_sql
        + " ORDER BY x.due_date DESC, x.id DESC LIMIT ? OFFSET ?",
        count_params + [page_size, meta["offset"]],
    ).fetchall()
    items = [_normalize_assignment(dict(row)) for row in rows]
    return items, meta


def get_assignment_filter_counts(conn):
    active_total = count_active_students(conn)
    today = today_text()
    rows = conn.execute(
        "SELECT * FROM (" + _assignment_wrapper() + ") x", (active_total,)
    ).fetchall()
    counts = {"all": len(rows), "in_progress": 0, "closed": 0, "missing": 0}
    for row in rows:
        item = _normalize_assignment(dict(row))
        if item["due_date"] >= today:
            counts["in_progress"] += 1
        else:
            counts["closed"] += 1
        if item["missing"] > 0:
            counts["missing"] += 1
    return counts


def get_assignment(conn, assignment_id):
    active_total = count_active_students(conn)
    row = conn.execute(
        "SELECT * FROM (" + _assignment_wrapper() + ") x WHERE x.id = ?",
        (active_total, assignment_id),
    ).fetchone()
    return _normalize_assignment(dict(row)) if row is not None else None


def create_assignment(conn, title, due_date, description, subject):
    title = (title or "").strip()
    due_date = (due_date or "").strip()
    description = (description or "").strip()
    subject = (subject or "").strip()
    if not title:
        return False, "作业名称不能为空"
    if len(title) > 100:
        return False, "作业名称不能超过 100 个字符"
    if not subject:
        return False, "科目不能为空"
    if len(subject) > 50:
        return False, "科目不能超过 50 个字符"
    if not due_date:
        return False, "截止日期不能为空"
    try:
        datetime.strptime(due_date, "%Y-%m-%d")
    except ValueError:
        return False, "截止日期格式不正确"
    if len(description) > 500:
        return False, "说明不能超过 500 个字符"
    conn.execute(
        "INSERT INTO assignments (title, due_date, description, subject) VALUES (?, ?, ?, ?)",
        (title, due_date, description, subject),
    )
    conn.commit()
    return True, "已添加作业"


def list_assignment_students(conn, assignment_id, page, page_size, status_filter=""):
    base = (
        "SELECT s.id, s.student_no, s.name, s.group_name, "
        "COALESCE((SELECT sub.status FROM submissions sub "
        "WHERE sub.assignment_id = ? AND sub.student_id = s.id), 'missing') AS status "
        "FROM students s WHERE s.active = 1"
    )
    where_sql = ""
    filter_params = []
    if status_filter in ("submitted", "late", "missing"):
        where_sql = " WHERE x.status = ?"
        filter_params.append(status_filter)
    count_params = [assignment_id] + filter_params
    total = conn.execute(
        "SELECT COUNT(*) AS cnt FROM (" + base + ") x" + where_sql, count_params
    ).fetchone()["cnt"]
    meta = page_meta(total, page, page_size)
    rows = conn.execute(
        "SELECT * FROM (" + base + ") x" + where_sql
        + " ORDER BY x.student_no ASC, x.id ASC LIMIT ? OFFSET ?",
        count_params + [page_size, meta["offset"]],
    ).fetchall()
    return [dict(row) for row in rows], meta


def get_assignment_status_counts(conn, assignment_id):
    active_total = count_active_students(conn)
    rows = conn.execute(
        "SELECT COALESCE((SELECT sub.status FROM submissions sub "
        "WHERE sub.assignment_id = ? AND sub.student_id = s.id), 'missing') AS status, "
        "COUNT(*) AS cnt FROM students s WHERE s.active = 1 GROUP BY status",
        (assignment_id,),
    ).fetchall()
    counts = {"all": active_total, "submitted": 0, "late": 0, "missing": 0}
    for row in rows:
        if row["status"] in counts:
            counts[row["status"]] = int(row["cnt"])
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
        if status not in ("submitted", "late", "missing"):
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


def missing_streaks(conn, threshold=2):
    assignments = conn.execute(
        "SELECT id FROM assignments ORDER BY due_date DESC, id DESC"
    ).fetchall()
    students = conn.execute(
        "SELECT id, student_no, name, group_name FROM students WHERE active = 1 "
        "ORDER BY student_no ASC, id ASC"
    ).fetchall()
    subs = {}
    for row in conn.execute(
        "SELECT assignment_id, student_id, status FROM submissions"
    ).fetchall():
        subs[(row["assignment_id"], row["student_id"])] = row["status"]

    result = []
    for student in students:
        streak = 0
        for assignment in assignments:
            status = subs.get((assignment["id"], student["id"]), "missing")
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
    streak = 0
    streak_open = True
    recent = []
    for assignment in assignments:
        status = subs.get(assignment["id"], "missing")
        if status == "submitted":
            submitted += 1
        elif status == "late":
            late += 1
        if streak_open:
            if status == "missing":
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
        "missing": max(0, total - submitted - late),
        "streak": streak,
        "recent": recent[:10],
    }
