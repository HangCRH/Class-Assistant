import argparse
import os
import random
import sys
from datetime import datetime, timedelta

from werkzeug.security import generate_password_hash

import db
from services.common import now_text
from services.permissions import (
    PERMISSION_CATALOG,
    SYSTEM_ROLE_DEFAULTS,
    expand_perms,
    load_implications,
)

SYSTEM_ROLES = [
    ("super_admin", "超级管理员", "系统内置角色，拥有全部权限"),
    ("admin", "管理员", "系统内置角色，默认拥有全部教学业务权限"),
    ("user", "普通用户", "系统内置角色，仅拥有基线只读权限"),
]

DEFAULT_PERMISSION_IMPLICATIONS = (
    ("rollcall.use", "rollcall.view"),
    ("homework.manage", "homework.view"),
    ("homework.record", "homework.view"),
    ("homework.export", "homework.view"),
    ("grades.manage", "grades.view"),
    ("grades.record", "grades.view"),
    ("grades.exam.manage", "grades.view"),
    ("class.edit", "class.view"),
    ("account.create", "account.view"),
    ("account.edit", "account.view"),
    ("account.assign_role", "account.view"),
    ("role.create", "role.view"),
    ("role.edit", "role.view"),
    ("role.grant", "role.view"),
    ("role.delete", "role.view"),
    ("settings.edit", "settings.view"),
)

DEFAULT_GRADE_LEVELS = (
    ("优秀", 90.0),
    ("良好", 80.0),
    ("及格", 60.0),
    ("不及格", 0.0),
)

SURNAMES = [
    "赵", "钱", "孙", "李", "周", "吴", "郑", "王", "冯", "陈",
    "褚", "卫", "蒋", "沈", "韩", "杨", "朱", "秦", "尤", "许",
]
GIVEN_CHARS = [
    "思", "远", "雨", "桐", "嘉", "怡", "梓", "萱", "浩", "然",
    "欣", "怡", "宇", "航", "诗", "涵", "明", "轩", "可", "欣",
    "子", "涵", "俊", "杰", "静", "雅", "文", "博", "一", "诺",
]
GROUPS = ["第一组", "第二组", "第三组", "第四组", "第五组"]


def init_system_data(conn):
    catalog_keys = [item["key"] for item in PERMISSION_CATALOG]
    existing_keys = {
        row["key"]
        for row in conn.execute("SELECT key FROM permissions").fetchall()
    }
    is_fresh = not existing_keys
    new_keys = set(catalog_keys) - existing_keys
    placeholders = ",".join("?" for _ in catalog_keys)
    conn.execute(
        "DELETE FROM permissions WHERE key NOT IN (" + placeholders + ")",
        catalog_keys,
    )
    for item in PERMISSION_CATALOG:
        conn.execute(
            "INSERT INTO permissions (key, name, group_name, description) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(key) DO UPDATE SET name = excluded.name, "
            "group_name = excluded.group_name, description = excluded.description",
            (item["key"], item["name"], item["group_name"], item["description"]),
        )
    implication_count = conn.execute(
        "SELECT COUNT(*) AS cnt FROM permission_implications"
    ).fetchone()["cnt"]
    for permission_key, implied_key in DEFAULT_PERMISSION_IMPLICATIONS:
        if is_fresh or implication_count == 0 or permission_key in new_keys:
            conn.execute(
                "INSERT OR IGNORE INTO permission_implications (permission_key, implied_key) VALUES (?, ?)",
                (permission_key, implied_key),
            )
    implications = load_implications(conn)
    for code, name, description in SYSTEM_ROLES:
        existing = conn.execute(
            "SELECT id FROM roles WHERE code = ?", (code,)
        ).fetchone()
        defaults = SYSTEM_ROLE_DEFAULTS.get(code) or []
        if existing is not None:
            if code == "admin" and new_keys:
                for key in sorted(expand_perms(defaults, implications)):
                    if key in new_keys:
                        conn.execute(
                            "INSERT OR IGNORE INTO role_permissions (role_id, permission_key) VALUES (?, ?)",
                            (existing["id"], key),
                        )
            continue
        cursor = conn.execute(
            "INSERT INTO roles (code, name, description, is_system, created_at) VALUES (?, ?, ?, 1, ?)",
            (code, name, description, now_text()),
        )
        role_id = cursor.lastrowid
        for key in sorted(expand_perms(defaults, implications)):
            conn.execute(
                "INSERT INTO role_permissions (role_id, permission_key) VALUES (?, ?)",
                (role_id, key),
            )
    if conn.execute("SELECT COUNT(*) AS cnt FROM grade_levels").fetchone()["cnt"] == 0:
        for name, min_score in DEFAULT_GRADE_LEVELS:
            conn.execute(
                "INSERT OR IGNORE INTO grade_levels (name, min_score) VALUES (?, ?)",
                (name, min_score),
            )
    conn.commit()


def _generate_names(rng, count):
    names = []
    seen = set()
    while len(names) < count:
        name = rng.choice(SURNAMES) + "".join(rng.choice(GIVEN_CHARS) for _ in range(2))
        if name not in seen:
            seen.add(name)
            names.append(name)
    return names


def seed_demo(conn):
    rng = random.Random(20261220)
    today = datetime.now().date()

    names = _generate_names(rng, 40)
    for index, name in enumerate(names, start=1):
        group_name = GROUPS[(index - 1) // 8]
        weight_mult = 1.5 if index in (5, 18, 33) else 1.0
        conn.execute(
            "INSERT INTO students (student_no, name, group_name, weight_mult, active) VALUES (?, ?, ?, ?, 1)",
            (str(24000 + index), name, group_name, weight_mult),
        )

    roles = {
        row["code"]: row["id"]
        for row in conn.execute("SELECT id, code FROM roles").fetchall()
    }
    demo_accounts = [
        ("admin", "admin123", "teacher", "super_admin", "信息技术"),
        ("teacher", "teacher123", "teacher", "admin", "数学"),
        ("visitor", "visitor123", "teacher", "user", ""),
    ]
    for username, password, account_type, role_code, subject in demo_accounts:
        conn.execute(
            "INSERT INTO accounts (username, password_hash, type, role_id, subject, active, created_at) "
            "VALUES (?, ?, ?, ?, ?, 1, ?)",
            (
                username,
                generate_password_hash(password),
                account_type,
                roles[role_code],
                subject,
                now_text(),
            ),
        )

    settings_values = {
        "class_name": "示例班级 1 班",
        "class_term": "2026-2027 学年第一学期",
        "class_school": "示例中学",
        "class_note": "演示数据，仅供功能展示",
    }
    for key, value in settings_values.items():
        conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )

    subject_ids = {}
    for order, subject_name in enumerate(["信息技术", "数学", "语文"], start=1):
        cursor = conn.execute(
            "INSERT INTO subjects (name, sort_order, created_at) VALUES (?, ?, ?)",
            (subject_name, order, now_text()),
        )
        subject_ids[subject_name] = cursor.lastrowid

    exam_cursor = conn.execute(
        "INSERT INTO exams (name, exam_date, description, status, created_by, created_at, published_at) "
        "VALUES ('期中考试', ?, '示例大考：信息技术与语文共用同一考试事件', 'published', 1, ?, ?)",
        (
            (today - timedelta(days=20)).isoformat(),
            now_text(),
            now_text(),
        ),
    )
    big_exam_id = exam_cursor.lastrowid
    big_exam_specs = [
        ("信息技术", 0.3, 0),
        ("语文", 0.6, 0),
    ]
    item_ids = []
    for subject_name, weight, bonus_max in big_exam_specs:
        subject_id = subject_ids[subject_name]
        conn.execute(
            "INSERT INTO exam_subjects "
            "(exam_id, subject_id, weight, min_score, max_score, bonus_max) "
            "VALUES (?, ?, ?, 0, 100, ?)",
            (big_exam_id, subject_id, weight, bonus_max),
        )
        cursor = conn.execute(
            "INSERT INTO grade_items "
            "(subject_id, exam_id, parent_id, name, tag, weight, min_score, max_score, "
            "bonus_max, include_in_total, sort_order, created_at) "
            "VALUES (?, ?, NULL, '期中考试', '', ?, 0, 100, ?, 1, 1, ?)",
            (subject_id, big_exam_id, weight, bonus_max, now_text()),
        )
        item_ids.append(cursor.lastrowid)

    extra_items = [
        ("信息技术", "平时成绩", "平时", 0.3, 0),
        ("信息技术", "期末考试", "考试", 0.4, 0),
        ("语文", "平时作业", "平时", 0.4, 0),
    ]
    for subject_name, name, tag, weight, bonus_max in extra_items:
        cursor = conn.execute(
            "INSERT INTO grade_items "
            "(subject_id, exam_id, parent_id, name, tag, weight, min_score, max_score, "
            "bonus_max, include_in_total, sort_order, created_at) "
            "VALUES (?, NULL, NULL, ?, ?, ?, 0, 100, ?, 1, 2, ?)",
            (
                subject_ids[subject_name],
                name,
                tag,
                weight,
                bonus_max,
                now_text(),
            ),
        )
        item_ids.append(cursor.lastrowid)

    student_rows = conn.execute(
        "SELECT id FROM students ORDER BY id ASC"
    ).fetchall()
    student_ids = [row["id"] for row in student_rows]

    for student_id in student_ids:
        for item_id in item_ids:
            roll = rng.random()
            if roll < 0.06:
                continue
            if roll < 0.09:
                conn.execute(
                    "INSERT INTO grade_entries "
                    "(grade_item_id, student_id, score, bonus, status, note, updated_at) "
                    "VALUES (?, ?, NULL, 0, 'absent', '', ?)",
                    (item_id, student_id, now_text()),
                )
                continue
            score = round(rng.uniform(48, 99), 1)
            conn.execute(
                "INSERT INTO grade_entries "
                "(grade_item_id, student_id, score, bonus, status, note, updated_at) "
                "VALUES (?, ?, ?, 0, 'normal', '', ?)",
                (item_id, student_id, score, now_text()),
            )

    assignments = [
        ("作业一：变量与输入", (today - timedelta(days=12)).isoformat(), "练习变量的定义与基本输入输出。", "信息技术"),
        ("作业二：条件与循环", (today - timedelta(days=8)).isoformat(), "完成分支与循环结构的练习。", "信息技术"),
        ("作业三：列表与字典", (today - timedelta(days=4)).isoformat(), "整理一组数据并统计频次。", "信息技术"),
        ("作业四：函数与模块", (today + timedelta(days=2)).isoformat(), "把作业三拆分为函数并封装成模块。", "信息技术"),
        ("作业五：文件读写", (today + timedelta(days=6)).isoformat(), "读取本地文件并输出处理结果。", "信息技术"),
    ]
    assignment_ids = []
    for title, due_date, description, subject in assignments:
        cursor = conn.execute(
            "INSERT INTO assignments (title, due_date, description, subject) VALUES (?, ?, ?, ?)",
            (title, due_date, description, subject),
        )
        assignment_ids.append(cursor.lastrowid)

    latest_two = assignment_ids[-2:]
    for student_index, student_id in enumerate(student_ids):
        for assignment_index, assignment_id in enumerate(assignment_ids):
            if student_index < 4 and assignment_id in latest_two:
                continue
            if student_index == 0 and assignment_index == len(assignment_ids) - 3:
                continue
            roll = rng.random()
            if roll < 0.72:
                status = "submitted"
            elif roll < 0.82:
                status = "late"
            else:
                continue
            conn.execute(
                "INSERT INTO submissions (assignment_id, student_id, status) VALUES (?, ?, ?)",
                (assignment_id, student_id, status),
            )

    for _ in range(80):
        student_id = rng.choice(student_ids)
        days_ago = rng.randint(0, 13)
        minutes = rng.randint(0, 600)
        called_at = datetime.now() - timedelta(days=days_ago, minutes=minutes)
        conn.execute(
            "INSERT INTO call_records (student_id, called_at, note) VALUES (?, ?, '')",
            (student_id, called_at.strftime("%Y-%m-%d %H:%M:%S")),
        )

    conn.commit()


def create_demo_database(db_path, overwrite=False):
    if os.path.exists(db_path):
        if not overwrite:
            raise FileExistsError(db_path)
        os.remove(db_path)
    directory = os.path.dirname(os.path.abspath(db_path))
    if directory and not os.path.isdir(directory):
        os.makedirs(directory, exist_ok=True)
    conn = db.connect(db_path)
    try:
        db.apply_schema(conn)
        init_system_data(conn)
        seed_demo(conn)
    finally:
        conn.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description="生成 ClassMate 演示数据库（开发与演示用途）")
    parser.add_argument(
        "--demo",
        action="store_true",
        help="生成带演示账号和演示数据的数据库",
    )
    parser.add_argument(
        "--database",
        default=os.path.join(db.BASE_DIR, "demo.db"),
        help="目标数据库文件路径，默认 demo.db（不会修改正式 data.db）",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="目标数据库已存在时覆盖",
    )
    args = parser.parse_args(argv)
    if not args.demo:
        parser.print_help()
        print("\n提示：正常运行项目不需要执行本脚本；首次启动后访问 /setup 创建管理员即可。")
        return 1
    target = os.path.abspath(args.database)
    if os.path.exists(target) and not args.force:
        print("目标数据库已存在：%s" % target)
        print("如需覆盖请追加 --force。本脚本不会修改默认的 data.db。")
        return 1
    create_demo_database(target, overwrite=args.force)
    print("演示数据库已生成：%s" % target)
    print("使用方式：python app.py --database %s" % target)
    print("演示账号：")
    print("  super_admin  admin / admin123")
    print("  admin        teacher / teacher123")
    print("  user         visitor / visitor123")
    return 0


if __name__ == "__main__":
    sys.exit(main())
