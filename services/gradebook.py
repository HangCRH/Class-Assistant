import csv
import io
import math

from services import settings as settings_service
from services.common import now_text

UNKNOWN_SUBJECT = "未分科"
FORMULA_MODES = ("auto", "raw", "normalized")
GRADE_FORMULA_MODE_KEY = "grade_formula_mode"
GRADE_INCLUDE_BONUS_KEY = "grade_include_bonus"
DEFAULT_GRADE_LEVELS = (
    ("优秀", 90.0),
    ("良好", 80.0),
    ("及格", 60.0),
    ("不及格", 0.0),
)
ENTRY_STATUSES = ("normal", "absent", "not_applicable", "unset")
STATUS_LABELS = {
    "normal": "正常",
    "absent": "缺考",
    "not_applicable": "不适用",
    "unset": "未录入",
}
STATUS_ALIASES = {
    "normal": "normal",
    "正常": "normal",
    "absent": "absent",
    "缺考": "absent",
    "not_applicable": "not_applicable",
    "notapplicable": "not_applicable",
    "不适用": "not_applicable",
    "unset": "unset",
    "未录入": "unset",
}
IMPORT_COLUMN_ALIASES = {
    "student_no": {"学号", "学生学号", "编号", "student_no", "studentno", "no"},
    "name": {"姓名", "学生姓名", "名字", "name"},
    "status": {"状态", "成绩状态", "status"},
    "score": {"分数", "成绩", "得分", "score"},
    "bonus": {"附加分", "加分", "bonus"},
    "total": {"合计", "总分", "total"},
}


def _subject_label(subject):
    subject = (subject or "").strip()
    return subject or UNKNOWN_SUBJECT


def _parse_number(text, label, default_text=None):
    if text is None and default_text is not None:
        text = default_text
    raw = ("" if text is None else str(text)).strip()
    if raw == "" and default_text is not None:
        raw = str(default_text)
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None, "%s必须是数字" % label
    if not math.isfinite(value):
        return None, "%s必须是数字" % label
    return value, None


def _in_clause(values):
    return ",".join("?" for _ in values)


def _format_score(value):
    if value is None:
        return "—"
    return "%g" % value


# ---------- 科目 ----------


def list_subjects(conn):
    rows = conn.execute(
        "SELECT id, name, sort_order FROM subjects ORDER BY sort_order ASC, id ASC"
    ).fetchall()
    return [dict(row) for row in rows]


def get_subject(conn, subject_id):
    row = conn.execute(
        "SELECT id, name, sort_order FROM subjects WHERE id = ?", (subject_id,)
    ).fetchone()
    return dict(row) if row is not None else None


def get_subject_by_name(conn, name):
    row = conn.execute(
        "SELECT id, name, sort_order FROM subjects WHERE name = ?",
        ((name or "").strip(),),
    ).fetchone()
    return dict(row) if row is not None else None


def ensure_subject(conn, name):
    name = (name or "").strip()
    if not name:
        return None
    row = conn.execute("SELECT id FROM subjects WHERE name = ?", (name,)).fetchone()
    if row is not None:
        return row["id"]
    max_order = conn.execute(
        "SELECT COALESCE(MAX(sort_order), 0) AS mx FROM subjects"
    ).fetchone()["mx"]
    cursor = conn.execute(
        "INSERT INTO subjects (name, sort_order, created_at) VALUES (?, ?, ?)",
        (name, int(max_order) + 1, now_text()),
    )
    return cursor.lastrowid


def create_subject(conn, name):
    name = (name or "").strip()
    if not name:
        return False, "科目名称不能为空"
    if len(name) > 50:
        return False, "科目名称不能超过 50 个字符"
    if conn.execute("SELECT 1 FROM subjects WHERE name = ?", (name,)).fetchone():
        return False, "科目已存在"
    max_order = conn.execute(
        "SELECT COALESCE(MAX(sort_order), 0) AS mx FROM subjects"
    ).fetchone()["mx"]
    conn.execute(
        "INSERT INTO subjects (name, sort_order, created_at) VALUES (?, ?, ?)",
        (name, int(max_order) + 1, now_text()),
    )
    conn.commit()
    return True, "科目已添加"


def update_subject(conn, subject_id, name):
    subject = get_subject(conn, subject_id)
    if subject is None:
        return False, "科目不存在"
    name = (name or "").strip()
    if not name:
        return False, "科目名称不能为空"
    if len(name) > 50:
        return False, "科目名称不能超过 50 个字符"
    exists = conn.execute(
        "SELECT 1 FROM subjects WHERE name = ? AND id != ?", (name, subject_id)
    ).fetchone()
    if exists:
        return False, "科目已存在"
    old_name = subject["name"]
    conn.execute("UPDATE subjects SET name = ? WHERE id = ?", (name, subject_id))
    if old_name != name:
        conn.execute(
            "UPDATE accounts SET subject = ? WHERE type = 'teacher' AND subject = ?",
            (name, old_name),
        )
        conn.execute(
            "UPDATE assignments SET subject = ? WHERE subject = ?", (name, old_name)
        )
    conn.commit()
    return True, "科目已保存"


def delete_subject(conn, subject_id):
    subject = get_subject(conn, subject_id)
    if subject is None:
        return False, "科目不存在"
    count = conn.execute(
        "SELECT COUNT(*) AS cnt FROM grade_items WHERE subject_id = ? AND parent_id IS NULL",
        (subject_id,),
    ).fetchone()["cnt"]
    if count:
        return False, "该科目下还有 %d 个成绩项，无法删除" % int(count)
    exam_count = conn.execute(
        "SELECT COUNT(*) AS cnt FROM exam_subjects WHERE subject_id = ?",
        (subject_id,),
    ).fetchone()["cnt"]
    if exam_count:
        return False, "该科目仍在大考范围内，无法删除"
    conn.execute("DELETE FROM subjects WHERE id = ?", (subject_id,))
    conn.commit()
    return True, "科目已删除"


# ---------- 大考 ----------


def _validate_big_exam_specs(conn, specs, exam_id=None):
    if not specs:
        return None, "请至少选择一个科目"
    seen = set()
    cleaned = []
    for spec in specs:
        try:
            subject_id = int(spec.get("subject_id"))
        except (TypeError, ValueError):
            return None, "科目无效"
        if subject_id in seen:
            continue
        seen.add(subject_id)
        subject = get_subject(conn, subject_id)
        if subject is None:
            return None, "科目不存在"
        weight, error = _parse_number(spec.get("weight"), "权重", "1")
        if error:
            return None, "科目「%s」%s" % (subject["name"], error)
        if weight <= 0:
            return None, "科目「%s」权重必须大于 0" % subject["name"]
        if weight > 10:
            return None, "科目「%s」权重数值过大" % subject["name"]
        min_score, error = _parse_number(spec.get("min_score"), "最低分", "0")
        if error:
            return None, "科目「%s」%s" % (subject["name"], error)
        if min_score < 0 or min_score > 1000:
            return None, "科目「%s」最低分必须在 0 到 1000 之间" % subject["name"]
        max_score, error = _parse_number(spec.get("max_score"), "满分", "100")
        if error:
            return None, "科目「%s」%s" % (subject["name"], error)
        if max_score <= min_score:
            return None, "科目「%s」满分必须大于最低分" % subject["name"]
        if max_score > 1000:
            return None, "科目「%s」满分不能超过 1000" % subject["name"]
        bonus_max, error = _parse_number(spec.get("bonus_max"), "附加分上限", "0")
        if error:
            return None, "科目「%s」%s" % (subject["name"], error)
        if bonus_max < 0 or bonus_max > 1000:
            return None, "科目「%s」附加分上限必须在 0 到 1000 之间" % subject["name"]
        cleaned.append(
            {
                "subject_id": subject_id,
                "subject_name": subject["name"],
                "weight": weight,
                "min_score": min_score,
                "max_score": max_score,
                "bonus_max": bonus_max,
            }
        )
    return cleaned, None


def _validate_big_exam_basic(conn, name, exam_date, description, specs, exam_id=None):
    name = (name or "").strip()
    if not name:
        return None, "大考名称不能为空"
    if len(name) > 50:
        return None, "大考名称不能超过 50 个字符"
    exam_date = (exam_date or "").strip()
    if len(exam_date) > 20:
        return None, "考试日期过长"
    description = (description or "").strip()
    if len(description) > 500:
        return None, "说明不能超过 500 个字符"
    cleaned_specs, error = _validate_big_exam_specs(conn, specs, exam_id)
    if error:
        return None, error
    for spec in cleaned_specs:
        if exam_id is None:
            duplicate = conn.execute(
                "SELECT 1 FROM grade_items WHERE parent_id IS NULL "
                "AND subject_id = ? AND name = ?",
                (spec["subject_id"], name),
            ).fetchone()
        else:
            duplicate = conn.execute(
                "SELECT 1 FROM grade_items gi LEFT JOIN exams e ON e.id = gi.exam_id "
                "WHERE gi.parent_id IS NULL AND gi.subject_id = ? AND gi.name = ? "
                "AND (gi.exam_id IS NULL OR gi.exam_id != ?)",
                (spec["subject_id"], name, exam_id),
            ).fetchone()
        if duplicate:
            return None, "科目「%s」下已有同名成绩项" % spec["subject_name"]
    return {
        "name": name,
        "exam_date": exam_date,
        "description": description,
        "specs": cleaned_specs,
    }, None


def _create_exam_items(conn, exam_id, exam_name, specs, start_order=0):
    created = []
    for index, spec in enumerate(specs, start=start_order):
        cursor = conn.execute(
            "INSERT INTO grade_items "
            "(subject_id, exam_id, parent_id, name, tag, weight, min_score, max_score, "
            "bonus_max, include_in_total, sort_order, created_at) "
            "VALUES (?, ?, NULL, ?, '', ?, ?, ?, ?, 1, ?, ?)",
            (
                spec["subject_id"],
                exam_id,
                exam_name,
                spec["weight"],
                spec["min_score"],
                spec["max_score"],
                spec["bonus_max"],
                index,
                now_text(),
            ),
        )
        created.append(cursor.lastrowid)
    return created


def list_big_exams(conn):
    rows = conn.execute(
        "SELECT e.id, e.name, e.exam_date, e.description, e.status, e.created_by, "
        "e.created_at, e.published_at, e.locked_at, "
        "COALESCE(a.username, '') AS created_by_name "
        "FROM exams e LEFT JOIN accounts a ON a.id = e.created_by "
        "ORDER BY CASE e.status WHEN 'published' THEN 0 WHEN 'draft' THEN 1 ELSE 2 END, "
        "e.exam_date DESC, e.id DESC"
    ).fetchall()
    result = []
    for row in rows:
        item = dict(row)
        subjects = conn.execute(
            "SELECT es.subject_id, s.name AS subject_name, es.weight, es.min_score, "
            "es.max_score, es.bonus_max, "
            "(SELECT gi.id FROM grade_items gi WHERE gi.exam_id = es.exam_id "
            " AND gi.subject_id = es.subject_id AND gi.parent_id IS NULL LIMIT 1) AS item_id "
            "FROM exam_subjects es JOIN subjects s ON s.id = es.subject_id "
            "WHERE es.exam_id = ? ORDER BY s.sort_order ASC, s.id ASC",
            (row["id"],),
        ).fetchall()
        item["subjects"] = [dict(subj) for subj in subjects]
        item["subject_names"] = [subj["subject_name"] for subj in item["subjects"]]
        result.append(item)
    return result


def get_big_exam(conn, exam_id):
    row = conn.execute(
        "SELECT e.id, e.name, e.exam_date, e.description, e.status, e.created_by, "
        "e.created_at, e.published_at, e.locked_at, "
        "COALESCE(a.username, '') AS created_by_name "
        "FROM exams e LEFT JOIN accounts a ON a.id = e.created_by WHERE e.id = ?",
        (exam_id,),
    ).fetchone()
    if row is None:
        return None
    item = dict(row)
    subjects = conn.execute(
        "SELECT es.subject_id, s.name AS subject_name, es.weight, es.min_score, "
        "es.max_score, es.bonus_max, "
        "(SELECT gi.id FROM grade_items gi WHERE gi.exam_id = es.exam_id "
        " AND gi.subject_id = es.subject_id AND gi.parent_id IS NULL LIMIT 1) AS item_id "
        "FROM exam_subjects es JOIN subjects s ON s.id = es.subject_id "
        "WHERE es.exam_id = ? ORDER BY s.sort_order ASC, s.id ASC",
        (exam_id,),
    ).fetchall()
    item["subjects"] = [dict(subj) for subj in subjects]
    item["subject_names"] = [subj["subject_name"] for subj in item["subjects"]]
    return item


def create_big_exam(conn, name, exam_date, description, specs, created_by=None):
    data, error = _validate_big_exam_basic(
        conn, name, exam_date, description, specs
    )
    if error:
        return False, error
    try:
        cursor = conn.execute(
            "INSERT INTO exams (name, exam_date, description, status, created_by, created_at) "
            "VALUES (?, ?, ?, 'draft', ?, ?)",
            (data["name"], data["exam_date"], data["description"], created_by, now_text()),
        )
        exam_id = cursor.lastrowid
        for spec in data["specs"]:
            conn.execute(
                "INSERT INTO exam_subjects "
                "(exam_id, subject_id, weight, min_score, max_score, bonus_max) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    exam_id,
                    spec["subject_id"],
                    spec["weight"],
                    spec["min_score"],
                    spec["max_score"],
                    spec["bonus_max"],
                ),
            )
        _create_exam_items(conn, exam_id, data["name"], data["specs"])
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return True, "大考已创建（草稿），发布后教师可见并可录入"


def update_big_exam(conn, exam_id, name, exam_date, description, specs):
    exam = get_big_exam(conn, exam_id)
    if exam is None:
        return False, "大考不存在"
    if exam["status"] != "draft":
        return False, "只有草稿状态的大考可以修改"
    data, error = _validate_big_exam_basic(
        conn, name, exam_date, description, specs, exam_id=exam_id
    )
    if error:
        return False, error
    wanted = {spec["subject_id"]: spec for spec in data["specs"]}
    existing = {subj["subject_id"]: subj for subj in exam["subjects"]}
    for subject_id in list(existing.keys()):
        if subject_id in wanted:
            continue
        item_id = existing[subject_id]["item_id"]
        if item_id is not None:
            entry_count = conn.execute(
                "SELECT COUNT(*) AS cnt FROM grade_entries WHERE grade_item_id = ?",
                (item_id,),
            ).fetchone()["cnt"]
            if entry_count:
                return False, "科目「%s」已有成绩，不能从大考范围中移除" % existing[subject_id]["subject_name"]
    try:
        conn.execute(
            "UPDATE exams SET name = ?, exam_date = ?, description = ? WHERE id = ?",
            (data["name"], data["exam_date"], data["description"], exam_id),
        )
        for subject_id, subj in existing.items():
            if subject_id not in wanted:
                item_id = subj["item_id"]
                if item_id is not None:
                    conn.execute("DELETE FROM grade_items WHERE id = ?", (item_id,))
                conn.execute(
                    "DELETE FROM exam_subjects WHERE exam_id = ? AND subject_id = ?",
                    (exam_id, subject_id),
                )
        max_order = conn.execute(
            "SELECT COALESCE(MAX(sort_order), 0) AS mx FROM grade_items WHERE exam_id = ?",
            (exam_id,),
        ).fetchone()["mx"]
        new_specs = []
        for spec in data["specs"]:
            subject_id = spec["subject_id"]
            if subject_id in existing:
                item_id = existing[subject_id]["item_id"]
                conn.execute(
                    "UPDATE exam_subjects SET weight = ?, min_score = ?, max_score = ?, "
                    "bonus_max = ? WHERE exam_id = ? AND subject_id = ?",
                    (
                        spec["weight"],
                        spec["min_score"],
                        spec["max_score"],
                        spec["bonus_max"],
                        exam_id,
                        subject_id,
                    ),
                )
                if item_id is not None:
                    conn.execute(
                        "UPDATE grade_items SET name = ?, weight = ?, min_score = ?, "
                        "max_score = ?, bonus_max = ? WHERE id = ?",
                        (
                            data["name"],
                            spec["weight"],
                            spec["min_score"],
                            spec["max_score"],
                            spec["bonus_max"],
                            item_id,
                        ),
                    )
            else:
                conn.execute(
                    "INSERT INTO exam_subjects "
                    "(exam_id, subject_id, weight, min_score, max_score, bonus_max) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (
                        exam_id,
                        subject_id,
                        spec["weight"],
                        spec["min_score"],
                        spec["max_score"],
                        spec["bonus_max"],
                    ),
                )
                new_specs.append(spec)
        if new_specs:
            _create_exam_items(
                conn, exam_id, data["name"], new_specs, start_order=int(max_order) + 1
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return True, "大考已保存"


def publish_big_exam(conn, exam_id):
    exam = get_big_exam(conn, exam_id)
    if exam is None:
        return False, "大考不存在"
    if exam["status"] != "draft":
        return False, "只有草稿状态的大考可以发布"
    if not exam["subjects"]:
        return False, "大考尚未设置科目范围"
    missing = [subj["subject_name"] for subj in exam["subjects"] if subj["item_id"] is None]
    if missing:
        return False, "以下科目缺少对应成绩项：%s" % "、".join(missing)
    conn.execute(
        "UPDATE exams SET status = 'published', published_at = ? WHERE id = ?",
        (now_text(), exam_id),
    )
    conn.commit()
    return True, "大考已发布，相关科目教师可以开始录入"


def lock_big_exam(conn, exam_id):
    exam = get_big_exam(conn, exam_id)
    if exam is None:
        return False, "大考不存在"
    if exam["status"] != "published":
        return False, "只有已发布的大考可以锁定"
    conn.execute(
        "UPDATE exams SET status = 'locked', locked_at = ? WHERE id = ?",
        (now_text(), exam_id),
    )
    conn.commit()
    return True, "大考已锁定，成绩只读"


def reopen_big_exam(conn, exam_id):
    exam = get_big_exam(conn, exam_id)
    if exam is None:
        return False, "大考不存在"
    if exam["status"] != "locked":
        return False, "只有已锁定的大考可以重开"
    conn.execute(
        "UPDATE exams SET status = 'published', locked_at = '' WHERE id = ?",
        (exam_id,),
    )
    conn.commit()
    return True, "大考已重新开放录入"


def delete_big_exam(conn, exam_id):
    exam = get_big_exam(conn, exam_id)
    if exam is None:
        return False, "大考不存在"
    entry_count = conn.execute(
        "SELECT COUNT(*) AS cnt FROM grade_entries ge "
        "JOIN grade_items gi ON gi.id = ge.grade_item_id WHERE gi.exam_id = ?",
        (exam_id,),
    ).fetchone()["cnt"]
    conn.execute("DELETE FROM grade_items WHERE exam_id = ?", (exam_id,))
    conn.execute("DELETE FROM exams WHERE id = ?", (exam_id,))
    conn.commit()
    return True, "大考已删除，同时清除 %d 条成绩记录" % int(entry_count)


def big_exam_teacher_warnings(conn, exam):
    missing = []
    for subj in exam.get("subjects", []):
        row = conn.execute(
            "SELECT 1 FROM accounts WHERE type = 'teacher' AND active = 1 "
            "AND subject = ? LIMIT 1",
            (subj["subject_name"],),
        ).fetchone()
        if row is None:
            missing.append(subj["subject_name"])
    return missing


# ---------- 成绩项与子项 ----------


def list_subitems(conn, task_id):
    rows = conn.execute(
        "SELECT id, parent_id AS task_id, name, min_score, max_score, sort_order "
        "FROM grade_items WHERE parent_id = ? ORDER BY sort_order ASC, id ASC",
        (task_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def _attach_subitems(conn, items):
    if not items:
        return items
    ids = [item["id"] for item in items]
    rows = conn.execute(
        "SELECT id, parent_id AS task_id, name, min_score, max_score, sort_order "
        "FROM grade_items WHERE parent_id IN (" + _in_clause(ids) + ") "
        "ORDER BY sort_order ASC, id ASC",
        ids,
    ).fetchall()
    grouped = {}
    for row in rows:
        grouped.setdefault(row["task_id"], []).append(dict(row))
    for item in items:
        subs = grouped.get(item["id"], [])
        item["subitems"] = subs
        item["has_subitems"] = bool(subs)
    return items


def list_grade_items(conn, subject_id=None, exam_id=None, include_draft_exams=True):
    sql = (
        "SELECT gi.id, gi.subject_id, gi.exam_id, gi.parent_id, gi.name, gi.tag, "
        "gi.weight, gi.min_score, gi.max_score, gi.bonus_max, gi.include_in_total, "
        "gi.sort_order, gi.created_at, s.name AS subject_name, "
        "e.name AS exam_name, e.status AS exam_status, e.exam_date "
        "FROM grade_items gi JOIN subjects s ON s.id = gi.subject_id "
        "LEFT JOIN exams e ON e.id = gi.exam_id WHERE gi.parent_id IS NULL"
    )
    params = []
    if subject_id is not None:
        sql += " AND gi.subject_id = ?"
        params.append(subject_id)
    if exam_id is not None:
        sql += " AND gi.exam_id = ?"
        params.append(exam_id)
    if not include_draft_exams:
        sql += " AND (gi.exam_id IS NULL OR COALESCE(e.status, '') != 'draft')"
    sql += (
        " ORDER BY CASE WHEN gi.exam_id IS NULL THEN 1 ELSE 0 END, "
        "gi.sort_order ASC, gi.id ASC"
    )
    rows = conn.execute(sql, params).fetchall()
    items = [dict(row) for row in rows]
    _attach_subitems(conn, items)
    return items


def get_grade_item(conn, item_id):
    row = conn.execute(
        "SELECT gi.id, gi.subject_id, gi.exam_id, gi.parent_id, gi.name, gi.tag, "
        "gi.weight, gi.min_score, gi.max_score, gi.bonus_max, gi.include_in_total, "
        "gi.sort_order, gi.created_at, s.name AS subject_name, "
        "e.name AS exam_name, e.status AS exam_status, e.exam_date "
        "FROM grade_items gi JOIN subjects s ON s.id = gi.subject_id "
        "LEFT JOIN exams e ON e.id = gi.exam_id WHERE gi.id = ?",
        (item_id,),
    ).fetchone()
    if row is None:
        return None
    item = dict(row)
    item["subitems"] = list_subitems(conn, item_id)
    item["has_subitems"] = bool(item["subitems"])
    return item


def _validate_item_fields(
    conn,
    name,
    weight_text,
    subject_id,
    min_score_text,
    max_score_text,
    bonus_max_text,
    tag="",
    exclude_id=None,
):
    name = (name or "").strip()
    if not name:
        return None, "成绩项名称不能为空"
    if len(name) > 50:
        return None, "成绩项名称不能超过 50 个字符"
    subject = get_subject(conn, subject_id)
    if subject is None:
        return None, "请选择科目"
    tag = (tag or "").strip()
    if len(tag) > 50:
        return None, "分类标签不能超过 50 个字符"
    if exclude_id is None:
        duplicate = conn.execute(
            "SELECT 1 FROM grade_items WHERE parent_id IS NULL AND subject_id = ? AND name = ?",
            (subject_id, name),
        ).fetchone()
    else:
        duplicate = conn.execute(
            "SELECT 1 FROM grade_items WHERE parent_id IS NULL AND subject_id = ? "
            "AND name = ? AND id != ?",
            (subject_id, name, exclude_id),
        ).fetchone()
    if duplicate:
        return None, "该科目下成绩项名称已存在"
    weight, error = _parse_number(weight_text, "权重")
    if error:
        return None, error
    if weight <= 0:
        return None, "权重必须大于 0"
    if weight > 10:
        return None, "权重数值过大"
    min_score, error = _parse_number(min_score_text, "最低分", "0")
    if error:
        return None, error
    if min_score < 0 or min_score > 1000:
        return None, "最低分必须在 0 到 1000 之间"
    max_score, error = _parse_number(max_score_text, "满分", "100")
    if error:
        return None, error
    if max_score <= min_score:
        return None, "满分必须大于最低分"
    if max_score > 1000:
        return None, "满分不能超过 1000"
    bonus_max, error = _parse_number(bonus_max_text, "附加分上限", "0")
    if error:
        return None, error
    if bonus_max < 0 or bonus_max > 1000:
        return None, "附加分上限必须在 0 到 1000 之间"
    return {
        "name": name,
        "weight": weight,
        "subject_id": subject_id,
        "tag": tag,
        "min_score": min_score,
        "max_score": max_score,
        "bonus_max": bonus_max,
    }, None


def create_grade_item(
    conn,
    name,
    weight_text,
    subject_id,
    min_score_text=0,
    max_score_text=100,
    bonus_max_text=0,
    tag="",
):
    data, error = _validate_item_fields(
        conn,
        name,
        weight_text,
        subject_id,
        min_score_text,
        max_score_text,
        bonus_max_text,
        tag=tag,
    )
    if error:
        return False, error
    max_order = conn.execute(
        "SELECT COALESCE(MAX(sort_order), 0) AS mx FROM grade_items WHERE subject_id = ?",
        (data["subject_id"],),
    ).fetchone()["mx"]
    conn.execute(
        "INSERT INTO grade_items "
        "(subject_id, exam_id, parent_id, name, tag, weight, min_score, max_score, "
        "bonus_max, include_in_total, sort_order, created_at) "
        "VALUES (?, NULL, NULL, ?, ?, ?, ?, ?, ?, 1, ?, ?)",
        (
            data["subject_id"],
            data["name"],
            data["tag"],
            data["weight"],
            data["min_score"],
            data["max_score"],
            data["bonus_max"],
            int(max_order) + 1,
            now_text(),
        ),
    )
    conn.commit()
    return True, "成绩项已添加"


def update_grade_item(
    conn,
    item_id,
    name,
    weight_text,
    subject_id,
    min_score_text=0,
    max_score_text=100,
    bonus_max_text=0,
    tag="",
):
    item = get_grade_item(conn, item_id)
    if item is None:
        return False, "成绩项不存在"
    if item["exam_id"] is not None:
        return False, "大考生成的任务请在大考管理中调整"
    data, error = _validate_item_fields(
        conn,
        name,
        weight_text,
        subject_id,
        min_score_text,
        max_score_text,
        bonus_max_text,
        tag=tag,
        exclude_id=item_id,
    )
    if error:
        return False, error
    conn.execute(
        "UPDATE grade_items SET name = ?, tag = ?, weight = ?, subject_id = ?, "
        "min_score = ?, max_score = ?, bonus_max = ? WHERE id = ?",
        (
            data["name"],
            data["tag"],
            data["weight"],
            data["subject_id"],
            data["min_score"],
            data["max_score"],
            data["bonus_max"],
            item_id,
        ),
    )
    _sync_parent_totals(conn, item_id)
    conn.commit()
    return True, "成绩项已保存"


def delete_grade_item(conn, item_id):
    item = get_grade_item(conn, item_id)
    if item is None:
        return False, "成绩项不存在"
    if item["exam_id"] is not None:
        return False, "大考生成的任务不能在这里删除，请到大考管理中调整范围或删除大考"
    count = conn.execute(
        "SELECT COUNT(*) AS cnt FROM grade_entries WHERE grade_item_id = ?",
        (item_id,),
    ).fetchone()["cnt"]
    conn.execute("DELETE FROM grade_items WHERE id = ?", (item_id,))
    conn.commit()
    return True, "成绩项已删除，同时清除 %d 条成绩记录" % int(count)


def _sync_parent_totals(conn, task_id):
    row = conn.execute(
        "SELECT COUNT(*) AS cnt, COALESCE(SUM(min_score), 0) AS min_sum, "
        "COALESCE(SUM(max_score), 0) AS max_sum FROM grade_items WHERE parent_id = ?",
        (task_id,),
    ).fetchone()
    if int(row["cnt"]) > 0:
        conn.execute(
            "UPDATE grade_items SET min_score = ?, max_score = ? WHERE id = ?",
            (row["min_sum"], row["max_sum"], task_id),
        )


def _check_subitem_allowed(conn, task):
    if task is None or task["parent_id"] is not None:
        return False, "任务不存在"
    if task["exam_id"] is not None and task.get("exam_status") != "draft":
        return False, "大考已发布或锁定，不能修改子项"
    return True, None


def create_subitem(conn, task_id, name, min_score_text, max_score_text):
    task = get_grade_item(conn, task_id)
    allowed, error = _check_subitem_allowed(conn, task)
    if not allowed:
        return False, error
    name = (name or "").strip()
    if not name:
        return False, "子项名称不能为空"
    if len(name) > 50:
        return False, "子项名称不能超过 50 个字符"
    if conn.execute(
        "SELECT 1 FROM grade_items WHERE parent_id = ? AND name = ?",
        (task_id, name),
    ).fetchone():
        return False, "该任务下子项名称已存在"
    min_score, error = _parse_number(min_score_text, "最低分", "0")
    if error:
        return False, error
    if min_score < 0 or min_score > 1000:
        return False, "最低分必须在 0 到 1000 之间"
    max_score, error = _parse_number(max_score_text, "满分", "100")
    if error:
        return False, error
    if max_score <= min_score:
        return False, "满分必须大于最低分"
    if max_score > 1000:
        return False, "满分不能超过 1000"
    entry_count = conn.execute(
        "SELECT COUNT(*) AS cnt FROM grade_entries WHERE grade_item_id = ?",
        (task_id,),
    ).fetchone()["cnt"]
    if int(entry_count) > 0:
        return False, "该任务已有成绩，不能再拆分子项"
    max_order = conn.execute(
        "SELECT COALESCE(MAX(sort_order), 0) AS mx FROM grade_items WHERE parent_id = ?",
        (task_id,),
    ).fetchone()["mx"]
    conn.execute(
        "INSERT INTO grade_items "
        "(subject_id, exam_id, parent_id, name, tag, weight, min_score, max_score, "
        "bonus_max, include_in_total, sort_order, created_at) "
        "VALUES (?, NULL, ?, ?, '', 0, ?, ?, 0, 0, ?, ?)",
        (
            task["subject_id"],
            task_id,
            name,
            min_score,
            max_score,
            int(max_order) + 1,
            now_text(),
        ),
    )
    _sync_parent_totals(conn, task_id)
    conn.commit()
    return True, "子项已添加，任务满分已按子项合计"


def update_subitem(conn, subitem_id, name, min_score_text, max_score_text):
    row = conn.execute(
        "SELECT g.id, g.parent_id, g.name, gi.id AS parent_task_id, "
        "gi.exam_id AS exam_id, e.status AS exam_status "
        "FROM grade_items g JOIN grade_items gi ON gi.id = g.parent_id "
        "LEFT JOIN exams e ON e.id = gi.exam_id WHERE g.id = ?",
        (subitem_id,),
    ).fetchone()
    if row is None:
        return False, "子项不存在"
    task = get_grade_item(conn, row["parent_task_id"])
    allowed, error = _check_subitem_allowed(conn, task)
    if not allowed:
        return False, error
    name = (name or "").strip()
    if not name:
        return False, "子项名称不能为空"
    if len(name) > 50:
        return False, "子项名称不能超过 50 个字符"
    if conn.execute(
        "SELECT 1 FROM grade_items WHERE parent_id = ? AND name = ? AND id != ?",
        (row["parent_task_id"], name, subitem_id),
    ).fetchone():
        return False, "该任务下子项名称已存在"
    min_score, error = _parse_number(min_score_text, "最低分", "0")
    if error:
        return False, error
    if min_score < 0 or min_score > 1000:
        return False, "最低分必须在 0 到 1000 之间"
    max_score, error = _parse_number(max_score_text, "满分", "100")
    if error:
        return False, error
    if max_score <= min_score:
        return False, "满分必须大于最低分"
    if max_score > 1000:
        return False, "满分不能超过 1000"
    conn.execute(
        "UPDATE grade_items SET name = ?, min_score = ?, max_score = ? WHERE id = ?",
        (name, min_score, max_score, subitem_id),
    )
    _sync_parent_totals(conn, row["parent_task_id"])
    conn.commit()
    return True, "子项已保存"


def delete_subitem(conn, subitem_id):
    row = conn.execute(
        "SELECT id, parent_id FROM grade_items WHERE id = ?", (subitem_id,)
    ).fetchone()
    if row is None or row["parent_id"] is None:
        return False, "子项不存在"
    task = get_grade_item(conn, row["parent_id"])
    allowed, error = _check_subitem_allowed(conn, task)
    if not allowed:
        return False, error
    entry_count = conn.execute(
        "SELECT COUNT(*) AS cnt FROM grade_entries WHERE grade_item_id = ?",
        (row["parent_id"],),
    ).fetchone()["cnt"]
    if int(entry_count) > 0:
        return False, "该任务已有成绩，不能删除子项"
    conn.execute("DELETE FROM grade_items WHERE id = ?", (subitem_id,))
    _sync_parent_totals(conn, row["parent_id"])
    conn.commit()
    return True, "子项已删除"


# ---------- 成绩条目 ----------


def get_task_entries(conn, task_id, student_ids=None):
    entries = {}
    sql = (
        "SELECT grade_item_id, student_id, score, bonus, status, note, updated_at "
        "FROM grade_entries WHERE grade_item_id = ?"
    )
    params = [task_id]
    if student_ids is not None:
        if not student_ids:
            return {}
        sql += " AND student_id IN (" + _in_clause(student_ids) + ")"
        params.extend(student_ids)
    for row in conn.execute(sql, params).fetchall():
        entries[row["student_id"]] = {
            "grade_item_id": row["grade_item_id"],
            "student_id": row["student_id"],
            "score": row["score"],
            "bonus": row["bonus"],
            "status": row["status"],
            "note": row["note"],
            "updated_at": row["updated_at"],
            "sub_scores": {},
        }
    sub_sql = (
        "SELECT gi.parent_id AS task_id, gs.student_id, gs.subitem_id, gs.score "
        "FROM grade_subentries gs JOIN grade_items gi ON gi.id = gs.subitem_id "
        "WHERE gi.parent_id = ?"
    )
    sub_params = [task_id]
    if student_ids is not None:
        sub_sql += " AND gs.student_id IN (" + _in_clause(student_ids) + ")"
        sub_params.extend(student_ids)
    for row in conn.execute(sub_sql, sub_params).fetchall():
        entry = entries.get(row["student_id"])
        if entry is None:
            entries[row["student_id"]] = {
                "grade_item_id": task_id,
                "student_id": row["student_id"],
                "score": None,
                "bonus": 0.0,
                "status": "unset",
                "note": "",
                "updated_at": "",
                "sub_scores": {},
            }
            entry = entries[row["student_id"]]
        entry["sub_scores"][row["subitem_id"]] = row["score"]
    return entries


def _parse_entry_for_student(task, subitems, form, student_id):
    status = (form.get("status_%d" % student_id) or "normal").strip()
    if status not in ENTRY_STATUSES:
        return None, None, "成绩状态无效"
    if status in ("unset", "absent", "not_applicable"):
        return {
            "student_id": student_id,
            "status": status,
            "score": None,
            "bonus": 0.0,
            "sub_scores": {},
        }, None, None
    bonus_raw = (form.get("bonus_%d" % student_id) or "").strip()
    bonus_value = 0.0
    bonus_max = float(task["bonus_max"])
    if bonus_raw != "":
        if bonus_max <= 0:
            return None, None, "该任务未开启附加分"
        try:
            bonus_value = float(bonus_raw)
        except ValueError:
            return None, None, "附加分必须是数字"
        if not math.isfinite(bonus_value):
            return None, None, "附加分必须是数字"
        if bonus_value < 0 or bonus_value > bonus_max:
            return None, None, "附加分必须在 0 到 %g 之间" % bonus_max
    if subitems:
        sub_scores = {}
        total = 0.0
        for sub in subitems:
            raw = (
                form.get("sub_%d_%d" % (student_id, sub["id"])) or ""
            ).strip()
            if raw == "":
                return None, None, "请填写全部子项，或将学生标记为缺考/不适用/未录入"
            try:
                value = float(raw)
            except ValueError:
                return None, None, "子项分数必须是数字"
            if not math.isfinite(value):
                return None, None, "子项分数必须是数字"
            sub_min = float(sub["min_score"])
            sub_max = float(sub["max_score"])
            if value < sub_min or value > sub_max:
                return (
                    None,
                    None,
                    "子项「%s」分数必须在 %g 到 %g 之间"
                    % (sub["name"], sub_min, sub_max),
                )
            sub_scores[sub["id"]] = value
            total += value
        return {
            "student_id": student_id,
            "status": "normal",
            "score": total,
            "bonus": bonus_value,
            "sub_scores": sub_scores,
        }, None, None
    raw_score = (form.get("score_%d" % student_id) or "").strip()
    if raw_score == "":
        if bonus_raw != "":
            return None, None, "附加分必须配合分数填写"
        return {
            "student_id": student_id,
            "status": "unset",
            "score": None,
            "bonus": 0.0,
            "sub_scores": {},
        }, None, None
    try:
        score_value = float(raw_score)
    except ValueError:
        return None, None, "分数必须是数字"
    if not math.isfinite(score_value):
        return None, None, "分数必须是数字"
    min_score = float(task["min_score"])
    max_score = float(task["max_score"])
    if score_value < min_score or score_value > max_score:
        return None, None, "分数必须在 %g 到 %g 之间" % (min_score, max_score)
    return {
        "student_id": student_id,
        "status": "normal",
        "score": score_value,
        "bonus": bonus_value,
        "sub_scores": {},
    }, None, None


def save_task_entries(conn, task_id, form, student_ids):
    task = get_grade_item(conn, task_id)
    if task is None:
        return False, "任务不存在"
    if task["exam_id"] is not None and task.get("exam_status") == "locked":
        return False, "该大考已锁定，不能修改成绩"
    subitems = task["subitems"]
    active_ids = {
        row["id"]
        for row in conn.execute(
            "SELECT id FROM students WHERE active = 1"
        ).fetchall()
    }
    parsed = []
    for student_id in student_ids:
        if student_id not in active_ids:
            continue
        entry, _unused, error = _parse_entry_for_student(
            task, subitems, form, student_id
        )
        if error:
            return False, error
        parsed.append(entry)
    try:
        for entry in parsed:
            student_id = entry["student_id"]
            if entry["status"] == "unset":
                conn.execute(
                    "DELETE FROM grade_entries WHERE grade_item_id = ? AND student_id = ?",
                    (task_id, student_id),
                )
                conn.execute(
                    "DELETE FROM grade_subentries WHERE student_id = ? AND subitem_id IN "
                    "(SELECT id FROM grade_items WHERE parent_id = ?)",
                    (student_id, task_id),
                )
                continue
            conn.execute(
                "INSERT INTO grade_entries "
                "(grade_item_id, student_id, score, bonus, status, note, updated_at) "
                "VALUES (?, ?, ?, ?, ?, '', ?) "
                "ON CONFLICT(grade_item_id, student_id) DO UPDATE SET "
                "score = excluded.score, bonus = excluded.bonus, "
                "status = excluded.status, updated_at = excluded.updated_at",
                (
                    task_id,
                    student_id,
                    entry["score"],
                    entry["bonus"],
                    entry["status"],
                    now_text(),
                ),
            )
            conn.execute(
                "DELETE FROM grade_subentries WHERE student_id = ? AND subitem_id IN "
                "(SELECT id FROM grade_items WHERE parent_id = ?)",
                (student_id, task_id),
            )
            if entry["status"] == "normal" and entry["sub_scores"]:
                for sub_id, value in entry["sub_scores"].items():
                    conn.execute(
                        "INSERT INTO grade_subentries (subitem_id, student_id, score) "
                        "VALUES (?, ?, ?)",
                        (sub_id, student_id, value),
                    )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return True, "成绩已保存"


def task_progress(conn, task_id, active_total=None):
    if active_total is None:
        active_total = conn.execute(
            "SELECT COUNT(*) AS cnt FROM students WHERE active = 1"
        ).fetchone()["cnt"]
    filled = conn.execute(
        "SELECT COUNT(*) AS cnt FROM grade_entries ge "
        "JOIN students st ON st.id = ge.student_id AND st.active = 1 "
        "WHERE ge.grade_item_id = ? AND ge.status IN ('normal', 'absent', 'not_applicable')",
        (task_id,),
    ).fetchone()["cnt"]
    filled = int(filled)
    active_total = int(active_total)
    return {
        "active_total": active_total,
        "filled": filled,
        "pending": max(0, active_total - filled),
        "complete": active_total > 0 and filled >= active_total,
    }


def pending_task_count(conn, subject_id=None):
    active_total = conn.execute(
        "SELECT COUNT(*) AS cnt FROM students WHERE active = 1"
    ).fetchone()["cnt"]
    if active_total <= 0:
        return 0
    if subject_id is not None:
        if int(subject_id) <= 0:
            return 0
        tasks = conn.execute(
            "SELECT gi.id FROM grade_items gi LEFT JOIN exams e ON e.id = gi.exam_id "
            "WHERE gi.parent_id IS NULL AND gi.subject_id = ? "
            "AND (gi.exam_id IS NULL OR COALESCE(e.status, '') = 'published')",
            (subject_id,),
        ).fetchall()
    else:
        tasks = conn.execute(
            "SELECT gi.id FROM grade_items gi LEFT JOIN exams e ON e.id = gi.exam_id "
            "WHERE gi.parent_id IS NULL "
            "AND (gi.exam_id IS NULL OR COALESCE(e.status, '') = 'published')"
        ).fetchall()
    if not tasks:
        return 0
    task_ids = [row["id"] for row in tasks]
    counts = {}
    rows = conn.execute(
        "SELECT ge.grade_item_id, COUNT(*) AS cnt FROM grade_entries ge "
        "JOIN students st ON st.id = ge.student_id AND st.active = 1 "
        "WHERE ge.status IN ('normal', 'absent', 'not_applicable') "
        "AND ge.grade_item_id IN (" + _in_clause(task_ids) + ") "
        "GROUP BY ge.grade_item_id",
        task_ids,
    ).fetchall()
    for row in rows:
        counts[row["grade_item_id"]] = int(row["cnt"])
    pending = 0
    for task_id in task_ids:
        if counts.get(task_id, 0) < active_total:
            pending += 1
    return pending


pending_exam_count = pending_task_count


# ---------- 等级与设置 ----------


def list_grade_levels(conn, subject_id=None):
    if subject_id is None:
        rows = conn.execute(
            "SELECT id, subject_id, name, min_score FROM grade_levels "
            "WHERE subject_id IS NULL ORDER BY min_score DESC, id ASC"
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT id, subject_id, name, min_score FROM grade_levels "
            "WHERE subject_id = ? ORDER BY min_score DESC, id ASC",
            (subject_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def levels_for_subject(conn, subject_id=None):
    if subject_id is not None:
        overrides = list_grade_levels(conn, subject_id=subject_id)
        if overrides:
            return overrides
    levels = list_grade_levels(conn, subject_id=None)
    if levels:
        return levels
    return [
        {"id": None, "subject_id": None, "name": name, "min_score": min_score}
        for name, min_score in DEFAULT_GRADE_LEVELS
    ]


def _validate_level_fields(conn, name, min_score_text, subject_id=None, exclude_id=None):
    name = (name or "").strip()
    if not name:
        return None, "等级名称不能为空"
    if len(name) > 50:
        return None, "等级名称不能超过 50 个字符"
    if subject_id is not None and get_subject(conn, subject_id) is None:
        return None, "科目不存在"
    min_score, error = _parse_number(min_score_text, "最低分")
    if error:
        return None, error
    if min_score < 0 or min_score > 1000:
        return None, "最低分必须在 0 到 1000 之间"
    for row in list_grade_levels(conn, subject_id=subject_id):
        if exclude_id is not None and row["id"] == exclude_id:
            continue
        if row["name"] == name:
            return None, "同一范围内等级名称已存在"
        if abs(float(row["min_score"]) - min_score) < 1e-9:
            return None, "同一范围内该最低分已被其他等级使用"
    return {"name": name, "min_score": min_score}, None


def create_grade_level(conn, name, min_score_text, subject_id=None):
    if subject_id is not None:
        try:
            subject_id = int(subject_id)
        except (TypeError, ValueError):
            return False, "科目无效"
    data, error = _validate_level_fields(
        conn, name, min_score_text, subject_id=subject_id
    )
    if error:
        return False, error
    conn.execute(
        "INSERT INTO grade_levels (subject_id, name, min_score) VALUES (?, ?, ?)",
        (subject_id, data["name"], data["min_score"]),
    )
    conn.commit()
    return True, "等级已添加"


def update_grade_level(conn, level_id, name, min_score_text, subject_id=None):
    level = conn.execute(
        "SELECT id, subject_id FROM grade_levels WHERE id = ?", (level_id,)
    ).fetchone()
    if level is None:
        return False, "等级不存在"
    scope_subject = level["subject_id"]
    data, error = _validate_level_fields(
        conn,
        name,
        min_score_text,
        subject_id=scope_subject,
        exclude_id=level_id,
    )
    if error:
        return False, error
    conn.execute(
        "UPDATE grade_levels SET name = ?, min_score = ? WHERE id = ?",
        (data["name"], data["min_score"], level_id),
    )
    conn.commit()
    return True, "等级已保存"


def delete_grade_level(conn, level_id):
    level = conn.execute(
        "SELECT id, subject_id FROM grade_levels WHERE id = ?", (level_id,)
    ).fetchone()
    if level is None:
        return False, "等级不存在"
    if level["subject_id"] is None:
        total = conn.execute(
            "SELECT COUNT(*) AS cnt FROM grade_levels WHERE subject_id IS NULL"
        ).fetchone()["cnt"]
        if int(total) <= 1:
            return False, "全局等级至少需要保留一个"
    conn.execute("DELETE FROM grade_levels WHERE id = ?", (level_id,))
    conn.commit()
    return True, "等级已删除"


def get_grade_settings(conn):
    formula_mode = settings_service.get_setting(conn, GRADE_FORMULA_MODE_KEY, "auto")
    formula_mode = (formula_mode or "").strip()
    if formula_mode not in FORMULA_MODES:
        formula_mode = "auto"
    bonus_value = settings_service.get_setting(conn, GRADE_INCLUDE_BONUS_KEY, "1")
    include_bonus = str(bonus_value).strip() != "0"
    return {"formula_mode": formula_mode, "include_bonus": include_bonus}


def update_grade_settings(conn, form):
    current = get_grade_settings(conn)
    formula_mode = (form.get("formula_mode") or current["formula_mode"] or "auto").strip()
    if formula_mode not in FORMULA_MODES:
        return False, "计分公式模式无效"
    raw_bonus = str(form.get("include_bonus") or "").strip().lower()
    include_bonus = "1" if raw_bonus in ("1", "on", "true") else "0"
    settings_service.set_settings(
        conn,
        {
            GRADE_FORMULA_MODE_KEY: formula_mode,
            GRADE_INCLUDE_BONUS_KEY: include_bonus,
        },
    )
    return True, "成绩配置已保存"


# ---------- 统计计算 ----------


def resolve_formula_mode(mode, exams):
    if mode in ("raw", "normalized"):
        return mode
    return "normalized"


def _match_level_name(total, levels):
    if total is None:
        return "—"
    for level in levels:
        if total >= float(level["min_score"]):
            return level["name"]
    return "—"


def _active_students(conn, student_ids=None):
    if student_ids is None:
        return conn.execute(
            "SELECT id, student_no, name, group_name FROM students WHERE active = 1 "
            "ORDER BY student_no ASC, id ASC"
        ).fetchall()
    if not student_ids:
        return []
    wanted = [int(value) for value in student_ids]
    return conn.execute(
        "SELECT id, student_no, name, group_name FROM students "
        "WHERE active = 1 AND id IN (" + _in_clause(wanted) + ") "
        "ORDER BY student_no ASC, id ASC",
        wanted,
    ).fetchall()


def _rank_records(records):
    ranked = sorted(
        [record for record in records if record["total"] is not None],
        key=lambda record: (-record["total"], record["student_no"], record["id"]),
    )
    previous_total = None
    previous_rank = 0
    for index, record in enumerate(ranked, start=1):
        if previous_total is not None and record["total"] == previous_total:
            record["rank"] = previous_rank
        else:
            record["rank"] = index
            previous_rank = index
            previous_total = record["total"]


def summarize(records, levels=None):
    if levels is None:
        levels = [
            {"name": name, "min_score": min_score}
            for name, min_score in DEFAULT_GRADE_LEVELS
        ]
    totals = [record["total"] for record in records if record["total"] is not None]
    scored = len(totals)
    result = {
        "count": len(records),
        "scored": scored,
        "has_data": bool(totals),
        "average_text": "—",
        "max_text": "—",
        "min_text": "—",
        "pass_rate_text": "—",
        "excellent_rate_text": "—",
        "levels": [],
        "distribution": [],
    }
    if totals:
        average = sum(totals) / float(len(totals))
        pass_rate = sum(1 for value in totals if value >= 60) * 100.0 / len(totals)
        excellent_rate = sum(1 for value in totals if value >= 90) * 100.0 / len(totals)
        result["average_text"] = "%.1f" % average
        result["max_text"] = "%.1f" % max(totals)
        result["min_text"] = "%.1f" % min(totals)
        result["pass_rate_text"] = "%.1f%%" % pass_rate
        result["excellent_rate_text"] = "%.1f%%" % excellent_rate
    level_counts = [0] * len(levels)
    for total in totals:
        for index, level in enumerate(levels):
            if total >= float(level["min_score"]):
                level_counts[index] += 1
                break
    level_stats = []
    for level, count in zip(levels, level_counts):
        percent = round(count * 100.0 / scored, 1) if scored else 0.0
        level_stats.append(
            {
                "name": level["name"],
                "min_score": float(level["min_score"]),
                "count": count,
                "percent": percent,
                "percent_text": "%.1f%%" % percent,
            }
        )
    result["levels"] = level_stats
    result["distribution"] = [
        {"label": item["name"], "count": item["count"], "percent": item["percent"]}
        for item in level_stats
    ]
    return result


def compute_subject_grades(
    conn,
    subject_id,
    task_ids=None,
    student_ids=None,
    include_bonus=True,
):
    subject = get_subject(conn, subject_id)
    if subject is None:
        return {
            "subject": None,
            "tasks": [],
            "all_tasks": [],
            "records": [],
            "selected_task_ids": [],
            "weight_total": 0.0,
            "selected_weight": 0.0,
            "official_ready": False,
            "preview": False,
            "levels": levels_for_subject(conn, None),
            "summary": summarize([], levels_for_subject(conn, None)),
            "include_bonus": include_bonus,
        }
    all_tasks = [
        item
        for item in list_grade_items(conn, subject_id=subject_id)
        if item["exam_id"] is None or item["exam_status"] in ("published", "locked")
    ]
    if task_ids is not None:
        wanted = {int(value) for value in task_ids}
        selected_tasks = [task for task in all_tasks if task["id"] in wanted]
    else:
        selected_tasks = list(all_tasks)
    counted_all = [task for task in all_tasks if int(task["include_in_total"] or 0) == 1]
    weight_total = sum(float(task["weight"]) for task in counted_all)
    official_ready = bool(counted_all) and abs(weight_total - 1.0) <= 1e-6
    selected_counted = [
        task for task in selected_tasks if int(task["include_in_total"] or 0) == 1
    ]
    selected_weight = sum(float(task["weight"]) for task in selected_counted)
    preview = {task["id"] for task in selected_tasks} != {task["id"] for task in all_tasks}
    levels = levels_for_subject(conn, subject_id)

    students = _active_students(conn, student_ids)
    task_ids_all = [task["id"] for task in selected_tasks]
    entries_map = {}
    if task_ids_all and students:
        rows = conn.execute(
            "SELECT grade_item_id, student_id, score, bonus, status FROM grade_entries "
            "WHERE grade_item_id IN (" + _in_clause(task_ids_all) + ")",
            task_ids_all,
        ).fetchall()
        for row in rows:
            entries_map[(row["grade_item_id"], row["student_id"])] = row

    records = []
    for student in students:
        items = []
        total_num = 0.0
        total_weight = 0.0
        for task in selected_tasks:
            row = entries_map.get((task["id"], student["id"]))
            status = row["status"] if row is not None else "unset"
            score = float(row["score"]) if row is not None and row["score"] is not None else None
            bonus = float(row["bonus"] or 0.0) if row is not None else 0.0
            max_score = float(task["max_score"])
            effective = None
            if status == "normal":
                raw = float(score or 0.0) + (bonus if include_bonus else 0.0)
                effective = raw / max_score * 100.0 if max_score > 0 else 0.0
                score_text = _format_score(score)
                bonus_text = (
                    "%g" % bonus if include_bonus and bonus > 0 else "—"
                )
            elif status == "absent":
                effective = 0.0
                score_text = "缺考"
                bonus_text = "—"
            elif status == "not_applicable":
                score_text = "不适用"
                bonus_text = "—"
            else:
                score_text = "未录入"
                bonus_text = "—"
            if effective is not None and int(task["include_in_total"] or 0) == 1:
                total_num += effective * float(task["weight"])
                total_weight += float(task["weight"])
            items.append(
                {
                    "id": task["id"],
                    "task_id": task["id"],
                    "name": task["name"],
                    "exam_id": task["exam_id"],
                    "exam_name": task["exam_name"],
                    "exam_status": task["exam_status"],
                    "tag": task["tag"],
                    "weight": float(task["weight"]),
                    "min_score": float(task["min_score"]),
                    "max_score": max_score,
                    "bonus_max": float(task["bonus_max"]),
                    "include_in_total": int(task["include_in_total"] or 0),
                    "has_subitems": task["has_subitems"],
                    "status": status,
                    "status_label": STATUS_LABELS.get(status, status),
                    "score": score,
                    "bonus": bonus,
                    "score_text": score_text,
                    "bonus_text": bonus_text,
                    "effective": effective,
                    "effective_text": "—" if effective is None else "%.1f" % effective,
                }
            )
        total = None
        if official_ready and total_weight > 0:
            total = round(total_num / total_weight, 1)
        records.append(
            {
                "id": student["id"],
                "student_no": student["student_no"],
                "name": student["name"],
                "group_name": student["group_name"],
                "items": items,
                "total": total,
                "total_text": "—" if total is None else "%.1f" % total,
                "level": _match_level_name(total, levels),
                "rank": None,
            }
        )
    _rank_records(records)
    records.sort(
        key=lambda record: (
            record["rank"] is None,
            record["rank"] if record["rank"] is not None else 0,
            record["student_no"],
            record["id"],
        )
    )
    summary = summarize(records, levels)
    return {
        "subject": subject,
        "tasks": selected_tasks,
        "all_tasks": all_tasks,
        "records": records,
        "selected_task_ids": [task["id"] for task in selected_tasks],
        "weight_total": weight_total,
        "selected_weight": selected_weight,
        "official_ready": official_ready,
        "preview": preview,
        "levels": levels,
        "summary": summary,
        "include_bonus": include_bonus,
    }


def compute_exam_grades(conn, exam_id, student_ids=None, include_bonus=True):
    exam = get_big_exam(conn, exam_id)
    if exam is None:
        return None
    subjects = exam["subjects"]
    tasks = {}
    for subj in subjects:
        if subj["item_id"] is None:
            continue
        task = get_grade_item(conn, subj["item_id"])
        if task is not None:
            tasks[subj["subject_id"]] = task
    task_ids = [task["id"] for task in tasks.values()]
    entries = {}
    if task_ids:
        rows = conn.execute(
            "SELECT grade_item_id, student_id, score, bonus, status FROM grade_entries "
            "WHERE grade_item_id IN (" + _in_clause(task_ids) + ")",
            task_ids,
        ).fetchall()
        for row in rows:
            entries[(row["grade_item_id"], row["student_id"])] = row
    students = _active_students(conn, student_ids)
    levels = levels_for_subject(conn, None)
    records = []
    for student in students:
        cells = []
        values = []
        has_unset = False
        for subj in subjects:
            task = tasks.get(subj["subject_id"])
            if task is None:
                cells.append(
                    {
                        "subject_id": subj["subject_id"],
                        "subject_name": subj["subject_name"],
                        "task_id": None,
                        "status": "not_applicable",
                        "status_label": "不适用",
                        "score_text": "不适用",
                        "bonus_text": "—",
                        "normalized": None,
                        "normalized_text": "—",
                    }
                )
                continue
            row = entries.get((task["id"], student["id"]))
            status = row["status"] if row is not None else "unset"
            score = float(row["score"]) if row is not None and row["score"] is not None else None
            bonus = float(row["bonus"] or 0.0) if row is not None else 0.0
            max_score = float(task["max_score"])
            normalized = None
            if status == "normal":
                raw = float(score or 0.0) + (bonus if include_bonus else 0.0)
                normalized = raw / max_score * 100.0 if max_score > 0 else 0.0
                score_text = _format_score(score)
                bonus_text = "%g" % bonus if include_bonus and bonus > 0 else "—"
                values.append(normalized)
            elif status == "absent":
                normalized = 0.0
                score_text = "缺考"
                bonus_text = "—"
                values.append(0.0)
            elif status == "not_applicable":
                score_text = "不适用"
                bonus_text = "—"
            else:
                has_unset = True
                score_text = "未录入"
                bonus_text = "—"
            cells.append(
                {
                    "subject_id": subj["subject_id"],
                    "subject_name": subj["subject_name"],
                    "task_id": task["id"],
                    "status": status,
                    "status_label": STATUS_LABELS.get(status, status),
                    "score_text": score_text,
                    "bonus_text": bonus_text,
                    "normalized": normalized,
                    "normalized_text": "—" if normalized is None else "%.1f" % normalized,
                }
            )
        total = None
        if not has_unset and values:
            total = round(sum(values) / float(len(values)), 1)
        records.append(
            {
                "id": student["id"],
                "student_no": student["student_no"],
                "name": student["name"],
                "group_name": student["group_name"],
                "items": cells,
                "total": total,
                "total_text": "—" if total is None else "%.1f" % total,
                "level": _match_level_name(total, levels),
                "rank": None,
            }
        )
    _rank_records(records)
    records.sort(
        key=lambda record: (
            record["rank"] is None,
            record["rank"] if record["rank"] is not None else 0,
            record["student_no"],
            record["id"],
        )
    )
    progress = []
    active_total = conn.execute(
        "SELECT COUNT(*) AS cnt FROM students WHERE active = 1"
    ).fetchone()["cnt"]
    for subj in subjects:
        task = tasks.get(subj["subject_id"])
        if task is None:
            progress.append(
                {
                    "subject_id": subj["subject_id"],
                    "subject_name": subj["subject_name"],
                    "item_id": None,
                    "weight": subj["weight"],
                    "progress": {"active_total": int(active_total), "filled": 0, "pending": int(active_total), "complete": False},
                }
            )
            continue
        progress.append(
            {
                "subject_id": subj["subject_id"],
                "subject_name": subj["subject_name"],
                "item_id": task["id"],
                "weight": subj["weight"],
                "progress": task_progress(conn, task["id"], active_total),
            }
        )
    return {
        "exam": exam,
        "subjects": subjects,
        "records": records,
        "summary": summarize(records, levels),
        "progress": progress,
        "include_bonus": include_bonus,
    }


def compute_all_subject_summary(conn, student_ids=None, include_bonus=True):
    subjects = list_subjects(conn)
    students = _active_students(conn, student_ids)
    ready = []
    not_ready = []
    subject_views = {}
    for subject in subjects:
        view = compute_subject_grades(
            conn,
            subject["id"],
            student_ids=[student["id"] for student in students],
            include_bonus=include_bonus,
        )
        subject_views[subject["id"]] = view
        if view["official_ready"]:
            ready.append(
                {
                    "subject_id": subject["id"],
                    "subject_name": subject["name"],
                    "records": {record["id"]: record for record in view["records"]},
                    "summary": view["summary"],
                }
            )
        elif view["all_tasks"]:
            not_ready.append(
                {
                    "subject_id": subject["id"],
                    "subject_name": subject["name"],
                    "weight_total": view["weight_total"],
                }
            )
    global_levels = levels_for_subject(conn, None)
    if not ready:
        return {
            "subjects": ready,
            "not_ready_subjects": not_ready,
            "records": [],
            "summary": summarize([], global_levels),
            "levels": global_levels,
            "include_bonus": include_bonus,
        }
    records = []
    for student in students:
        items = []
        totals = []
        missing = 0
        for column in ready:
            record = column["records"].get(student["id"])
            if record is None or record["total"] is None:
                missing += 1
                items.append(
                    {
                        "subject_id": column["subject_id"],
                        "subject_name": column["subject_name"],
                        "total": None,
                        "total_text": "—",
                        "level": "—",
                        "rank": None,
                    }
                )
            else:
                totals.append(record["total"])
                items.append(
                    {
                        "subject_id": column["subject_id"],
                        "subject_name": column["subject_name"],
                        "total": record["total"],
                        "total_text": record["total_text"],
                        "level": record["level"],
                        "rank": record["rank"],
                    }
                )
        total = None
        if missing == 0 and totals:
            total = round(sum(totals) / float(len(totals)), 1)
        records.append(
            {
                "id": student["id"],
                "student_no": student["student_no"],
                "name": student["name"],
                "group_name": student["group_name"],
                "items": items,
                "total": total,
                "total_text": "—" if total is None else "%.1f" % total,
                "level": _match_level_name(total, global_levels),
                "rank": None,
                "missing_count": missing,
            }
        )
    _rank_records(records)
    records.sort(
        key=lambda record: (
            record["rank"] is None,
            record["rank"] if record["rank"] is not None else 0,
            record["student_no"],
            record["id"],
        )
    )
    return {
        "subjects": ready,
        "not_ready_subjects": not_ready,
        "records": records,
        "summary": summarize(records, global_levels),
        "levels": global_levels,
        "include_bonus": include_bonus,
    }


def class_average_text(conn):
    settings = get_grade_settings(conn)
    view = compute_all_subject_summary(
        conn, include_bonus=settings["include_bonus"]
    )
    summary = view.get("summary") or {}
    return summary.get("average_text", "—")


def _csv_num(value):
    if value is None:
        return ""
    return "%g" % float(value)


def _parse_csv_number(raw, label):
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None, "%s必须是数字" % label
    if not math.isfinite(value):
        return None, "%s必须是数字" % label
    return value, None


def _entry_display_text(task, entry):
    if entry is None:
        return "未录入"
    status = entry.get("status") or "unset"
    if status != "normal":
        return STATUS_LABELS.get(status, "未录入")
    if task["subitems"]:
        parts = []
        for sub in task["subitems"]:
            value = (entry.get("sub_scores") or {}).get(sub["id"])
            parts.append("%s=%s" % (sub["name"], _csv_num(value) or "空"))
        text = "；".join(parts) + "（合计 %s）" % (_csv_num(entry.get("score")) or "空")
    else:
        text = "分数 %s" % (_csv_num(entry.get("score")) or "空")
    bonus = float(entry.get("bonus") or 0.0)
    if float(task.get("bonus_max") or 0.0) > 0 and bonus > 0:
        text += "，附加 %s" % _csv_num(bonus)
    return text


def get_task_export_data(conn, task_id, student_ids=None):
    task = get_grade_item(conn, task_id)
    if task is None:
        return None
    students = _active_students(conn, student_ids)
    student_id_list = [student["id"] for student in students]
    entries = get_task_entries(conn, task_id, student_id_list) if student_id_list else {}
    headers = ["学号", "姓名", "状态"]
    if task["subitems"]:
        headers.extend("子项:%s" % sub["name"] for sub in task["subitems"])
        headers.append("合计")
    else:
        headers.append("分数")
    has_bonus = float(task["bonus_max"] or 0.0) > 0
    if has_bonus:
        headers.append("附加分")
    rows = []
    for student in students:
        entry = entries.get(student["id"])
        status = entry["status"] if entry is not None else "unset"
        if status not in ENTRY_STATUSES:
            status = "unset"
        status_label = "" if status == "unset" else STATUS_LABELS[status]
        row = [student["student_no"], student["name"], status_label]
        if status == "normal":
            if task["subitems"]:
                for sub in task["subitems"]:
                    row.append(_csv_num((entry.get("sub_scores") or {}).get(sub["id"])))
                row.append(_csv_num(entry.get("score")))
            else:
                row.append(_csv_num(entry.get("score")))
            if has_bonus:
                bonus = float(entry.get("bonus") or 0.0)
                row.append(_csv_num(bonus) if bonus > 0 else "")
        else:
            blanks = len(task["subitems"]) + 1 if task["subitems"] else 1
            row.extend([""] * blanks)
            if has_bonus:
                row.append("")
        rows.append(row)
    return {"task": task, "headers": headers, "rows": rows}


def _parse_grade_header(cells, task):
    header_map = {}
    subitem_map = {}
    for index, cell in enumerate(cells):
        raw = cell.strip()
        lowered = raw.lower()
        matched_fixed = False
        for key, aliases in IMPORT_COLUMN_ALIASES.items():
            if lowered in aliases or lowered == key:
                header_map.setdefault(key, index)
                matched_fixed = True
                break
        if matched_fixed:
            continue
        sub_name = raw
        for prefix in ("子项:", "子项：", "[子项]", "子项"):
            if raw.startswith(prefix):
                sub_name = raw[len(prefix):].strip()
                break
        for sub in task["subitems"]:
            if sub_name == sub["name"].strip() or sub_name.lower() == sub["name"].strip().lower():
                subitem_map.setdefault(sub["id"], index)
                break
    return header_map, subitem_map


def _entry_signature(status, score, bonus, sub_scores, subitem_ids):
    sub_values = []
    for sub_id in subitem_ids:
        value = (sub_scores or {}).get(sub_id)
        sub_values.append((sub_id, round(float(value), 6) if value is not None else None))
    return (
        status,
        round(float(score), 6) if score is not None else None,
        round(float(bonus or 0.0), 6),
        tuple(sorted(sub_values)),
    )


def prepare_grade_import(conn, task_id, text):
    task = get_grade_item(conn, task_id)
    if task is None:
        return None, "任务不存在"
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
    header_map, subitem_map = _parse_grade_header(first_cells, task)
    if "student_no" not in header_map:
        return None, "表头必须包含「学号」列"
    if task["subitems"]:
        if "score" in header_map:
            return None, "该任务按子项录入，请使用子项列，不要使用「分数」列"
        missing_subitems = [
            sub["name"] for sub in task["subitems"] if sub["id"] not in subitem_map
        ]
        if missing_subitems:
            return None, "表头缺少子项列：%s" % "、".join(missing_subitems)
    elif "score" not in header_map:
        return None, "表头缺少「分数」列"
    data_rows = rows[1:]
    if not data_rows:
        return None, "CSV 中没有成绩数据"

    students = {}
    for row in conn.execute(
        "SELECT id, student_no, name, active FROM students ORDER BY id ASC"
    ).fetchall():
        students[row["student_no"]] = dict(row)
    existing_entries = get_task_entries(conn, task_id)
    subitem_ids = [sub["id"] for sub in task["subitems"]]
    seen_in_file = {}
    entries = []

    def cell_value(cells, key):
        index = header_map.get(key)
        if index is None or index >= len(cells):
            return ""
        return cells[index]

    for line_no, cells in data_rows:
        student_no = cell_value(cells, "student_no")
        name = cell_value(cells, "name")
        raw_status = cell_value(cells, "status")
        raw_bonus = cell_value(cells, "bonus") if "bonus" in header_map else ""
        raw_score = cell_value(cells, "score") if not task["subitems"] else ""
        raw_sub_values = {}
        for sub in task["subitems"]:
            index = subitem_map.get(sub["id"])
            raw_sub_values[sub["id"]] = cells[index] if index is not None and index < len(cells) else ""
        has_any_value = bool(
            raw_score.strip()
            or raw_bonus.strip()
            or any(value.strip() for value in raw_sub_values.values())
        )
        errors = []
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
        if raw_status.strip():
            status = STATUS_ALIASES.get(raw_status.strip().lower())
            if status is None:
                errors.append("成绩状态无效（应为：正常、缺考、不适用、未录入）")
                status = "unset"
        elif has_any_value:
            status = "normal"
        else:
            status = "unset"

        score = None
        bonus = 0.0
        sub_scores = {}
        if status in ("absent", "not_applicable", "unset"):
            if has_any_value:
                errors.append(
                    "状态为「%s」时不要填写分数或附加分" % STATUS_LABELS[status]
                )
        elif status == "normal":
            if task["subitems"]:
                for sub in task["subitems"]:
                    raw_value = raw_sub_values.get(sub["id"], "")
                    if raw_value == "":
                        errors.append("请填写子项「%s」" % sub["name"])
                        continue
                    value, error = _parse_csv_number(raw_value, "子项「%s」分数" % sub["name"])
                    if error:
                        errors.append(error)
                        continue
                    min_score = float(sub["min_score"])
                    max_score = float(sub["max_score"])
                    if value < min_score or value > max_score:
                        errors.append(
                            "子项「%s」分数必须在 %g 到 %g 之间"
                            % (sub["name"], min_score, max_score)
                        )
                        continue
                    sub_scores[sub["id"]] = value
                if len(sub_scores) == len(task["subitems"]):
                    score = sum(sub_scores.values())
            else:
                if raw_score.strip() == "":
                    errors.append("状态为「正常」时必须填写分数")
                else:
                    value, error = _parse_csv_number(raw_score, "分数")
                    if error:
                        errors.append(error)
                    else:
                        min_score = float(task["min_score"])
                        max_score = float(task["max_score"])
                        if value < min_score or value > max_score:
                            errors.append(
                                "分数必须在 %g 到 %g 之间" % (min_score, max_score)
                            )
                        else:
                            score = value
            if raw_bonus.strip() != "":
                if float(task["bonus_max"] or 0.0) <= 0:
                    errors.append("该任务未开启附加分")
                else:
                    value, error = _parse_csv_number(raw_bonus, "附加分")
                    if error:
                        errors.append(error)
                    else:
                        bonus_max = float(task["bonus_max"])
                        if value < 0 or value > bonus_max:
                            errors.append("附加分必须在 0 到 %g 之间" % bonus_max)
                        else:
                            bonus = value

        entry = {
            "line_no": line_no,
            "student_id": student["id"] if student is not None else None,
            "student_no": student_no,
            "name": name or (student["name"] if student is not None else ""),
            "status": status,
            "status_label": STATUS_LABELS.get(status, ""),
            "score": score,
            "bonus": bonus,
            "sub_scores": sub_scores,
            "has_record": False,
            "kind": "error",
            "message": "",
            "change_text": "",
            "summary_text": "",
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
        existing = existing_entries.get(student["id"])
        entry["has_record"] = existing is not None
        entry["summary_text"] = _entry_display_text(task, entry)
        old_text = _entry_display_text(task, existing) if existing is not None else "未录入"
        old_signature = _entry_signature(
            existing["status"] if existing is not None else "unset",
            existing["score"] if existing is not None else None,
            existing["bonus"] if existing is not None else 0.0,
            existing["sub_scores"] if existing is not None else {},
            subitem_ids,
        )
        new_signature = _entry_signature(
            status, score, bonus, sub_scores, subitem_ids
        )
        if old_signature == new_signature:
            entry["kind"] = "same"
            entry["change_text"] = "无变化（%s）" % entry["summary_text"]
        else:
            entry["kind"] = "change"
            entry["change_text"] = "%s → %s" % (old_text, entry["summary_text"])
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


def import_grade_entries(
    conn,
    task_id,
    entries,
    existing_action="overwrite",
    error_action="skip",
):
    if existing_action not in ("overwrite", "skip", "cancel"):
        return False, "已有成绩处理方式无效"
    if error_action not in ("skip", "cancel"):
        return False, "错误行处理方式无效"
    if existing_action == "cancel" or error_action == "cancel":
        return True, "已取消导入，未写入任何成绩"
    task = get_grade_item(conn, task_id)
    if task is None:
        return False, "任务不存在"
    if task["exam_id"] is not None and task.get("exam_status") == "locked":
        return False, "该大考已锁定，不能修改成绩"
    updated = 0
    skipped_existing = 0
    skipped_same = 0
    skipped_errors = 0
    try:
        for entry in entries:
            if entry["kind"] == "error":
                skipped_errors += 1
                continue
            if entry["kind"] == "same":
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
            student_id = entry["student_id"]
            if entry["status"] == "unset":
                conn.execute(
                    "DELETE FROM grade_entries WHERE grade_item_id = ? AND student_id = ?",
                    (task_id, student_id),
                )
                conn.execute(
                    "DELETE FROM grade_subentries WHERE student_id = ? AND subitem_id IN "
                    "(SELECT id FROM grade_items WHERE parent_id = ?)",
                    (student_id, task_id),
                )
                updated += 1
                continue
            conn.execute(
                "INSERT INTO grade_entries "
                "(grade_item_id, student_id, score, bonus, status, note, updated_at) "
                "VALUES (?, ?, ?, ?, ?, '', ?) "
                "ON CONFLICT(grade_item_id, student_id) DO UPDATE SET "
                "score = excluded.score, bonus = excluded.bonus, "
                "status = excluded.status, updated_at = excluded.updated_at",
                (
                    task_id,
                    student_id,
                    entry["score"],
                    entry["bonus"],
                    entry["status"],
                    now_text(),
                ),
            )
            conn.execute(
                "DELETE FROM grade_subentries WHERE student_id = ? AND subitem_id IN "
                "(SELECT id FROM grade_items WHERE parent_id = ?)",
                (student_id, task_id),
            )
            if entry["status"] == "normal" and entry["sub_scores"]:
                for sub_id, value in entry["sub_scores"].items():
                    conn.execute(
                        "INSERT INTO grade_subentries (subitem_id, student_id, score) "
                        "VALUES (?, ?, ?)",
                        (sub_id, student_id, value),
                    )
            updated += 1
        conn.commit()
    except Exception:
        conn.rollback()
        raise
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
        return True, "没有导入任何成绩"
    return True, "导入完成：" + "，".join(parts)


def student_grade_export_data(conn, student_id):
    summary = get_student_grade_summary(conn, student_id)
    headers = [
        "科目",
        "成绩项",
        "类型/分类",
        "权重",
        "状态",
        "得分",
        "附加分",
        "科目总评",
        "科目等级",
        "科目排名",
    ]
    rows = []
    for subject in summary["subjects"]:
        for item in subject["items"]:
            status = item.get("status") or "unset"
            if status == "normal":
                score_text = _csv_num(item.get("score"))
                bonus_text = (
                    _csv_num(item.get("bonus"))
                    if float(item.get("bonus") or 0.0) > 0
                    else ""
                )
            else:
                score_text = ""
                bonus_text = ""
            categories = [value for value in (item.get("exam_name"), item.get("tag")) if value]
            rows.append(
                [
                    subject["subject"],
                    item.get("name", ""),
                    " · ".join(categories),
                    "%g%%" % (float(item.get("weight") or 0.0) * 100),
                    item.get("status_label") or STATUS_LABELS.get(status, ""),
                    score_text,
                    bonus_text,
                    subject.get("total_text", "—"),
                    subject.get("level", "—"),
                    subject.get("rank_text", "—"),
                ]
            )
    return {"headers": headers, "rows": rows, "has_data": bool(rows)}


def get_student_grade_summary(conn, student_id, include_bonus=None):
    settings = get_grade_settings(conn)
    if include_bonus is None:
        include_bonus = settings["include_bonus"]
    all_view = compute_all_subject_summary(conn, include_bonus=include_bonus)
    overall = None
    for record in all_view["records"]:
        if record["id"] == student_id:
            overall = record
            break
    sections = []
    all_items = []
    for subject in list_subjects(conn):
        view = compute_subject_grades(
            conn,
            subject["id"],
            include_bonus=include_bonus,
        )
        if not view["all_tasks"]:
            continue
        student_record = None
        for record in view["records"]:
            if record["id"] == student_id:
                student_record = record
                break
        if student_record is None:
            continue
        items = student_record["items"]
        all_items.extend(items)
        sections.append(
            {
                "subject_id": subject["id"],
                "subject": subject["name"],
                "total_text": student_record["total_text"],
                "rank_text": "—" if student_record["rank"] is None else str(student_record["rank"]),
                "level": student_record["level"],
                "items": items,
                "official_ready": view["official_ready"],
                "weight_total": view["weight_total"],
            }
        )
    if overall is None:
        total_text = "—"
        rank_text = "—"
        level = "—"
    else:
        total_text = overall["total_text"]
        rank_text = "—" if overall["rank"] is None else str(overall["rank"])
        level = overall["level"]
    return {
        "total_text": total_text,
        "rank_text": rank_text,
        "level": level,
        "items": all_items,
        "subjects": sections,
        "has_exams": bool(all_items),
    }
