import math

UNKNOWN_SUBJECT = "未分科"


def _subject_label(subject):
    subject = (subject or "").strip()
    return subject or UNKNOWN_SUBJECT


def list_exams(conn, subject=None):
    sql = "SELECT id, name, weight, subject FROM exams"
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


def create_exam(conn, name, weight_text, subject):
    name = (name or "").strip()
    subject = (subject or "").strip()
    if not name:
        return False, "成绩项名称不能为空"
    if len(name) > 50:
        return False, "成绩项名称不能超过 50 个字符"
    if not subject:
        return False, "科目不能为空"
    if len(subject) > 50:
        return False, "科目不能超过 50 个字符"
    if conn.execute(
        "SELECT 1 FROM exams WHERE name = ? AND subject = ?", (name, subject)
    ).fetchone():
        return False, "该科目下成绩项名称已存在"
    try:
        weight = float(weight_text)
    except (TypeError, ValueError):
        return False, "权重必须是数字"
    if not math.isfinite(weight):
        return False, "权重必须是数字"
    if weight <= 0:
        return False, "权重必须大于 0"
    if weight > 10:
        return False, "权重数值过大"
    conn.execute(
        "INSERT INTO exams (name, weight, subject) VALUES (?, ?, ?)",
        (name, weight, subject),
    )
    conn.commit()
    return True, "成绩项已添加"


def _format_score(value):
    if value is None:
        return "—"
    return "%g" % value


def compute_grades(conn, subject=None):
    exams = list_exams(conn, subject=subject)
    students = conn.execute(
        "SELECT id, student_no, name, group_name FROM students WHERE active = 1 "
        "ORDER BY student_no ASC, id ASC"
    ).fetchall()
    scores = {}
    for row in conn.execute(
        "SELECT exam_id, student_id, score FROM scores WHERE score IS NOT NULL"
    ).fetchall():
        scores[(row["student_id"], row["exam_id"])] = float(row["score"])

    records = []
    for student in students:
        items = []
        total_num = 0.0
        total_weight = 0.0
        for exam in exams:
            value = scores.get((student["id"], exam["id"]))
            items.append(
                {
                    "exam_id": exam["id"],
                    "exam_name": exam["name"],
                    "subject": exam["subject"],
                    "weight": exam["weight"],
                    "score": value,
                    "score_text": _format_score(value),
                }
            )
            if value is not None:
                total_num += value * float(exam["weight"])
                total_weight += float(exam["weight"])
        total = None
        if total_weight > 0:
            total = round(total_num / total_weight, 1)
        if total is None:
            level = "—"
        elif total >= 90:
            level = "优秀"
        elif total >= 60:
            level = "及格"
        else:
            level = "不及格"
        records.append(
            {
                "id": student["id"],
                "student_no": student["student_no"],
                "name": student["name"],
                "group_name": student["group_name"],
                "items": items,
                "total": total,
                "total_text": "—" if total is None else "%.1f" % total,
                "level": level,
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


def summarize(records):
    totals = [record["total"] for record in records if record["total"] is not None]
    result = {
        "count": len(records),
        "scored": len(totals),
        "has_data": bool(totals),
        "average_text": "—",
        "max_text": "—",
        "min_text": "—",
        "pass_rate_text": "—",
        "excellent_rate_text": "—",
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

    buckets = [0, 0, 0, 0, 0]
    for value in totals:
        if value < 60:
            buckets[0] += 1
        elif value < 70:
            buckets[1] += 1
        elif value < 80:
            buckets[2] += 1
        elif value < 90:
            buckets[3] += 1
        else:
            buckets[4] += 1
    labels = ["<60", "60-69", "70-79", "80-89", "90+"]
    max_count = max(buckets) if buckets else 0
    distribution = []
    for label, count in zip(labels, buckets):
        percent = round(count * 100.0 / max_count) if max_count > 0 else 0
        distribution.append({"label": label, "count": count, "percent": percent})
    result["distribution"] = distribution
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
                "items": record["items"],
                "has_exams": bool(record["items"]),
            }
    return {"total_text": "—", "rank_text": "—", "items": [], "has_exams": False}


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
        "WHERE sc.score IS NOT NULL GROUP BY sc.exam_id"
    ).fetchall():
        counts[row["exam_id"]] = int(row["cnt"])
    pending = 0
    for exam in exams:
        if counts.get(exam["id"], 0) < active_total:
            pending += 1
    return pending
