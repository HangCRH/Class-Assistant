import csv
import io
import math
import sqlite3

from services.paging import like_pattern, page_meta

IMPORT_COLUMN_ALIASES = {
    "student_no": {"学号", "学生学号", "编号", "student_no", "studentno", "no"},
    "name": {"姓名", "学生姓名", "名字", "name"},
    "group_name": {"分组", "组别", "组", "group", "group_name", "groupname"},
    "weight_mult": {"必点系数", "系数", "权重", "weight_mult", "weight", "weightmult"},
}
EXPORT_COLUMN_ORDER = ("student_no", "name", "group_name", "weight_mult", "status")
EXPORT_COLUMN_LABELS = {
    "student_no": "学号",
    "name": "姓名",
    "group_name": "分组",
    "weight_mult": "必点系数",
    "status": "状态",
}
PUBLIC_EXPORT_COLUMNS = ("student_no", "name", "group_name")
PROTECTED_EXPORT_COLUMNS = ("weight_mult", "status")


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


def list_students_for_export(conn, group="", status="1", q=""):
    where = []
    params = []
    if status in ("0", "1"):
        where.append("active = ?")
        params.append(int(status))
    if group:
        where.append("group_name = ?")
        params.append(group)
    if q:
        pattern = like_pattern(q)
        where.append("(student_no LIKE ? ESCAPE '\\' OR name LIKE ? ESCAPE '\\')")
        params.extend([pattern, pattern])
    where_sql = (" WHERE " + " AND ".join(where)) if where else ""
    rows = conn.execute(
        "SELECT id, student_no, name, group_name, weight_mult, active "
        "FROM students" + where_sql + " ORDER BY student_no ASC, id ASC",
        params,
    ).fetchall()
    return [dict(row) for row in rows]


def prepare_student_import(conn, text):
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

    first_line, first_cells = rows[0]
    header_map = {}
    for index, cell in enumerate(first_cells):
        normalized = cell.strip().lower()
        for key, aliases in IMPORT_COLUMN_ALIASES.items():
            if normalized in aliases or normalized == key:
                header_map.setdefault(key, index)
                break
    has_header = "student_no" in header_map or "name" in header_map
    if has_header:
        if "student_no" not in header_map or "name" not in header_map:
            return None, "表头必须包含「学号」和「姓名」两列"
        data_rows = rows[1:]
    else:
        header_map = {
            "student_no": 0,
            "name": 1,
            "group_name": 2,
            "weight_mult": 3,
        }
        data_rows = rows
    if not data_rows:
        return None, "CSV 中没有学生数据"

    existing_rows = {
        row["student_no"]: dict(row)
        for row in conn.execute(
            "SELECT id, student_no, name, group_name, weight_mult, active FROM students"
        ).fetchall()
    }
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
        group_name = cell("group_name")
        raw_weight = cell("weight_mult")
        errors = []
        if not student_no:
            errors.append("学号不能为空")
        elif len(student_no) > 30:
            errors.append("学号不能超过 30 个字符")
        if not name:
            errors.append("姓名不能为空")
        elif len(name) > 50:
            errors.append("姓名不能超过 50 个字符")
        if len(group_name) > 30:
            errors.append("分组不能超过 30 个字符")
        weight_mult = 1.0
        weight_valid = True
        if raw_weight != "":
            try:
                weight_mult = float(raw_weight)
            except ValueError:
                weight_valid = False
                errors.append("必点系数必须是数字")
            else:
                if not math.isfinite(weight_mult):
                    weight_valid = False
                    errors.append("必点系数必须是数字")
                elif weight_mult < 0.1 or weight_mult > 10:
                    weight_valid = False
                    errors.append("必点系数必须在 0.1 到 10 之间")
        entry = {
            "line_no": line_no,
            "student_no": student_no,
            "name": name,
            "group_name": group_name,
            "weight_mult": weight_mult if weight_valid else None,
            "weight_text": raw_weight if raw_weight else "1.0",
            "kind": "add",
            "message": "",
            "existing": None,
        }
        if errors:
            entry["kind"] = "error"
            entry["message"] = "；".join(errors)
            entries.append(entry)
            continue
        if student_no in seen_in_file:
            entry["kind"] = "error"
            entry["message"] = "文件内学号重复（首次出现在第 %d 行）" % seen_in_file[student_no]
            entries.append(entry)
            continue
        seen_in_file[student_no] = line_no
        existing = existing_rows.get(student_no)
        if existing is not None:
            entry["kind"] = "duplicate"
            entry["existing"] = existing
            entry["message"] = "已存在（%s）：%s / %s / 必点系数 %g" % (
                "在册" if existing["active"] else "已移出",
                existing["name"],
                existing["group_name"] or "未分组",
                float(existing["weight_mult"]),
            )
        entries.append(entry)
    result = {
        "entries": entries,
        "has_header": has_header,
        "total": len(entries),
        "add_count": sum(1 for entry in entries if entry["kind"] == "add"),
        "duplicate_count": sum(1 for entry in entries if entry["kind"] == "duplicate"),
        "error_count": sum(1 for entry in entries if entry["kind"] == "error"),
    }
    return result, None


def import_students(conn, entries, duplicate_action="skip", error_action="skip"):
    if duplicate_action not in ("skip", "replace", "cancel"):
        return False, "重复学号处理方式无效"
    if error_action not in ("skip", "cancel"):
        return False, "错误行处理方式无效"
    if duplicate_action == "cancel" or error_action == "cancel":
        return True, "已取消导入，未写入任何学生"
    added = 0
    updated = 0
    restored = 0
    skipped_duplicates = 0
    skipped_errors = 0
    try:
        for entry in entries:
            if entry["kind"] == "error":
                skipped_errors += 1
                continue
            if entry["kind"] == "duplicate":
                if duplicate_action == "skip":
                    skipped_duplicates += 1
                    continue
                existing = entry["existing"]
                was_active = bool(existing["active"])
                conn.execute(
                    "UPDATE students SET name = ?, group_name = ?, weight_mult = ?, active = 1 WHERE id = ?",
                    (
                        entry["name"],
                        entry["group_name"],
                        entry["weight_mult"],
                        existing["id"],
                    ),
                )
                if was_active:
                    updated += 1
                else:
                    restored += 1
                continue
            conn.execute(
                "INSERT INTO students (student_no, name, group_name, weight_mult, active) "
                "VALUES (?, ?, ?, ?, 1)",
                (
                    entry["student_no"],
                    entry["name"],
                    entry["group_name"],
                    entry["weight_mult"],
                ),
            )
            added += 1
        conn.commit()
    except sqlite3.IntegrityError:
        conn.rollback()
        return False, "导入失败：存在冲突的学号，请重新预览后重试"
    parts = []
    if added:
        parts.append("新增 %d 人" % added)
    if updated:
        parts.append("更新 %d 人" % updated)
    if restored:
        parts.append("恢复在册 %d 人" % restored)
    if skipped_duplicates:
        parts.append("忽略重复 %d 条" % skipped_duplicates)
    if skipped_errors:
        parts.append("跳过错误 %d 行" % skipped_errors)
    if not parts:
        return True, "没有导入任何学生"
    return True, "导入完成：" + "，".join(parts)
