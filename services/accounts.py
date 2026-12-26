import sqlite3

from werkzeug.security import check_password_hash, generate_password_hash

from services.common import now_text
from services.paging import page_meta
from services.roles import effective_role_perms, get_role


def load_account(conn, account_id):
    return conn.execute(
        "SELECT a.id, a.username, a.password_hash, a.display_name, a.type, a.role_id, "
        "a.subject, a.student_id, a.active, a.created_at, "
        "r.code AS role_code, r.name AS role_name, r.is_system AS role_is_system, "
        "COALESCE(NULLIF(TRIM(a.display_name), ''), "
        "CASE WHEN a.type = 'student' THEN s.name END, a.username) AS shown_name "
        "FROM accounts a JOIN roles r ON r.id = a.role_id "
        "LEFT JOIN students s ON s.id = a.student_id WHERE a.id = ?",
        (account_id,),
    ).fetchone()


def get_account(conn, account_id):
    return conn.execute(
        "SELECT * FROM accounts WHERE id = ?", (account_id,)
    ).fetchone()


def authenticate(conn, username, password):
    account = conn.execute(
        "SELECT * FROM accounts WHERE username = ?", (username,)
    ).fetchone()
    if account is None or not check_password_hash(account["password_hash"], password):
        return None, "用户名或密码错误"
    if not account["active"]:
        return None, "账号已停用"
    return account, None


def count_accounts(conn):
    return conn.execute("SELECT COUNT(*) AS cnt FROM accounts").fetchone()["cnt"]


def count_active_super_admins(conn):
    return conn.execute(
        "SELECT COUNT(*) AS cnt FROM accounts a JOIN roles r ON r.id = a.role_id "
        "WHERE r.code = 'super_admin' AND a.active = 1"
    ).fetchone()["cnt"]


def is_last_active_super_admin(conn, target):
    if target["role_code"] != "super_admin" or not target["active"]:
        return False
    return count_active_super_admins(conn) <= 1


def can_manage_account(conn, actor, target):
    if actor["is_super_admin"]:
        return True
    if target["role_code"] == "super_admin":
        return False
    role = get_role(conn, target["role_id"])
    if role is None:
        return False
    return effective_role_perms(conn, role) <= actor["perms"]


def assignable_roles(conn, actor, account_type="teacher"):
    roles = conn.execute(
        "SELECT * FROM roles ORDER BY is_system DESC, id ASC"
    ).fetchall()
    perms_cache = {}
    result = []
    for role in roles:
        if account_type == "student" and role["code"] != "user":
            continue
        if not actor["is_super_admin"]:
            if role["code"] == "super_admin":
                continue
            if role["id"] not in perms_cache:
                perms_cache[role["id"]] = effective_role_perms(conn, role)
            if not (perms_cache[role["id"]] <= actor["perms"]):
                continue
        result.append(dict(role))
    return result


def list_visible_accounts(conn, actor, filters=None):
    filters = filters or {}
    rows = conn.execute(
        "SELECT a.id, a.username, a.display_name, a.type, a.role_id, a.subject, "
        "a.student_id, a.active, a.created_at, r.code AS role_code, "
        "r.name AS role_name, r.is_system AS role_is_system, "
        "COALESCE(NULLIF(TRIM(a.display_name), ''), "
        "CASE WHEN a.type = 'student' THEN s.name END, a.username) AS shown_name "
        "FROM accounts a JOIN roles r ON r.id = a.role_id "
        "LEFT JOIN students s ON s.id = a.student_id ORDER BY a.id ASC"
    ).fetchall()
    role_rows = conn.execute("SELECT * FROM roles").fetchall()
    role_by_id = {role["id"]: role for role in role_rows}
    perms_cache = {}

    type_filter = (filters.get("type") or "").strip()
    active_filter = (filters.get("active") or "").strip()
    keyword = (filters.get("q") or "").strip().lower()

    result = []
    for row in rows:
        role = role_by_id.get(row["role_id"])
        if role is None:
            continue
        if not actor["is_super_admin"]:
            if row["role_code"] == "super_admin":
                continue
            if role["id"] not in perms_cache:
                perms_cache[role["id"]] = effective_role_perms(conn, role)
            if not (perms_cache[role["id"]] <= actor["perms"]):
                continue
        if type_filter and row["type"] != type_filter:
            continue
        if active_filter in ("0", "1") and str(row["active"]) != active_filter:
            continue
        if keyword and keyword not in row["username"].lower():
            continue
        item = dict(row)
        item["is_self"] = row["id"] == actor["id"]
        result.append(item)
    return result


def paginate_items(items, page, page_size):
    meta = page_meta(len(items), page, page_size)
    start = meta["offset"]
    return items[start:start + page_size], meta


def _role_assignable(conn, actor, role, account_type):
    if role is None:
        return False, "角色不存在"
    if account_type == "student" and role["code"] != "user":
        return False, "学生账号只能分配普通用户角色"
    if not actor["is_super_admin"]:
        if role["code"] == "super_admin":
            return False, "不能分配超级管理员角色"
        if not (effective_role_perms(conn, role) <= actor["perms"]):
            return False, "不能分配权限高于自己的角色"
    return True, None


def list_linkable_students(conn, exclude_account_id=None):
    rows = conn.execute(
        "SELECT s.id, s.student_no, s.name, s.group_name "
        "FROM students s WHERE s.active = 1 AND NOT EXISTS ("
        "SELECT 1 FROM accounts a WHERE a.student_id = s.id AND a.id != ?"
        ") ORDER BY s.student_no ASC, s.id ASC",
        (exclude_account_id or 0,),
    ).fetchall()
    return [dict(row) for row in rows]


def _ensure_subject_row(conn, subject):
    subject = (subject or "").strip()
    if not subject:
        return
    if conn.execute("SELECT 1 FROM subjects WHERE name = ?", (subject,)).fetchone():
        return
    max_order = conn.execute(
        "SELECT COALESCE(MAX(sort_order), 0) AS mx FROM subjects"
    ).fetchone()["mx"]
    conn.execute(
        "INSERT INTO subjects (name, sort_order, created_at) VALUES (?, ?, ?)",
        (subject, int(max_order) + 1, now_text()),
    )


def _account_integrity_message(exc, default):
    detail = str(exc).lower()
    if "username" in detail:
        return "用户名已存在"
    if "student_id" in detail:
        return "该学生已关联其他学生账号"
    return default


def _validate_student_link(conn, student_id, exclude_account_id=None):
    try:
        student_id = int(student_id)
    except (TypeError, ValueError):
        return None, "请选择要关联的学生"
    student = conn.execute(
        "SELECT id, student_no, name, group_name, active FROM students WHERE id = ?",
        (student_id,),
    ).fetchone()
    if student is None or not student["active"]:
        return None, "关联的学生不存在或已移出"
    linked = conn.execute(
        "SELECT 1 FROM accounts WHERE student_id = ? AND id != ?",
        (student_id, exclude_account_id or 0),
    ).fetchone()
    if linked is not None:
        return None, "该学生已关联其他学生账号"
    return student, None


def create_account(
    conn,
    actor,
    username,
    password,
    account_type,
    role_id,
    subject,
    student_id=None,
    display_name="",
    confirm_password=None,
):
    username = (username or "").strip()
    subject = (subject or "").strip()
    display_name = (display_name or "").strip()
    if len(username) < 2 or len(username) > 20:
        return False, "用户名长度需为 2 到 20 个字符"
    if len(password or "") < 6:
        return False, "密码至少 6 位"
    if confirm_password is not None and (password or "") != (confirm_password or ""):
        return False, "两次输入的密码不一致"
    if account_type not in ("teacher", "student"):
        return False, "账号类型无效"
    if len(subject) > 50:
        return False, "科目不能超过 50 个字符"
    if len(display_name) > 50:
        return False, "姓名不能超过 50 个字符"
    if conn.execute(
        "SELECT 1 FROM accounts WHERE username = ?", (username,)
    ).fetchone():
        return False, "用户名已存在"
    try:
        role_id = int(role_id)
    except (TypeError, ValueError):
        return False, "请选择角色"
    role = get_role(conn, role_id)
    allowed, message = _role_assignable(conn, actor, role, account_type)
    if not allowed:
        return False, message

    linked_student_id = None
    if account_type == "student":
        student, error = _validate_student_link(conn, student_id)
        if error:
            return False, error
        linked_student_id = student["id"]
        subject = ""

    try:
        if account_type == "teacher":
            _ensure_subject_row(conn, subject)
        conn.execute(
            "INSERT INTO accounts "
            "(username, password_hash, display_name, type, role_id, subject, student_id, active, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?)",
            (
                username,
                generate_password_hash(password),
                display_name,
                account_type,
                role_id,
                subject,
                linked_student_id,
                now_text(),
            ),
        )
    except sqlite3.IntegrityError as exc:
        conn.rollback()
        return False, _account_integrity_message(exc, "账号数据无效")
    conn.commit()
    return True, "账号已创建"


def update_profile(
    conn,
    actor,
    target,
    subject,
    student_id=None,
    update_student_link=False,
    display_name=None,
):
    if not can_manage_account(conn, actor, target):
        return False, "不能修改该账号"
    subject = (subject or "").strip()
    if len(subject) > 50:
        return False, "科目不能超过 50 个字符"
    if display_name is None:
        new_display_name = (target["display_name"] or "").strip()
    else:
        new_display_name = display_name.strip()
        if len(new_display_name) > 50:
            return False, "姓名不能超过 50 个字符"
    new_student_id = target["student_id"]
    if target["type"] == "student":
        subject = ""
        if update_student_link:
            student, error = _validate_student_link(
                conn, student_id, exclude_account_id=target["id"]
            )
            if error:
                return False, error
            new_student_id = student["id"]
    else:
        new_student_id = None
    try:
        if target["type"] == "teacher":
            _ensure_subject_row(conn, subject)
        conn.execute(
            "UPDATE accounts SET display_name = ?, subject = ?, student_id = ? WHERE id = ?",
            (new_display_name, subject, new_student_id, target["id"]),
        )
    except sqlite3.IntegrityError as exc:
        conn.rollback()
        return False, _account_integrity_message(exc, "账号资料无效")
    conn.commit()
    return True, "资料已保存"


def reset_password(conn, actor, target, password, confirm_password=None):
    if not can_manage_account(conn, actor, target):
        return False, "不能修改该账号"
    if len(password or "") < 6:
        return False, "密码至少 6 位"
    if confirm_password is not None and (password or "") != (confirm_password or ""):
        return False, "两次输入的新密码不一致"
    conn.execute(
        "UPDATE accounts SET password_hash = ? WHERE id = ?",
        (generate_password_hash(password), target["id"]),
    )
    conn.execute("DELETE FROM user_sessions WHERE account_id = ?", (target["id"],))
    conn.commit()
    return True, "密码已重置，该账号的所有登录设备已退出"


def update_display_name(conn, account_id, display_name):
    display_name = (display_name or "").strip()
    if len(display_name) > 50:
        return False, "姓名不能超过 50 个字符"
    conn.execute(
        "UPDATE accounts SET display_name = ? WHERE id = ?",
        (display_name, account_id),
    )
    conn.commit()
    return True, "姓名已保存"


def change_password(conn, account_id, current_password, new_password, confirm_password):
    account = conn.execute(
        "SELECT id, password_hash FROM accounts WHERE id = ?", (account_id,)
    ).fetchone()
    if account is None:
        return False, "账号不存在"
    if not check_password_hash(account["password_hash"], current_password or ""):
        return False, "当前密码不正确"
    if len(new_password or "") < 6:
        return False, "新密码至少 6 位"
    if (new_password or "") != (confirm_password or ""):
        return False, "两次输入的新密码不一致"
    conn.execute(
        "UPDATE accounts SET password_hash = ? WHERE id = ?",
        (generate_password_hash(new_password), account_id),
    )
    conn.execute("DELETE FROM user_sessions WHERE account_id = ?", (account_id,))
    conn.commit()
    return True, "密码已修改，请重新登录"


def toggle_account(conn, actor, target):
    if not can_manage_account(conn, actor, target):
        return False, "不能操作该账号"
    if target["id"] == actor["id"]:
        return False, "不能停用当前登录的账号"
    new_active = 0 if target["active"] else 1
    if new_active == 0 and is_last_active_super_admin(conn, target):
        return False, "至少保留一个启用的超级管理员"
    conn.execute(
        "UPDATE accounts SET active = ? WHERE id = ?",
        (new_active, target["id"]),
    )
    if new_active == 0:
        conn.execute("DELETE FROM user_sessions WHERE account_id = ?", (target["id"],))
    conn.commit()
    return True, "账号已停用" if new_active == 0 else "账号已启用"


def change_account_role(conn, actor, target, new_role_id):
    if not can_manage_account(conn, actor, target):
        return False, "不能操作该账号"
    if target["id"] == actor["id"]:
        return False, "不能修改自己的角色"
    try:
        new_role_id = int(new_role_id)
    except (TypeError, ValueError):
        return False, "请选择角色"
    role = get_role(conn, new_role_id)
    allowed, message = _role_assignable(conn, actor, role, target["type"])
    if not allowed:
        return False, message
    if (
        target["active"]
        and target["role_code"] == "super_admin"
        and role["code"] != "super_admin"
        and is_last_active_super_admin(conn, target)
    ):
        return False, "至少保留一个启用的超级管理员"
    conn.execute(
        "UPDATE accounts SET role_id = ? WHERE id = ?",
        (new_role_id, target["id"]),
    )
    conn.commit()
    return True, "角色已调整"


def create_first_admin(conn, username, password, confirm):
    if count_accounts(conn) > 0:
        return None, "系统已完成初始化"
    username = (username or "").strip()
    if len(username) < 2 or len(username) > 20:
        return None, "用户名长度需为 2 到 20 个字符"
    if len(password or "") < 6:
        return None, "密码至少 6 位"
    if password != confirm:
        return None, "两次输入的密码不一致"
    if conn.execute(
        "SELECT 1 FROM accounts WHERE username = ?", (username,)
    ).fetchone():
        return None, "用户名已存在"
    role = conn.execute(
        "SELECT * FROM roles WHERE code = 'super_admin'"
    ).fetchone()
    if role is None:
        return None, "系统角色未初始化，请重新启动应用"
    cursor = conn.execute(
        "INSERT INTO accounts (username, password_hash, type, role_id, subject, active, created_at) "
        "VALUES (?, ?, 'teacher', ?, '', 1, ?)",
        (username, generate_password_hash(password), role["id"], now_text()),
    )
    conn.commit()
    return cursor.lastrowid, None
