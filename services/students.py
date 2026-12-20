import math
import sqlite3

from services.paging import like_pattern, page_meta


def count_active_students(conn):
    return conn.execute(
        "SELECT COUNT(*) AS cnt FROM students WHERE active = 1"
    ).fetchone()["cnt"]


def list_active_students_paged(conn, page, page_size, q="", group=""):
    where = ["s.active = 1"]
    params = []
    if q:
        pattern = like_pattern(q)
        where.append("(s.student_no LIKE ? ESCAPE '\\' OR s.name LIKE ? ESCAPE '\\')")
        params.extend([pattern, pattern])
    if group:
        where.append("s.group_name = ?")
        params.append(group)
    where_sql = " WHERE " + " AND ".join(where)

    total = conn.execute(
        "SELECT COUNT(s.id) AS cnt FROM students s" + where_sql, params
    ).fetchone()["cnt"]
    meta = page_meta(total, page, page_size)
    rows = conn.execute(
        "SELECT s.id, s.student_no, s.name, s.group_name, s.weight_mult, "
        "COUNT(c.id) AS call_times "
        "FROM students s LEFT JOIN call_records c ON c.student_id = s.id"
        + where_sql
        + " GROUP BY s.id ORDER BY s.student_no ASC, s.id ASC LIMIT ? OFFSET ?",
        params + [page_size, meta["offset"]],
    ).fetchall()
    items = []
    for row in rows:
        items.append(
            {
                "id": row["id"],
                "student_no": row["student_no"],
                "name": row["name"],
                "group_name": row["group_name"],
                "weight_mult": float(row["weight_mult"]),
                "call_times": int(row["call_times"]),
            }
        )
    return items, meta


def _status_condition(status):
    if status in ("0", "1"):
        return " AND active = ?", [int(status)]
    return "", []


def get_group_counts(conn, status="1"):
    cond, params = _status_condition(status)
    rows = conn.execute(
        "SELECT group_name, COUNT(*) AS cnt, MIN(student_no) AS first_no "
        "FROM students WHERE group_name != ''" + cond + " GROUP BY group_name ORDER BY first_no ASC",
        params,
    ).fetchall()
    total = conn.execute(
        "SELECT COUNT(*) AS cnt FROM students WHERE 1 = 1" + cond, params
    ).fetchone()["cnt"]
    groups = [{"name": row["group_name"], "count": int(row["cnt"])} for row in rows]
    return {"total": int(total), "groups": groups}


def get_status_counts(conn, group=""):
    where = " WHERE 1 = 1"
    params = []
    if group:
        where += " AND group_name = ?"
        params.append(group)
    rows = conn.execute(
        "SELECT active, COUNT(*) AS cnt FROM students" + where + " GROUP BY active",
        params,
    ).fetchall()
    counts = {"all": 0, "active": 0, "inactive": 0}
    for row in rows:
        counts["all"] += int(row["cnt"])
        if row["active"]:
            counts["active"] = int(row["cnt"])
        else:
            counts["inactive"] = int(row["cnt"])
    return counts


def list_students_for_manage(conn, page, page_size, group="", status="1"):
    where = []
    params = []
    if status in ("0", "1"):
        where.append("s.active = ?")
        params.append(int(status))
    if group:
        where.append("s.group_name = ?")
        params.append(group)
    where_sql = (" WHERE " + " AND ".join(where)) if where else ""
    total = conn.execute(
        "SELECT COUNT(*) AS cnt FROM students s" + where_sql, params
    ).fetchone()["cnt"]
    meta = page_meta(total, page, page_size)
    rows = conn.execute(
        "SELECT s.id, s.student_no, s.name, s.group_name, s.weight_mult, s.active, "
        "(SELECT COUNT(*) FROM call_records c WHERE c.student_id = s.id) AS call_times "
        "FROM students s" + where_sql + " ORDER BY s.student_no ASC, s.id ASC LIMIT ? OFFSET ?",
        params + [page_size, meta["offset"]],
    ).fetchall()
    items = []
    for row in rows:
        item = dict(row)
        item["weight_mult"] = float(item["weight_mult"])
        item["call_times"] = int(item["call_times"])
        items.append(item)
    return items, meta


def get_student(conn, student_id, include_inactive=False):
    sql = "SELECT * FROM students WHERE id = ?"
    if not include_inactive:
        sql += " AND active = 1"
    row = conn.execute(sql, (student_id,)).fetchone()
    return dict(row) if row is not None else None


def _validate_student_fields(conn, form, check_no=True, exclude_id=None):
    student_no = (form.get("student_no") or "").strip()
    name = (form.get("name") or "").strip()
    group_name = (form.get("group_name") or "").strip()
    weight_text = (form.get("weight_mult") or "1.0").strip()
    if check_no:
        if not student_no:
            return None, "学号不能为空"
        if len(student_no) > 30:
            return None, "学号不能超过 30 个字符"
        if exclude_id is None:
            exists = conn.execute(
                "SELECT 1 FROM students WHERE student_no = ?", (student_no,)
            ).fetchone()
        else:
            exists = conn.execute(
                "SELECT 1 FROM students WHERE student_no = ? AND id != ?",
                (student_no, exclude_id),
            ).fetchone()
        if exists:
            return None, "学号已存在"
    if not name:
        return None, "姓名不能为空"
    if len(name) > 50:
        return None, "姓名不能超过 50 个字符"
    if len(group_name) > 30:
        return None, "分组不能超过 30 个字符"
    try:
        weight_mult = float(weight_text)
    except (TypeError, ValueError):
        return None, "必点系数必须是数字"
    if not math.isfinite(weight_mult):
        return None, "必点系数必须是数字"
    if weight_mult <= 0:
        return None, "必点系数必须大于 0"
    if weight_mult > 10:
        return None, "必点系数不能超过 10"
    return {
        "student_no": student_no,
        "name": name,
        "group_name": group_name,
        "weight_mult": weight_mult,
    }, None


def create_student(conn, form):
    data, error = _validate_student_fields(conn, form, check_no=True)
    if error:
        return False, error
    try:
        conn.execute(
            "INSERT INTO students (student_no, name, group_name, weight_mult, active) VALUES (?, ?, ?, ?, 1)",
            (data["student_no"], data["name"], data["group_name"], data["weight_mult"]),
        )
    except sqlite3.IntegrityError:
        conn.rollback()
        return False, "学号已存在"
    conn.commit()
    return True, "学生已添加"


def update_student(conn, student_id, form):
    student = get_student(conn, student_id, include_inactive=True)
    if student is None:
        return False, "学生不存在"
    data, error = _validate_student_fields(
        conn, form, check_no=False, exclude_id=student_id
    )
    if error:
        return False, error
    try:
        conn.execute(
            "UPDATE students SET name = ?, group_name = ?, weight_mult = ? WHERE id = ?",
            (data["name"], data["group_name"], data["weight_mult"], student_id),
        )
    except sqlite3.IntegrityError:
        conn.rollback()
        return False, "学生资料无效"
    conn.commit()
    return True, "学生资料已保存"


def deactivate_student(conn, student_id):
    student = get_student(conn, student_id, include_inactive=True)
    if student is None:
        return False, "学生不存在"
    if not student["active"]:
        return False, "学生已移出"
    conn.execute("UPDATE students SET active = 0 WHERE id = ?", (student_id,))
    conn.commit()
    return True, "学生已移出"
