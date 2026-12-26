import random

from services.common import now_text

MEMORY_WINDOW = 5
WEIGHT_MIN = 0.2
WEIGHT_MAX = 5.0


def total_calls(conn):
    return conn.execute("SELECT COUNT(*) AS cnt FROM call_records").fetchone()["cnt"]


def _students_with_calls(conn):
    rows = conn.execute(
        "SELECT s.id, s.student_no, s.name, s.group_name, s.weight_mult, COUNT(c.id) AS called "
        "FROM students s LEFT JOIN call_records c ON c.student_id = s.id "
        "WHERE s.active = 1 GROUP BY s.id ORDER BY s.student_no ASC, s.id ASC"
    ).fetchall()
    result = []
    for row in rows:
        item = dict(row)
        item["called"] = int(item["called"])
        item["weight_mult"] = float(item["weight_mult"])
        result.append(item)
    return result


def _public_item(item):
    return {
        "id": item["id"],
        "student_no": item["student_no"],
        "name": item["name"],
        "group_name": item["group_name"],
        "called": item["called"],
        "gap": item["gap"],
        "weight": item["weight"],
        "prob": item["prob"],
    }


def _base_weight(average, called):
    gap = average - called
    return max(WEIGHT_MIN, min(WEIGHT_MAX, 1 + 0.5 * gap))


def _weight_for(student, average):
    return _base_weight(average, student["called"]) * student["weight_mult"]


def _compute(conn):
    students = _students_with_calls(conn)
    n = len(students)
    total = total_calls(conn)
    if n == 0:
        return {
            "students": [],
            "average": 0.0,
            "total_calls": total,
            "pool": [],
            "window": [],
        }

    active_total = sum(student["called"] for student in students)
    average_raw = active_total / float(n)
    weights = {student["id"]: _weight_for(student, average_raw) for student in students}

    recent_rows = conn.execute(
        "SELECT c.student_id FROM call_records c "
        "JOIN students s ON s.id = c.student_id "
        "WHERE s.active = 1 "
        "ORDER BY c.called_at DESC, c.id DESC LIMIT ?",
        (MEMORY_WINDOW,),
    ).fetchall()
    recent_ids = []
    for row in recent_rows:
        sid = row["student_id"]
        if sid not in recent_ids:
            recent_ids.append(sid)

    window = []
    candidates = []
    for size in range(len(recent_ids), -1, -1):
        excluded = set(recent_ids[:size])
        current = [s for s in students if s["id"] not in excluded]
        if current:
            window = recent_ids[:size]
            candidates = current
            break
    if not candidates:
        candidates = students

    total_weight = sum(weights[s["id"]] for s in candidates)
    pool = []
    for student in candidates:
        weight = weights[student["id"]]
        prob = (weight / total_weight) if total_weight > 0 else 0.0
        pool.append(
            {
                "id": student["id"],
                "student_no": student["student_no"],
                "name": student["name"],
                "group_name": student["group_name"],
                "called": student["called"],
                "gap": round(average_raw - student["called"], 2),
                "weight": round(weight, 3),
                "prob": round(prob, 4),
                "_weight": weight,
            }
        )
    pool.sort(key=lambda item: (-item["_weight"], item["student_no"], item["id"]))
    return {
        "students": students,
        "average": round(average_raw, 2),
        "_average_raw": average_raw,
        "total_calls": total,
        "pool": pool,
        "window": window,
    }


def ranking(conn, limit=12):
    students = _students_with_calls(conn)
    students.sort(key=lambda item: (-item["called"], item["student_no"], item["id"]))
    return [
        {
            "id": item["id"],
            "student_no": item["student_no"],
            "name": item["name"],
            "group_name": item["group_name"],
            "called": item["called"],
        }
        for item in students[:limit]
    ]


def history(conn, limit=15):
    rows = conn.execute(
        "SELECT c.id, c.called_at, s.id AS student_id, s.name, s.student_no, s.group_name "
        "FROM call_records c JOIN students s ON s.id = c.student_id "
        "ORDER BY c.called_at DESC, c.id DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return [dict(row) for row in rows]


def student_call_summary(conn, student_id):
    called = conn.execute(
        "SELECT COUNT(*) AS cnt FROM call_records WHERE student_id = ?", (student_id,)
    ).fetchone()["cnt"]
    recent = conn.execute(
        "SELECT called_at, note FROM call_records WHERE student_id = ? "
        "ORDER BY called_at DESC, id DESC LIMIT 10",
        (student_id,),
    ).fetchall()
    return {"called": int(called), "recent": [dict(row) for row in recent]}


def snapshot(conn):
    state = _compute(conn)
    return {
        "has_students": len(state["students"]) > 0,
        "student_count": len(state["students"]),
        "average": state["average"],
        "total_calls": state["total_calls"],
        "pool": [_public_item(item) for item in state["pool"]],
        "window": state["window"],
        "ranking": ranking(conn, 12),
        "history": history(conn, 15),
    }


def _chosen_after_draw(state, student_id, fallback):
    student = next(
        (item for item in state["students"] if item["id"] == student_id), None
    )
    if student is None:
        return _public_item(fallback)
    average = state.get("_average_raw", state["average"])
    pool_item = next(
        (item for item in state["pool"] if item["id"] == student_id), None
    )
    called = student["called"]
    return {
        "id": student["id"],
        "student_no": student["student_no"],
        "name": student["name"],
        "group_name": student["group_name"],
        "called": called,
        "gap": round(average - called, 2),
        "weight": round(_weight_for(student, average), 3),
        "prob": pool_item["prob"] if pool_item is not None else 0.0,
    }


def perform_rollcall(conn):
    state = _compute(conn)
    if not state["students"]:
        return None
    pool = state["pool"]
    weights = [item["_weight"] for item in pool]
    chosen_raw = random.choices(pool, weights=weights, k=1)[0]
    conn.execute(
        "INSERT INTO call_records (student_id, called_at, note) VALUES (?, ?, '')",
        (chosen_raw["id"], now_text()),
    )
    conn.commit()
    post_state = _compute(conn)
    chosen = _chosen_after_draw(post_state, chosen_raw["id"], chosen_raw)
    return {
        "chosen": chosen,
        "pool": [_public_item(item) for item in post_state["pool"]],
        "average": post_state["average"],
        "total_calls": post_state["total_calls"],
        "window": post_state["window"],
        "ranking": ranking(conn, 12),
        "history": history(conn, 15),
    }
