import math

from services import settings as settings_service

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


def _subject_label(subject):
    subject = (subject or "").strip()
    return subject or UNKNOWN_SUBJECT


def list_exams(conn, subject=None):
    sql = (
        "SELECT id, name, weight, subject, min_score, max_score, bonus_max FROM exams"
    )
    params = []
    if subject:
        if subject == UNKNOWN_SUBJECT:
            sql += " WHERE subject = ''"
        else:
            sql += " WHERE subject = ?"
            params.append(subject)
    sql += " ORDER BY id ASC"
    rows = conn.execute(sql, params).fetchall()
    return [dict(row) for row in rows]


def get_exam(conn, exam_id):
    row = conn.execute(
        "SELECT id, name, weight, subject, min_score, max_score, bonus_max "
        "FROM exams WHERE id = ?",
        (exam_id,),
    ).fetchone()
    return dict(row) if row is not None else None


def get_exam_subject_counts(conn):
    exams = list_exams(conn)
    order = []
    counts = {}
    for exam in exams:
        label = _subject_label(exam.get("subject"))
        if label not in counts:
            counts[label] = 0
            order.append(label)
        counts[label] += 1
    return {
        "total": len(exams),
        "subjects": [{"name": name, "count": counts[name]} for name in order],
    }


def get_exam_subjects(conn):
    return [item["name"] for item in get_exam_subject_counts(conn)["subjects"]]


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


def _validate_exam_fields(
    conn,
    name,
    weight_text,
    subject,
    min_score_text,
    max_score_text,
    bonus_max_text,
    exclude_id=None,
):
    name = (name or "").strip()
    subject = (subject or "").strip()
    if not name:
        return None, "成绩项名称不能为空"
    if len(name) > 50:
        return None, "成绩项名称不能超过 50 个字符"
    if not subject:
        return None, "科目不能为空"
    if len(subject) > 50:
        return None, "科目不能超过 50 个字符"
    if exclude_id is None:
        duplicate = conn.execute(
            "SELECT 1 FROM exams WHERE name = ? AND subject = ?", (name, subject)
        ).fetchone()
    else:
        duplicate = conn.execute(
            "SELECT 1 FROM exams WHERE name = ? AND subject = ? AND id != ?",
            (name, subject, exclude_id),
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
        "subject": subject,
        "min_score": min_score,
        "max_score": max_score,
        "bonus_max": bonus_max,
    }, None


def create_exam(
    conn,
    name,
    weight_text,
    subject,
    min_score_text=0,
    max_score_text=100,
    bonus_max_text=0,
):
    data, error = _validate_exam_fields(
        conn,
        name,
        weight_text,
        subject,
        min_score_text,
        max_score_text,
        bonus_max_text,
    )
    if error:
        return False, error
    conn.execute(
        "INSERT INTO exams (name, weight, subject, min_score, max_score, bonus_max) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (
            data["name"],
            data["weight"],
            data["subject"],
            data["min_score"],
            data["max_score"],
            data["bonus_max"],
        ),
    )
    conn.commit()
    return True, "成绩项已添加"


def update_exam(
    conn,
    exam_id,
    name,
    weight_text,
    subject,
    min_score_text=0,
    max_score_text=100,
    bonus_max_text=0,
):
    exam = conn.execute("SELECT id FROM exams WHERE id = ?", (exam_id,)).fetchone()
    if exam is None:
        return False, "成绩项不存在"
    data, error = _validate_exam_fields(
        conn,
        name,
        weight_text,
        subject,
        min_score_text,
        max_score_text,
        bonus_max_text,
        exclude_id=exam_id,
    )
    if error:
        return False, error
    conn.execute(
        "UPDATE exams SET name = ?, weight = ?, subject = ?, min_score = ?, max_score = ?, bonus_max = ? "
        "WHERE id = ?",
        (
            data["name"],
            data["weight"],
            data["subject"],
            data["min_score"],
            data["max_score"],
            data["bonus_max"],
            exam_id,
        ),
    )
    conn.commit()
    return True, "成绩项已保存"


def delete_exam(conn, exam_id):
    exam = conn.execute("SELECT id FROM exams WHERE id = ?", (exam_id,)).fetchone()
    if exam is None:
        return False, "成绩项不存在"
    count = conn.execute(
        "SELECT COUNT(*) AS cnt FROM scores WHERE exam_id = ?", (exam_id,)
    ).fetchone()["cnt"]
    conn.execute("DELETE FROM scores WHERE exam_id = ?", (exam_id,))
    conn.execute("DELETE FROM exams WHERE id = ?", (exam_id,))
    conn.commit()
    return True, "成绩项已删除，同时清除 %d 条成绩记录" % int(count)


def _format_score(value):
    if value is None:
        return "—"
    return "%g" % value


def _match_level_name(total, levels):
    if total is None:
        return "—"
    for level in levels:
        if total >= float(level["min_score"]):
            return level["name"]
    return "—"


def resolve_formula_mode(mode, exams):
    if mode in ("raw", "normalized"):
        return mode
    if not exams:
        return "raw"
    first_max = float(exams[0]["max_score"])
    all_same = all(abs(float(exam["max_score"]) - first_max) < 1e-9 for exam in exams)
    return "raw" if all_same else "normalized"


def compute_grades(
    conn,
    exam_ids=None,
    student_ids=None,
    formula_mode="auto",
    include_bonus=True,
    levels=None,
    subject=None,
):
    all_exams = list_exams(conn, subject=subject)
    if exam_ids is not None:
        wanted_exams = set(exam_ids)
        exams = [exam for exam in all_exams if exam["id"] in wanted_exams]
    else:
        exams = all_exams
    if student_ids is None:
        students = conn.execute(
            "SELECT id, student_no, name, group_name FROM students WHERE active = 1 "
            "ORDER BY student_no ASC, id ASC"
        ).fetchall()
    else:
        wanted_students = [int(value) for value in student_ids]
        if wanted_students:
            placeholders = ",".join("?" for _ in wanted_students)
            students = conn.execute(
                "SELECT id, student_no, name, group_name FROM students "
                "WHERE active = 1 AND id IN (" + placeholders + ") "
                "ORDER BY student_no ASC, id ASC",
                wanted_students,
            ).fetchall()
        else:
            students = []
    if levels is None:
        levels = list_grade_levels(conn)
    effective_mode = resolve_formula_mode(formula_mode, exams)

    score_map = {}
    for row in conn.execute(
        "SELECT exam_id, student_id, score, absent, bonus FROM scores"
    ).fetchall():
        score_map[(row["student_id"], row["exam_id"])] = row

    records = []
    for student in students:
        items = []
        total_num = 0.0
        total_weight = 0.0
        for exam in exams:
            weight = float(exam["weight"])
            max_score = float(exam["max_score"])
            bonus_max = float(exam["bonus_max"])
            row = score_map.get((student["id"], exam["id"]))
            score = None
            bonus = 0.0
            absent = False
            status = "unset"
            if row is not None:
                if bool(row["absent"]):
                    absent = True
                    status = "absent"
                elif row["score"] is not None:
                    score = float(row["score"])
                    status = "scored"
                    stored_bonus = float(row["bonus"] or 0.0)
                    bonus = stored_bonus if bonus_max > 0 else 0.0
            if status == "scored":
                effective = score + (bonus if include_bonus else 0.0)
                score_text = "%g" % score
                bonus_text = "%g" % bonus
                effective_text = "%g" % effective
            elif status == "absent":
                effective = 0.0
                score_text = "缺考"
                bonus_text = "—"
                effective_text = "%g" % effective
            else:
                effective = None
                score_text = "—"
                bonus_text = "—"
                effective_text = "—"
            if effective is not None:
                value = effective
                if effective_mode == "normalized":
                    value = effective / max_score * 100.0 if max_score > 0 else 0.0
                total_num += value * weight
                total_weight += weight
            items.append(
                {
                    "exam_id": exam["id"],
                    "exam_name": exam["name"],
                    "subject": exam["subject"],
                    "weight": weight,
                    "min_score": float(exam["min_score"]),
                    "max_score": max_score,
                    "bonus_max": bonus_max,
                    "score": score,
                    "bonus": bonus,
                    "absent": absent,
                    "status": status,
                    "score_text": score_text,
                    "bonus_text": bonus_text,
                    "effective_text": effective_text,
                }
            )
        total = None
        if total_weight > 0:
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

    records.sort(
        key=lambda record: (
            record["rank"] is None,
            record["rank"] if record["rank"] is not None else 0,
            record["student_no"],
            record["id"],
        )
    )
    return records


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


def class_average_text(conn):
    records = compute_grades(conn)
    totals = [record["total"] for record in records if record["total"] is not None]
    if not totals:
        return "—"
    return "%.1f" % (sum(totals) / float(len(totals)))


def get_student_grade_summary(conn, student_id):
    records = compute_grades(conn)
    for record in records:
        if record["id"] == student_id:
            return {
                "total_text": record["total_text"],
                "rank_text": "—" if record["rank"] is None else str(record["rank"]),
                "level": record["level"],
                "items": record["items"],
                "has_exams": bool(record["items"]),
            }
    return {
        "total_text": "—",
        "rank_text": "—",
        "level": "—",
        "items": [],
        "has_exams": False,
    }


def pending_exam_count(conn):
    active_total = conn.execute(
        "SELECT COUNT(*) AS cnt FROM students WHERE active = 1"
    ).fetchone()["cnt"]
    exams = list_exams(conn)
    if active_total <= 0 or not exams:
        return 0
    counts = {}
    for row in conn.execute(
        "SELECT sc.exam_id, COUNT(*) AS cnt FROM scores sc "
        "JOIN students st ON st.id = sc.student_id AND st.active = 1 "
        "WHERE (sc.score IS NOT NULL OR sc.absent = 1) GROUP BY sc.exam_id"
    ).fetchall():
        counts[row["exam_id"]] = int(row["cnt"])
    pending = 0
    for exam in exams:
        if counts.get(exam["id"], 0) < active_total:
            pending += 1
    return pending


def list_grade_levels(conn):
    rows = conn.execute(
        "SELECT id, name, min_score FROM grade_levels ORDER BY min_score DESC, id ASC"
    ).fetchall()
    return [dict(row) for row in rows]


def _validate_level_fields(conn, name, min_score_text, exclude_id=None):
    name = (name or "").strip()
    if not name:
        return None, "等级名称不能为空"
    if len(name) > 50:
        return None, "等级名称不能超过 50 个字符"
    min_score, error = _parse_number(min_score_text, "最低分")
    if error:
        return None, error
    if min_score < 0 or min_score > 1000:
        return None, "最低分必须在 0 到 1000 之间"
    if exclude_id is None:
        duplicate_name = conn.execute(
            "SELECT 1 FROM grade_levels WHERE name = ?", (name,)
        ).fetchone()
        duplicate_score = conn.execute(
            "SELECT 1 FROM grade_levels WHERE min_score = ?", (min_score,)
        ).fetchone()
    else:
        duplicate_name = conn.execute(
            "SELECT 1 FROM grade_levels WHERE name = ? AND id != ?", (name, exclude_id)
        ).fetchone()
        duplicate_score = conn.execute(
            "SELECT 1 FROM grade_levels WHERE min_score = ? AND id != ?",
            (min_score, exclude_id),
        ).fetchone()
    if duplicate_name:
        return None, "等级名称已存在"
    if duplicate_score:
        return None, "该最低分已被其他等级使用"
    return {"name": name, "min_score": min_score}, None


def create_grade_level(conn, name, min_score_text):
    data, error = _validate_level_fields(conn, name, min_score_text)
    if error:
        return False, error
    conn.execute(
        "INSERT INTO grade_levels (name, min_score) VALUES (?, ?)",
        (data["name"], data["min_score"]),
    )
    conn.commit()
    return True, "等级已添加"


def update_grade_level(conn, level_id, name, min_score_text):
    level = conn.execute(
        "SELECT id FROM grade_levels WHERE id = ?", (level_id,)
    ).fetchone()
    if level is None:
        return False, "等级不存在"
    data, error = _validate_level_fields(conn, name, min_score_text, exclude_id=level_id)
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
        "SELECT id FROM grade_levels WHERE id = ?", (level_id,)
    ).fetchone()
    if level is None:
        return False, "等级不存在"
    total = conn.execute("SELECT COUNT(*) AS cnt FROM grade_levels").fetchone()["cnt"]
    if int(total) <= 1:
        return False, "至少需要保留一个等级"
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
    formula_mode = (form.get("formula_mode") or "auto").strip()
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