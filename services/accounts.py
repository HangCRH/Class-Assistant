from werkzeug.security import check_password_hash, generate_password_hash

from services.common import now_text
from services.paging import page_meta
from services.roles import effective_role_perms, get_role


def load_account(conn, account_id):
    return conn.execute(
        "SELECT a.*, r.code AS role_code, r.name AS role_name, r.is_system AS role_is_system "
        "FROM accounts a JOIN roles r ON r.id = a.role_id WHERE a.id = ?",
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
        "SELECT a.id, a.username, a.type, a.role_id, a.display_name, a.subject, "
        "a.active, a.created_at, r.code AS role_code, r.name AS role_name, "
        "r.is_system AS role_is_system "
        "FROM accounts a JOIN roles r ON r.id = a.role_id ORDER BY a.id ASC"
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
        if keyword:
            haystack = (row["username"] + " " + (row["display_name"] or "")).lower()
            if keyword not in haystack:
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


def create_account(conn, actor, username, password, account_type, role_id, display_name, subject):
    username = (username or "").strip()
    display_name = (display_name or "").strip()
    subject = (subject or "").strip()
    if len(username) < 2 or len(username) > 20:
        return False, "用户名长度需为 2 到 20 个字符"
    if len(password or "") < 6:
        return False, "密码至少 6 位"
    if account_type not in ("teacher", "student"):
        return False, "账号类型无效"
    if len(display_name) > 50:
        return False, "显示姓名不能超过 50 个字符"
    if len(subject) > 50:
        return False, "科目不能超过 50 个字符"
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
    conn.execute(
        "INSERT INTO accounts (username, password_hash, type, role_id, display_name, subject, active, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, 1, ?)",
        (
            username,
            generate_password_hash(password),
            account_type,
            role_id,
            display_name,
            subject,
            now_text(),
        ),
    )
    conn.commit()
    return True, "账号已创建"


def update_profile(conn, actor, target, display_name, subject):
    if not can_manage_account(conn, actor, target):
        return False, "不能修改该账号"
    display_name = (display_name or "").strip()
    subject = (subject or "").strip()
    if len(display_name) > 50:
        return False, "显示姓名不能超过 50 个字符"
    if len(subject) > 50:
        return False, "科目不能超过 50 个字符"
    conn.execute(
        "UPDATE accounts SET display_name = ?, subject = ? WHERE id = ?",
        (display_name, subject, target["id"]),
    )
    conn.commit()
    return True, "资料已保存"


def reset_password(conn, actor, target, password):
    if not can_manage_account(conn, actor, target):
        return False, "不能修改该账号"
    if len(password or "") < 6:
        return False, "密码至少 6 位"
    conn.execute(
        "UPDATE accounts SET password_hash = ? WHERE id = ?",
        (generate_password_hash(password), target["id"]),
    )
    conn.commit()
    return True, "密码已重置"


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
        "INSERT INTO accounts (username, password_hash, type, role_id, display_name, subject, active, created_at) "
        "VALUES (?, ?, 'teacher', ?, '', '', 1, ?)",
        (username, generate_password_hash(password), role["id"], now_text()),
    )
    conn.commit()
    return cursor.lastrowid, None
