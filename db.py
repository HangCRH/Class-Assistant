import os
import sqlite3

from flask import current_app, g

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATABASE_PATH = os.path.join(BASE_DIR, "data.db")
SCHEMA_PATH = os.path.join(BASE_DIR, "schema.sql")


def connect(db_path=DATABASE_PATH):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def get_db():
    if "db" not in g:
        conn = connect(current_app.config.get("DATABASE", DATABASE_PATH))
        g.db = conn
    return g.db


def close_db(exc=None):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def init_app(app):
    app.teardown_appcontext(close_db)


def _ensure_column(conn, table, column, definition):
    columns = {
        row[1]
        for row in conn.execute("PRAGMA table_info(%s)" % table).fetchall()
    }
    if column not in columns:
        conn.execute(
            "ALTER TABLE %s ADD COLUMN %s %s" % (table, column, definition)
        )


def _migrate_submissions_status(conn):
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'submissions'"
    ).fetchone()
    if row is None or "'exempt'" in (row["sql"] or ""):
        return
    conn.commit()
    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        conn.execute("DROP TABLE IF EXISTS submissions_migrated")
        conn.execute(
            "CREATE TABLE submissions_migrated ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "assignment_id INTEGER NOT NULL REFERENCES assignments(id) ON DELETE CASCADE, "
            "student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE, "
            "status TEXT NOT NULL CHECK (status IN ('submitted', 'late', 'missing', 'exempt')), "
            "UNIQUE (assignment_id, student_id))"
        )
        conn.execute(
            "INSERT INTO submissions_migrated (id, assignment_id, student_id, status) "
            "SELECT id, assignment_id, student_id, status FROM submissions"
        )
        conn.execute("DROP TABLE submissions")
        conn.execute("ALTER TABLE submissions_migrated RENAME TO submissions")
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_submissions_student ON submissions(student_id)"
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.execute("PRAGMA foreign_keys = ON")


def _table_exists(conn, table):
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table,),
    ).fetchone()
    return row is not None


def _table_columns(conn, table):
    return {
        row[1]
        for row in conn.execute("PRAGMA table_info(%s)" % table).fetchall()
    }


def _rename_legacy_grades_tables(conn):
    if not _table_exists(conn, "exams"):
        return False
    columns = _table_columns(conn, "exams")
    if "weight" not in columns or "exam_date" in columns:
        return False
    conn.commit()
    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        conn.execute("ALTER TABLE exams RENAME TO exams_legacy")
        if _table_exists(conn, "scores"):
            conn.execute("ALTER TABLE scores RENAME TO scores_legacy")
        if _table_exists(conn, "grade_levels"):
            level_columns = _table_columns(conn, "grade_levels")
            if "subject_id" not in level_columns:
                conn.execute("ALTER TABLE grade_levels RENAME TO grade_levels_legacy")
        conn.commit()
        return True
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.execute("PRAGMA foreign_keys = ON")


def _ensure_subject(conn, name, cache):
    name = (name or "").strip() or "未分科"
    if name in cache:
        return cache[name]
    row = conn.execute("SELECT id FROM subjects WHERE name = ?", (name,)).fetchone()
    if row is None:
        max_order = conn.execute(
            "SELECT COALESCE(MAX(sort_order), 0) AS mx FROM subjects"
        ).fetchone()["mx"]
        cursor = conn.execute(
            "INSERT INTO subjects (name, sort_order, created_at) VALUES (?, ?, ?)",
            (name, int(max_order) + 1, ""),
        )
        subject_id = cursor.lastrowid
    else:
        subject_id = row["id"]
    cache[name] = subject_id
    return subject_id


def _import_legacy_grades(conn):
    if not _table_exists(conn, "exams_legacy"):
        return
    cache = {}
    for row in conn.execute(
        "SELECT name, subject FROM exams_legacy ORDER BY id ASC"
    ).fetchall():
        _ensure_subject(conn, row["subject"] or "未分科", cache)
    for row in conn.execute(
        "SELECT DISTINCT subject FROM accounts WHERE subject != ''"
    ).fetchall():
        _ensure_subject(conn, row["subject"], cache)
    legacy_columns = _table_columns(conn, "exams_legacy")
    select_parts = [
        "id",
        "name",
        "COALESCE(weight, 0)" if "weight" in legacy_columns else "0",
        "subject" if "subject" in legacy_columns else "''",
        "COALESCE(min_score, 0)" if "min_score" in legacy_columns else "0",
        "COALESCE(max_score, 100)" if "max_score" in legacy_columns else "100",
        "COALESCE(bonus_max, 0)" if "bonus_max" in legacy_columns else "0",
    ]
    exam_rows = conn.execute(
        "SELECT " + ", ".join(select_parts) + " FROM exams_legacy ORDER BY id ASC"
    ).fetchall()
    for order, row in enumerate(exam_rows, start=1):
        subject_name = row[3] or "未分科"
        subject_id = _ensure_subject(conn, subject_name, cache)
        conn.execute(
            "INSERT OR IGNORE INTO grade_items "
            "(id, subject_id, exam_id, parent_id, name, tag, weight, "
            "min_score, max_score, bonus_max, include_in_total, sort_order, created_at) "
            "VALUES (?, ?, NULL, NULL, ?, '', ?, ?, ?, ?, 1, ?, '')",
            (
                row[0],
                subject_id,
                row[1],
                row[2],
                row[4],
                row[5],
                row[6],
                order,
            ),
        )
    if _table_exists(conn, "scores_legacy"):
        score_columns = _table_columns(conn, "scores_legacy")
        absent_expr = "COALESCE(absent, 0)" if "absent" in score_columns else "0"
        bonus_expr = "COALESCE(bonus, 0)" if "bonus" in score_columns else "0"
        for row in conn.execute(
            "SELECT exam_id, student_id, score, " + absent_expr + ", " + bonus_expr
            + " FROM scores_legacy"
        ).fetchall():
            exam_id, student_id, score, absent, bonus = row
            exists = conn.execute(
                "SELECT 1 FROM grade_items WHERE id = ?", (exam_id,)
            ).fetchone()
            if exists is None:
                continue
            if absent:
                status = "absent"
                score = None
                bonus = 0
            elif score is not None:
                status = "normal"
            else:
                status = "unset"
            conn.execute(
                "INSERT OR IGNORE INTO grade_entries "
                "(grade_item_id, student_id, score, bonus, status, note, updated_at) "
                "VALUES (?, ?, ?, ?, ?, '', '')",
                (exam_id, student_id, score, bonus, status),
            )
    if _table_exists(conn, "grade_levels_legacy"):
        for row in conn.execute(
            "SELECT id, name, min_score FROM grade_levels_legacy ORDER BY id ASC"
        ).fetchall():
            conn.execute(
                "INSERT OR IGNORE INTO grade_levels (id, subject_id, name, min_score) "
                "VALUES (?, NULL, ?, ?)",
                (row[0], row[1], row[2]),
            )
    conn.execute("DROP TABLE IF EXISTS scores_legacy")
    conn.execute("DROP TABLE IF EXISTS exams_legacy")
    conn.execute("DROP TABLE IF EXISTS grade_levels_legacy")
    conn.commit()


def _migrate_grade_levels(conn):
    if not _table_exists(conn, "grade_levels"):
        return
    if "subject_id" in _table_columns(conn, "grade_levels"):
        return
    conn.commit()
    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        conn.execute("ALTER TABLE grade_levels RENAME TO grade_levels_legacy")
        conn.execute(
            "CREATE TABLE grade_levels ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "subject_id INTEGER REFERENCES subjects(id) ON DELETE CASCADE, "
            "name TEXT NOT NULL, min_score REAL NOT NULL)"
        )
        conn.execute(
            "INSERT INTO grade_levels (id, subject_id, name, min_score) "
            "SELECT id, NULL, name, min_score FROM grade_levels_legacy"
        )
        conn.execute("DROP TABLE grade_levels_legacy")
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.execute("PRAGMA foreign_keys = ON")


def _ensure_subjects_from_accounts(conn):
    if conn.execute("SELECT COUNT(*) AS cnt FROM subjects").fetchone()["cnt"] > 0:
        return
    rows = conn.execute(
        "SELECT DISTINCT subject FROM accounts WHERE subject != '' AND type = 'teacher'"
    ).fetchall()
    for index, row in enumerate(rows, start=1):
        conn.execute(
            "INSERT OR IGNORE INTO subjects (name, sort_order, created_at) VALUES (?, ?, '')",
            (row["subject"], index),
        )


def apply_schema(conn):
    legacy_grades = _rename_legacy_grades_tables(conn)
    with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
        conn.executescript(f.read())
    if legacy_grades:
        _import_legacy_grades(conn)
    _ensure_column(conn, "assignments", "subject", "TEXT NOT NULL DEFAULT ''")
    _ensure_column(conn, "accounts", "display_name", "TEXT NOT NULL DEFAULT ''")
    _migrate_submissions_status(conn)
    _migrate_grade_levels(conn)
    _ensure_subjects_from_accounts(conn)
    conn.commit()
