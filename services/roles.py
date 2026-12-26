from services.common import now_text
from services.permissions import (
    PERMISSION_KEYS,
    SYSTEM_ROLE_DEFAULTS,
    expand_perms,
    load_implications,
)


def get_role(conn, role_id):
    return conn.execute("SELECT * FROM roles WHERE id = ?", (role_id,)).fetchone()


def get_role_by_code(conn, code):
    return conn.execute("SELECT * FROM roles WHERE code = ?", (code,)).fetchone()


def effective_role_perms(conn, role):
    if role["code"] == "super_admin":
        return set(PERMISSION_KEYS)
    rows = conn.execute(
        "SELECT permission_key FROM role_permissions WHERE role_id = ?",
        (role["id"],),
    ).fetchall()
    return expand_perms(
        [row["permission_key"] for row in rows],
        load_implications(conn),
    )


def can_manage_role(conn, actor, role):
    if actor["is_super_admin"]:
        return True
    if role["code"] == "super_admin":
        return False
    return effective_role_perms(conn, role) <= actor["perms"]


def can_grant_role(conn, actor, role):
    if role["code"] == "super_admin":
        return False
    if actor["is_super_admin"]:
        return True
    if role["id"] == actor["role_id"]:
        return False
    if role["is_system"]:
        return False
    return effective_role_perms(conn, role) <= actor["perms"]


def can_edit_role_meta(conn, actor, role):
    return can_manage_role(conn, actor, role)


def list_visible_roles(conn, actor, filter_key="all"):
    roles = conn.execute(
        "SELECT * FROM roles ORDER BY is_system DESC, id ASC"
    ).fetchall()
    account_counts = {}
    for row in conn.execute(
        "SELECT role_id, COUNT(*) AS cnt FROM accounts GROUP BY role_id"
    ).fetchall():
        account_counts[row["role_id"]] = row["cnt"]

    perms_cache = {}
    result = []
    for role in roles:
        if role["id"] not in perms_cache:
            perms_cache[role["id"]] = effective_role_perms(conn, role)
        perms = perms_cache[role["id"]]

        if not actor["is_super_admin"]:
            if role["code"] == "super_admin":
                continue
            if not (perms <= actor["perms"]):
                continue
        if filter_key == "system" and not role["is_system"]:
            continue
        if filter_key == "custom" and role["is_system"]:
            continue

        is_super = role["code"] == "super_admin"
        item = dict(role)
        item["is_super_admin_role"] = is_super
        item["perm_count"] = len(PERMISSION_KEYS) if is_super else len(perms)
        item["perm_count_text"] = "全部" if is_super else str(len(perms))
        item["account_count"] = account_counts.get(role["id"], 0)
        item["can_edit"] = can_edit_role_meta(conn, actor, role)
        item["can_grant"] = can_grant_role(conn, actor, role)
        item["can_delete"] = (
            not role["is_system"]
            and item["account_count"] == 0
            and can_manage_role(conn, actor, role)
        )
        result.append(item)
    return result


def role_filter_counts(conn, actor):
    roles = list_visible_roles(conn, actor)
    system_count = sum(1 for r in roles if r["is_system"])
    return {
        "all": len(roles),
        "system": system_count,
        "custom": len(roles) - system_count,
    }


def _generate_custom_code(conn):
    index = 1
    while True:
        code = "custom_%d" % index
        exists = conn.execute(
            "SELECT 1 FROM roles WHERE code = ?", (code,)
        ).fetchone()
        if exists is None:
            return code
        index += 1


def create_role(conn, name, description):
    name = (name or "").strip()
    description = (description or "").strip()
    if not name:
        return False, "角色名称不能为空"
    if len(name) > 30:
        return False, "角色名称不能超过 30 个字符"
    if len(description) > 200:
        return False, "角色说明不能超过 200 个字符"
    if conn.execute("SELECT 1 FROM roles WHERE name = ?", (name,)).fetchone():
        return False, "角色名称已存在"
    code = _generate_custom_code(conn)
    conn.execute(
        "INSERT INTO roles (code, name, description, is_system, created_at) VALUES (?, ?, ?, 0, ?)",
        (code, name, description, now_text()),
    )
    conn.commit()
    return True, "角色已创建"


def update_role_meta(conn, actor, role, name, description):
    if not can_manage_role(conn, actor, role):
        return False, "不能修改权限高于自己的角色"
    name = (name or "").strip()
    description = (description or "").strip()
    if not name:
        return False, "角色名称不能为空"
    if len(name) > 30:
        return False, "角色名称不能超过 30 个字符"
    if len(description) > 200:
        return False, "角色说明不能超过 200 个字符"
    duplicate = conn.execute(
        "SELECT 1 FROM roles WHERE name = ? AND id != ?", (name, role["id"])
    ).fetchone()
    if duplicate:
        return False, "角色名称已存在"
    conn.execute(
        "UPDATE roles SET name = ?, description = ? WHERE id = ?",
        (name, description, role["id"]),
    )
    conn.commit()
    return True, "角色信息已保存"


def grant_role_permissions(conn, actor, role, submitted_keys):
    if role["code"] == "super_admin":
        return False, "超级管理员的权限只读，始终拥有全部权限"
    if not can_grant_role(conn, actor, role):
        if not actor["is_super_admin"] and role["id"] == actor["role_id"]:
            return False, "不能修改自己所属角色的权限"
        if role["is_system"] and not actor["is_super_admin"]:
            return False, "系统角色的权限仅超级管理员可修改"
        return False, "不能修改权限高于自己的角色"
    perms = expand_perms(submitted_keys, load_implications(conn))
    if not actor["is_super_admin"] and not (perms <= actor["perms"]):
        return False, "不能授予自己没有的权限"
    conn.execute("DELETE FROM role_permissions WHERE role_id = ?", (role["id"],))
    for key in sorted(perms):
        conn.execute(
            "INSERT INTO role_permissions (role_id, permission_key) VALUES (?, ?)",
            (role["id"], key),
        )
    conn.commit()
    return True, "权限已保存"


def delete_role(conn, actor, role):
    if role["is_system"]:
        return False, "系统角色不可删除"
    if not can_manage_role(conn, actor, role):
        return False, "不能删除权限高于自己的角色"
    used = conn.execute(
        "SELECT COUNT(*) AS cnt FROM accounts WHERE role_id = ?", (role["id"],)
    ).fetchone()["cnt"]
    if used > 0:
        return False, "仍有 %d 个账号使用该角色，无法删除" % used
    conn.execute("DELETE FROM roles WHERE id = ?", (role["id"],))
    conn.commit()
    return True, "角色已删除"


def reset_system_defaults(conn):
    for code in ("admin", "user"):
        role = get_role_by_code(conn, code)
        if role is None:
            continue
        conn.execute(
            "DELETE FROM role_permissions WHERE role_id = ?", (role["id"],)
        )
        defaults = SYSTEM_ROLE_DEFAULTS.get(code) or []
        for key in sorted(expand_perms(defaults, load_implications(conn))):
            conn.execute(
                "INSERT INTO role_permissions (role_id, permission_key) VALUES (?, ?)",
                (role["id"], key),
            )
    conn.commit()
    return True, "已恢复系统角色的默认权限"
